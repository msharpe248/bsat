"""Replay accepted backend submissions independently of the SMT prefix cache."""
from dataclasses import dataclass
from random import Random

from projection_cases import Case


def boolean_cases(script):
    """Expected input domains and truth tables for retained.smt2."""
    answers = [
        ("a", lambda a: a),
        ("a", lambda a: not a),
        ("ab", lambda a, b: a and b),
        ("a", lambda a: a),
        ("ab", lambda a, b: a and b),
        ("ab", lambda a, b: a or b),
        ("ab", lambda a, b: not (a or b)),
        ("abc", lambda a, b, c: c),
        ("a", lambda a: False),
        ("", lambda: True),
        ("d", lambda d: d),
        ("a", lambda a: not a),
    ]
    queries = [line for line in script.splitlines() if line.startswith("(check-sat")]
    assert len(queries) == len(answers)
    return [Case(f"Boolean check {i+1}", dict.fromkeys(names, 0), queries[i], evaluate)
            for i, (names, evaluate) in enumerate(answers)]


def cancellation_cases(script, zero):
    """Source predicates for the base, repeated division and opposite query."""
    def base(x, y):
        return x < y

    def even(x, y):
        # The zero divisor returns all ones, an odd quotient.
        return x != 0 and ((2**32 + y) // x) % 2 == 0

    def extension(x, y):
        return base(x, y) and even(x, y) and (not zero or x == 0)

    predicates = [base, extension, extension, base, extension,
                  lambda x, y: base(x, y) and not even(x, y)]
    queries = [line for line in script.splitlines() if line.startswith("(check-sat")]
    assert len(queries) == len(predicates)
    return [Case(f"cancel {i+1}", {"x": 2, "y": 2}, queries[i], fn)
            for i, fn in enumerate(predicates)]


def boolean_declarations():
    return ["(set-logic QF_BV)"] + [f"(declare-const {name} Bool)" for name in ("unused", "a", "b", "c")]


def transitions():
    """Try every ordered pair in one session, so old suffixes can survive."""
    terms = [
        ("true", "", lambda: True),
        ("a", "a", lambda a: a),
        ("(not a)", "a", lambda a: not a),
        ("(and a b)", "ab", lambda a, b: a and b),
        ("(or a b)", "ab", lambda a, b: a or b),
        ("(xor a b)", "ab", lambda a, b: a != b),
        ("(ite c a b)", "abc", lambda a, b, c: a if c else b),
        ("(and (= a a) (= b b) c)", "abc", lambda a, b, c: c),
    ]
    script = boolean_declarations()
    cases = []
    for first in terms:
        for second in terms:
            for term, inputs, evaluate in (first, second):
                script.append(f"(check-sat-assuming ({term}))")
                cases.append(Case(f"transition {len(cases)+1}", dict.fromkeys(inputs, 0), term, evaluate))
    return "\n".join(script) + "\n", cases


def stress_cases():
    """Generate longer histories, using eight-bit truth tables for three inputs."""
    rng = Random(76)
    terms = [("a", 0xf0), ("b", 0xcc), ("c", 0xaa)]
    for _ in range(96):
        (x, a), (y, b) = rng.choices(terms[-18:], k=2)
        if len(x) + len(y) > 160:
            (x, a), (y, b) = rng.choices(terms[:8], k=2)
        op, word = rng.choice([("and", a & b), ("or", a | b), ("xor", a ^ b),
                               ("=", 255 ^ (a ^ b)), ("=>", 255 ^ (a & ~b))])
        terms.append((f"({op} {x} {y})", word))

    script = boolean_declarations()
    # Keep the three input ranges present even in a constant query.
    script.append("(assert (and (= a a) (= b b) (= c c)))")
    cases = []
    for _ in range(512):
        x, a = rng.choice(terms)
        y, b = rng.choice(terms)
        for expr, word in [(x, a), (f"{x} {y}", a & b), (x, a), (f"(not {x})", 255 ^ a)]:
            script.append(f"(check-sat-assuming ({expr}))")
            cases.append(Case(f"stress {len(cases)+1}", dict.fromkeys("abc", 0), expr,
                              lambda a, b, c, mask=word: (mask >> (4*a + 2*b + c)) & 1))
    return "\n".join(script) + "\n", cases


@dataclass
class Submission:
    rows: list       # All accepted clauses on this handle, in submission order.
    root: list       # Temporary assumptions on this call only.
    previous: int    # Number of rows at the previous solve on this handle.

    def compare(self, case, fresh, variables):
        # A variable-introduction tautology is harmless wherever it occurs.
        # Keep it in the semantic check, remove it for comparing definitions.
        def definitions(rows):
            return [r for r in rows if len(r) != 2 or r[0] != -r[1]]

        assert self.root == fresh[-1], (case.label, self.root, fresh[-1])
        # The highest ID may have no remaining gate uses. Its tautology
        # must still reach SAT when this handle first grows to that size.
        before = max((abs(x) for row in self.rows[:self.previous] for x in row), default=0)
        if variables > before:
            assert len(self.rows) > self.previous and self.rows[-1] == [variables, -variables], case.label
        needed = definitions(fresh[:-1])
        retained = definitions(self.rows)
        assert retained[:len(needed)] == needed, (case.label, "changed definitions")
        if not self.previous:
            assert len(needed) == len(retained), (case.label, "extra clauses on new handle")
            return "new"
        if len(self.rows) > self.previous:
            assert len(needed) == len(retained), (case.label, "extra clauses on extension")
            return "extend"
        return "shorter" if len(needed) < len(retained) else "same"


@dataclass
class Interrupted:
    added: list  # Successful additions since the last solve on this handle.
    root: list   # Empty until the SAT call begins.


def submissions(log):
    """Reconstruct each query from handle lifetimes, adds and solve arguments.

    Only a successful create starts a database. A new check never empties
    it. Check the reported reuse bit against the observed calls afterwards.
    """
    rows = root = None
    previous = 0
    events = iter(log.splitlines())
    for line in events:
        event, *args = line.split()
        if event == "new":
            assert rows is None and not args
            rows, previous = [], 0
        elif event == "drop":
            assert rows is not None and root is None and previous == len(rows) and not args
            rows = None
        elif event == "add":
            assert rows is not None and root is None and 1 <= len(args) <= 3
            row = list(map(int, args))
            assert all(row)
            rows.append(row)
        elif event == "cancel":
            assert rows and previous and len(args) == 1, line
            added = rows[previous:]
            assert len(added) == int(args[0]), line
            if root is not None:
                # The SAT call has begun with a complete clause database.
                previous = len(rows)
            elif added:
                assert next(events, None) == "drop", "incomplete extension survived"
                rows, previous = None, 0
            assert next(events, None) == "unknown", "expected UNKNOWN on cancellation"
            yield Interrupted(added, root or [])
            root = None
        elif event == "solve":
            assert rows and root is None and len(args) == 1 and int(args[0])
            root = [int(args[0])]
        else:
            assert event in ("fresh", "reused") and not args, line
            if root is None:
                # A successful source-level shortcut can skip SAT entirely.
                assert event == "fresh" and (rows is None or len(rows) == previous)
                yield None
                continue
            assert (event == "reused") == bool(previous), (event, previous)
            yield Submission(rows.copy(), root, previous)
            previous, root = len(rows), None
    assert rows is None and root is None, "unclosed SAT handle"
