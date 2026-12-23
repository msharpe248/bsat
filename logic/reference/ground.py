"""Small exact reductions to QF_BV for teaching and differential tests.

Programs construct typed terms directly. No parsing or rewriting SMT-LIB strings.
Each Ground problem uses a single scalar sort, either an abstract sort or one
fixed word width. Arrays map words to words of that same width.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Value:
    owner: object
    name: str


@dataclass(frozen=True)
class Array:
    owner: object
    base: int
    writes: tuple = ()


class Ground:
    def __init__(self, width=None):
        if width is not None and (type(width) is not int or width < 1):
            raise ValueError("expected a positive word width")
        self.width = width
        self.values = []
        self.assertions = []
        self.functions = {}
        self.arities = {}
        self.arrays = 0
        self.indices = set()
        self.equal_arrays = []
        self.reads = {}

    def value(self):
        term = Value(self, f"v{len(self.values)}")
        self.values.append(term)
        return term

    def _check(self, *terms):
        if any(not isinstance(t, Value) or t.owner is not self for t in terms):
            raise ValueError("expected scalar terms in the same problem")

    def constrain(self, a, b, *, equal=True):
        self._check(a, b)
        op = "=" if equal else "distinct"
        self.assertions.append(f"({op} {a.name} {b.name})")

    def call(self, function, *args):
        if not isinstance(function, str) or not args:
            raise ValueError("expected a function name and arguments")
        self._check(*args)
        if self.arities.setdefault(function, len(args)) != len(args):
            raise ValueError("function arity changed")
        return self._apply(("function", function), args)

    def _apply(self, key, args):
        calls = self.functions.setdefault(key, {})
        if args in calls:
            return calls[args]
        result = self.value()
        for prior, other in calls.items():
            tests = [f"(= {x.name} {y.name})" for x, y in zip(prior, args)]
            same = tests[0] if len(tests) == 1 else "(and " + " ".join(tests) + ")"
            self.assertions.append(f"(=> {same} (= {other.name} {result.name}))")
        calls[args] = result
        return result

    def array(self):
        if self.width is None:
            raise ValueError("arrays require a fixed word width")
        self.arrays += 1
        return Array(self, self.arrays)

    def _array(self, a):
        if not isinstance(a, Array) or a.owner is not self:
            raise ValueError("expected an array in the same problem")

    def store(self, a, index, value):
        self._array(a)
        self._check(index, value)
        self.indices.add(index)
        return Array(self, a.base, a.writes + ((index, value),))

    def select(self, a, index):
        self._array(a)
        self._check(index)
        self.indices.add(index)
        if (a, index) in self.reads:
            return self.reads[a, index]
        result = self._apply(("array", a.base), (index,))
        for address, value in a.writes:
            old = result
            result = self.value()
            self.assertions.append(f"(= {result.name} (ite (= {address.name} {index.name}) "
                                   f"{value.name} {old.name}))")
        self.reads[a, index] = result
        return result

    def arrays_agree(self, a, b, *, equal=True):
        self._array(a)
        self._array(b)
        if equal:
            self.equal_arrays.append((a, b))
        else:
            witness = self.value()
            self.constrain(self.select(a, witness), self.select(b, witness), equal=False)

    def script(self):
        # Include later reads, stores and disequality witnesses. Every index
        # outside this set can receive a common default in every base array.
        matches = []
        for i in sorted(self.indices, key=lambda v: v.name):
            for a, b in self.equal_arrays:
                x, y = self.select(a, i), self.select(b, i)
                matches.append(f"(= {x.name} {y.name})")
        width = self.width or max(1, (len(self.values) - 1).bit_length())
        declarations = [f"(declare-const {t.name} (_ BitVec {width}))" for t in self.values]
        assertions = [f"(assert {t})" for t in self.assertions + matches]
        return "\n".join(["(set-logic QF_BV)", *declarations, *assertions, "(check-sat)", ""])


if __name__ == "__main__":
    problem = Ground(8)
    i, j, value = problem.value(), problem.value(), problem.value()
    memory = problem.array()
    changed = problem.store(memory, i, value)
    problem.constrain(i, j)
    problem.constrain(problem.select(changed, j), value, equal=False)
    print(problem.script(), end="")
