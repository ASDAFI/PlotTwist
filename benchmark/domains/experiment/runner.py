"""Dispatch scheduled requests and resume from stored attempts."""

import fcntl
import hashlib
import json
import math
import random
import time
from collections import Counter, defaultdict, deque
from collections.abc import Mapping
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

from benchmark.domains.experiment.image_cache import _ImageDataCache, _image_text, _wire_messages
from benchmark.domains.experiment.ledger import _is_finished
from benchmark.domains.experiment.protocol import FOLLOWUP, _message_parts, _reasoning_provider, _response_message
from benchmark.paths import asset_path
from benchmark.storage import atomic_writer, utc_now, write_json


def _call_task(client, task, baseline=None, image_cache=None):
    first = _image_text(task['prompt'], task['clean'])
    messages = [first]
    if baseline:
        origin = _response_message(baseline['raw_response'])
        reply = {'role': 'assistant', 'content': baseline['text']}
        if origin.get('reasoning_details'):
            reply['reasoning_details'] = origin['reasoning_details']
        messages.extend([reply, _image_text(FOLLOWUP, task['image'])])
    payload = {'model': task['model'], 'messages': _wire_messages(messages, image_cache), **task['settings']}
    if baseline:
        provider = _reasoning_provider(origin.get('reasoning_details') or [])
        if provider:
            payload['provider'] = {'only': [provider], 'allow_fallbacks': False}
    media = [part['image_url']['url'].split(';', 1)[0].removeprefix('data:')
             for part in _message_parts(payload['messages']) if part.get('type') == 'image_url']
    meta = {**task, 'request': {**payload, 'messages': messages, 'wire_image_formats': media}}
    return client.complete(task['request_key'], payload, meta)


def _ordered(tasks):
    shuffled = list(tasks)
    random.Random(60417).shuffle(shuffled)
    return shuffled


def _initial_queues(tasks, known, priority_items=()):
    baselines, followups, waiting = defaultdict(deque), defaultdict(deque), defaultdict(list)
    unique = {task['request_key']: task for task in tasks}
    ordered = _ordered(unique.values())
    if priority_items:
        ordered.sort(key=lambda task: task.get('item_id') not in priority_items)
    for task in ordered:
        if _is_finished(known.get(task['request_key'])):
            continue
        model = task['model']
        if task['condition'] == 'baseline':
            baselines[model].append(task)
        elif known.get(task['history_id'], {}).get('status') == 'completed':
            followups[model].append(task)
        else:
            waiting[task['history_id']].append(task)
    return baselines, followups, waiting


def _next_task(models, baselines, followups, in_flight, caps, prefer_followup, blocked):
    for _ in range(len(models)):
        model = models[0]
        models.rotate(-1)
        if model in blocked or in_flight[model] >= caps[model]:
            continue
        first, second = (followups, baselines) if prefer_followup else (baselines, followups)
        pending = first[model] or second[model]
        if pending:
            return pending.popleft()
    return None


def _run_stage(tasks, client, workers, max_tasks, progress, ready_first, per_model, image_cache,
               priority_items=()):
    keys = {task['request_key'] for task in tasks} | {task['history_id'] for task in tasks}
    known = client.ledger.records(keys)
    baselines, followups, waiting = _initial_queues(tasks, known, priority_items)
    models = deque(sorted(set(baselines) | set(followups)))
    if not models:
        return []
    default = max(1, math.ceil(workers / len(models)))
    caps = {model: max(1, min(workers, per_model.get(model, default)
                             if isinstance(per_model, Mapping) else per_model or default))
            for model in models}
    in_flight = Counter()
    blocked = set()
    results = []
    dispatched = 0
    prefer_followup = ready_first
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {}
        while True:
            while len(futures) < workers and not client.stop.is_set() and (
                max_tasks is None or dispatched < max_tasks
            ):
                task = _next_task(models, baselines, followups, in_flight, caps, prefer_followup, blocked)
                if task is None:
                    break
                model = task['model']
                is_baseline = task['condition'] == 'baseline'
                parent = None if is_baseline else known[task['history_id']]
                futures[pool.submit(_call_task, client, task, parent, image_cache)] = task
                in_flight[model] += 1
                dispatched += 1
                prefer_followup = is_baseline
            if not futures:
                break
            finished, _ = wait(futures, return_when=FIRST_COMPLETED)
            for future in finished:
                task = futures.pop(future)
                model = task['model']
                in_flight[model] -= 1
                row = future.result()
                results.append(row)
                if row.get('reason') == 'upstream_cooldown':
                    blocked.add(model)
                if task['condition'] == 'baseline' and row['status'] == 'completed':
                    known[task['request_key']] = row
                    followups[model].extend(waiting.pop(task['request_key'], []))
                if progress:
                    progress(task, row)
    return results


def _record_progress(run_dir, plan, client, callback):
    keys = {task['request_key'] for task in plan['tasks']}
    settled = {key: row['status'] for key, row in client.ledger.records(keys).items() if _is_finished(row)}
    counts = Counter(settled.values())
    attempted = 0
    starting_settled = len(settled)
    started = time.monotonic()
    last_write = 0

    def write(stage, task=None, row=None):
        nonlocal attempted, last_write
        now = time.monotonic()
        if task is not None:
            attempted += 1
            if _is_finished(row) and task['request_key'] not in settled:
                settled[task['request_key']] = row['status']
                counts[row['status']] += 1
            if callback:
                callback(task, row)
        if task is None or attempted % 32 == 0 or now - last_write >= 5:
            last_write = now
            write_json(run_dir / 'progress.json', {
                'stage': stage, 'unique_tasks': len(keys),
                'completed': counts['completed'], 'missing': counts['missing'],
                'pending': len(keys) - len(settled), 'executed_this_process': attempted,
                'pause_reason': client.pause_reason,
                'process_tasks_per_minute': round(60 * attempted / max(1, now - started), 1),
                'process_settled_per_minute': round(60 * (len(settled) - starting_settled) /
                                                    max(1, now - started), 1),
                'updated_at': utc_now(), 'budget': client.ledger.budget(),
            })

    return write


def run_experiment(run_dir, client, max_workers=12, max_tasks=None, progress=None, ready_first=False,
                   per_model=None, lossless_images=False, matched_first=False, hosted_images_only=False):
    run_dir = Path(run_dir)
    plan = json.loads((run_dir / 'experiment.json').read_text())
    for task in plan['tasks']:
        for field in ('image', 'clean'):
            prior_path = Path(task[field]['path'])
            if not prior_path.is_file():
                task[field]['path'] = str(asset_path(prior_path))
    images = {image['path']: image['sha256'] for task in plan['tasks'] for image in (task['image'], task['clean'])}
    for path, sha256 in images.items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != sha256:
            raise ValueError(f'Frozen stimulus checksum changed for {Path(path).name}')
    remaining = max_tasks
    notify = _record_progress(run_dir, plan, client, progress)
    cache_dir = run_dir / 'image-cache'
    if lossless_images and (cache_dir / 'manifest.json').exists():
        from benchmark.domains.experiment.image_cache import PreparedImageCache
        urls_path = cache_dir / 'urls.json'
        urls = json.loads(urls_path.read_text()) if urls_path.exists() else None
        image_cache = PreparedImageCache(cache_dir, urls=urls)
    else:
        image_cache = _ImageDataCache(lossless=lossless_images)
    if hosted_images_only and not hasattr(image_cache, 'has_url'):
        raise ValueError('Prepare and upload image assets before using hosted-images-only')
    priority_items = set()
    if matched_first:
        manifest = json.loads(asset_path(plan['stimuli_manifest']).read_text())
        priority_items = {item['item_id'] for item in manifest['items']
                          if any(pair.get('geometrically_matched') for pair in item['comparisons'].values())}
    try:
        for stage_name, trial, include_panels in (
            ('core', 1, False), ('repeat', 2, False), ('panels', 1, True)
        ):
            stage = [task for task in plan['tasks']
                     if task['trial'] == trial and (':panel' in task['condition']) == include_panels
                     and (not hosted_images_only or
                          all(image_cache.has_url(task[name]) for name in ('image', 'clean')))]
            if not stage:
                continue
            notify(stage_name)
            results = _run_stage(stage, client, max_workers, remaining,
                                 lambda task, row: notify(stage_name, task, row),
                                 ready_first, per_model, image_cache, priority_items)
            if remaining is not None:
                remaining -= len(results)
            if any(row.get('reason') == 'budget_limit' for row in results):
                client.pause_reason = client.pause_reason or 'local_budget_limit'
            if remaining == 0 or client.stop.is_set() or client.pause_reason == 'local_budget_limit':
                break
    finally:
        rows = export_results(run_dir, client.ledger)
        notify('paused' if any(not _is_finished(row) for row in rows) else 'finished')
    return rows


def export_results(run_dir, ledger):
    run_dir = Path(run_dir)
    with (run_dir / 'results.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _export_results(run_dir, ledger)


def _export_results(run_dir, ledger):
    tasks = json.loads((run_dir / 'experiment.json').read_text())['tasks']
    known = ledger.records({task['request_key'] for task in tasks})
    rows = []
    for task in tasks:
        row = known.get(task['request_key'])
        if row and not _is_finished(row):
            row = {**row, 'status': 'pending', 'reason': 'retry_pending', 'answer': None}
        if not row:
            baseline = known.get(task['history_id'])
            no_baseline = _is_finished(baseline) and baseline.get('status') == 'missing'
            row = {**task, 'status': 'missing' if no_baseline else 'pending',
                   'reason': 'unavailable_baseline' if no_baseline else 'not_run', 'answer': None}
        else:
            row = {**row, 'condition': task['condition'], 'image': task['image']}
        rows.append(row)
    target = run_dir / 'results.jsonl'
    with atomic_writer(target) as file:
        for row in rows:
            file.write(json.dumps(row, ensure_ascii=False) + '\n')
    return rows


def read_results(run_dir):
    path = Path(run_dir) / 'results.jsonl'
    if not path.exists():
        return []
    with path.open() as input_stream:
        return [json.loads(line) for line in input_stream if line.strip()]
