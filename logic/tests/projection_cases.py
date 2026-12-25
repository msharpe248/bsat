"""Small input domains for exhaustive checks of large bit-vector circuits."""
from dataclasses import dataclass
from itertools import product
from typing import Callable


@dataclass
class Case:
    label: str
    inputs: dict  # In declaration order, width zero for Bool.
    formula: str
    evaluate: Callable

    def script(self):
        # The fresh internal name @1 belongs to an unreachable declaration.
        text = "(set-logic QF_BV)\n(declare-const unused Bool)\n"
        for name, width in self.inputs.items():
            sort = f"(_ BitVec {width})" if width else "Bool"
            text += f"(declare-const {name} {sort})\n"
        return text + f"(assert {self.formula})\n"

    def rows(self):
        for args in product(*(range(1 << w) if w else (False, True) for w in self.inputs.values())):
            yield args, bool(self.evaluate(*args))


def literal(x, w):
    return f"(_ bv{x % (1 << w)} {w})"


def select(name, choices):
    """Select a word using the two bits of name."""
    assert len(choices) == 4
    term = choices[-1]
    for i in (2, 1, 0):
        term = f"(ite (= {name} {literal(i, 2)}) {choices[i]} {term})"
    return term


def table_case(w, label, terms, evaluate):
    # Pair every operation with a table of *whole* expected words. A free
    # Boolean makes both agreement and disagreement observable after export.
    checks = []
    for i, term in enumerate(terms):
        table = select("x", [select("y", [literal(evaluate(x, y)[i], w)
                                          for y in range(4)]) for x in range(4)])
        checks.append(f"(= {term} {table})")
    return Case(f"{w}:{label}", {"x": 2, "y": 2, "agree": 0},
                f"(= agree (and {' '.join(checks)}))", lambda x, y, agree: agree)


def wide():
    for w in (64, 65, 127, 128, 129, 193, 257):
        # At a multiple of 64, the carry out is discarded. With one more
        # bit it survives. Chained subtraction can borrow through all limbs.
        boundary = 1 << (w // 64 * 64)
        x = f"((_ zero_extend {w-2}) x)"
        y = f"((_ zero_extend {w-2}) y)"
        a = f"(bvadd {literal(boundary-2, w)} {x})"
        b = f"(bvsub {literal(boundary, w)} {y})"
        yield table_case(w, "carry and borrow",
                         [f"(bvadd {a} {y})", f"(bvsub {b} {x})", f"(bvsub {a} {b})"],
                         lambda i, j: (boundary-2+i+j, boundary-j-i, i+j-2))

        if w in (65, 129, 193, 257):
            # Also probe both predicates directly. The borrow test can
            # detect swapped input ranges even if the carry test cannot.
            pair = {"x": 2, "y": 2}
            yield Case(f"{w}:borrow", pair,
                       f"(bvult (bvsub (bvadd {literal(boundary, w)} {x}) {y}) {literal(boundary, w)})",
                       lambda i, j: i < j)
            yield Case(f"{w}:carry", pair,
                       f"(= ((_ extract {w-1} {w-1}) (bvadd {a} {y})) #b1)",
                       lambda i, j: i+j >= 2)

        if w in (65, 129, 257):
            mask = (1 << w) - 1
            high = 1 << (w-1)
            values = [1, high+1, high-1, mask-1]
            for distances in ([63, 64, 65, high], [w-1, w, w+1, 0]):
                v = select("x", [literal(i, w) for i in values])
                d = select("y", [literal(i, w) for i in distances])

                def shifts(i, j):
                    n, k = values[i], min(w, distances[j])
                    signed = n - (1 << w) if n >= high else n
                    return n << k, n >> k, signed >> k

                yield table_case(w, f"shifts {distances[:3]}",
                                 [f"({op} {v} {d})" for op in ("bvshl", "bvlshr", "bvashr")], shifts)

        if w in (65, 129):
            yield table_case(w, "product", [f"(bvmul {a} {b})", f"(bvmul {a} {y})"],
                             lambda i, j: ((boundary-2+i)*(boundary-j), (boundary-2+i)*j))

    for w in (65, 129):
        high = 1 << (w-1)
        dividends = [0, high-1, high, high+7]
        divisors = [0, 3, high, high+1]
        a = select("x", [literal(i, w) for i in dividends])
        b = select("y", [literal(i, w) for i in divisors])

        def unsigned(i, j, ns=dividends, ds=divisors):
            n, d = ns[i], ds[j]
            return divmod(n, d) if d else (-1, n)

        yield table_case(w, "unsigned division", [f"(bvudiv {a} {b})", f"(bvurem {a} {b})"], unsigned)

        yield Case(f"{w}:remainder", {"x": 2, "y": 2},
                   f"(= (bvurem {a} {b}) {literal(0, w)})",
                   lambda i, j, divide=unsigned: divide(i, j)[1] == 0)

        dividends = [-high, -7, 0, 7]
        divisors = [-1, 0, -3, 3]
        a = select("x", [literal(i, w) for i in dividends])
        b = select("y", [literal(i, w) for i in divisors])

        def signed(i, j):
            n, d = dividends[i], divisors[j]
            if not d:
                return (1 if n < 0 else -1), n, n
            q = abs(n) // abs(d)
            if (n < 0) != (d < 0):
                q = -q
            return q, n - q*d, n % d

        yield table_case(w, "signed division",
                         [f"({op} {a} {b})" for op in ("bvsdiv", "bvsrem", "bvsmod")], signed)


def session_cases(script):
    """Independent truth tables in the order of wide-assumptions.smt2."""
    def answers(x, y, p=False):
        total = (1 << 64) - 2 + x + y
        carry, borrow = x + y >= 2, x < y
        base = carry or borrow
        pushed = base and not borrow
        quotient = total // y if y else (1 << 65) - 1
        return (
            base,
            base and not carry,
            base and not carry,
            base and carry,
            base and p and borrow,
            base and not p and not borrow,
            False,  # p and its negation are both temporary.
            base,
            pushed and borrow,
            pushed,
            pushed and not carry,
            pushed and not carry,
            pushed and p and carry,
            base and not carry and borrow,
            base and (quotient & 1),
            base and ((total >> x) & 1),
            base,
        )

    queries = [line for line in script.splitlines() if line.startswith("(check-sat")]
    assert len(queries) == len(answers(0, 0))
    for i, query in enumerate(queries):
        # p is reachable only in the four queries that mention it.
        inputs = {"x": 2, "y": 2}
        if i in (4, 5, 6, 12):
            inputs["p"] = 0
        yield Case(f"session {i+1} {query}", inputs, query,
                   lambda *args, step=i: answers(*args)[step])
