#!/usr/bin/env python3
"""Independent truth-table, original-model and RUP/RAT certificate validation.

Uses no BSAT parser or solver code. Saves minimized failing CNFs and exact
commands. Optional --checker invokes drat-trim on every UNSAT certificate.
"""
import argparse
import itertools
import json
import random
import resource
import signal
import os
import subprocess
import tempfile
from pathlib import Path


def parse_cnf(text):
    clauses, clause = [], []
    n = None
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith('c'):
            continue
        if line.startswith('p '):
            _, kind, n, count = line.split()
            assert kind == 'cnf'
            n, count = int(n), int(count)
            continue
        for token in line.split():
            lit = int(token)
            if lit:
                clause.append(lit)
            else:
                clauses.append(clause)
                clause = []
    assert n is not None and not clause and len(clauses) == count
    return n, clauses


def cnf_text(n, clauses):
    return f'p cnf {n} {len(clauses)}\n' + ''.join(' '.join(map(str, c)) + ' 0\n' for c in clauses)


def truth(n, clauses):
    return any(all(any(bits[abs(lit)-1] == (lit > 0) for lit in c) for c in clauses)
               for bits in itertools.product((False, True), repeat=n))


def checker_verified(result):
    lines = result.stdout.splitlines()
    if 's VERIFIED' not in lines or any(line.startswith('s ') and line != 's VERIFIED' for line in lines):
        return False
    # Some drat-trim versions return 1 on their successful trivial-UNSAT path.
    return result.returncode == 0 or (result.returncode == 1 and 'c trivial UNSAT' in lines)


def model_valid(clauses, output):
    values = {}
    for line in output.splitlines():
        if line.startswith('v '):
            for token in line[2:].split():
                lit = int(token)
                if lit:
                    if abs(lit) in values and values[abs(lit)] != (lit > 0):
                        return False
                    values[abs(lit)] = lit > 0
    return all(any(abs(lit) in values and values[abs(lit)] == (lit > 0) for lit in c) for c in clauses)


def rup(clauses, candidate):
    values = {}
    for lit in candidate:
        if abs(lit) in values and values[abs(lit)] == (lit > 0):
            return True  # negated candidate is contradictory
        values[abs(lit)] = lit < 0
    changed = True
    while changed:
        changed = False
        for clause in clauses:
            c = set(clause)
            if any(-lit in c for lit in c):
                continue
            if any(abs(lit) in values and values[abs(lit)] == (lit > 0) for lit in c):
                continue
            pending = [lit for lit in c if abs(lit) not in values]
            if not pending:
                return True
            if len(pending) == 1:
                lit = pending[0]
                values[abs(lit)] = lit > 0
                changed = True
    return False


def proof_steps(data, binary=False):
    if not binary:
        for line in data.decode().splitlines():
            tokens = line.split()
            deletion = tokens[0] == 'd'
            literals = list(map(int, tokens[1:] if deletion else tokens))
            assert literals[-1] == 0
            yield deletion, literals[:-1]
    else:
        at = 0
        while at < len(data):
            marker = data[at]
            assert marker in (ord('a'), ord('d'))
            at += 1
            clause = []
            while data[at]:
                value, shift = 0, 0
                while True:
                    byte = data[at]
                    at += 1
                    value |= (byte & 127) << shift
                    if byte < 128:
                        break
                    shift += 7
                clause.append(-(value >> 1) if value & 1 else value >> 1)
            at += 1
            yield marker == ord('d'), clause


def rat(active, clause, pivot):
    # DRAT takes the first emitted literal as pivot. Check every resolvent,
    # including those from clauses introduced earlier in the proof.
    return all(rup(active, (clause - {pivot}) | (other - {-pivot}))
               for other in active if -pivot in other)


def verify_proof(clauses, data, binary=False, require_empty=True, allow_rat=False):
    active = [frozenset(c) for c in clauses]
    empty = False
    for deletion, c in proof_steps(data, binary):
        pivot = c[0] if c else None
        c = frozenset(c)
        if deletion:
            if c in active:
                active.remove(c)
        else:
            if not rup(active, c):
                assert allow_rat and pivot and rat(active, c, pivot), (
                    f'invalid proof step {sorted(c)} on pivot {pivot}')
            active.append(c)
            empty |= not c
    assert empty or not require_empty, 'missing empty clause'


def run_case(solver, n, clauses, options, directory, checker=None, text=None, allow_rat=False):
    allow_rat = allow_rat or '--factor' in options
    inp, proof = directory/'input.cnf', directory/'proof.drat'
    inp.write_text(text if text is not None else cnf_text(n, clauses))
    cmd = [solver, *options, '--proof', str(proof), str(inp)]
    expected = truth(n, clauses)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        assert r.returncode == (10 if expected else 20), (r.returncode, r.stdout, r.stderr)
        assert 'runtime error:' not in r.stderr and 'AddressSanitizer' not in r.stderr, r.stderr
        if expected:
            assert model_valid(clauses, r.stdout), f'invalid model: {r.stdout}'
            verify_proof(clauses, proof.read_bytes(), '--binary-proof' in options, require_empty=False,
                         allow_rat=allow_rat)
        else:
            verify_proof(clauses, proof.read_bytes(), '--binary-proof' in options, allow_rat=allow_rat)
            if checker:
                checked = subprocess.run([checker, str(inp), str(proof)], capture_output=True, text=True, timeout=20)
                assert checker_verified(checked), checked.stdout + checked.stderr
    except (AssertionError, subprocess.TimeoutExpired) as exc:
        return str(exc)
    return None


def check_competition_packing(solver, directory, checker):
    rows = [[1, 2, 3, 4], [5, 6, 7, 8]]
    clauses = rows + [[-a, -b] for row in rows for a in row for b in row if a < b]
    clauses += [[-a, a+4] for a in rows[0]]
    impossible = clauses + [[-a, -a-4] for a in rows[0]]
    inp = directory / "packing.cnf"
    trial = ["--profile", "competition-packing"]
    auto = ["--profile", "competition-auto"]

    def profile(options):
        result = subprocess.run([solver, *options, "--features", "--show-profile", str(inp)],
                                capture_output=True, text=True, timeout=10, check=True)
        return next(line for line in result.stdout.splitlines() if line.startswith("c profile "))

    inp.write_text(cnf_text(8, clauses))
    vsids = ["--no-inprocess", "--no-alternating", "--no-phase-saving", "--var-decay=.70",
             "--equiv", "--equiv-budget=20000000"]
    selected = profile(trial)
    adaptive = ["--profile", "competition-adaptive"]
    assert selected == profile(adaptive)
    assert "packing-sweep" in selected and "packing-grid=1" in selected, selected
    assert selected == profile(auto + vsids) and selected != profile(auto)
    overrides = ["--inprocess", "--alternating", "--phase-saving", "--var-decay=.95"]
    assert profile(overrides + trial) == profile(trial + overrides) == profile(auto)
    assert profile(trial + ["--preprocess-budget=0"]) == profile(auto + ["--preprocess-budget=0"])
    for width in (3, 4):
        graph = [list(range(i, i+width)) for i in range(1, 65*width+1, width)]
        edges = [[-a, -b] for i, row in enumerate(graph) for a, b in zip(row, graph[i-1])]
        inp.write_text(cnf_text(65*width, graph + edges))
        assert ("graph-tabu=1" in profile(adaptive)) == (width == 4)
        for flag in ("--no-tabu-walk", "--no-assignment-walk", "--preprocess-budget=0"):
            assert "graph-tabu" not in profile([flag] + adaptive)
            assert profile(adaptive + [flag]) == profile([flag] + adaptive)
        assert "tabu-walk=1" in profile(adaptive + ["--tabu-walk"])
        assert "graph-tabu" not in profile(trial)
    # Equal row sizes and clause counts alone do not establish a packing
    # instance. Repeating variable 1 also leaves variable 5 without a cell.
    overlap = [rows[0], [1, 6, 7, 8]] + clauses[2:]
    inp.write_text(cnf_text(8, overlap))
    assert "packing-sweep" in profile(auto)
    assert profile(trial) == profile(auto)
    # The same coarse route can exceed the mask size for resource columns.
    many = [list(range(i, i+4)) for i in range(1, 137, 4)]
    exclusions = [[-a, -b] for row in many for a in row for b in row if a < b]
    inp.write_text(cnf_text(136, many + exclusions + [[-1, 5]]))
    assert "packing-sweep" in profile(auto)
    assert profile(trial) == profile(auto)
    for formula in (clauses, impossible):
        for extra in ([], ["--binary-proof"]):
            failure = run_case(solver, 8, formula, trial + extra, directory, checker)
            assert failure is None, failure
    inp.write_text(cnf_text(2, [[1, 2], [-1, 2]]))
    assert profile(trial) == profile(auto)


def check_adaptive_restarts(solver, directory):
    inp = directory/'adaptive.cnf'

    def schedule(n, width=16, binary="-1 2 0", sparse=False):
        # Exercise the 20% and 40% binary regimes and the old variable cap.
        triples = 4*n if sparse else 3*n//2
        body = (binary + "\n") * n + "1 -2 3 0\n" * triples
        tail = " ".join(map(str, range(4, width+3)))
        inp.write_text(f"p cnf {n} {n + triples + 2}\n{n} 0\n{body}{tail} {n} 0\n")

    def inspect(*options):
        r = subprocess.run([solver, "--features", "--show-profile", *options, str(inp)],
                           text=True, capture_output=True, check=True, timeout=10)
        return [line for line in r.stdout.splitlines() if line.startswith(("c profile ", "c search "))]

    def settings(*options):
        text = " ".join(inspect(*options))
        return "deep-restarts=1" in text, "chrono=0" in text

    trial = ["--profile", "competition-adaptive"]
    schedule(250001)
    assert settings(*trial) == (True, True)
    schedule(65536)
    assert settings(*trial) == (True, True)
    assert settings("--profile", "competition-packing") == (False, False)
    for flag in ("--chrono", "--chrono-mode=stable", "--chrono-levels=12",
                 "--no-deep-restarts", "--adaptive-restarts", "--no-restarts",
                 "--no-alternating", "--stable-conflicts", "--preprocess-budget=0"):
        assert settings(flag, *trial) == settings(*trial, flag) == (False, False), flag
    assert settings(*trial, "--no-chrono") == (False, True)
    for args in ((65535,), (65536, 15), (65536, 16, "-1 -2 0")):
        schedule(*args)
        assert settings(*trial) == (False, False)
    schedule(65536, sparse=True)
    profile = inspect(*trial)[0]
    assert "local-watches=1" in profile and "reuse-trail=0" in profile
    assert "diversify=1" in profile
    assert "choice-queue=1" in profile
    for args in ((*trial, "--no-choice-queue"), ("--no-choice-queue", *trial)):
        assert "choice-queue=1" not in inspect(*args)[0]
        assert "diversify=1" in inspect(*args)[0]
    assert "diversify=1" not in inspect(*trial, "--no-diversify")[0]
    assert "reuse-trail=0" in inspect("--no-diversify", *trial)[0]
    assert settings(*trial) == (False, True)
    for flag in ("--reuse-trail", "--chrono", "--no-restarts", "--no-alternating",
                 "--random-bursts", "--vmtf", "--preprocess-budget=0"):
        assert inspect(flag, *trial) == inspect(*trial, flag)
        assert "reuse-trail=0" not in inspect(flag, *trial)[0]
        assert "choice-queue=1" not in inspect(flag, *trial)[0]
        assert settings(flag, *trial) == (False, False)
    assert "local-watches=1" not in inspect(*trial, "--no-local-watches")[0]
    assert "local-watches=1" not in inspect("--profile", "competition-packing")[0]
    assert "diversify=1" not in inspect("--profile", "diversify", "--no-diversify")[0]

    # The factored route needs paired transitions and negative triples.
    rows = [[1, 2, 3, 4], [-1, -2], [-1, 2, 3], [1, -2, -3], [5]]
    rows += [[-1, -2, -v] for v in range(3, 8)] + [[-2, -3, -4], [-2, -3, -5]]
    inp.write_text(cnf_text(7, rows))
    assert "factored alternating=0" in inspect(*trial)[0]
    for flag in ("--alternating", "--no-factor", "--vmtf", "--lrb", "--random-bursts"):
        assert inspect(flag, *trial) == inspect(*trial, flag)
        assert "factored alternating=1" in inspect(*trial, flag)[0]
    inp.write_text(cnf_text(7, rows + [[1, 2, -4]]))
    assert "factored" not in inspect(*trial)[0]


def check_cli(solver, directory):
    inp = directory/'cli.cnf'
    inp.write_text('p cnf 1 1\n1 0\n')
    for options in (['--reduce-interval', '0'], ['--glucose-window-size', '0'],
                    ['--reduce-increment', '-1'], ['--reduce-increment', '4294967296'],
                    ['--seed', '-1'], ['--time', 'nan'], ['--time', 'junk'],
                    ['--minimize-budget', '-1'], ['--minimize-budget', '4294967296'],
                    ['--equiv-budget', '-1'], ['--equiv-budget', '18446744073709551616'],
                    ['--no-congruence', '--congruence'], ['--no-gauss', '--adaptive-gauss'], ['--models', 'all', '--mus'],
                    ['--threads', '2', '--models', 'all'], ['--portfolio', '1', '--backbone'],
                    ['--lrat', str(directory/'out'), '--proof', str(directory/'drat')],
                    ['--glucose-k', '2'], ['--proof', str(inp)],
                    ['--proof', str(directory/'absent'/'proof')]):
        result = subprocess.run([solver, *options, str(inp)], capture_output=True, text=True, timeout=5)
        assert result.returncode == 1, (options, result.returncode, result.stderr)
    assert inp.read_text() == 'p cnf 1 1\n1 0\n'
    for suffix, data in (('cnf', 'p cnf 1 1\n1 0\n'), ('opb', '+1 x1 >= 1 ;\n'),
                         ('wcnf', 'p wcnf 1 1 10\n1 1 0\n')):
        src = directory / ('alias.' + suffix)
        src.write_text(data)
        alias = directory / ('hardlink.' + suffix)
        os.link(src, alias)
        for dest in (src, alias):
            for mode in ('--proof', '--lrat'):
                r = subprocess.run([solver, mode, dest, src], capture_output=True, timeout=5)
                assert r.returncode == 1 and src.read_text() == data, (mode, src, r)

    def fail_writes():
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))

    inp.write_text('p cnf 1 2\n1 0\n-1 0\n')
    for flags in (['--proof'], ['--lrat'], ['--binary-lrat', '--lrat']):
        r = subprocess.run([solver, *flags, directory / 'full', inp], capture_output=True,
                           timeout=5, preexec_fn=fail_writes)
        assert r.returncode == 1 and b's UNSATISFIABLE' not in r.stdout, (flags, r)
    for malformed in ('p cnf 1 1\n1\0x 0\n', 'p cnf\0x 1 1\n1 0\n'):
        inp.write_text(malformed)
        result = subprocess.run([solver, str(inp)], capture_output=True, text=True, timeout=5)
        assert result.returncode == 1 and not any(line.startswith('s ') for line in result.stdout.splitlines()), result
    inp.write_text('p cnf 4 2\n1 2 0\n3 4 0\n')
    result = subprocess.run([solver, '--no-probing', '--decisions', '1', str(inp)], capture_output=True, text=True, timeout=5)
    assert result.returncode == 0 and 's UNKNOWN' in result.stdout, result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--solver', default='bin/bsat')
    p.add_argument('--checker')
    p.add_argument('--cases', type=int, default=200)
    p.add_argument('--seed', type=int, default=20260906)
    p.add_argument('--failures', type=Path, default=Path('validation-failures'))
    args = p.parse_args()
    solver = str(Path(args.solver).resolve())
    rng = random.Random(args.seed)
    configs = [[], ['--no-probing'], ['--elim'], ['--bce'],
               ['--elim', '--bce'], ['--glucose-restart-avg', '--no-probing'],
               ['--luby-restart', '--luby-unit', '1', '--no-probing'],
               ['--inprocess', '--inprocess-interval', '1', '--no-probing', '--glucose-min-conflicts', '1'],
               ['--reduce-interval', '1', '--glue-lbd', '0', '--max-lbd', '1', '--no-probing'],
               ['--local-search', '--ls-interval', '1', '--no-probing'],
               ['--alternating', '--no-circular', '--no-probing'], ['--binary-proof', '--elim'],
               ['--iterative-minimize', '--minimize-budget', '1', '--no-probing'],
               ['--iterative-minimize', '--minimize-budget', '0', '--no-probing']]
    configs += [['--iterative-minimize'] + options for options in configs[:12]]
    configs += [['--minimize-budget', '0', '--no-probing'],
                ['--minimize-budget', '1', '--no-probing']]
    configs += [['--equiv'], ['--equiv', '--binary-proof'],
                ['--equiv', '--elim', '--bce'], ['--equiv', '--equiv-budget', '1'],
                ['--equiv', '--equiv-budget', '64'], ['--equiv', '--equiv-budget', '128']]
    configs += [['--dynamic-lbd'],
                ['--dynamic-lbd', '--reduce-interval', '1', '--reduce-fraction', '0'],
                ['--dynamic-lbd', '--binary-proof', '--equiv', '--elim', '--bce']]
    configs += [['--time', '5'],
                ['--time', '5', '--iterative-minimize', '--equiv', '--elim', '--bce'],
                ['--time', '5', '--inprocess', '--inprocess-interval', '1',
                 '--reduce-interval', '1', '--dynamic-lbd', '--binary-proof']]
    configs += [['--protect-used'],
                ['--protect-used', '--binary-proof', '--reduce-interval', '1', '--max-lbd', '3'],
                ['--protect-used', '--dynamic-lbd', '--equiv', '--elim', '--bce',
                 '--inprocess', '--inprocess-interval', '1']]
    configs += [['--vmtf'],
                ['--vmtf', '--protect-used', '--dynamic-lbd', '--reduce-interval', '1', '--binary-proof'],
                ['--vmtf', '--equiv', '--elim', '--bce', '--inprocess', '--inprocess-interval', '1'],
                ['--vmtf', '--local-search', '--ls-interval', '1', '--no-probing', '--iterative-minimize']]
    configs += [['--binary-minimize'], ['--binary-minimize', '--vmtf'],
                ['--binary-minimize', '--binary-proof', '--reduce-interval', '1', '--no-probing'],
                ['--binary-minimize', '--equiv', '--elim', '--bce', '--inprocess', '--inprocess-interval', '1'],
                ['--binary-minimize', '--iterative-minimize'],
                ['--binary-minimize', '--minimize-budget', '1'],
                ['--binary-minimize', '--minimize-budget', '0']]
    configs += [['--random-phase'],
                ['--random-phase', '--vmtf', '--binary-proof'],
                ['--random-phase', '--equiv', '--elim', '--bce'],
                ['--random-phase', '--inprocess', '--inprocess-interval', '1',
                 '--local-search', '--ls-interval', '1', '--no-probing']]
    configs += [['--reuse-trail', '--no-probing', '--glucose-min-conflicts', '1'],
                ['--reuse-trail', '--vmtf', '--binary-proof', '--no-probing'],
                ['--reuse-trail', '--luby-restart', '--luby-unit', '1', '--no-probing'],
                ['--reuse-trail', '--equiv', '--elim', '--bce', '--inprocess', '--inprocess-interval', '1'],
                ['--reuse-trail', '--random-phase', '--local-search', '--ls-interval', '1']]
    configs += [['--lrb'], ['--lrb', '--binary-proof', '--dynamic-lbd', '--protect-used'],
                ['--lrb', '--reuse-trail', '--no-probing'],
                ['--lrb', '--equiv', '--elim', '--bce'],
                ['--lrb', '--alternating'], ['--lrb', '--vmtf']]
    configs += [['--rephase-interval', '1', '--no-probing'],
                ['--no-rephase', '--no-probing'],
                ['--rephase-interval', '1', '--alternating'],
                ['--rephase-interval', '1', '--vmtf', '--binary-proof']]
    configs += [['--portfolio', '0.000000000001'],
                ['--portfolio', '0.000000000001', '--binary-proof'],
                ['--portfolio', '0.000000000001', '--elim', '--bce', '--equiv'],
                ['--portfolio', '2']]
    configs += [['--profile', 'competition-selective'], ['--profile', 'competition-selective', '--binary-proof']]
    configs += [['--profile', 'competition-reflect'], ['--profile', 'competition-reflect', '--binary-proof']]
    configs += [['--profile', 'competition-search'], ['--profile', 'competition-search', '--binary-proof']]
    configs += [['--profile', 'competition-packing'], ['--profile', 'competition-packing', '--binary-proof']]
    configs += [['--profile', 'competition-adaptive', '--binary-proof']]
    configs += [['--choice-queue', '--binary-proof'], ['--choice-queue', '--no-chrono']]
    configs += [['--profile', 'competition-adaptive', '--diversify', '--no-chrono',
                 '--no-reuse-trail', '--local-watches', '--binary-proof']]
    configs += [['--profile', 'direct-walk', '--tabu-walk', '--binary-proof'],
                ['--tabu-walk', '--profile', 'competition-packing']]
    configs += [['--profile', 'competition-auto'], ['--profile', 'competition-auto', '--binary-proof'],
                ['--profile', 'competition-auto', '--no-fast-input', '--preprocess-budget=0']]
    configs += [['--adaptive-choice-walk'], ['--fast-input'], ['--fast-input', '--binary-proof', '--profile', 'relations'],
                ['--profile', 'relations'], ['--profile', 'relations', '--binary-proof'],
                ['--profile', 'row-mixed', '--binary-proof'],
                ['--profile', 'row-search'], ['--profile', 'direct-walk', '--binary-proof'],
                ['--support-model', '--auto-symmetry', '--binary-proof']]
    configs += [['--no-congruence'], ['--congruence', '--no-probing'],
                ['--congruence', '--binary-proof'],
                ['--congruence', '--equiv', '--no-probing'],
                ['--congruence', '--portfolio', '0.000000000001', '--bce', '--elim']]
    configs += [['--factor', '--factor-repeat', '--factor-refine', '--no-probing'],
                ['--vivify-used', '--binary-proof'],
                ['--factor', '--factor-degree', '--factor-refine', '--binary-proof']]
    configs += [['--chrono-mode', mode, '--chrono-levels', '0', '--no-probing', '--binary-proof']
                for mode in ('focused', 'stable')]
    configs += [['--chrono'],
                ['--chrono', '--chrono-levels', '0', '--reuse-trail', '--luby-restart', '--luby-unit', '1'],
                ['--chrono', '--chrono-levels', '0', '--no-probing'],
                ['--chrono', '--chrono-levels', '0', '--alternating', '--vmtf', '--binary-proof'],
                ['--chrono', '--chrono-levels', '0', '--congruence', '--equiv'],
                ['--chrono', '--chrono-levels', '0', '--portfolio', '0.000000000001', '--bce', '--elim']]
    configs += [['--reduce-increment', '0'],
                ['--reduce-interval', '1', '--reduce-increment', '1', '--no-probing'],
                ['--reduce-interval', '1', '--reduce-increment', '2', '--chrono', '--equiv', '--congruence'],
                ['--reduce-interval', '1', '--reduce-increment', '1', '--vmtf', '--binary-proof', '--dynamic-lbd', '--protect-used'],
                ['--reduce-increment', '4294967295', '--portfolio', '0.000000000001']]
    configs += [['--age-glue', '--vmtf', '--stable-focused-restarts', '--reduce-interval', '1',
                 '--reduce-increment', '0', '--binary-proof', '--no-probing'],
                ['--age-glue', '--no-protect-used', '--short-clauses', '--reuse-rank',
                 '--reduce-fraction', '0', '--reduce-interval', '1', '--reduce-increment', '0']]
    configs += [['--decision-guard', '--reuse-rank', '--reduce-interval', '1',
                 '--reduce-increment', '0', '--short-clauses', '--binary-proof'],
                ['--reuse-rank', '--no-probing', '--reduce-interval', '1']]
    configs += [['--adaptive-passes'], ['--level-minimize', '--no-probing'],
                ['--level-minimize', '--adaptive-passes', '--binary-proof'],
                ['--level-minimize', '--chrono', '--chrono-levels', '0', '--no-probing', '--binary-proof']]
    configs += [['--lean-startup', '--adaptive-restarts', '--uip-bonus', '--conflict-retention',
                 '--reduce-interval', '1', '--reduce-increment', '1', '--binary-proof'],
                ['--deep-restarts', '--binary-proof'],
                ['--mirror-choices'],
                ['--relaxed-mirror'],
                ['--partial-mirror'],
                ['--signed-choices'],
                ['--auto-choices'],
                ['--color-choices'],
                ['--auto-symmetry'],
                ['--signed-rows', '--row-order'],
                ['--row-phases', '--rephase-interval=1'],
                ['--adaptive-branch', '--work-preprocess'],
                ['--adaptive-branch', '--stable-saved-phases', '--stable-focused-restarts',
                 '--deferred-preprocess', '--binary-proof'],
                ['--periodic-branch', '--no-alternating', '--work-preprocess', '--binary-proof']]
    fixed = [
        (5, [[1, 2], [1, -2], [-3, 4], [3, -4], [4, 5]], None),
        (5, [[-4], [-1, 2, 4], [1, -2, 4]] +
         [[(-1 if bits & 1 else 1)*2, (-1 if bits & 2 else 1)*3,
           (-1 if bits & 4 else 1)*5] for bits in range(8)], None),
        (4, [[-1, 2], [1, -2]] +
         [[(-1 if bits & 1 else 1)*2, (-1 if bits & 2 else 1)*3,
           (-1 if bits & 4 else 1)*4] for bits in range(8)], None),
        (4, [[1, 2], [-1, -2]] +
         [[(-1 if bits & 1 else 1)*2, (-1 if bits & 2 else 1)*3,
           (-1 if bits & 4 else 1)*4] for bits in range(8)], None),
        (3, [[-1, 2], [1, -2], [2, 3]], None),
        (3, [[1, 2], [-1, -2], [2, 3]], None),
        (2, [[1, 2], [-1, 2], [1, -2], [-1, -2]], None),
        (1, [[]], 'p cnf 1 1\n0\n'),
        (1, [[1], [-1]], 'p cnf 1 2\n1 0 -1 0\n'),
        (2, [[1, 2], [-1]], 'p cnf 2 2\n1\n2 0\n-1 0\n'),
        (6, [[-4, 5, 3], [-3, -4, -5]], None),
        (0, [], 'p cnf 0 0\n'),
        (3, [[1, 1], [2, -2, 3], [-1, -1]], None),
    ]
    # Complete duplicate gate definitions, with SAT and contradictory-output
    # variants. The existing truth-table and certificate oracles are independent
    # of gate extraction and of the C solver's internal RUP checks.
    gate_pairs = [
        [[-4, 1], [-4, 2], [4, -1, -2], [-5, 2], [-5, 1], [5, -2, -1]],
        [[1, 2, -4], [-1, -2, -4], [1, -2, 4], [-1, 2, 4],
         [2, 1, -5], [-2, -1, -5], [2, -1, 5], [-2, 1, 5]],
        [[-3, -1, 4], [-3, 1, -4], [3, -2, 4], [3, 2, -4],
         [3, -2, 5], [3, 2, -5], [-3, -1, 5], [-3, 1, -5]],
    ]
    for clauses in gate_pairs:
        fixed += [(5, clauses, None), (5, clauses + [[4, 5], [-4, -5]], None)]
    fixed += [(5, gate_pairs[0] + [[-4, -1], [4, 1], [2]], None),
              (5, gate_pairs[1] + [[-4, 1], [4, -1], [2]], None),
              (5, gate_pairs[2] + [[-4, 1], [4, -1], [-2, -1], [2, 1], [-3]], None)]
    fixed += [(6, [[-3, 4], [3, -4], [5, 6, 2], [5, 6, -2]], None)]
    total = 0
    with tempfile.TemporaryDirectory(prefix='bsat-validation-') as tmp:
        directory = Path(tmp)
        check_cli(solver, directory)
        check_competition_packing(solver, directory, args.checker)
        check_adaptive_restarts(solver, directory)
        total += 4
        # A partial third row makes 3x4 preferable to 2x5. Each column
        # is a pair of literals. Implications let the last clause force
        # a whole column false without simplifying the pairs to units.
        pairs = [[i, j, j+1] for i in (1, 2, 3) for j in range(4, 14, 2) if (i, j) != (3, 12)]
        constraints = [[j, -j-1] for j in range(4, 12, 2)] + [[-1, -2, -3], [-4, -6, -8, -10]]
        for clauses in (pairs, pairs + constraints):
            for extra in ([], ['--binary-proof', '--factor-degree']):
                options = ['--factor', '--factor-refine', '--factor-max-variables=1',
                           '--no-probing', '--support-budget=0', *extra]
                failure = run_case(solver, 13, clauses, options, directory, args.checker)
                if failure:
                    raise SystemExit(f'FAIL ternary factoring {options}: {failure}')
                total += 1
        # Congruence introduces -7 before SCC substitutes 4 with 2.
        # Check the SAT proof prefix even after the old reasons disappear.
        root_unit = [[2, -7], [-4, 2], [-7, -4, -1], [4, -2], [-2, 4, 5, 7],
                     [7, -5, -2], [1, -7], [2, 5], [-5, -7]]
        for extra in ([], ['--binary-proof']):
            options = ['--congruence', '--no-probing', *extra]
            failure = run_case(solver, 7, root_unit, options, directory, args.checker)
            if failure:
                raise SystemExit(f'FAIL root unit after SCC {options}: {failure}')
            total += 1
        # Probing proves -2, which propagates -5. SCC retires (2 or -5).
        # The proof must record -5 before losing that binary reason.
        implied = [[5, -2], [8, -6], [4, -5], [2, -5], [7, 6], [3, -5, -7],
                   [-6, -7], [-2, 7, -6], [1, -3, -4], [6, -1, -4, -7]]
        for options in ([], ['--binary-proof']):
            failure = run_case(solver, 8, implied, options, directory, args.checker)
            if failure:
                raise SystemExit(f'FAIL propagated unit before SCC {options}: {failure}')
            total += 1
        for i in range(args.cases + len(fixed)):
            if i < len(fixed):
                n, clauses, text = fixed[i]
            else:
                n = rng.randint(2, 9)
                clauses = [[v if rng.randrange(2) else -v
                            for v in rng.sample(range(1, n+1), rng.randint(1 if i % 4 == 0 else 2, min(4,n)))]
                           for _ in range(rng.randint(n, 6*n))]
                text = None
            for options in configs:
                failure = run_case(solver, n, clauses, options, directory, args.checker, text)
                total += 1
                if failure:
                    minimized = clauses[:]
                    for c in clauses:
                        trial = minimized[:]
                        trial.remove(c)
                        if run_case(solver, n, trial, options, directory, args.checker):
                            minimized = trial
                    args.failures.mkdir(parents=True, exist_ok=True)
                    (args.failures/'original.cnf').write_text(text or cnf_text(n,clauses))
                    (args.failures/'minimized.cnf').write_text(cnf_text(n,minimized))
                    (args.failures/'failure.json').write_text(json.dumps({'options':options, 'seed':args.seed, 'case':i, 'failure':failure},indent=2))
                    raise SystemExit(f'FAIL {options}: {failure}\nSaved to {args.failures}')
    print(f'PASS: {total} solves; truth-table answers, original models, text/binary RUP/RAT proofs checked (seed {args.seed})')


if __name__ == '__main__':
    main()
