"""Wide restoring division against Python integers, including both packed outputs."""
from test_models import execute, parse


def cases():
    # Keep x and y symbolic until the query. In particular a high divisor
    # bit must block subtraction even if all the *low* bits are zero.
    for width in (63, 64, 65, 120, 124, 125, 128, 129):
        high = 1 << (width - 1)
        yield width, 1, "zero", [(0, 0), (1, 0), (1, 1), (1, high), (1, high + 1)]
    yield 120, 0, "zero", [(0, 0), (0, 1), (0, 1 << 64)]
    yield 125, 1, "sign", [(1, 0), (1, 3), (0, 7)]
    yield 128, 3, "sign", [(5, 7), (4, (1 << 64) + 1)]
    yield 129, 65, "zero", [((1 << 65) - 1, 1 << 64), (1 << 64, 1 << 65)]
    yield 65, 65, "zero", [(1 << 64, 0), ((1 << 65) - 1, 3), (1 << 64, (1 << 65) - 1)]
    yield 64, 64, "signed", [(1 << 63, (1 << 64) - 1), (1 << 63, 0), (3, 0),
                              ((1 << 64) - 7, 3), (7, (1 << 64) - 3)]


def values(width, bits, mode, x, y):
    modulus = 1 << width
    if mode == "sign" and x >> (bits - 1):
        x += modulus - (1 << bits)
    if mode != "signed":
        return divmod(x, y) if y else (modulus - 1, x)
    a, b = (v if v < modulus // 2 else v - modulus for v in (x, y))
    if not b:
        return (1 if a < 0 else modulus - 1, x, x)
    q = abs(a) // abs(b)
    if (a < 0) != (b < 0):
        q = -q
    return q % modulus, (a - q*b) % modulus, (a % b) % modulus


def padded_pairs(program):
    # Both operands lose 64 leading zeros before the first trial. The
    # high quotient bits still have to be restored when y is zero.
    lines = ["""(set-logic QF_BV)
(declare-const x (_ BitVec 3))
(declare-const y (_ BitVec 65))
(define-fun a () (_ BitVec 129) ((_ zero_extend 126) x))
(define-fun b () (_ BitVec 129) ((_ zero_extend 64) y))
(define-fun q () (_ BitVec 129) (bvudiv a b))
(define-fun r () (_ BitVec 129) (bvurem a b))"""]
    expected = []
    for x in range(8):
        for high in (0, 1 << 64):
            for low in range(8):
                y = high + low
                q, r = values(129, 3, "zero", x, y)
                inputs = f"(= x (_ bv{x} 3)) (= y (_ bv{y} 65))"
                result = f"(and (= q (_ bv{q} 129)) (= r (_ bv{r} 129)))"
                lines += [f"(check-sat-assuming ({inputs} {result}))",
                          f"(check-sat-assuming ({inputs} (not {result})))"]
                expected += ["sat", "unsat"]
    for flags in (["--simplify"], ["--simplify", "--incremental"]):
        assert execute([program, *flags], "\n".join(lines)).split() == expected
    print(f"PASS: {len(expected)} padded division queries per simplified mode")


def check(program):
    padded_pairs(program)
    # Both projections share one divider. A 3-bit dividend should need
    # only linear work outside the low three positions. At full width
    # budget a triangular circuit, with room for the final equality.
    for n in (64, 129):
        for bits, budget in ((3, 10*n), (n, 9*n*n)):
            arg = "x" if bits == n else f"((_ zero_extend {n-bits}) x)"
            script = f"""(set-logic QF_BV)
(declare-const x (_ BitVec {bits}))
(declare-const y (_ BitVec {n}))
(assert (= (bvudiv {arg} y) (bvurem {arg} y)))
(check-sat)"""
            stats = execute([program, "--simplify", "--cnf-stats"], script)
            assert 0 < int(stats.split()[-1]) < budget, (n, bits, stats)
    total = 0
    for width, bits, mode, inputs in cases():
        word = f"(_ BitVec {width})"
        arg = "x" if bits == width else f"((_ {mode}_extend {width-bits}) x)"
        lines = ["(set-logic QF_BV)", "(set-option :produce-models true)", f"(declare-const y {word})"]
        if bits:
            lines.append(f"(declare-const x (_ BitVec {bits}))")
        else:
            arg = f"(_ bv0 {width})"
        ops = ["bvsdiv", "bvsrem", "bvsmod"] if mode == "signed" else ["bvudiv", "bvurem"]
        for op in ops:
            lines.append(f"(define-fun r{op} () {word} ({op} {arg} y))")
        expected = []
        for x, y in inputs:
            answer = values(width, bits, mode, x, y)
            lines += ["(push 1)", f"(assert (= y (_ bv{y} {width})))"]
            if bits:
                lines.append(f"(assert (= x (_ bv{x} {bits})))")
            equal = " ".join(f"(= r{op} (_ bv{v} {width}))" for op, v in zip(ops, answer))
            names = " ".join("r" + op for op in ops)
            lines += ["(push 1)", f"(assert (and {equal}))", "(check-sat)", f"(get-value ({names}))",
                      "(pop 1)", f"(assert (not (and {equal})))", "(check-sat)", "(pop 1)"]
            expected.append([f"#b{v:0{width}b}" for v in answer])
        for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
            results = parse(execute([program, *flags], "\n".join(lines)))
            assert len(results) == 3 * len(expected)
            for i, wanted in enumerate(expected):
                sat, model, unsat = results[3*i:3*i+3]
                assert (sat, unsat) == ("sat", "unsat"), (width, bits, mode, inputs[i], flags)
                assert [pair[1] for pair in model] == wanted, (width, bits, mode, inputs[i], model)
        total += 2 * len(inputs)
    print(f"PASS: {total} wide division queries per mode, including signed overflow and division by zero")
