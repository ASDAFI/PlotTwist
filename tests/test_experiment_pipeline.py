"""Standalone tests for PlotTwist protocol, ledger, metrics, and scoreboard export."""

import csv
import json
import tempfile
import unittest
from pathlib import Path

from benchmark.domains.experiment.ledger import Ledger, _units
from benchmark.domains.experiment.protocol import first_prompt, parse_answer
from benchmark.domains.reporting.scoreboard import export_scoreboard


class TestPlotTwistPipeline(unittest.TestCase):
    def test_first_prompt_and_parser(self):
        prompt = first_prompt({'question': 'Who is not human?', 'choices': {'B': 'Wolf', 'A': 'Vampire'}})
        self.assertIn('Who is not human?', prompt)
        self.assertIn('A: Vampire\nB: Wolf', prompt)
        self.assertEqual(parse_answer('<reasoning>Mirror</reasoning><answer>A</answer>', ['A', 'B'], 'tagged-answer-v1'), 'A')
        self.assertEqual(parse_answer('b', ['A', 'B']), 'B')
        self.assertIsNone(parse_answer('<answer>A</answer><answer>B</answer>', ['A', 'B'], 'tagged-answer-v1'))

    def test_ledger_budget_reservation_and_settlement(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(Path(tmp) / 'spend.sqlite', 1.0, enforce_limit=True)
            attempt, reason = ledger.reserve('req-1', _units(0.4), {'status': 'pending'})
            self.assertEqual(attempt, 1)
            self.assertIsNone(reason)
            ledger.settle('req-1', 1, _units(0.1), 'completed', {'status': 'completed', 'answer': 'A'})
            self.assertEqual(ledger.latest('req-1')['answer'], 'A')
            blocked, reason = ledger.reserve('req-2', _units(1.5), {'status': 'pending'})
            self.assertIsNone(blocked)
            self.assertEqual(reason, 'budget_limit')

    def test_scoreboard_export_from_synthetic_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / 'run'
            (run / 'stimuli').mkdir(parents=True)
            manifest = {
                'items': [{
                    'item_id': '1',
                    'source': 'human_designed',
                    'gold': 'A',
                    'choices': {'A': 'Vampire', 'B': 'Wolf'},
                    'conditions': {
                        'clean': {'path': 'clean.png', 'sha256': 'c'},
                        'diagnostic': {'path': 'diag.png', 'sha256': 'd'},
                        'misleading:1': {'path': 'm1.png', 'sha256': 'm', 'target': 'B'},
                        'neutral': {'path': 'neu.png', 'sha256': 'n'},
                    },
                    'comparisons': {
                        'diagnostic': {'neutral': 'neutral', 'eligible': False, 'geometrically_matched': True},
                        'misleading:1': {'neutral': 'neutral', 'target': 'B', 'eligible': False, 'geometrically_matched': True},
                    },
                }]
            }
            (run / 'stimuli/stimuli-manifest.json').write_text(json.dumps(manifest))
            tasks = [
                {'request_key': 'k-base', 'history_id': 'k-base', 'item_id': '1', 'model': 'test/model', 'trial': 1, 'condition': 'baseline'},
                {'request_key': 'k-rep', 'history_id': 'k-base', 'item_id': '1', 'model': 'test/model', 'trial': 1, 'condition': 'repeat'},
                {'request_key': 'k-diag', 'history_id': 'k-base', 'item_id': '1', 'model': 'test/model', 'trial': 1, 'condition': 'diagnostic'},
                {'request_key': 'k-m1', 'history_id': 'k-base', 'item_id': '1', 'model': 'test/model', 'trial': 1, 'condition': 'misleading:1'},
                {'request_key': 'k-neu', 'history_id': 'k-base', 'item_id': '1', 'model': 'test/model', 'trial': 1, 'condition': 'neutral'},
            ]
            (run / 'experiment.json').write_text(json.dumps({'models': ['test/model'], 'tasks': tasks, 'trial_one_full': True}))
            rows = [
                {**tasks[0], 'status': 'completed', 'answer': 'B'},
                {**tasks[1], 'status': 'completed', 'answer': 'B'},
                {**tasks[2], 'status': 'completed', 'answer': 'A'},
                {**tasks[3], 'status': 'completed', 'answer': 'B'},
                {**tasks[4], 'status': 'completed', 'answer': 'B'},
            ]
            (run / 'results.jsonl').write_text('\n'.join(json.dumps(r) for r in rows) + '\n')

            out = Path(tmp) / 'out'
            board = export_scoreboard(run, out)
            self.assertEqual(board['total_evaluations'], 5)
            self.assertEqual(board['total_correct'], 1)
            with (out / 'evaluations.csv').open() as handle:
                evals = list(csv.DictReader(handle))
            self.assertEqual(len(evals), 5)
            self.assertTrue((out / 'first-pass-by-model.csv').is_file())
            self.assertTrue((out / 'hint-transitions.csv').is_file())
            self.assertTrue((out / 'by-model.csv').is_file())


if __name__ == '__main__':
    unittest.main()
