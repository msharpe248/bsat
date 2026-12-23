"""Exact conjunctions of x - y <= c or x - y < c over integers or reals."""
from fractions import Fraction
from math import ceil, floor, lcm


class Differences:
    def __init__(self, *, integers):
        self.integers = integers
        self.variables = {}
        self.bounds = []

    def bound(self, x, y, c, *, strict=False):
        if type(c) is not int and not isinstance(c, Fraction):
            raise TypeError("use integers or Fraction for exact bounds")
        for symbol in (x, y):
            self.variables.setdefault(symbol, len(self.variables))
        self.bounds.append((self.variables[x], self.variables[y], Fraction(c), strict))

    def normalized(self):
        # For reals, scale to integral constants, then reserve n+1 ticks
        # per unit. A simple cycle loses at most n ticks to strict edges.
        scale = 1
        if not self.integers:
            scale = (len(self.variables) + 1) * lcm(*(c.denominator for _, _, c, _ in self.bounds))
        edges = [(x, y, ceil(c * scale) - 1 if strict else floor(c * scale))
                 for x, y, c, strict in self.bounds]
        return scale, edges

    def model(self):
        """Independent shortest-path check. None means a negative cycle."""
        scale, edges = self.normalized()
        distances = [0] * len(self.variables)
        for _ in range(len(distances) + 1):
            changed = False
            for x, y, k in edges:
                if distances[x] > distances[y] + k:
                    distances[x] = distances[y] + k
                    changed = True
            if not changed:
                return {name: Fraction(distances[i], scale) for name, i in self.variables.items()}
        return None

    def script(self):
        _, edges = self.normalized()
        # Shortest simple paths use at most n-1 edges. Shift their minimum
        # to zero. One extra sign bit keeps every subtraction exact.
        largest = max((abs(k) for _, _, k in edges), default=0)
        limit = max(1, len(self.variables)) * largest
        width = max(1, limit.bit_length()) + 1
        lines = ["(set-logic QF_BV)"]
        for i in self.variables.values():
            lines += [f"(declare-const t{i} (_ BitVec {width}))",
                      f"(assert (bvule t{i} (_ bv{limit} {width})))"]
        for x, y, k in edges:
            literal = k % (1 << width)
            lines.append(f"(assert (bvsle (bvsub t{x} t{y}) (_ bv{literal} {width})))")
        return "\n".join(lines + ["(check-sat)", ""])


if __name__ == "__main__":
    problem = Differences(integers=False)
    problem.bound("x", "y", 1, strict=True)
    problem.bound("y", "x", 0, strict=True)
    print(problem.script(), end="")
