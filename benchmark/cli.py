"""Command-line entry points for running the PlotTwist benchmark experiment."""

import argparse
import json
from pathlib import Path

from benchmark.storage import load, write_json


def _cmd_prepare(args):
    from benchmark.domains.dataset.annotations import load_dataset
    from benchmark.domains.dataset.stimuli import prepare_stimuli
    from benchmark.domains.experiment.openrouter import fetch_models, resolve_key
    from benchmark.domains.experiment.schedule import freeze_experiment

    items = load_dataset(args.dataset)
    run_dir = args.run_dir.resolve()
    stimuli_dir = run_dir / 'stimuli'
    manifest = prepare_stimuli(items, stimuli_dir)
    if args.catalog:
        catalog = load(args.catalog)
    else:
        key = resolve_key(args.api_key_file)
        catalog = fetch_models(key)
        write_json(run_dir / 'model-catalog.json', catalog)
    plan = freeze_experiment(run_dir, stimuli_dir / 'stimuli-manifest.json', catalog, limit=args.budget_usd)
    return {
        'status': 'prepared',
        'run_dir': str(run_dir),
        'items': len(manifest['items']),
        'models': len(plan['models']),
        'tasks': len(plan['tasks']),
        'estimated_usd': plan['estimated_usd'],
    }


def _cmd_run(args):
    from benchmark.domains.experiment.image_cache import _ImageDataCache, prepare_images
    from benchmark.domains.experiment.ledger import Ledger
    from benchmark.domains.experiment.openrouter import OpenRouter, fetch_models, resolve_key
    from benchmark.domains.experiment.runner import run_experiment

    run_dir = args.run_dir.resolve()
    plan = load(run_dir / 'experiment.json')
    key = resolve_key(args.api_key_file)
    catalog_path = run_dir / 'model-catalog.json'
    catalog = load(catalog_path) if catalog_path.exists() else fetch_models(key)
    ledger = Ledger(run_dir / 'spending.sqlite', args.budget_usd, enforce_limit=args.budget_usd is not None)
    client = OpenRouter(key, ledger, catalog)
    cache = _ImageDataCache(lossless=True)
    if args.prepare_image_cache:
        images = [img for task in plan['tasks'] for img in (task['image'], task['clean'])]
        prepare_images(images, run_dir / 'image-cache')
    return run_experiment(
        run_dir,
        client,
        workers=args.workers,
        max_tasks=args.max_tasks,
        image_cache=cache,
    )


def _cmd_recover(args):
    from benchmark.domains.experiment.ledger import Ledger
    from benchmark.domains.experiment.openrouter import OpenRouter, fetch_models, resolve_key
    from benchmark.domains.experiment.recovery import recover_answers

    run_dir = args.run_dir.resolve()
    key = resolve_key(args.api_key_file)
    catalog_path = run_dir / 'model-catalog.json'
    catalog = load(catalog_path) if catalog_path.exists() else fetch_models(key)
    ledger = Ledger(run_dir / 'spending.sqlite', args.budget_usd, enforce_limit=args.budget_usd is not None)
    client = OpenRouter(key, ledger, catalog)
    return recover_answers(run_dir, client, workers=args.workers, max_items=args.max_items)


def _cmd_score(args):
    from benchmark.domains.reporting.scoreboard import export_scoreboard

    return export_scoreboard(args.run_dir.resolve(), args.output_dir.resolve(), ratings_path=args.ratings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)

    prep = sub.add_parser('prepare', help='Validate dataset, render stimuli, and freeze experiment schedule')
    prep.add_argument('--dataset', type=Path, required=True, help='Directory containing images/ and json/')
    prep.add_argument('--run-dir', type=Path, required=True, help='Output run directory')
    prep.add_argument('--budget-usd', type=float, default=50.0, help='Target collection budget in USD')
    prep.add_argument('--catalog', type=Path, help='Optional saved OpenRouter model catalog JSON')
    prep.add_argument('--api-key-file', type=Path, help='Optional file containing OpenRouter API key')

    run = sub.add_parser('run', help='Execute or resume scheduled OpenRouter evaluation calls')
    run.add_argument('--run-dir', type=Path, required=True, help='Prepared run directory')
    run.add_argument('--budget-usd', type=float, required=True, help='Cumulative USD spending cap')
    run.add_argument('--workers', type=int, default=8, help='Concurrent worker threads')
    run.add_argument('--max-tasks', type=int, help='Optional maximum number of tasks for this invocation')
    run.add_argument('--prepare-image-cache', action='store_true', help='Pre-encode lossless WebP/PNG image cache')
    run.add_argument('--api-key-file', type=Path, help='Optional file containing OpenRouter API key')

    rec = sub.add_parser('recover', help='Recover explicit choices and run forced-choice resolution on incomplete replies')
    rec.add_argument('--run-dir', type=Path, required=True, help='Completed run directory')
    rec.add_argument('--budget-usd', type=float, required=True, help='Cumulative USD spending cap')
    rec.add_argument('--workers', type=int, default=4, help='Concurrent worker threads')
    rec.add_argument('--max-items', type=int, help='Optional maximum number of recovery items')
    rec.add_argument('--api-key-file', type=Path, help='Optional file containing OpenRouter API key')

    score = sub.add_parser('score', help='Compute controlled metrics and export result CSVs and scoreboard.json')
    score.add_argument('--run-dir', type=Path, required=True, help='Run directory with results.jsonl and stimuli manifest')
    score.add_argument('--output-dir', type=Path, default=Path('results'), help='Directory to write CSVs and scoreboard.json')
    score.add_argument('--ratings', type=Path, help='Optional human ratings JSON')

    args = parser.parse_args()
    handlers = {'prepare': _cmd_prepare, 'run': _cmd_run, 'recover': _cmd_recover, 'score': _cmd_score}
    try:
        result = handlers[args.command](args)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (ValueError, OSError, RuntimeError) as error:
        parser.exit(1, str(error) + '\n')
