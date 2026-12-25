"""Finite equality patterns for ground uninterpreted sorts and functions."""
from dataclasses import dataclass
from itertools import combinations
from operator import itemgetter
from pathlib import Path
from typing import Callable, Union

from test_models import parse, replay as replay_model, sexpr


@dataclass(frozen=True)
class Word:
    width: int

    def __str__(self):
        return f"(_ BitVec {self.width})"


@dataclass(frozen=True)
class Argument:
    """A computed input adds no free coordinate to the exported query."""
    sort: Union[str, Word]
    text: str
    evaluate: Callable[[tuple], int]


def abstract(sort):
    return sort != "Bool" and not isinstance(sort, Word)


def width(sort):
    if isinstance(sort, Word):
        return sort.width
    return 0 if sort == "Bool" else 32


def partitions(sorts, prefix=()):
    """Name each new class by the next unused number in its own sort."""
    i = len(prefix)
    if i == len(sorts):
        yield prefix
        return
    sort = sorts[i]
    if sort == "Bool":
        choices = (False, True)
    elif isinstance(sort, Word):
        choices = range(1 << sort.width)
    else:
        used = {v for s, v in zip(sorts, prefix) if s == sort}
        choices = range(len(used) + 1)
    for value in choices:
        yield from partitions(sorts, prefix + (value,))


def normalize(sorts, values):
    """Compare abstract values only by equality within the current model and sort."""
    assert len(sorts) == len(values)
    classes = {}
    result = []
    for sort, value in zip(sorts, values):
        if sort == "Bool":
            assert value in ("true", "false"), value
            result.append(value == "true")
        elif isinstance(sort, Word):
            # Z3 can print a multiple of four bits in hexadecimal.
            assert isinstance(value, str) and value.startswith(("#b", "#x")), value
            bits = 1 if value.startswith("#b") else 4
            assert (len(value) - 2) * bits == sort.width, (value, sort)
            digits = "01" if bits == 1 else "0123456789abcdefABCDEF"
            assert all(d in digits for d in value[2:]), value
            result.append(int(value[2:], 1 << bits))
        else:
            # BSAT prints sort-qualified identifiers. Z3 may use bare names.
            if isinstance(value, list):
                assert len(value) == 3 and value[0] == "as" and value[2] == sort, (value, sort)
                value = value[1]
            assert isinstance(value, str) and value not in ("true", "false"), value
            assert not value.startswith(("#b", "#x")), value
            table = classes.setdefault(sort, {})
            result.append(table.setdefault(value, len(table)))
    return tuple(result)


def tag(v, shift):
    """Rotate the class ID, complementing all bits on odd rotations."""
    mask = (1 << 32) - 1
    rotated = ((v << shift) | (v >> (32 - shift))) & mask
    return rotated ^ (mask if shift % 2 else 0)


class Step:
    def __init__(self, session, command, predicate):
        self.label = f"{session.name} {len(session.steps)+1}"
        self.inputs = session.inputs
        self.formula = command
        self.allowed = {p for p in session.valid if predicate(*p)}
        self.session = session

    def evaluate(self, *args):
        return args in self.allowed

    def rows(self):
        for pattern in self.session.patterns:
            yield pattern, pattern in self.allowed

    def encodings(self):
        # Every rotation and complement is a bijection of 32-bit labels.
        # With a one-bit class difference we can test each wire separately.
        for pattern, expected in self.rows():
            for shift in self.session.rotations:
                yield tuple(tag(v, shift) if abstract(sort) else v
                            for v, sort in zip(pattern, self.session.sorts)), expected


class Session:
    def __init__(self, name, constants, calls, probes, *, arrays=(), observations=()):
        # Arguments can be indices of earlier terms or computed expressions.
        self.name = name
        self.rotations = (0, 31)
        self.terms = list(constants)
        self.sorts = list(constants.values())
        self.calls = []
        self.computed = []
        signatures = {}
        for fn, result, *inputs in calls:
            args = []
            for arg in inputs:
                if isinstance(arg, Argument):
                    if arg not in self.computed:
                        self.computed.append(arg)
                else:
                    arg = Argument(self.sorts[arg], self.terms[arg], itemgetter(arg))
                args.append(arg)
            signature = (tuple(arg.sort for arg in args), result)
            previous = signatures.setdefault(fn, signature)
            assert previous == signature, fn
            text = " ".join(arg.text for arg in args)
            self.calls.append((fn, args, len(self.terms)))
            self.terms.append(f"({fn} {text})")
            self.sorts.append(result)

        self.computed.extend(observations)
        self.observed_sorts = self.sorts + [arg.sort for arg in self.computed]
        domains = list(dict.fromkeys(s for s in self.observed_sorts if abstract(s)))
        logic = "QF_UFBV" if any(isinstance(s, Word) for s in self.observed_sorts) else "QF_UF"
        if arrays:
            logic = "QF_AUFBV"
        self.arrays = arrays
        self.probes = probes
        self.declarations = [*constants, *signatures]
        self.sort_decls = [f"(declare-sort {s} 0)" for s in domains]
        self.lines = [f"(set-logic {logic})", *self.sort_decls]
        self.lines += [f"(declare-const {k} {v})" for k, v in constants.items()]
        self.lines += [f"(declare-fun {fn} ({' '.join(map(str, args))}) {result})"
                       for fn, (args, result) in signatures.items()]
        # Declare every observation in dependency order, even if a
        # particular query is independent of it.
        self.lines += [f"(assert (= {t} {t}))" for t in self.terms]
        # Declare the arrays after the projected coordinates. Their
        # read results, defaults and witnesses are existential in CNF.
        for array, sort, cells in arrays:
            self.declarations.append(array)
            self.lines.append(f"(declare-const {array} {sort})")
            for index, cell in cells:
                self.lines.append(f"(assert (= (select {array} {index}) {cell}))")
        self.inputs = {t: width(s) for t, s in zip(self.terms, self.sorts)}
        assert len(self.inputs) == len(self.terms)
        # Sort and function declarations consume serials but no SAT inputs.
        first_constant = len(domains) + 1
        first_result = first_constant + len(constants) + len(signatures)
        self.names = [f"@{first_constant+i}" for i in range(len(constants))]
        self.names += [f"@{first_result+i}" for i in range(len(calls))]
        self.pairs = [(i, j) for i, j in combinations(range(len(self.terms)), 2)
                      if self.sorts[i] == self.sorts[j] and abstract(self.sorts[i])]
        self.equalities = [f"(= {self.terms[i]} {self.terms[j]})" for i, j in self.pairs]
        self.observed = self.terms + [arg.text for arg in self.computed] + self.equalities
        self.inspections = []
        self.patterns = list(partitions(self.sorts))
        self.valid = [p for p in self.patterns if self.congruent(p)]
        self.steps = []
        self.base = []

    def congruent(self, pattern):
        table = {}
        for fn, args, result in self.calls:
            key = (fn, tuple(arg.evaluate(pattern) for arg in args))
            if table.setdefault(key, pattern[result]) != pattern[result]:
                return False
        return True

    def check(self, assumption=None, predicate=None):
        if predicate is None:
            assert assumption is None
            self.base.append(len(self.steps))
            predicate = lambda *args: True
        command = "(check-sat)" if assumption is None else f"(check-sat-assuming ({assumption}))"
        self.lines.append(command)
        self.steps.append(Step(self, command, predicate))

    def script(self, args=None, models=False, definitions=False):
        lines = self.lines.copy()
        if args is not None:
            # Fix an equality pattern using only source-level predicates.
            facts = [eq if args[i] == args[j] else f"(not {eq})"
                     for eq, (i, j) in zip(self.equalities, self.pairs)]
            facts.extend(t if v else f"(not {t})" for t, s, v in zip(self.terms, self.sorts, args)
                         if s == "Bool")
            facts.extend(f"(= {t} #b{v:0{s.width}b})" for t, s, v in zip(self.terms, self.sorts, args)
                         if isinstance(s, Word))
            if facts:
                condition = facts[0] if len(facts) == 1 else f"(and {' '.join(facts)})"
                lines.insert(lines.index("(check-sat)"), f"(assert {condition})")
        if models:
            script = ["(set-option :produce-models true)"]
            steps = iter(self.steps)
            for line in lines:
                script.append(line)
                if line.startswith("(check-sat"):
                    allowed = next(steps).allowed
                    sat = bool(allowed) if args is None else args in allowed
                    if not sat:
                        continue
                    if definitions:
                        script.append("(get-model)")
                    script.append(f"(get-value ({' '.join(self.observed + self.inspections)}))")
                    if definitions:
                        script.append(f"(get-value ({' '.join(self.probes)}))")
                        script.append("(get-model)")
            lines = script
        return "\n".join(lines) + "\n"

    def replay(self, model, pairs, probes):
        # Probe applications absent from the assertions. A new argument
        # tuple can use a default or alias an existing entry in this model.
        assert [d[1] for d in model] == self.declarations, self.name
        assert [sexpr(t) for t, _ in probes] == self.probes, self.name
        return replay_model("\n".join(self.sort_decls), model, pairs + probes, [])

    def check_model(self, i, pins, pairs):
        step = self.steps[i]
        assert [sexpr(t) for t, _ in pairs] == self.observed, step.label
        values = [v for _, v in pairs]
        n = len(self.observed_sorts)
        observed = normalize(self.observed_sorts, values[:n])
        pattern = observed[:len(self.terms)]
        for arg, got in zip(self.computed, observed[len(self.terms):]):
            assert got == arg.evaluate(pattern), (step.label, arg.text, got, pattern)
        assert pins is None or pins == pattern, (step.label, pins, pattern)
        assert pattern in step.allowed, (step.label, pattern)
        # Ask for the equalities too. A collision in printed identifiers
        # would otherwise look like an ordinary merge of two classes.
        expected = ["true" if pattern[a] == pattern[b] else "false" for a, b in self.pairs]
        assert values[n:] == expected, (step.label, values[n:], expected)
        return pattern


def unary():
    s = Session("iteration", dict(x="Item", y="Item"),
                [("f", "Item", 0), ("f", "Item", 1), ("f", "Item", 2)],
                ["(f (f y))", "(f (f (f x)))"])
    s.check()
    s.check("(and (distinct x y) (= (f x) (f y)))", lambda x, y, a, b, c: x != y and a == b)
    s.check("(and (distinct x (f x)) (= (f (f x)) x))", lambda x, y, a, b, c: x != a and c == x)
    s.check("(distinct x y (f x) (f y) (f (f x)))", lambda *p: len(set(p)) == 5)
    s.lines += ["(push 1)", "(assert (= x y))"]
    s.check("(distinct (f x) (f y))", lambda *p: False)
    s.check(predicate=lambda x, y, a, b, c: x == y)
    s.lines.append("(pop 1)")
    s.check("(distinct (f x) (f y))", lambda x, y, a, b, c: a != b)
    s.check()
    return s


def chain():
    s = Session("two sorts", dict(x="Item", y="Item"),
                [("key", "Key", 0), ("key", "Key", 1),
                 ("back", "Item", 2), ("back", "Item", 3),
                 ("valid", "Bool", 2), ("valid", "Bool", 3)],
                ["(key (back (key x)))", "(valid (key (back (key y))))"])
    s.check()
    s.check("(distinct (valid (key x)) (valid (key y)))", lambda *p: p[6] != p[7])
    s.check("(and (= x y) (distinct (back (key x)) (back (key y))))", lambda *p: False)
    s.lines += ["(push 1)", "(assert (= (key x) (key y)))"]
    s.check("(distinct x y)", lambda *p: p[2] == p[3] and p[0] != p[1])
    s.check("(and (valid (key x)) (not (valid (key y))))", lambda *p: False)
    s.check(predicate=lambda *p: p[2] == p[3])
    s.lines.append("(pop 1)")
    s.check()
    return s


def binary():
    s = Session("binary", dict(x="Item", y="Item", a="Key", b="Key"),
                [("f", "Value", 0, 2), ("f", "Value", 1, 3), ("g", "Value", 0, 2)],
                ["(f x b)", "(f y a)", "(g y b)"])
    s.check()
    s.check("(distinct (f x a) (g x a))", lambda *p: p[4] != p[6])
    s.check("(and (= x y) (distinct (f x a) (f y b)))", lambda *p: p[0] == p[1] and p[4] != p[5])
    s.lines += ["(push 1)", "(assert (= a b))"]
    s.check("(and (= x y) (distinct (f x a) (f y b)))", lambda *p: False)
    s.check("(distinct (f x a) (f y b))", lambda *p: p[2] == p[3] and p[4] != p[5])
    s.lines.append("(pop 1)")
    s.check()
    return s


def choice():
    s = Session("choice", dict(c="Bool", x="Item", y="Item", z="Item"), [],
                ["(ite c x y)", "(ite (distinct x z) y x)"])
    s.check()
    s.check("(= (ite c x y) z)", lambda c, x, y, z: (x if c else y) == z)
    s.check()
    s.check("(distinct (ite c x y) z)", lambda c, x, y, z: (x if c else y) != z)
    s.lines += ["(push 1)", "(assert (distinct x y))"]
    s.check("(= (ite c x y) y)", lambda c, x, y, z: x != y and not c)
    s.lines.append("(pop 1)")
    s.check()
    return s


def controls(first):
    # Bell numbers for zero through five terms. Different sorts split
    # independently, and each Boolean contributes exactly two choices.
    for n, count in enumerate([1, 1, 2, 5, 15, 52]):
        patterns = list(partitions(["Item"] * n))
        assert len(patterns) == len(set(patterns)) == count
    assert {tag(0, i) ^ tag(1, i) for i in range(32)} == {1 << i for i in range(32)}
    sorts = ["Item", "Key", "Item", "Key", "Bool"]
    assert len(set(partitions(sorts))) == 8
    assert normalize(sorts, ["p", "q", "r", "q", "true"]) == (0, 0, 1, 0, True)
    assert normalize(sorts, ["q", "q", "p", "q", "true"]) == (0, 0, 1, 0, True)

    # All five observations coincide in a constant model. Reject a
    # mismatched sort, inconsistent equality and noncongruent results.
    terms = [parse(t)[0] for t in first.terms + first.equalities]
    model = [["as", "@a", "Item"]] * 5 + ["true"] * len(first.pairs)
    first.check_model(0, None, list(zip(terms, model)))
    bad_result = model.copy()
    bad_result[3] = ["as", "@b", "Item"]
    bad_result[5:] = ["false" if 3 in pair else "true" for pair in first.pairs]
    for damaged in [[["as", "@a", "Key"]] + model[1:], model[:-1] + ["false"], bad_result]:
        try:
            first.check_model(0, None, list(zip(terms, damaged)))
        except AssertionError:
            continue
        raise AssertionError(("accepted invalid abstract model", damaged))


def sessions(stress=False):
    first = unary()
    example = Path(__file__).resolve().parents[1] / "examples/partitions.smt2"
    assert example.read_text().split() == first.script().split()
    controls(first)
    problems = [first, chain(), binary(), choice()]
    if stress:
        for problem in problems:
            problem.rotations = range(32)
    return problems
