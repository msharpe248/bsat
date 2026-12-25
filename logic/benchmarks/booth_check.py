"""Check the retired unsigned Booth circuit independently, including every output column."""
from collections import Counter
from itertools import product
import json
from operator import add, mul, sub
from pathlib import Path
import re

from fetch import digest
from holdout import MANIFEST, ROOT, require


def partials(x, y, width):
    """Return right-aligned residues, including the unsigned correction."""
    def bit(i):
        return (y >> i) & 1 if i >= 0 else 0

    for offset in range(0, width, 2):
        digit = bit(offset - 1) + bit(offset) - 2 * bit(offset + 1)
        yield (x * digit) % (1 << (2 * width - offset))
    yield x * bit(width - 1)


def columns(rows, width):
    # Only the low 2w columns matter. Carry may exceed one.
    carry = result = 0
    for i in range(2 * width):
        total = carry + sum((row >> (i - 2*j)) & 1 for j, row in enumerate(rows) if i >= 2*j)
        result |= (total & 1) << i
        carry = total >> 1
    return result


def instructions(lines):
    """Read just the acyclic word equations of the pinned circuit, in file order."""
    widths = {int(v): int(w) for v, w in re.findall(
        r"\(declare-fun var(\d+) \(\) \(_ BitVec (\d+)\)\)", "\n".join(lines))}
    known = {2, 3}
    operations = {"bvadd": add, "bvsub": sub, "bvmul": mul}
    for line in lines:
        if not line.startswith("(assert "):
            continue
        if line == "(assert (= (= Fresh__0 (_ bv1 1)) (= var633 var631)))":
            require(633 in known and 631 in known, "output words")
            return
        dest, rhs = re.fullmatch(r"\(assert \(= var(\d+) (.*)\)\)", line).groups()
        d = int(dest)
        require(d not in known, line)
        extract = re.fullmatch(r"\(\(_ extract (\d+) (\d+)\) var(\d+)\)", rhs)
        if extract:
            hi, lo, a = map(int, extract.groups())
            require(a in known and lo <= hi < widths[a] and hi - lo + 1 == widths[d], line)
            yield d, a, 0, lo, (1 << widths[d]) - 1, None
        else:
            def operand(token):
                if token.startswith("zero"):
                    return 0, int(token[4:])
                v = int(token.removeprefix("var"))
                require(v in known, line)
                return v, widths[v]
            op, left, right = re.sub(r"\(_ bv0 (\d+)\)", r"zero\1", rhs[1:-1]).split()
            a, m = operand(left)
            b, n = operand(right)
            if op == "concat":
                require(m + n == widths[d], line)
                yield d, a, b, n, (1 << widths[d]) - 1, add
            else:
                require(m == n == widths[d], line)
                yield d, a, b, 0, (1 << n) - 1, operations[op]
        known.add(d)
    raise ValueError("missing output comparison")


def run():
    case, = [c for c in json.loads(MANIFEST.read_text())["files"]
             if Path(c["path"]).name == "mult_ub_8x8_1.sf.smt2"]
    path = ROOT / (case["sha256"] + ".smt2")
    require(digest(path) == case["sha256"], "changed benchmark")
    code = list(instructions(path.read_text().splitlines()))
    values = [0] * 634
    for width in (2, 4, 6, 8):
        errors = Counter()
        for x, y in product(range(1 << width), repeat=2):
            rows = list(partials(x, y, width))
            require(columns(rows, width) == x*y, (width, x, y, rows))
            short = [rows[0] % (1 << (2*width - 1)), *rows[1:]]
            errors["omitted correction"] += columns(rows[:-1], width) != x*y
            errors["short first row"] += columns(short, width) != x*y
            if width == 8:
                values[2], values[3] = x, y
                for d, a, b, shift, mask, op in code:
                    result = op(values[a] << shift, values[b]) if op else values[a] >> shift
                    values[d] = result & mask
                require(rows == [values[i] for i in (34, 62, 90, 114, 11)], (x, y, "residues"))
                require(values[631] == values[633] == x*y, (x, y, "columns"))
        require(all(errors[k] for k in ("omitted correction", "short first row")), "weak controls")
        print(width, 1 << (2*width), "pairs checked, mutation failures", dict(errors))


if __name__ == "__main__":
    run()
