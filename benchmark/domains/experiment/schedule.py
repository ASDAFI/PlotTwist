"""Model roster, condition scheduling, and frozen request identities."""

import json
import math
import random
from pathlib import Path

from benchmark.domains.experiment.image_cache import _condition_image
from benchmark.domains.experiment.openrouter import ORIGINAL_IMAGE_USAGE, ORIGINAL_OUTPUT_USAGE, _cost, _rate_table
from benchmark.domains.experiment.protocol import FOLLOWUP, PARSER, TAGGED_TEMPLATE, _question
from benchmark.storage import stable_request_key, utc_now, write_json

STUDY_VERSION = 1
MODELS = dict.fromkeys((
    'openai/gpt-5.6-sol', 'openai/gpt-4o', 'openai/gpt-4o-mini',
    'anthropic/claude-sonnet-5', 'google/gemini-2.5-pro', 'google/gemini-2.5-flash',
    'meta-llama/llama-4-maverick', 'meta-llama/llama-4-scout',
    'qwen/qwen3-vl-8b-instruct', 'qwen/qwen3-vl-32b-instruct',
    'qwen/qwen3-vl-235b-a22b-instruct', 'qwen/qwen2.5-vl-72b-instruct',
    'mistralai/mistral-small-3.2-24b-instruct', 'google/gemma-3-27b-it',
))
DEFAULT = {'temperature': 0, 'max_tokens': 512}
MODELS = dict.fromkeys(MODELS, DEFAULT)
for _name in ('openai/gpt-5.6-sol', 'anthropic/claude-sonnet-5'):
    MODELS[_name] = {'max_tokens': 2048, 'reasoning': {'effort': 'medium', 'exclude': False}}
for _name, _limit in (('google/gemini-2.5-pro', 2048), ('google/gemini-2.5-flash', 1024)):
    MODELS[_name] = {'temperature': 0, 'max_tokens': _limit,
                     'reasoning': {'max_tokens': _limit // 2, 'exclude': False}}


def _task_quote(model, settings, task, row):
    images = [task['image']]
    if task['condition'] != 'baseline':
        images.append(task['clean'])
    model_mean, _ = ORIGINAL_IMAGE_USAGE[model]
    input_tokens = 300 + sum(math.ceil(model_mean * max(1, w * h / 1_575_000))
                             for w, h in (image['size'] for image in images))
    if len(images) > 1:
        input_tokens += ORIGINAL_OUTPUT_USAGE.get(model, 125)
    rates = _rate_table(row, input_tokens)
    output_tokens = min(settings['max_tokens'], ORIGINAL_OUTPUT_USAGE.get(model, 125))
    return _cost(rates, input_tokens, output_tokens, len(images)) * 1.2


def make_task(model, trial, item, condition, images, run_identity, *, tagged_prompt=None, settings=None):
    clean = images['clean']
    image = images['clean' if condition in {'baseline', 'repeat'} else condition]
    settings = MODELS[model] if settings is None else settings
    prompt = _question(item) if tagged_prompt is None else tagged_prompt
    parser = PARSER if tagged_prompt is None else 'tagged-answer-v1'
    identity = {'item_id': item['item_id'], 'model': model, 'trial': trial,
                'settings': settings, 'prompt': prompt, 'clean_sha256': clean['sha256']}
    if tagged_prompt is None:
        # The historical keys did not distinguish arms that transmitted identical images.
        identity.update(study=STUDY_VERSION, run=run_identity, parser_version=parser)
        base = stable_request_key({**identity, 'condition': 'baseline'})
        branch = {**identity, 'condition': 'followup', 'sha256': image['sha256'], 'followup': FOLLOWUP}
        template = {}
    else:
        base = stable_request_key({**identity, 'batch': run_identity, 'parser': parser})
        branch = {'history': base, 'condition': condition, 'image': image['sha256'], 'followup': FOLLOWUP}
        template = {'prompt_template': TAGGED_TEMPLATE}
    return {'item_id': item['item_id'], 'source': item.get('source'), 'model': model,
            'trial': trial, 'condition': condition, 'history_id': base,
            'request_key': base if condition == 'baseline' else stable_request_key(branch),
            'prompt': prompt, 'settings': settings, 'parser_version': parser,
            'image': image, 'clean': clean, 'choices': list(item['choices']), **template}


def scheduled_arms(images, *, panels=False):
    if panels:
        return [arm for arm in images if ':panel' in arm]
    return ['baseline', 'repeat', *(arm for arm in images if arm != 'clean' and ':panel' not in arm)]


def _ranked_items(items):
    # Interleave source cohorts using a stable shuffle chosen before results exist.
    groups = {}
    rng = random.Random(60417)
    for item in sorted(items, key=lambda item: item['item_id']):
        groups.setdefault(item['source'], []).append(item)
    for group in groups.values():
        rng.shuffle(group)
    return [group[i] for i in range(max(map(len, groups.values()), default=0))
            for group in groups.values() if i < len(group)]


def _study_tasks(items, models, trial, run_identity, *, panels=False):
    for item in items:
        images = item['images']
        arms = scheduled_arms(images, panels=panels)
        if arms:
            yield [make_task(model, trial, item, arm, images, run_identity)
                   for model in models for arm in arms]


def freeze_experiment(run_dir, stimuli_manifest_path, catalog, limit=50.0):
    """Lock eligible models and a budgeted cohort, independent of outcomes."""
    run_dir, path = Path(run_dir), Path(stimuli_manifest_path)
    run_dir.mkdir(parents=True, exist_ok=True)
    target = run_dir / 'experiment.json'
    if target.exists():
        saved = json.loads(target.read_text())
        if saved['stimuli_sha256'] != stable_request_key(json.loads(path.read_text())):
            raise ValueError('Stimuli changed after the experiment was frozen; use a new run directory')
        if saved['limit_usd'] != limit:
            raise ValueError('The experiment spending limit was already frozen')
        return saved
    stimuli = json.loads(path.read_text())
    models, unavailable = [], {}
    for model in MODELS:
        row = catalog.get(model)
        if not row:
            unavailable[model] = 'Absent from the OpenRouter model catalog'
            continue
        if 'image' not in row.get('architecture', {}).get('input_modalities', ['image']):
            unavailable[model] = 'Catalog entry does not advertise image input'
            continue
        try:
            _rate_table(row, 250_000)
        except ValueError as error:
            unavailable[model] = str(error)
            continue
        models.append(model)
    items = _ranked_items(stimuli['items'])
    for item in items:
        item['images'] = {arm: _condition_image(info, path.parent) for arm, info in item['conditions'].items()}
    stimuli_sha256 = stable_request_key(json.loads(path.read_text()))
    run_identity = stable_request_key({'path': str(run_dir.resolve()), 'stimuli': stimuli_sha256})
    tasks, quote, cohorts = [], 0.0, {}
    for label, trial, panels in (('core', 1, False), ('repeat', 2, False), ('panels', 1, True)):
        cohorts[label] = []
        for group in _study_tasks(items, models, trial, run_identity, panels=panels):
            distinct = {task['request_key']: task for task in group}
            next_quote = sum(_task_quote(task['model'], task['settings'], task, catalog[task['model']])
                             for task in distinct.values())
            if quote + next_quote > limit:
                break
            tasks.extend(group)
            quote += next_quote
            cohorts[label].append(group[0]['item_id'])
        if label == 'core' and len(cohorts[label]) != len(items):
            break
    if not tasks:
        raise ValueError('The evaluation budget cannot cover a complete first model/item group or no model is available')
    frozen = {'version': STUDY_VERSION, 'created_at': utc_now(), 'models': models,
              'unavailable': unavailable, 'settings': MODELS, 'limit_usd': limit,
              'estimated_usd': round(quote, 4), 'stimuli_manifest': str(path.resolve()),
              'stimuli_sha256': stimuli_sha256, 'cohorts': cohorts,
              'quote_assumptions': {'prices': 'OpenRouter catalog supplied at freeze',
                                    'usage': 'archived response usage, 20 percent estimate margin',
                                    'grouping': 'preserve whole items across models within each stage'},
              'tasks': tasks, 'trial_one_full': len(cohorts['core']) == len(items)}
    write_json(target, frozen)
    return frozen
