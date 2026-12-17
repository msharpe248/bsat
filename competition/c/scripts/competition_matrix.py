#!/usr/bin/env python3
"""Paired competition runs using cached, labelled SAT Competition manifests."""
import argparse
import hashlib
import json
import math
import platform
import random
import statistics
from pathlib import Path

from suite_runner import DEFAULT_BSAT, load_instances, run_one

# Named pilot is intentionally enriched for past solves and XOR instances.
PILOT = ('1b86f59c', '1d1af993', '1eea3d91', '8403d03d', '8ffd718f', '0c9bcbc8',
         '36dbc206', 'c69c5163', 'cb2e8b7f', '7bdf3e54', '8f391f2b', '96dea345')
PICCOLO = ('7bdf3e54', '96dea345')
SCPC = ('1a40d2d8', '9de6dddd', 'a18b6fbd', 'af3d5273', 'faeb1138')
BINARY = ('1a40d2d8', '29bab0de', '44b249f5', '14e4cfcf',
          '578b5e6a', '7aaf3275', '953e9ff7', '96977e8e')
PROFILES = {'default': [], 'no-support': ['--support-budget', '0'],
            'no-matching': ['--no-matching'], 'no-weighted-walk': ['--weighted-walk', '0'], 'no-cover-walk': ['--cover-walk', '0'],
            'cover-walk': ['--cover-walk', '500000'],
            'no-sym': ['--no-sym'], 'no-sbva': ['--no-sbva'],
            'no-gauss': ['--no-gauss'], 'adaptive': ['--adaptive-gauss'],
            'no-inprocess': ['--no-inprocess'], 'accounting': ['--accounting'],
            'congruence': ['--congruence'], 'no-congruence': ['--no-congruence'],
            'congruence-accounting': ['--congruence', '--accounting']}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--solver', type=Path, default=DEFAULT_BSAT)
    p.add_argument('--output', type=Path, required=True)
    sample = p.add_mutually_exclusive_group()
    sample.add_argument('--piccolo', action='store_true', help='Piccolo BEQ and JALR hardware miters')
    sample.add_argument('--scpc', action='store_true', help='Five positive covers with pairwise exclusions')
    sample.add_argument('--binary-heavy', action='store_true', help='Eight binary-heavy cases')
    sample.add_argument('--full', action='store_true', help='Run all 150 cached cases')
    p.add_argument('--pinned', action='store_true', help='Use the SHA-256-pinned satcomp-a89ca16 pack')
    p.add_argument('--reference', type=Path, help='Require the input hashes from a prior JSON report')
    p.add_argument('--timeout', type=float, default=60)
    p.add_argument('--seeds', type=int, nargs='+', default=[1])
    p.add_argument('--profiles', choices=PROFILES, nargs='+', default=['default'])
    p.add_argument('--checker', help='Request binary DRAT and check every UNSAT proof')
    args = p.parse_args()
    packs = ['satcomp-a89ca16'] if args.pinned else ['satcomp-2023', 'satcomp-2024', 'satcomp-2025']
    cases = load_instances(packs, [], [])
    corpus, selected = 'pilot', PILOT
    if args.piccolo:
        corpus, selected = 'piccolo', PICCOLO
    elif args.scpc:
        corpus, selected = 'scpc', SCPC
    elif args.binary_heavy:
        corpus, selected = 'binary-heavy', BINARY
    elif args.full:
        corpus = 'full'
    if not args.full:
        cases = [c for c in cases if Path(c['abs_path']).name.startswith(selected)]
    ids = [Path(c['abs_path']).name.split('-')[0] for c in cases]
    if len(set(ids)) != (150 if args.full else len(selected)) or len(ids) != len(set(ids)):
        p.error('Incomplete or duplicate corpus. Check dataset/corpora manifests and files.')
    if not math.isfinite(args.timeout) or args.timeout <= 0 or any(s < 0 or s > 4294967295 for s in args.seeds):
        p.error('Expected positive timeout and unsigned 32-bit seeds')
    if len(set(args.seeds)) != len(args.seeds) or len(set(args.profiles)) != len(args.profiles):
        p.error('Seeds and profiles must be unique')
    profiles = {name: PROFILES[name] for name in args.profiles}
    report = dict(machine=platform.machine(), system=platform.system(), timeout=args.timeout,
                  binary_sha256=digest(args.solver), profiles=profiles, seeds=args.seeds,
                  corpus=corpus, proof=bool(args.checker),
                  inputs={key: digest(c['abs_path']) for key, c in zip(ids, cases)}, runs=[])
    if args.pinned:
        source = Path(__file__).resolve().parents[1] / 'benchmark_results/satcomp-a89ca16.json'
        pinned = {Path(c['path']).name.split('-')[0]: (c['sha256'], c['expected'])
                  for c in json.loads(source.read_text())['cases']}
        for key, case in zip(ids, cases):
            if pinned.get(key) != (report['inputs'][key], case['expected']):
                p.error(f'Input hash or label differs for {key}')
    if args.reference and json.loads(args.reference.read_text())['inputs'] != report['inputs']:
        p.error('Input hashes differ from reference')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    for seed in args.seeds:
        rng = random.Random(seed)
        for key, case in zip(ids, cases):
            order = list(profiles)
            rng.shuffle(order)
            for name in order:
                cmd = [str(args.solver.resolve()), '--seed', str(seed), *profiles[name]]
                row = run_one(name, cmd, case, args.timeout, checker=args.checker,
                              use_proof=bool(args.checker), binary_proof=bool(args.checker))
                if row['status'] not in ('SAT', 'UNSAT', 'UNKNOWN') or (
                        args.checker and row['status'] == 'UNSAT' and not row.get('proof_checked')):
                    raise SystemExit(str(row))
                fields = ('status', 'seconds', 'par2', 'conflicts', 'decisions', 'phases',
                          'gauss_skips', 'support_nodes', 'proof_checked', 'cover_walk_flips', 'weighted_walk_flips', 'local_search_flips',
                          'restarts', 'symmetry_clauses', 'initial_n_ary_merges', 'congruence_clauses')
                report['runs'].append(dict(id=key, seed=seed, profile=name,
                                           **{k: row[k] for k in fields if k in row}))
                print(key, seed, name, row['status'], row['seconds'], flush=True)
                args.output.write_text(json.dumps(report, indent=2) + '\n')
    for name in profiles:
        rows = [r for r in report['runs'] if r['profile'] == name]
        print(name, 'SAT', sum(r['status'] == 'SAT' for r in rows),
              'UNSAT', sum(r['status'] == 'UNSAT' for r in rows),
              'PAR-2', round(statistics.mean(r['par2'] for r in rows), 4))


if __name__ == '__main__':
    main()
