"""Compare transition words, masks and zero tests with independent Python arithmetic."""
from test_models import execute, parse


def cases():
    for width in range(1, 7):
        full = (1 << width) - 1
        for change in ("add", "subtract", "swap"):
            for mask in sorted({0, full, full ^ 1, full >> 1, full // 3}):
                yield width, change, mask, range(full + 1)
    for width in (8, 15, 17, 30, 33, 63, 65, 97, 127, 129):
        full = (1 << width) - 1
        high = 1 << (width - 1)
        middle = 1 << (width // 2)
        for mask in (full, full ^ high, full ^ middle, full // 3):
            yield width, "swap", mask, (0, 1, middle - 1, high - 1, high, full - 1, full)
    # Close syntactic matches must retain ordinary semantics.
    for change in ("step2", "shift2", "arithmetic", "other", "wrong_sub"):
        yield 5, change, 31, range(32)
    for change in ("wide_step", "wide_shift"):
        yield 65, change, (1 << 65) - 1, (0, 1, 3, 1 << 64, (1 << 65) - 1)


def check(program):
    total = 0
    for width, change, mask, inputs in cases():
        full = (1 << width) - 1
        word = f"(_ BitVec {width})"

        def bv(x):
            return f"(_ bv{x} {width})"

        step = {"step2": 2, "wide_step": (1 << 64) + 1}.get(change, 1)
        distance = {"shift2": 2, "wide_shift": (1 << 64) + 1}.get(change, 1)
        update = {"subtract": f"(bvsub x {bv(1)})", "swap": f"(bvadd {bv(1)} x)",
                  "wrong_sub": f"(bvsub {bv(1)} x)"}.get(change, f"(bvadd x {bv(step)})")
        shift = "bvashr" if change == "arithmetic" else "bvlshr"
        rhs = "x" if change == "other" else "y"
        xor = "(bvxor b a)" if change == "swap" else "(bvxor a b)"
        observed = f"(bvand {bv(mask)} d)" if change == "swap" else f"(bvand d {bv(mask)})"
        cleared = "(bvand prev v)" if change == "swap" else "(bvand v prev)"
        lines = ["(set-logic QF_BV)", "(set-option :produce-models true)",
                 f"(declare-const x {word})", f"(define-fun y () {word} {update})",
                 f"(define-fun a () {word} (bvxor x (bvlshr x {bv(1)})))",
                 f"(define-fun b () {word} (bvxor ({shift} {rhs} {bv(distance)}) y))",
                 f"(define-fun d () {word} {xor})", f"(define-fun v () {word} {observed})",
                 f"(define-fun prev () {word} (bvsub v {bv(1)}))",
                 f"(define-fun cleared () {word} {cleared})",
                 f"(define-fun zero () Bool (= {bv(0)} v))",
                 f"(define-fun changed () Bool (distinct d {bv(0)}))"]
        names = "y a b d v prev cleared zero changed".split()
        expected = []
        for x in inputs:
            y = {"subtract": x - 1, "wrong_sub": 1 - x}.get(change, x + step) & full
            a = x ^ (x >> 1)
            source = x if change == "other" else y
            if change == "arithmetic" and source >> (width-1):
                source -= 1 << width
            b = y ^ ((source >> distance) & full)
            d = a ^ b
            v = d & mask
            prev = (v - 1) & full
            values = [y, a, b, d, v, prev, v & prev]
            constants = [bv(z) for z in values] + [str(v == 0).lower(), str(d != 0).lower()]
            equal = " ".join(f"(= {name} {z})" for name, z in zip(names, constants))
            lines += ["(push 1)", f"(assert (= x {bv(x)}))", f"(assert (and {equal}))", "(check-sat)",
                      f"(get-value ({' '.join(names)}))", "(pop 1)", "(push 1)", f"(assert (= x {bv(x)}))",
                      f"(assert (not (and {equal})))", "(check-sat)", "(pop 1)"]
            expected.append([f"#b{z:0{width}b}" for z in values] + constants[-2:])
        for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
            results = parse(execute([program, *flags], "\n".join(lines)))
            assert len(results) == 3 * len(expected)
            for i, wanted in enumerate(expected):
                sat, model, unsat = results[3*i:3*i+3]
                assert (sat, unsat) == ("sat", "unsat"), (width, change, mask, i, flags, sat, unsat)
                assert [pair[1] for pair in model] == wanted, (width, change, mask, i, flags, model)
        total += 2 * len(expected)
    print(f"PASS: {total} transition queries per mode, including shared words and wraparound")
