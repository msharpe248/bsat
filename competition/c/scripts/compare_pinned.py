#!/usr/bin/env python3
"""Interleave two default solvers on the pinned competition sample."""
import argparse
import concurrent.futures
import json
from pathlib import Path
import platform
import random

from competition_matrix import digest
from suite_runner import DEFAULT_BSAT, load_instances, run_one, score_cutoff


PACKS = {'satcomp-a89ca16': 150, 'satcomp-holdout': 30, 'satcomp-validation': 60,
         'satcomp-multiseed': 90}


def pinned(pack='satcomp-a89ca16'):
    count = PACKS[pack]
    path = Path(__file__).resolve().parents[1] / 'benchmark_results' / (pack + '.json')
    records = json.loads(path.read_text())['cases']
    expected = {Path(c['path']).name: (c['sha256'], c['expected'])
                for c in records}
    cases = load_instances([pack], [], [])
    actual = {Path(c['abs_path']).name: (digest(c['abs_path']), c['expected']) for c in cases}
    if (actual != expected or len(records) != count or len(cases) != count
            or len({name[:32] for name in actual}) != count):
        raise SystemExit('Missing, duplicate or mismatched pinned input')
    return path, sorted(cases, key=lambda c: Path(c['abs_path']).name)


def summary(scores):
    lines = ['Cutoff  Solver     SAT  UNSAT  Solved  Unknown  Failed  Mean PAR-2']
    for cutoff, solvers in scores.items():
        for name, row in solvers.items():
            total = row['SAT'] + row['UNSAT']
            lines.append(f"{int(cutoff):5d}s  {name:<9} {row['SAT']:3d}  {row['UNSAT']:5d}"
                         f"  {total:6d}  {row['UNKNOWN']:7d}  {row['failed']:6d}"
                         f"  {row['mean_par2']:9.2f}s")
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--corpus', choices=PACKS, default='satcomp-a89ca16')
    parser.add_argument('--bsat', type=Path, default=DEFAULT_BSAT)
    parser.add_argument('--kissat', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=9)
    parser.add_argument('--seed', type=int, default=20261217)
    parser.add_argument('--timeout', type=int, default=300)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.timeout < 1 or args.workers < 1:
        parser.error('timeout and workers must be positive')
    solvers = {'bsat': args.bsat.resolve(), 'kissat': args.kissat.resolve()}
    hashes = {name: digest(path) for name, path in solvers.items()}
    manifest, cases = pinned(args.corpus)
    rng = random.Random(args.seed)
    rng.shuffle(cases)
    tasks = []
    for case in cases:
        order = list(solvers)
        rng.shuffle(order)
        tasks.extend((name, case) for name in order)

    report = dict(machine=platform.machine(), system=platform.system(), sha256=hashes,
                  manifest=manifest.name, manifest_sha256=digest(manifest),
                  workers=args.workers, shuffle_seed=args.seed, timeout=args.timeout,
                  instances=len(cases), scores={}, paired={}, solved_seconds={})
    results = {name: [] for name in solvers}
    with concurrent.futures.ThreadPoolExecutor(args.workers) as pool:
        jobs = [pool.submit(run_one, name, [str(solvers[name])], case, args.timeout)
                for name, case in tasks]
        for index, future in enumerate(concurrent.futures.as_completed(jobs), 1):
            row = future.result()
            if row['status'] != 'UNKNOWN' and not row['verified']:
                for job in jobs:
                    job.cancel()
                raise SystemExit(str(row))
            results[row['solver']].append(row)
            print(index, row['solver'], row['status'], row['seconds'], row['path'], flush=True)

    for name, rows in results.items():
        if digest(solvers[name]) != hashes[name]:
            raise SystemExit(f'{name} binary changed during the run')
        report['solved_seconds'][name] = dict(sorted(
            (Path(r['path']).name[:32], r['seconds']) for r in rows if r['verified']))
    for cutoff in sorted({min(60, args.timeout), args.timeout}):
        report['scores'][cutoff] = {name: score_cutoff(rows, cutoff) for name, rows in results.items()}
        solved = {name: {k for k, seconds in times.items() if seconds <= cutoff}
                  for name, times in report['solved_seconds'].items()}
        a, b = solved['bsat'], solved['kissat']
        report['paired'][cutoff] = dict(common=len(a & b), bsat_only=sorted(a-b), kissat_only=sorted(b-a))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(summary(report['scores']))


if __name__ == '__main__':
    main()
