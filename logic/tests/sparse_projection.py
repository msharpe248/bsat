"""Check possible completions of two partially observed four-cell arrays."""
from itertools import combinations, product
from pathlib import Path

from abstract_projection import Session, normalize
from memory_projection import ONE, ZERO
from test_models import parse, sexpr
from theory_projection import store
from word_projection import BIT, TWO_BITS

ARRAY = f"(Array {TWO_BITS} {BIT})"
INDICES = tuple(f"#b{i:02b}" for i in range(4))
TABLES = tuple(product(range(2), repeat=4))


def agree(index):
    return f"(= (select a {index}) (select b {index}))"


def equal_to_a(term, cellwise):
    if not cellwise:
        return f"(= a {term})"
    tests = [f"(= (select a {i}) (select {term} {i}))" for i in INDICES]
    return f"(and {' '.join(tests)})"


class Sparse(Session):
    def __init__(self, name, constants, calls, target, cellwise):
        # Copy one cell of a into b. The projection includes the scalar
        # terms and function results, leaving reads and witnesses free.
        super().__init__(name, constants, calls, [],
                         arrays=[("a", ARRAY, []), ("b", ARRAY, [])])
        self.target = target
        index = self.terms[target]
        self.copy = f"(store b {index} (select a {index}))"
        self.probes = ["a", "b", self.copy]
        self.inspections = [f"(select {array} {i})" for array in self.probes for i in INDICES]
        self.inspections += [equal_to_a("b", cellwise), equal_to_a(self.copy, cellwise)]
        self.completions = []

    def initialize(self, visible):
        self.lines += [f"(assert {agree(index)})" for index, _ in visible]
        self.candidates = {}
        for p in self.valid:
            known = [value(p) for _, value in visible]
            self.candidates[p] = [(a, b, store(b, p[self.target], a[p[self.target]]))
                                  for a, b in product(TABLES, repeat=2)
                                  if all(a[i] == b[i] for i in known)]

    def query(self, assumption=None, condition=None):
        allowed = {p: {triplet for triplet in tables
                       if condition is None or condition(p, *triplet)}
                   for p, tables in self.candidates.items()}
        self.completions.append(allowed)
        self.check(assumption, None if condition is None else lambda *p: bool(allowed[p]))

    def check_model(self, i, pins, pairs):
        n = len(self.observed)
        pattern = super().check_model(i, pins, pairs[:n])
        terms = pairs[n:]
        label = self.steps[i].label
        assert [sexpr(t) for t, _ in terms] == self.inspections, label
        values = normalize([BIT] * 12 + ["Bool"] * 2, [v for _, v in terms])
        a, b, copied = values[:4], values[4:8], values[8:12]
        assert (a, b, copied) in self.completions[i][pattern], (label, pattern, a, b, copied)
        assert values[12:] == (a == b, a == copied), (label, values)


def permutation(cellwise=False):
    # The four addresses are a permutation. Distinct results force the
    # four Item arguments to be distinct by congruence.
    s = Sparse("permutation", dict(x="Item", y="Item"),
               [("decode", "Item", ZERO), ("decode", "Item", ONE),
                ("addr", TWO_BITS, 0), ("addr", TWO_BITS, 1),
                ("addr", TWO_BITS, 2), ("addr", TWO_BITS, 3)], 6, cellwise)
    i, j, k, other = s.terms[4:]
    s.lines.append(f"(assert (distinct {i} {j} {k} {other}))")
    s.valid = [p for p in s.valid if len(set(p[4:])) == 4]
    # Also reject each way a single pair of Items or addresses can
    # coincide, holding the other four coordinates distinct.
    identity = tuple(range(4))
    collisions = [p for p in s.patterns if len(set(p[:4])) == 3 and p[4:] == identity]
    for left, right in combinations(range(4), 2):
        addresses = list(identity)
        addresses[right] = addresses[left]
        collisions.append(identity + tuple(addresses))
    assert len(s.valid) == 24 and len(collisions) == 12
    s.patterns = s.valid + collisions
    s.initialize([(i, lambda p: p[4]), (j, lambda p: p[5])])
    s.query()
    s.lines += ["(push 1)", "(assert (distinct a b))"]
    s.query(condition=lambda p, a, b, c: a != b)
    s.query(f"(= {s.copy} a)", lambda p, a, b, c: a != b and c == a)
    s.lines += ["(push 1)", f"(assert {agree(other)})"]
    s.query(f"(distinct {s.copy} a)", lambda p, a, b, c: a != b and a[p[7]] == b[p[7]] and c != a)
    s.query(condition=lambda p, a, b, c: a != b and a[p[7]] == b[p[7]])
    s.lines.append("(pop 1)")
    s.query(f"(distinct {s.copy} a)", lambda p, a, b, c: a != b and c != a)
    s.lines.append("(pop 1)")
    s.query("(= a b)", lambda p, a, b, c: a == b)
    s.query()
    return s


def alias(cellwise=False):
    # Here the two addresses can collide with each other or a visible cell.
    s = Sparse("alias", dict(x="Item", y="Item"),
               [("addr", TWO_BITS, 0), ("addr", TWO_BITS, 1)], 2, cellwise)
    s.initialize([("#b00", lambda p: 0), ("#b01", lambda p: 1)])
    repaired = f"(= {s.copy} a)"
    s.query()
    s.lines += ["(push 1)", "(assert (distinct a b))"]
    s.query(repaired, lambda p, a, b, c: a != b and c == a)
    s.lines += ["(push 1)", "(assert (distinct (select a (addr y)) (select b (addr y))))"]
    s.query(repaired, lambda p, a, b, c: a[p[3]] != b[p[3]] and c == a)
    s.query(f"(distinct {s.copy} a)", lambda p, a, b, c: a[p[3]] != b[p[3]] and c != a)
    s.lines.append("(pop 1)")
    s.query(repaired, lambda p, a, b, c: a != b and c == a)
    s.lines.append("(pop 1)")
    s.query(repaired, lambda p, a, b, c: c == a)
    s.query()
    return s


def last_cell(cellwise=False):
    s = Sparse("last cell", dict(x="Item"), [("addr", TWO_BITS, 0)], 1, cellwise)
    s.initialize([(term, lambda p, i=i: i) for i, term in enumerate(INDICES[:3])])
    s.query()
    s.query("(= (addr x) #b11)", lambda p, a, b, c: p[1] == 3)
    s.query()
    s.query("(distinct (addr x) #b11)", lambda p, a, b, c: p[1] != 3)
    s.lines += ["(push 1)", "(assert (distinct a b))"]
    s.query(f"(= {s.copy} a)", lambda p, a, b, c: a != b and c == a)
    s.query(f"(distinct {s.copy} a)", lambda p, a, b, c: a != b and c != a)
    s.lines.append("(pop 1)")
    s.query()
    return s


def controls(problem):
    # For fixed a, the visible cells leave two independent bits of b.
    # Count completions by the positions of the differences.
    for p in problem.valid:
        assert [len(step[p]) for step in problem.completions] == [64, 48, 16, 0, 16, 32, 16, 64]

    # The only difference is at 2. Copying it repairs the whole array.
    pattern = (0, 1, 2, 3, 0, 1, 2, 3)
    terms = [parse(t)[0] for t in problem.observed + problem.inspections]
    terms_values = ["x0", "x1", "x2", "x3", *INDICES, "#b0", "#b1"] + ["false"] * 6
    a = ["#b0"] * 4
    b = ["#b0", "#b0", "#b1", "#b0"]
    good = a + b + a + ["false", "true"]
    problem.check_model(2, pattern, list(zip(terms, terms_values + good)))
    # Reject an impossible witness, a stale copy, a wrong equality and
    # a valid repair reported for a check requiring a remaining difference.
    for step, damaged in [(2, a + a + a + ["true", "true"]),
                          (2, a + b + b + ["false", "false"]),
                          (2, good[:-1] + ["false"]), (5, good)]:
        try:
            problem.check_model(step, pattern, list(zip(terms, terms_values + damaged)))
        except AssertionError:
            continue
        raise AssertionError(("accepted inconsistent completion", step, damaged))


def sessions(stress=False, *, cellwise=False):
    problems = [permutation(cellwise), alias(cellwise), last_cell(cellwise)]
    controls(problems[0])
    example = Path(__file__).resolve().parents[1] / "examples/sparse-memory.smt2"
    assert example.read_text().split() == problems[0].script().split()
    if stress:
        for problem in problems:
            problem.rotations = range(32)
    return problems
