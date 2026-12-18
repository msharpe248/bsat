import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import compare_seeds as runner


class SeedTests(unittest.TestCase):
    def test_recorded_comparison(self):
        root = Path(__file__).resolve().parents[1] / 'benchmark_results'
        checks = json.loads((root / 'satcomp-multiseed-checks.json').read_text())
        path = root / checks['report']
        self.assertEqual(checks['report_sha256'], runner.digest(path))
        report = json.loads(path.read_text())
        self.assertEqual(report['revision']['bsat'], checks['revision'])
        self.assertEqual(report['sha256']['bsat'], checks['binary_sha256'])
        self.assertEqual(report['manifest'], runner.PACK + '.json')
        manifest = root / report['manifest']
        config = json.loads(manifest.read_text())
        self.assertEqual(report['manifest_sha256'], runner.digest(manifest))
        self.assertEqual(checks['manifest_sha256'], report['manifest_sha256'])
        seeds = config['solver_seeds']
        self.assertEqual(seeds, report['solver_seeds'])
        self.assertEqual([report['timeout']], config['cutoffs_seconds'])
        labels = {Path(r['path']).name[:32]: r['expected'] for r in config['cases']}
        for name in runner.SOLVERS:
            times = report['solved_seconds'][name]
            self.assertEqual(runner.summarize(times, labels, seeds, report['timeout']),
                             report['scores'][name])
        measured = report['solved_seconds']['bsat']
        baseline = report['solved_seconds']['baseline']
        gained = {(key, seed) for key, samples in measured.items()
                  for i, seed in enumerate(seeds)
                  if samples[i] is not None and baseline[key][i] is None}
        repeats = report['gain_repeat']['runs']
        self.assertCountEqual([(row['gbd'], row['seed'], row['solver']) for row in repeats],
                              [(key, seed, name) for key, seed in gained
                               for name in ('baseline', 'bsat')])
        expected = {key for key, samples in measured.items()
                    if labels[key] == 'UNSAT' and any(t is not None for t in samples)}
        self.assertEqual(set(checks['by_gbd']), expected)
        self.assertEqual(checks['checked'], len(expected))
        drat = sum(r['method'] == 'binary DRAT' for r in checks['by_gbd'].values())
        self.assertEqual(checks['binary_drat'], drat)
        self.assertEqual(checks['exhaustive'], len(expected) - drat)
        for key, record in checks['by_gbd'].items():
            if record['method'] == 'exhaustive unit propagation':
                self.assertIn(record['split_variables'], range(33))
                self.assertRegex(record['kernel_input_sha256'], '^[a-f0-9]{64}$')
                continue
            self.assertIsNotNone(measured[key][seeds.index(record['seed'])])
            self.assertEqual(record['method'], 'binary DRAT')
            self.assertRegex(record['proof_sha256'], '^[a-f0-9]{64}$')
            self.assertGreater(record['proof_bytes'], 0)

    def test_coverage_and_penalties(self):
        labels = {'a': 'SAT', 'b': 'UNSAT', 'c': 'SAT'}
        times = {'a': [0, 1], 'b': [2, None], 'c': [None, None]}
        scores = runner.summarize(times, labels, [2, 5], 10)
        self.assertEqual(scores['every_seed'], 1)
        self.assertEqual(scores['any_seed'], 2)
        self.assertEqual(scores['per_seed']['5']['UNKNOWN'], 2)
        self.assertEqual(scores['total'], dict(SAT=2, UNSAT=1, UNKNOWN=3, failed=0, mean_par2=10.5))
        for bad in ([1], [1, -1], [1, 11]):
            with self.assertRaises(ValueError):
                runner.summarize(dict(times, b=bad), labels, [2, 5], 10)

    def test_seed_arguments_and_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / 'cases.json'
            manifest.write_text(json.dumps(dict(seed=1, solver_seeds=[0, 2], cutoffs_seconds=[5])))
            path = 'a' * 32 + '.cnf'
            case = dict(abs_path=path, expected='SAT')
            args = ['test', '--baseline', __file__, '--bsat', __file__, '--kissat', __file__,
                    '--output', str(Path(tmp) / 'out.json'), '--workers', '1']
            calls = []
            def solve(name, cmd, instance, limit):
                calls.append((name, cmd[1:]))
                return dict(solver=name, path=path, status='SAT', verified=valid, seconds=1)
            for valid in (False, True):
                calls.clear()
                with patch.object(sys, 'argv', args), patch.object(runner, 'pinned', return_value=(
                        manifest, [case])), patch.object(runner, 'run_one', solve), patch('builtins.print'):
                    if valid:
                        runner.main()
                    else:
                        with self.assertRaises(SystemExit):
                            runner.main()
                        self.assertFalse((Path(tmp) / 'out.json').exists())
            for name in runner.SOLVERS:
                self.assertCountEqual([args for method, args in calls if method == name],
                                      [['--seed=' + s] if name == 'kissat' else ['--seed', s]
                                       for s in ('0', '2')])


if __name__ == '__main__':
    unittest.main()
