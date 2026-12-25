"""Generate small unsigned multipliers from signed radix-four rows and two-bit adders."""
import subprocess


def multiplier(width, change=""):
    statements = ["(set-logic QF_BV)", "(declare-const free Bool)",
                  f"(declare-const x (_ BitVec {width}))", f"(declare-const y (_ BitVec {width}))"]
    n = 2 * width

    def define(name, size, expr, optional=False):
        statements.append(f"(declare-const {name} (_ BitVec {size}))")
        eq = f"(= {name} {expr})"
        statements.append(f"(assert (or free {eq}))" if optional else f"(assert {eq})")
        return name

    def bit(word, i):
        return f"((_ extract {i} {i}) {word})"

    def pad(word, size, old=1):
        return word if size == old else f"(concat (_ bv0 {size-old}) {word})"

    rows = []
    for i in range(0, width, 2):
        size = n - i
        a = pad(bit("y", i), size)
        if i:
            prev = i if change == "overlap" else i-1
            a = f"(bvadd {a} {pad(bit('y', prev), size)})"
        b = pad(f"(concat {bit('y', i+1)} #b0)", size, 2)
        digit = define(f"d{i}", size, f"(bvsub {a} {b})")
        factor = "y" if i and change == "factor" else "x"
        row = define(f"r{i}", size, f"(bvmul {pad(factor, size, width)} {digit})",
                     i == 0 and change == "guard")
        rows.append((i, row))
    if change != "correction":
        high = pad(bit("y", width-1), width)
        rows.append((width, define("top", width, f"(bvmul x {high})")))

    # Reduce pairs or triples in each column. Their sum fits two bits.
    # Both output bits are consumed, except beyond the high end.
    carry, result = [], []
    for i in range(n):
        terms = carry + [bit(r, i-off) for off, r in rows if off <= i and
                         not (change == "short" and i == n-1 and not off)]
        carry = []
        while len(terms) > 1:
            take = min(3, len(terms))
            group, terms = terms[:take], terms[take:]
            total = pad(group[0], 2)
            for wire in group[1:]:
                total = f"(bvadd {total} {pad(wire, 2)})"
            pair = define(f"sum{i}_{len(carry)}", 2, total)
            terms.append(bit(pair, 0))
            carry.append(bit(pair, 1))
        if i == 2 and change == "missing":
            carry = []
        if i == 2 and change == "duplicate":
            carry += carry
        result.append(terms[0])
    word = result[0]
    for wire in result[1:]:
        word = f"(concat {wire} {word})"
    assembled = define("assembled", n, word)
    expected = f"(bvmul {pad('x', n, width)} {pad('y', n, width)})"
    statements.extend([f"(assert (distinct {expected} {assembled}))", "(check-sat)"])
    return "\n".join(statements)


def columns(program):
    for width in (4, 6):
        for change in ("", "overlap", "factor", "guard", "correction", "short", "missing", "duplicate"):
            text = multiplier(width, change)
            if not change:
                result = subprocess.run([program, "--simplify", "--profile"], input=text,
                                        capture_output=True, text=True, timeout=10, check=True)
                assert result.stdout.strip() == "unsat" and " decisions 0 " in result.stderr, result.stderr
            yield text, ["sat" if change else "unsat"]
