import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import compare_seeds as runner


class SeedTests(unittest.TestCase):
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
