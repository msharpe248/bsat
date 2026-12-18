#!/usr/bin/env python3
"""Compare two BSAT builds and Kissat on the same pinned inputs and seeds."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import platform
import random

from compare_pinned import pinned
from competition_matrix import digest
from suite_runner import DEFAULT_BSAT, run_one, score_cutoff


PACK = 'satcomp-multiseed'
SOLVERS = ('baseline', 'bsat', 'kissat')


def summarize(times, labels, seeds, timeout):
    """Times are in seed order. A missing solve contributes the full penalty."""
    if set(times) != labels.keys() or any(len(row) != len(seeds) for row in times.values()):
        raise ValueError('incomplete seed matrix')
    rows = []
    per_seed = {}
    for index, seed in enumerate(seeds):
        batch = []
        for key, samples in times.items():
            t = samples[index]
            if t is not None and not 0 <= t <= timeout:
                raise ValueError('out-of-range solve time')
            batch.append(dict(verified=t is not None, seconds=timeout if t is None else t,
                              status=labels[key] if t is not None else 'UNKNOWN'))
        per_seed[str(seed)] = score_cutoff(batch, timeout)
        rows.extend(batch)
    coverage = [sum(t is not None for t in samples) for samples in times.values()]
    return dict(per_seed=per_seed, total=score_cutoff(rows, timeout),
                every_seed=coverage.count(len(seeds)), any_seed=len(coverage) - coverage.count(0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', required=True, type=Path)
    parser.add_argument('--bsat', type=Path, default=DEFAULT_BSAT)
    parser.add_argument('--kissat', required=True, type=Path)
    parser.add_argument('--workers', type=int, default=9)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error('workers must be positive')
    manifest, cases = pinned(PACK)
    config = json.loads(manifest.read_text())
    seeds = config['solver_seeds']
    timeout, = config['cutoffs_seconds']
    labels = {Path(row['abs_path']).name[:32]: row['expected'] for row in cases}
    binaries = {name: getattr(args, name).resolve() for name in SOLVERS}
    hashes = {name: digest(path) for name, path in binaries.items()}
    times = {name: {key: [None] * len(seeds) for key in labels} for name in SOLVERS}
    rng = random.Random(config['seed'])
    blocks = [(case, i) for i in range(len(seeds)) for case in cases]
    rng.shuffle(blocks)
    with ThreadPoolExecutor(args.workers) as pool:
        jobs = {}
        for case, index in blocks:
            seed = str(seeds[index])
            for name in rng.sample(SOLVERS, len(SOLVERS)):
                option = ['--seed=' + seed] if name == 'kissat' else ['--seed', seed]
                job = pool.submit(run_one, name, [str(binaries[name]), *option], case, timeout)
                jobs[job] = index
        for count, job in enumerate(as_completed(jobs), 1):
            row = job.result()
            index = jobs[job]
            key = Path(row['path']).name[:32]
            name = row['solver']
            if row['status'] != 'UNKNOWN':
                if not row['verified'] or row['status'] != labels[key]:
                    for pending in jobs:
                        pending.cancel()
                    raise SystemExit(str(row))
                if row['seconds'] <= timeout:
                    times[name][key][index] = row['seconds']
            print(count, name, seeds[index], key, row['status'], row['seconds'], flush=True)
    if hashes != {name: digest(path) for name, path in binaries.items()}:
        raise SystemExit('binary changed during measurement')
    scores = {name: summarize(rows, labels, seeds, timeout) for name, rows in times.items()}
    report = dict(machine=platform.machine(), system=platform.system(), workers=args.workers,
                  manifest=manifest.name, manifest_sha256=digest(manifest), sha256=hashes,
                  solver_seeds=seeds, shuffle_seed=config['seed'], timeout=timeout,
                  scores=scores, solved_seconds=times)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print('Solver     SAT  UNSAT  Solved  All seeds  Any seed  Mean PAR-2')
    for name, score in scores.items():
        row = score['total']
        print(f"{name:<9} {row['SAT']:4d} {row['UNSAT']:6d} {row['SAT']+row['UNSAT']:7d}"
              f" {score['every_seed']:10d} {score['any_seed']:9d} {row['mean_par2']:10.2f}")


if __name__ == '__main__':
    main()
