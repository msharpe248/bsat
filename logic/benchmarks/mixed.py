"""qfbv-mixed-1. Two free bits per input give exactly 16 possible assignments."""
from dataclasses import dataclass
import hashlib
import re

WIDTHS = (5, 6, 7, 8, 9, 10, 12, 14, 15, 16, 17, 23, 24, 31, 32, 33)
FAMILIES = ("saturate", "distance", "shift", "rotate", "product", "division", "slice", "mux")


def operation(family, width):
    mask = (1 << width) - 1
    half = 1 << (width - 1)
    k = width // 2
    def signed(v):
        return (v ^ half) - half

    # Keep the semantic oracle independent of SMT printing and the C library.
    return {
        "saturate": (f"(ite (bvult (bvadd x y) x) (_ bv{mask} {width}) (bvadd x y))",
                     lambda x, y: min(mask, x + y)),
        "distance": ("(ite (bvslt x y) (bvsub y x) (bvsub x y))",
                     lambda x, y: abs(signed(x) - signed(y))),
        "shift": (f"(bvashr x (bvand y (_ bv{(1 << width.bit_length()) - 1} {width})))",
                  lambda x, y: signed(x) >> (y % (1 << width.bit_length()))),
        "rotate": (f"(bvxor ((_ rotate_left {k}) x) y)",
                   lambda x, y: ((x << k) | (x >> (width - k))) ^ y),
        "product": ("(bvadd (bvmul x y) (bvmul y x))", lambda x, y: 2 * x * y),
        "division": ("(bvadd (bvudiv x y) (bvurem x y))",
                     lambda x, y: sum(divmod(x, y)) if y else mask + x),
        "slice": (f"(concat ((_ extract {width-1} {k}) x) ((_ extract {k-1} 0) y))",
                  lambda x, y: (x >> k << k) + y % (1 << k)),
        "mux": ("(ite (= (bvand x y) x) (bvor x y) (bvand (bvnot x) y))",
                lambda x, y: y if x & y == x else y & ~x),
    }[family]


@dataclass(frozen=True)
class Problem:
    family: str
    width: int
    expected: str
    text: str
    models: tuple

    @property
    def name(self):
        return f"{self.family}-{self.width}-{self.expected}.smt2"

    def accepts(self, output):
        if self.expected == "unsat":
            return output.strip() == "unsat"
        value = r"(#b[01]+|#x[0-9a-fA-F]+)"
        reply = re.fullmatch(r"sat\s+\(\s*\(x\s+" + value + r"\)\s*\(y\s+" + value +
                             r"\)\s*\)", output.strip())
        if not reply:
            return False
        pair = []
        for word in reply.groups():
            bits = 1 if word[1] == "b" else 4
            if bits * (len(word) - 2) != self.width:
                return False
            pair.append(int(word[2:], 1 << bits))
        return tuple(pair) in self.models


def generate():
    for index, family in enumerate(FAMILIES):
        for w in WIDTHS:
            mask = (1 << w) - 1
            term, compute = operation(family, w)
            lines = ["(set-logic QF_BV)", "(set-option :produce-models true)"]
            inputs = []
            for i, name in enumerate(("x", "y")):
                seed = (index + 1) * 71 + w * 13 + i * 23
                a = 1 << (seed % w)
                b = 1 << ((seed + w // 2) % w)
                fixed = mask ^ a ^ b
                base = (seed * 2654435761) & fixed
                if family == "division" and i and w % 2 == 0:
                    base = 0
                inputs.append((base, base | a, base | b, base | a | b))
                lines += [f"(declare-const {name} (_ BitVec {w}))",
                          f"(assert (= (bvand {name} (_ bv{fixed} {w})) (_ bv{base} {w})))"]
            possible = {}
            for x in inputs[0]:
                for y in inputs[1]:
                    possible.setdefault(compute(x, y) & mask, []).append((x, y))
            target = sorted(possible)[(w + index) % len(possible)]
            missing = (target + 1) & mask
            while missing in possible:
                missing = (missing + 1) & mask
            for status, goal in (("sat", target), ("unsat", missing)):
                query = lines + [f"(assert (= {term} (_ bv{goal} {w})))", "(check-sat)"]
                if status == "sat":
                    query.append("(get-value (x y))")
                yield Problem(family, w, status, "\n".join(query + ["(exit)", ""]),
                              tuple(possible.get(goal, ())))


def fingerprint(problems):
    h = hashlib.sha256()
    for case in problems:
        h.update((case.name + "\n" + case.text).encode())
    return h.hexdigest()


if __name__ == "__main__":
    cases = list(generate())
    print(len(cases), fingerprint(cases))
