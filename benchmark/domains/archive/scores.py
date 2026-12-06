"""Resolve one scored choice per scheduled answer from persisted evidence."""

from benchmark.domains.experiment.recovery import resolved_results
from benchmark.domains.experiment.runner import read_results

from benchmark.storage import load


def score_rows(run, *, manifest=None, plan=None):
    raw = read_results(run)
    primary = resolved_results(run, raw, include_forced=False)
    register = load(run / 'answer-recovery.json', {})
    resolved = resolved_results(run, raw) if register.get('final_policy') == 'completed-choice' else primary
    supplemental = load(run / 'supplemental-answer-recovery.json', {}).get('entries', {})
    if manifest is None:
        manifest = load(run / 'stimuli/stimuli-manifest.json')
    items = {item['item_id']: item for item in manifest['items']}
    if supplemental and set(supplemental) != {r['request_key'] for r in primary if r['answer'] is None}:
        raise ValueError(f'Supplemental coverage disagrees with primary scores in {run}')
    scored = []
    for row in resolved:
        extra = supplemental.get(row['request_key'], {})
        if extra and (extra['model'] != row['model'] or extra['condition'] != row['condition']):
            raise ValueError(f'Supplemental request does not match {row["request_key"]}')
        answer = extra.get('answer', row['answer'])
        item = items[row['item_id']]
        if answer is not None and answer not in item['choices']:
            raise ValueError(f'Illegal scored choice for {row["request_key"]}')
        method = extra.get('method') or row.get('recovery_method') or ('direct' if answer else 'unresolved')
        scored.append({**row, 'answer': answer, 'score_method': method,
                       'score_request_key': (extra.get('extraction') or {}).get('request_key')
                       or extra.get('request_key') or row.get('extraction_request_key')
                       or row.get('response_request_key') or row['request_key']})
    if plan is None:
        plan = load(run / 'experiment.json')
    if len(scored) != len(plan['tasks']) or {r['request_key'] for r in scored} != {
        task['request_key'] for task in plan['tasks']
    }:
        raise ValueError(f'Results do not cover the frozen schedule in {run}')
    return raw, primary, scored


def choice_category(item, answer):
    if answer is None:
        return 'unresolved'
    if answer == item['gold']:
        return 'intended'
    targets = {v['target'] for k, v in item['comparisons'].items() if k.startswith('misleading:')}
    return 'lure' if answer in targets else 'other'
