"""Validate unsigned shift counts, saturation and sign fill against real exports."""
from itertools import product
from pathlib import Path

from check_boolean import Diagram, check, source
from projection_cases import literal
from test_arithmetic_check import query
from test_boolean import evaluate, reject
from test_order_check import signed
from test_word_check import check_identities, check_interpreter, counterexample, verify_relations

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/shift-check.smt2"
OPS = ("bvshl", "bvlshr", "bvashr")
SMALL = (1, 2, 3, 4, 5, 8, 9)
WIDE = (16, 63, 64, 65, 129)


def shifted(op, w, x, d):
    # Clamp before shifting so a 129-bit distance never becomes a
    # request to allocate a Python integer with 2**128 bits.
    d = min(w, d)
    if op == "bvshl":
        return (x << d) % (1 << w)
    if op == "bvlshr":
        return x >> d
    return (signed(x, w) >> d) % (1 << w)


def queries():
    yield EXAMPLE.read_text(), (65,), lambda d: d >= 1 << 64
    for w in SMALL:
        for op in OPS:
            yield (query(w, "xdz", f"(= ({op} x d) z)"), (w, w, w),
                   lambda x, d, z, o=op, n=w: shifted(o, n, x, d) == z)
    for w in WIDE:
        # Observe the bit that can select any of the input positions.
        for op in OPS:
            bit = w-1 if op == "bvshl" else 0
            condition = f"(= ((_ extract {bit} {bit}) ({op} x d)) #b1)"
            yield (query(w, "xd", condition), (w, w),
                   lambda x, d, o=op, n=w, b=bit: (shifted(o, n, x, d) >> b) & 1)


def samples(widths):
    w = widths[0]
    if w <= 4:
        yield from product(range(1 << w), repeat=len(widths))
        return
    high = 1 << (w-1)
    mask = 2*high-1
    counts = {0, 1, w-1, w, w+1, high, high+1, mask}
    counts.update(1 << k for k in (6, 63, 64, 128) if k < w)
    for d in sorted(counts):
        if len(widths) == 1:
            yield (d,)
            continue
        for x in (0, 1, high-1, high, high+1, mask-1, mask):
            if len(widths) == 2:
                yield x, d
            else:
                results = {shifted(op, w, x, d) for op in OPS}
                for z in sorted(results | {v ^ 1 for v in results}):
                    yield x, d, z


def slice_result(op, w, d):
    """Specify the entire result for a fixed count without any shifts."""
    if d == 0:
        return "x"
    if d >= w:
        if op == "bvashr":
            return f"(ite (bvslt x {literal(0, w)}) {literal(-1, w)} {literal(0, w)})"
        return literal(0, w)
    if op == "bvshl":
        return f"(concat ((_ extract {w-d-1} 0) x) {literal(0, d)})"
    extend = "sign_extend" if op == "bvashr" else "zero_extend"
    return f"((_ {extend} {d}) ((_ extract {w-1} {d}) x))"


def identities():
    for w in (1, 4, 65, 129, 193, 257):
        counts = {0, 1, w-1, w, w+1, 1 << (w-1), (1 << w)-1}
        counts.update(k for k in (63, 64, 65, 128, 192, 256) if k < w)
        for d in sorted(counts):
            if d >= 1 << w:
                continue
            for op in OPS:
                left = f"({op} x {literal(d, w)})"
                yield query(w, "x", f"(distinct {left} {slice_result(op, w, d)})")


def check_references(*solvers):
    check_interpreter(*solvers, cases=queries, sample_fn=samples, label="shift")
    check_identities(solvers, identities, "shift")


def controls(cases, exports, clauses):
    script, widths, original = cases[0]
    masked = script.replace("(_ bv2 65)) d", "(_ bv2 65)) (bvand d (_ bv63 65))")
    bad = masked, widths, lambda d: d >= 1 << 64 and (d & 63) != 0
    counterexample(bad, original, exports[0], clauses)
    paths = 1
    by_script = {case[0]: case for case in cases}
    for (script, widths, original), text in zip(cases[1:], exports[1:]):
        w = widths[0]
        if "bvashr" in script:
            # Replacing sign fill with zero fill changes even a one-bit word.
            counterexample(by_script[script.replace("bvashr", "bvlshr")], original, text, clauses)
            paths += 1
        if len(widths) != 3:
            continue
        mask = (1 << (w-1).bit_length()) - 1
        changed = script.replace(" x d)", f" x (bvand d {literal(mask, w)}))")
        if w == 1 and "bvashr" in script:
            # Replicating the only bit always preserves it.
            check(changed, text)
            continue

        def oracle(x, d, z, test=original, m=mask):
            return test(x, d & m, z)

        counterexample((changed, widths, oracle), original, text, clauses)
        paths += 1
    for term, reason in [
        ("(bvshl x)", "two words"), ("(bvlshr x x x)", "two words"),
        ("(bvashr true false)", "two words"), ("(bvshl x true)", "sort mismatch"),
        ("(bvlshr x #b0)", "sort mismatch"), ("(bvashr x x)", "expected Bool"),
    ]:
        reject(query(4, "x", term), exports[0], reason)
    return paths


def verify(program, export_queries, clauses):
    verify_relations(program, export_queries, clauses, label="shift",
                     queries=queries, samples=samples, identities=identities, controls=controls)


def verify_nested(program, export_queries):
    # Each word serves as data, a direct count and part of a computed
    # count. The addition wraps at the original width before the shift.
    scripts = []
    total = 0
    for w, outer, inner in product(range(1, 6), OPS, OPS):
        left = f"({outer} ({inner} x d) (bvadd d x))"
        script = query(w, "xd", f"(= {left} ({inner} d x))")
        diagram = Diagram()
        root, _, _ = source(script, diagram)
        for x, d in product(range(1 << w), repeat=2):
            count = (x + d) % (1 << w)
            value = shifted(outer, w, shifted(inner, w, x, d), count)
            expected = value == shifted(inner, w, d, x)
            assert evaluate(diagram, root, (x, d)) == expected, (script, x, d)
            total += 1
        scripts.append(script)
    batch = "\n(reset)\n".join(scripts) + "\n"
    for flags in ([], ["--incremental"], ["--simplify"], ["--simplify", "--incremental"]):
        exports = export_queries([program, "--strict-order", *flags], batch, scripts)
        for script, text in zip(scripts, exports):
            check(script, text)
        print(f"PASS {len(scripts)} nested shift translations, {total} assignments", *flags)
