"""Ground QF_UFBV cases with concrete words and abstract equality classes."""
from pathlib import Path

from abstract_projection import Argument, Session, Word, normalize
from test_models import parse

BIT = Word(1)
TWO_BITS = Word(2)


def wrap():
    # x, lookup(x+1), lookup(0), and the two corresponding code values.
    successor = Argument(TWO_BITS, "(bvadd x #b01)", lambda p: (p[0] + 1) % 4)
    zero = Argument(TWO_BITS, "#b00", lambda p: 0)
    s = Session("wrap", dict(x=TWO_BITS),
                [("lookup", "Item", successor), ("lookup", "Item", zero),
                 ("code", TWO_BITS, 1), ("code", TWO_BITS, 2)],
                ["(lookup x)", "(code (lookup (bvsub x #b01)))"])
    different = "(distinct (code (lookup (bvadd x #b01))) (code (lookup #b00)))"
    items = "(distinct (lookup (bvadd x #b01)) (lookup #b00))"
    s.check()
    s.check(different, lambda x, a, b, u, v: u != v)
    s.lines += ["(push 1)", "(assert (= x #b11))"]
    s.check(items, lambda *p: False)
    s.check(different, lambda *p: False)
    s.check(predicate=lambda x, a, b, u, v: x == 3)
    s.lines.append("(pop 1)")
    s.check(different, lambda x, a, b, u, v: u != v)
    s.check(f"(and {items} (not {different}))", lambda x, a, b, u, v: a != b and u == v)
    s.check()
    return s


def route():
    # read takes both an abstract argument and a bit. Either coordinate
    # can distinguish two calls, unless the current scope equates both.
    item = Argument("Item", "(ite c x y)", lambda p: p[2] if p[0] else p[3])
    bit = Argument(BIT, "(ite c #b1 b)", lambda p: 1 if p[0] else p[1])
    one = Argument(BIT, "#b1", lambda p: 1)
    s = Session("route", dict(c="Bool", b=BIT, x="Item", y="Item"),
                [("read", BIT, item, bit), ("read", BIT, 2, one)],
                ["(read y (bvnot b))", "(read (ite c y x) b)"])
    different = "(distinct (read (ite c x y) (ite c #b1 b)) (read x #b1))"
    s.check()
    s.check(f"(and c {different})", lambda *p: False)
    s.check(different, lambda c, b, x, y, u, v: u != v)
    s.lines += ["(push 1)", "(assert (= x y))"]
    s.check(different, lambda c, b, x, y, u, v: x == y and u != v)
    s.lines += ["(push 1)", "(assert (= b #b1))"]
    s.check(different, lambda *p: False)
    s.check(predicate=lambda c, b, x, y, u, v: x == y and b == 1)
    s.lines.append("(pop 1)")
    s.check(different, lambda c, b, x, y, u, v: x == y and u != v)
    s.lines.append("(pop 1)")
    s.check(f"(and (= b #b1) {different})", lambda c, b, x, y, u, v: b == 1 and u != v)
    s.check()
    return s


def feedback():
    # Use a computed word from a function result as an argument to
    # another function. A table entry can refer back to the original x.
    successor = Argument(TWO_BITS, "(bvadd (index x) #b01)", lambda p: (p[1] + 1) % 4)
    zero = Argument(TWO_BITS, "#b00", lambda p: 0)
    s = Session("feedback", dict(x="Item"),
                [("index", TWO_BITS, 0), ("slot", "Item", 1),
                 ("slot", "Item", successor), ("slot", "Item", zero)],
                ["(index (slot #b00))", "(slot (index (slot (index x))))"])
    s.check()
    s.check("(distinct (slot (index x)) x)", lambda x, i, a, b, z: a != x)
    s.lines += ["(push 1)", "(assert (= (slot (index x)) x))"]
    s.check("(= (slot (bvadd (index x) #b01)) x)", lambda x, i, a, b, z: a == b == x)
    s.check("(and (= (index x) #b00) (distinct (slot #b00) x))", lambda *p: False)
    s.check("(and (= (index x) #b11) (distinct (slot #b00) x))",
            lambda x, i, a, b, z: a == x and i == 3 and z != x)
    s.lines.append("(pop 1)")
    s.check("(and (= (index x) #b00) (distinct (slot #b00) x))",
            lambda x, i, a, b, z: i == 0 and z != x)
    s.check()
    return s


def roundtrip():
    # Signed and unsigned comparisons choose different branches for 10 and 11.
    s = Session("roundtrip", dict(x="Item", y="Item"),
                [("code", TWO_BITS, 0), ("lookup", "Item", 2)],
                ["(lookup (code y))", "(code (lookup (code x)))"])
    choice = "(ite (bvslt (code x) #b00) x y)"
    s.check()
    s.check(f"(= (lookup (code x)) {choice})", lambda x, y, u, a: a == (x if u >= 2 else y))
    s.check()
    s.check(f"(distinct (lookup (code x)) {choice})", lambda x, y, u, a: a != (x if u >= 2 else y))
    s.lines += ["(push 1)", "(assert (= (lookup (code x)) x))"]
    s.check(f"(distinct x {choice})", lambda x, y, u, a: a == x and u < 2 and x != y)
    s.lines.append("(pop 1)")
    s.check()
    return s


def boundary(width):
    # Move x into the top two bits before adding one at that position.
    # When x = 1 only the top bit differs from zero. At x = 3 we wrap.
    shift = width - 2
    wide = f"(bvshl ((_ zero_extend {shift}) x) (_ bv{shift} {width}))"
    address = Argument(Word(width), f"(bvadd {wide} (_ bv{1 << shift} {width}))",
                       lambda p: ((p[0] + 1) % 4) << shift)
    zero = Argument(Word(width), f"(_ bv0 {width})", lambda p: 0)
    s = Session(f"boundary {width}", dict(x=TWO_BITS),
                [("lookup", "Item", address), ("lookup", "Item", zero),
                 ("flag", BIT, 1), ("flag", BIT, 2)],
                [f"(lookup {wide})", f"(flag (lookup (bvnot {wide})))"])
    different = f"(distinct (flag (lookup {address.text})) (flag (lookup {zero.text})))"
    s.check()
    s.check(f"(and (= x #b01) {different})", lambda x, a, b, u, v: x == 1 and u != v)
    s.lines += ["(push 1)", "(assert (= x #b11))"]
    s.check(different, lambda *p: False)
    s.check(predicate=lambda x, a, b, u, v: x == 3)
    s.lines.append("(pop 1)")
    s.check(different, lambda x, a, b, u, v: u != v)
    s.check()
    return s


def controls(wrapped):
    assert normalize([Word(4), Word(4)], ["#xa", "#b1010"]) == (10, 10)
    for sort, value in [(BIT, "#b00"), (TWO_BITS, "#x1"), (TWO_BITS, "#b02"), ("Item", "#b01")]:
        try:
            normalize([sort], [value])
        except AssertionError:
            continue
        raise AssertionError(("accepted invalid word or sort", sort, value))

    # The concrete word coordinates must survive every relabeling of Item.
    step = wrapped.steps[0]
    encodings = iter(step.encodings())
    for pattern, ok in step.rows():
        x, a, b, u, v = pattern
        assert ok == ((x != 3 or a == b) and (a != b or u == v))
        for _ in wrapped.rotations:
            encoded, again = next(encodings)
            assert ok == again and encoded[0] == x and encoded[3:] == (u, v)
            assert (a == b) == (encoded[1] == encoded[2])
    assert next(encodings, None) is None

    # x = 3 wraps to 0. Both calls agree. A wrong computed argument
    # must fail even when the five independent coordinates are unchanged.
    terms = [parse(t)[0] for t in wrapped.observed]
    values = ["#b11", "a", "a", "#b01", "#b01", "#b00", "#b00", "true"]
    wrapped.check_model(0, None, list(zip(terms, values)))
    values[5] = "#b01"
    try:
        wrapped.check_model(0, None, list(zip(terms, values)))
    except AssertionError:
        return
    raise AssertionError("accepted a wrong successor in the model")


def sessions(stress=False):
    problems = [wrap(), route(), feedback(), roundtrip()]
    problems.extend(boundary(w) for w in (32, 64, 65, 129, 257))
    example = Path(__file__).resolve().parents[1] / "examples/word-lookup.smt2"
    assert example.read_text().split() == problems[0].script().split()
    if stress:
        for problem in problems:
            problem.rotations = range(32)
    controls(problems[0])
    return problems
