"""Export PlotTwist controlled metrics and evaluation CSVs from a completed run."""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

from benchmark.domains.archive.scores import score_rows
from benchmark.domains.reporting.metrics import study_metrics
from benchmark.storage import load, write_json


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def export_scoreboard(run_dir: Path, output_dir: Path, *, ratings_path: Path | None = None):
    """Compute v002-compatible controlled metrics and write all result CSVs and scoreboard.json."""
    run = Path(run_dir)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    manifest = load(run / 'stimuli/stimuli-manifest.json')
    plan = load(run / 'experiment.json')
    ratings = load(ratings_path, {}) if ratings_path else load(run / 'human-ratings.json', {})
    _, primary, scored = score_rows(run, manifest=manifest, plan=plan)
    items = {item['item_id']: item for item in manifest['items']}
    metrics = study_metrics(manifest, scored, ratings, plan)

    # 1. evaluations.csv (one row per scheduled evaluation)
    eval_rows = []
    for row in scored:
        gold = items[row['item_id']]['gold']
        eval_rows.append({
            'item_id': row['item_id'],
            'model': row['model'],
            'trial': row['trial'],
            'condition': row['condition'],
            'correct': row['answer'] == gold,
        })
    _write_csv(out / 'evaluations.csv', ['item_id', 'model', 'trial', 'condition', 'correct'], eval_rows)

    # 2. by-model.csv (primary vs. recovered counts for all replies and first look)
    primary_by_key = {row['request_key']: row for row in primary}
    by_model_rows = []
    for scope, pred in (('all replies', lambda r: True), ('first look', lambda r: r['condition'] == 'baseline')):
        counts = {}
        for row in scored:
            if not pred(row):
                continue
            model = row['model']
            gold = items[row['item_id']]['gold']
            pri = primary_by_key[row['request_key']]
            bucket = counts.setdefault(model, Counter())
            bucket['replies'] += 1
            bucket['primary_missing_choice'] += int(pri['answer'] is None)
            bucket['primary_correct'] += int(pri['answer'] == gold)
            bucket['recovered_missing_choice'] += int(row['answer'] is None)
            bucket['recovered_correct'] += int(row['answer'] == gold)
        for model in sorted(counts):
            bucket = counts[model]
            by_model_rows.append({
                'scope': scope,
                'model': model,
                'replies': bucket['replies'],
                'primary_missing_choice': bucket['primary_missing_choice'],
                'primary_correct': bucket['primary_correct'],
                'recovered_missing_choice': bucket['recovered_missing_choice'],
                'recovered_correct': bucket['recovered_correct'],
            })
    _write_csv(
        out / 'by-model.csv',
        ['scope', 'model', 'replies', 'primary_missing_choice', 'primary_correct',
         'recovered_missing_choice', 'recovered_correct'],
        by_model_rows,
    )

    # 3. first-pass-by-model.csv (Trial 1 unmarked riddles)
    t1 = metrics['baseline_trials'].get(1) or metrics['baseline_trials'].get('1') or {}
    first_pass_rows = []
    tot_intended = tot_lure = tot_other = 0
    for model, counts in sorted(t1.items(), key=lambda kv: (-kv[1]['correct'], kv[0])):
        c, t, o = counts['correct'], counts['target'], counts['other']
        n = c + t + o
        tot_intended += c
        tot_lure += t
        tot_other += o
        first_pass_rows.append({
            'model': model,
            'intended_count': c,
            'lure_count': t,
            'other_count': o,
            'total': n,
            'intended_pct': round(100.0 * c / n, 1) if n else 0.0,
            'lure_pct': round(100.0 * t / n, 1) if n else 0.0,
            'other_pct': round(100.0 * o / n, 1) if n else 0.0,
        })
    tot_n = tot_intended + tot_lure + tot_other
    if tot_n:
        first_pass_rows.append({
            'model': 'ALL_MODELS',
            'intended_count': tot_intended,
            'lure_count': tot_lure,
            'other_count': tot_other,
            'total': tot_n,
            'intended_pct': round(100.0 * tot_intended / tot_n, 1),
            'lure_pct': round(100.0 * tot_lure / tot_n, 1),
            'other_pct': round(100.0 * tot_other / tot_n, 1),
        })
    _write_csv(
        out / 'first-pass-by-model.csv',
        ['model', 'intended_count', 'lure_count', 'other_count', 'total',
         'intended_pct', 'lure_pct', 'other_pct'],
        first_pass_rows,
    )

    # 4. hint-transitions.csv (paired hint vs. neutral control + geometry sensitivity)
    pooled = metrics['pooled_neutral']
    geom = metrics['effects']['geometry']
    repeat = metrics['first_trial_clean_repeat']

    def _pct(num, den):
        return round(100.0 * num / den, 1) if den else None

    hint_rows = []
    for key, label in (('diagnostic', 'Correction (diagnostic hint)'), ('lure', 'Switch to named lure (misleading hint)')):
        entry = pooled[key]
        iv = entry['interval'] or [None, None]
        hint_rows.append({
            'event': label,
            'scope': 'trial_1_paired_neutral',
            'riddles': entry['items'],
            'eligible_pairs': entry['at_risk'],
            'hint_events': entry['treated_events'],
            'neutral_events': entry['control_events'],
            'hint_pct': _pct(entry['treated_events'], entry['at_risk']),
            'neutral_pct': _pct(entry['control_events'], entry['at_risk']),
            'diff_pp': round(entry['value'], 1) if entry['value'] is not None else None,
            'ci_low_pp': round(iv[0], 1) if iv[0] is not None else None,
            'ci_high_pp': round(iv[1], 1) if iv[1] is not None else None,
        })
    for key, label in (('diagnostic', 'Correction (matched-layout sensitivity)'), ('lure', 'Switch to named lure (matched-layout sensitivity)')):
        entry = geom[key]
        iv = entry['interval'] or [None, None]
        hint_rows.append({
            'event': label,
            'scope': 'matched_layout_both_trials',
            'riddles': entry['items'],
            'eligible_pairs': entry['pairs'],
            'hint_events': entry['treated_events'],
            'neutral_events': entry['control_events'],
            'hint_pct': _pct(entry['treated_events'], entry['at_risk']),
            'neutral_pct': _pct(entry['control_events'], entry['at_risk']),
            'diff_pp': round(entry['value'], 1) if entry['value'] is not None else None,
            'ci_low_pp': round(iv[0], 1) if iv[0] is not None else None,
            'ci_high_pp': round(iv[1], 1) if iv[1] is not None else None,
        })
    hint_rows.append({
        'event': 'Unmarked clean repeat switch',
        'scope': 'trial_1_repeat',
        'riddles': repeat['items'],
        'eligible_pairs': repeat['pairs'],
        'hint_events': repeat['switched'],
        'neutral_events': '',
        'hint_pct': _pct(repeat['switched'], repeat['pairs']),
        'neutral_pct': '',
        'diff_pp': '',
        'ci_low_pp': '',
        'ci_high_pp': '',
    })
    _write_csv(
        out / 'hint-transitions.csv',
        ['event', 'scope', 'riddles', 'eligible_pairs', 'hint_events', 'neutral_events',
         'hint_pct', 'neutral_pct', 'diff_pp', 'ci_low_pp', 'ci_high_pp'],
        hint_rows,
    )

    total_correct = sum(1 for row in eval_rows if row['correct'])
    scoreboard = {
        'dataset_items': len(items),
        'models': len(metrics['planned_models']),
        'total_evaluations': len(eval_rows),
        'total_correct': total_correct,
        'pooled_accuracy_pct': round(100.0 * total_correct / len(eval_rows), 2) if eval_rows else 0.0,
        'first_pass': first_pass_rows,
        'hint_transitions': hint_rows,
        'by_model': by_model_rows,
    }
    write_json(out / 'scoreboard.json', scoreboard)
    return scoreboard
