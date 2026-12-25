"""Check priority chains, including intermediate values omitted from the CNF."""
from test_models import execute, parse


def check(program):
    total = 0
    for width, arms, fallback, shared in (
        (3, [1, 2, 4], 0, False),          # too narrow
        (4, [2, 4, 1, 2, 8], 0, False),   # repeated lane
        (5, [1, 2, 3, 4, 8], 0, False),   # multi-bit middle arm
        (5, [4, 1, 2, 8], 3, False),      # nonzero default
        (8, [4, 2, 1, 8], 0, True),       # shared suffix
        (65, [1 << 64, 2, 1, 1 << 63], 0, False),
        (129, [2, 1 << 128, 16, 1 << 64, 16], 0, True),
    ):
        n = len(arms)
        word = f"(_ BitVec {width})"
        lines = ["(set-logic QF_BV)", "(set-option :produce-models true)",
                 f"(declare-const x (_ BitVec {n}))", f"(declare-const y {word})",
                 f"(define-fun v{n} () {word} (_ bv{fallback} {width}))"]
        for j in reversed(range(n)):
            test = f"(= ((_ extract {j} {j}) x) #b1)"
            lines.append(f"(define-fun v{j} () {word} (ite {test} (_ bv{arms[j]} {width}) v{j+1}))")
        lines.append("(assert (= y v0))")
        if shared:
            lines += [f"(declare-const z {word})", "(assert (= z v2))"]
        names = " ".join(["y"] + [f"v{j}" for j in range(n)])
        expected = []
        for x in range(1 << n):
            values = [fallback] * (n + 1)
            for j in reversed(range(n)):
                values[j] = arms[j] if x & (1 << j) else values[j + 1]
            lines += ["(push 1)", f"(assert (= x (_ bv{x} {n})))", "(check-sat)",
                      f"(get-value ({names}))", f"(assert (distinct y (_ bv{values[0]} {width})))",
                      "(check-sat)", "(pop 1)"]
            expected.append([values[0], *values[:-1]])
        for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
            results = parse(execute([program, *flags], "\n".join(lines)))
            assert len(results) == 3 * len(expected)
            for i, wanted in enumerate(expected):
                sat, model, unsat = results[3*i:3*i+3]
                assert sat == "sat" and unsat == "unsat", (width, i, flags)
                assert [int(pair[1][2:], 2) for pair in model] == wanted, (width, i, flags, model)
        total += 2 * len(expected)
    print(f"PASS: {total} priority queries per mode, including suffix values")
