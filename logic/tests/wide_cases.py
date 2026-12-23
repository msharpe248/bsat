"""Generate pinned SMT-LIB queries from independent Python integer arithmetic."""

import random
import re

WIDTHS = (1, 4, 31, 32, 33, 63, 64, 65, 68, 127, 128, 129, 191, 192, 193, 255, 256, 257, 513)


def binary(value, width):
    return "#b" + format(value, f"0{width}b")


def script_for(width, a, b):
    """Return a query and the unique expected get-value response."""
    mask = (1 << width) - 1
    total = (a + b) & mask
    joined = (a << width) | b
    # Take a window straddling the join, then the two original halves.
    start = width // 2
    steps = width + 3
    distance = steps % width
    signed = a - (1 << width) if a >> (width - 1) else a
    signed_b = b - (1 << width) if b >> (width - 1) else b
    if signed_b:
        quotient = abs(signed) // abs(signed_b)
        if (signed < 0) != (signed_b < 0):
            quotient = -quotient
    else:
        quotient = 1 if signed < 0 else -1
    divisions = {
        "bvudiv": a // b if b else mask,
        "bvurem": a % b if b else a,
        "bvsdiv": quotient & mask,
        "bvsrem": (signed - quotient * signed_b) & mask,
        "bvsmod": (signed % signed_b) & mask if signed_b else a,
    }
    # Shifting by the width already exhausts the input. Avoid building
    # enormous Python integers for e.g. a distance of 2**128.
    d = min(b, width)
    checks = {
        "sum": total,
        "(bvneg x)": -a & mask,
        "(bvsub x y)": (a - b) & mask,
        "(ite (bvult x y) x y)": min(a, b),
        "(bvnot x)": mask ^ a,
        "(bvand x y x)": a & b,
        "(bvor x y x)": a | b,
        "(bvxor x y x)": b,
        "(bvnand x y)": mask ^ (a & b),
        "(bvnor x y)": mask ^ (a | b),
        "(bvxnor x y)": mask ^ (a ^ b),
        f"((_ rotate_left {steps}) x)": ((a << distance) | (a >> (width - distance))) & mask,
        f"((_ rotate_right {steps}) x)": ((a >> distance) | (a << (width - distance))) & mask,
        "(slice joined)": (joined >> start) & mask,
        f"((_ extract {2 * width - 1} {width}) joined)": a,
        f"((_ extract {width - 1} 0) joined)": b,
    }
    for amount in ("y", binary(b, width)):
        checks[f"(bvshl x {amount})"] = (a << d) & mask
        checks[f"(bvlshr x {amount})"] = a >> d
        checks[f"(bvashr x {amount})"] = (signed >> d) & mask
    # Exercise full multiplier circuits at modest sizes and check model
    # evaluation at every size. Symbolic products grow quadratically.
    if width <= 65 or (width == 129 and b == 1):
        checks["product"] = (a * b) & mask
        checks[f"(bvmul x {binary(b, width)} (_ bv1 {width}))"] = (a * b) & mask
        checks.update({f"val_{op}": value for op, value in divisions.items()})
    constraints = [f"(= {expr} {binary(value, width)})" for expr, value in checks.items()]
    limit = 1 << (width - 1)
    overflow = {
        "(bvnego x)": signed == -limit,
        "(bvuaddo x y)": a + b > mask,
        "(bvsaddo x y)": not -limit <= signed + signed_b < limit,
        "(bvusubo x y)": a < b,
        "(bvssubo x y)": not -limit <= signed - signed_b < limit,
        "(bvsdivo x y)": signed == -limit and signed_b == -1,
    }
    if width <= 33 or (width == 65 and b in (1, 64)):
        overflow["(bvumulo x y)"] = a * b > mask
        overflow["(bvsmulo x y)"] = not -limit <= signed * signed_b < limit
    constraints.extend(f"(= {expr} {str(truth).lower()})" for expr, truth in overflow.items())
    for prefix, x, y in [("bvu", a, b), ("bvs", signed, signed_b)]:
        for suffix, truth in [("lt", x < y), ("le", x <= y), ("gt", x > y), ("ge", x >= y)]:
            constraints.append(f"(= ({prefix}{suffix} x y) {str(truth).lower()})")
    extended = signed % (1 << (width + 65))
    constraints.extend([
        f"(= ((_ zero_extend 65) x) {binary(a, width + 65)})",
        f"(= ((_ sign_extend 65) x) {binary(extended, width + 65)})",
        f"(= ((_ repeat 3) x) #b{format(a, f'0{width}b') * 3})",
        f"(= (bvcomp x y) #b{int(a == b)})",
        f"(= joined (_ bv{joined} {2 * width}))",
    ])
    if width % 4 == 0:
        constraints.append(f"(= x #x{a:0{width // 4}X})")
    sort = f"(_ BitVec {width})"
    double = f"(_ BitVec {2 * width})"
    definitions = "\n".join(f"(define-fun val_{op} () {sort} ({op} x y))" for op in divisions)
    names = " ".join(f"val_{op}" for op in divisions)
    values = " ".join(f"(val_{op} {binary(value, width)})" for op, value in divisions.items())
    script = f"""
(set-logic QF_BV)
(set-option :produce-models true)
(declare-const x {sort})
(declare-const y {sort})
(define-fun sum () {sort} (bvadd x y))
(define-fun product () {sort} (bvmul x y))
{definitions}
(define-fun joined () {double} (concat x y))
(define-fun slice ((v {double})) {sort} ((_ extract {start + width - 1} {start}) v))
(define-fun expected () Bool (and {' '.join(constraints)}))
(assert (= x (_ bv{a} {width})))
(assert (= y {binary(b, width)}))
(push 1)
(assert expected)
(check-sat)
(get-value (x y sum product {names}))
(pop 1)
(assert (not expected))
(check-sat)
(exit)
"""
    expected = (f"sat ((x {binary(a, width)}) (y {binary(b, width)}) "
                f"(sum {binary(total, width)}) (product {binary((a * b) & mask, width)}) {values}) unsat")
    return script, expected


def check_words(run):
    rng = random.Random(129)
    count = 0
    for width in WIDTHS:
        mask = (1 << width) - 1
        top = 1 << (width - 1)
        pairs = [(mask, 1), (top - 1, 1), (1, top | 1), (rng.getrandbits(width), rng.getrandbits(width))]
        if width in (4, 31, 64, 65, 127, 128, 129, 257):
            pairs.extend([(top, 0), (0, 1), (top, top), (top | 1, width - 1),
                          (top | 1, width), (top | 1, width + 1), (top, mask),
                          (mask - 6, 3), (7, mask - 2), (7, 0)])
        if width > 64:
            pairs.extend([(top | 1, 64), (top | 1, 1 << 64)])
        if width > 128:
            pairs.extend([(top | 1, 65), (top | 1, (1 << 128) + 1)])
        for a, b in pairs:
            script, expected = script_for(width, a, b)
            output = run(script)
            # Normalize external hex values while preserving every leading zero.
            output = re.sub(r"#x([a-fA-F0-9]+)",
                            lambda m: binary(int(m[1], 16), 4 * len(m[1])), output)
            if " ".join(output.split()) != expected:
                raise AssertionError((run.__name__, width, a, b, output, expected))
            count += 1
    return count
