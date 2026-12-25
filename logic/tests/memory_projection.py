"""Exhaust small memories wired to abstract address and decoding functions."""
from pathlib import Path

from abstract_projection import Argument, Session
from test_models import parse
from theory_projection import ARRAY, store
from word_projection import BIT


ZERO = Argument(BIT, "#b0", lambda p: 0)
ONE = Argument(BIT, "#b1", lambda p: 1)


def memory(name, lo, hi):
    return name, ARRAY, [("#b0", lo), ("#b1", hi)]


def cells(term, table):
    return [Argument(BIT, f"(select {term} #b{i})", lambda p, i=i: table(p)[i])
            for i in range(2)]


def equality(left, right, cellwise):
    # Z3 can return an unevaluated lambda for an array equality in
    # get-value. Both indices suffice to ask the same question.
    if cellwise:
        tests = [f"(= (select {left} #b{i}) (select {right} #b{i}))" for i in range(2)]
        return f"(and {' '.join(tests)})"
    return f"(= {left} {right})"


def overwrite(cellwise=False):
    # Coordinates are x, y, the initial cells, the two addresses and
    # the two decoder results. A decode may merge different bits.
    first = "(store mem (addr x) #b1)"
    second = f"(store {first} (addr y) #b0)"
    read_y = f"(select {first} (addr y))"
    read_x = f"(select {second} (addr x))"

    def once(p):
        return store(p[2:4], p[4], 1)

    def twice(p):
        return store(once(p), p[5], 0)

    def decoded_y(p):
        return p[6:8][once(p)[p[5]]]

    def decoded_x(p):
        return p[6:8][twice(p)[p[4]]]

    s = Session("overwrite", dict(x="Item", y="Item", lo=BIT, hi=BIT),
                [("addr", BIT, 0), ("addr", BIT, 1),
                 ("decode", "Value", ZERO), ("decode", "Value", ONE)],
                ["mem", first, second],
                arrays=[memory("mem", "lo", "hi")],
                observations=[
                    *cells("mem", lambda p: p[2:4]), *cells(first, once), *cells(second, twice),
                    Argument(BIT, read_y, lambda p: once(p)[p[5]]),
                    Argument(BIT, read_x, lambda p: twice(p)[p[4]]),
                    Argument("Value", f"(decode {read_y})", decoded_y),
                    Argument("Value", f"(decode {read_x})", decoded_x),
                    Argument("Bool", equality(second, "mem", cellwise), lambda p: twice(p) == p[2:4])])
    different = f"(distinct (decode {read_y}) (decode #b1))"
    s.check()
    s.check(different, lambda *p: decoded_y(p) != p[7])
    s.check(f"(= {read_x} #b1)", lambda *p: twice(p)[p[4]] == 1)
    s.lines += ["(push 1)", "(assert (= (addr x) (addr y)))"]
    s.check("(distinct x y)", lambda *p: p[4] == p[5] and p[0] != p[1])
    s.check(different, lambda *p: False)
    s.check(f"(= {read_x} #b1)", lambda *p: False)
    s.check(predicate=lambda *p: p[4] == p[5])
    s.lines.append("(pop 1)")
    s.check(f"(distinct (decode {read_x}) (decode #b0))",
            lambda *p: decoded_x(p) != p[6])
    s.check()
    return s


def indirect():
    # The decoder returns an Item that can itself be used for addressing.
    # Coordinates are lo, hi, decode(0), decode(1), addr(decode(0)), addr(decode(1)).
    i, j = "(addr (decode #b0))", "(addr (decode #b1))"
    branch = f"(ite (= {i} {j}) (store mem {i} #b0) (store mem {j} #b1))"
    loaded = f"(select {branch} {i})"
    next_index = f"(addr (decode {loaded}))"
    final = f"(select {branch} {next_index})"

    def updated(p):
        return store(p[:2], p[5], int(p[4] != p[5]))

    def load(p):
        return updated(p)[p[4]]

    def follow(p):
        return p[4:6][load(p)]

    s = Session("indirect", dict(lo=BIT, hi=BIT),
                [("decode", "Item", ZERO), ("decode", "Item", ONE),
                 ("addr", BIT, 2), ("addr", BIT, 3)],
                ["mem", branch, f"(addr (decode {final}))"],
                arrays=[memory("mem", "lo", "hi")],
                observations=[
                    *cells("mem", lambda p: p[:2]), *cells(branch, updated),
                    Argument(BIT, loaded, load),
                    Argument("Item", f"(decode {loaded})", lambda p: p[2:4][load(p)]),
                    Argument(BIT, next_index, follow),
                    Argument(BIT, final, lambda p: updated(p)[follow(p)])])
    s.check()
    s.check(f"(= {final} #b1)", lambda *p: updated(p)[follow(p)] == 1)
    s.check(f"(distinct {loaded} {final})", lambda *p: load(p) != updated(p)[follow(p)])
    s.lines += ["(push 1)", f"(assert (distinct {i} {j}))"]
    s.check(f"(= {next_index} {j})", lambda *p: p[4] != p[5] and follow(p) == p[5])
    s.check(f"(= {branch} mem)", lambda *p: p[4] != p[5] and updated(p) == p[:2])
    s.lines.append("(pop 1)")
    s.check(f"(= {branch} mem)", lambda *p: updated(p) == p[:2])
    s.check()
    return s


def snapshot(cellwise=False):
    # Two independently chosen tables. Only the pushed scope relates them.
    i, j = "(addr (decode #b0))", "(addr (decode #b1))"
    write = f"(store mem {i} #b1)"
    loaded = f"(select out {j})"

    def matches(p):
        return store(p[:2], p[6], 1) == p[2:4]

    def decoded(p):
        out, decoder, j = p[2:4], p[4:6], p[7]
        return decoder[out[j]]

    s = Session("snapshot", dict(a=BIT, b=BIT, c=BIT, d=BIT),
                [("decode", "Item", ZERO), ("decode", "Item", ONE),
                 ("addr", BIT, 4), ("addr", BIT, 5)],
                ["mem", "out", write],
                arrays=[memory("mem", "a", "b"), memory("out", "c", "d")],
                observations=[
                    *cells("mem", lambda p: p[:2]), *cells("out", lambda p: p[2:4]),
                    *cells(write, lambda p: store(p[:2], p[6], 1)),
                    Argument("Bool", equality("out", write, cellwise), matches),
                    Argument("Bool", equality("mem", "out", cellwise), lambda p: p[:2] == p[2:4]),
                    Argument("Item", f"(decode {loaded})", decoded)])
    different = f"(distinct (decode {loaded}) (decode #b1))"
    s.check()
    s.check(f"(= out {write})", lambda *p: matches(p))
    s.lines += ["(push 1)", f"(assert (= out {write}))"]
    s.check(different, lambda *p: matches(p) and decoded(p) != p[5])
    s.lines += ["(push 1)", f"(assert (= {i} {j}))"]
    s.check(different, lambda *p: False)
    s.check(predicate=lambda *p: matches(p) and p[6] == p[7])
    s.lines.append("(pop 1)")
    s.check(different, lambda *p: matches(p) and decoded(p) != p[5])
    s.lines.append("(pop 1)")
    s.check(f"(distinct out {write})", lambda *p: not matches(p))
    s.check()
    return s


def flip():
    # A single address call and constant reads let the SAT handle extend
    # and shorten without moving any congruence or array axioms.
    write = "(store mem (addr x) (bvnot (select mem #b0)))"
    read = f"(select {write} #b0)"

    def updated(p):
        return store(p[1:3], p[3], 1 - p[1])

    s = Session("flip", dict(x="Item", lo=BIT, hi=BIT),
                [("addr", BIT, 0), ("decode", "Item", ZERO), ("decode", "Item", ONE)],
                ["mem", write, "(addr (decode #b1))"],
                arrays=[memory("mem", "lo", "hi")],
                observations=[
                    *cells("mem", lambda p: p[1:3]), *cells(write, updated),
                    Argument("Item", f"(decode {read})", lambda p: p[4 + updated(p)[0]])])
    s.check()
    s.check("(= (addr x) (select mem #b0))", lambda x, lo, hi, i, a, b: i == lo)
    s.check()
    s.check("(distinct (decode #b0) (decode #b1))", lambda x, lo, hi, i, a, b: a != b)
    s.check()
    s.check(f"(= (decode {read}) x)", lambda *p: p[4 + updated(p)[0]] == p[0])
    s.check(f"(distinct {read} (select mem #b0))", lambda *p: updated(p)[0] != p[1])
    s.check()
    return s


def controls(problem):
    # Distinct items, distinct addresses and distinct decoder outputs.
    # (0,1) -> (1,1) -> (1,0). The two observed reads both return 1.
    pattern = (0, 1, 0, 1, 0, 1, 0, 1)
    terms = [parse(t)[0] for t in problem.observed]
    values = ["x0", "x1", "#b0", "#b1", "#b0", "#b1", "v0", "v1",
              "#b0", "#b1",                 # Constant arguments of decode.
              "#b0", "#b1", "#b1", "#b1", "#b1", "#b0",
              "#b1", "#b1", "v1", "v1", "false", "false", "false"]
    assert len(values) == len(terms)
    problem.check_model(0, pattern, list(zip(terms, values)))
    # Corrupt the untouched cell, second write, decoded result or equality.
    for index, value in [(13, "#b0"), (15, "#b1"), (19, "v0"), (20, "true")]:
        damaged = values.copy()
        damaged[index] = value
        try:
            problem.check_model(0, pattern, list(zip(terms, damaged)))
        except AssertionError:
            continue
        raise AssertionError(("accepted inconsistent memory model", terms[index]))


def sessions(stress=False, *, cellwise=False):
    problems = [overwrite(cellwise), indirect(), snapshot(cellwise), flip()]
    controls(problems[0])
    example = Path(__file__).resolve().parents[1] / "examples/item-memory.smt2"
    assert example.read_text().split() == problems[0].script().split()
    if stress:
        for problem in problems:
            problem.rotations = range(32)
    return problems
