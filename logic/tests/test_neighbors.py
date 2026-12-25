"""Guarded model proposals, exhaustive branch combinations and fallback checks."""
from itertools import product
from pathlib import Path

from test_models import execute, parse


def example(program):
    text = (Path(__file__).parents[1] / "examples/guarded-model.smt2").read_text()
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        response = parse(execute([program, *flags], text))
        assert response[0::2] == ["sat", "sat", "unsat"] and response[5] == "sat"
        for i in (1, 3):
            x, y, low = [v for _, v in response[i]]
            assert y == "#b1010" and (x, low) in (("#b1001", "true"), ("#b1011", "false"))
        assert response[3][0][1] == "#b1011"


def neighbors():
    # Vary all three-bit bounds, branch omissions and target values. In
    # particular many satisfying values lie outside the two proposals.
    for bound, left, right in product(range(8), range(2), range(2)):
        lines = [f"""(set-logic QF_BV)
(declare-const x (_ BitVec 3))
(declare-const y (_ BitVec 3))
(declare-const z (_ BitVec 3))
(define-const p Bool (bvult x (_ bv{bound} 3)))
(assert (= z (bvadd y #b001)))"""]
        if left:
            lines.append("(assert (or (not p) (= y (bvadd x #b001))))")
        if right:
            lines.append("(assert (or (= (bvsub x #b001) y) p))")
        answers = []
        for target, exclude in product(range(8), range(2)):
            terms = [f"(= z (_ bv{target} 3))"]
            if exclude:
                terms += [f"(distinct x (_ bv{v} 3))" for v in (bound-1, bound+1) if 0 <= v < 8]
            lines.append("(check-sat-assuming (" + " ".join(terms) + "))")
            possible = any((not left or x >= bound or y == (x+1) % 8)
                           and (not right or x < bound or y == (x-1) % 8)
                           and (y+1) % 8 == target and (not exclude or abs(x-bound) != 1)
                           for x, y in product(range(8), repeat=2))
            answers.append("sat" if possible else "unsat")
        yield "\n".join(lines), answers

    # Neither a self-reference nor a conflicting second definition can
    # certify a stale value. Removing the conflict restores a model.
    yield """(set-logic QF_BV)
(declare-const x (_ BitVec 4))(declare-const y (_ BitVec 4))
(assert (bvult x #x8))
(assert (or (not (bvult x #x8)) (= y (bvnot x))))
(push 1)(assert (= y x))(check-sat)(pop 1)
(check-sat-assuming ((= y (bvadd y #x1))))
(check-sat-assuming ((= x #x2)))
(check-sat)""", ["unsat", "unsat", "sat", "sat"]

    for width in (1, 64, 65, 128, 129):
        high = (1 << width) - 1
        for limit in (0, high):
            # Exercise constant-left comparisons, boundary arithmetic,
            # wide intermediates and the ordinary search fallback.
            word = f"(_ BitVec {width})"
            x = high - 1 if limit else 1
            yield f"""(set-logic QF_BV)
(declare-const x {word})(declare-const y {word})
(define-const p Bool (bvult (_ bv{limit} {width}) x))
(assert (or (not p) (= y x)))
(assert (or p (= x y)))
(assert (= y (_ bv{x} {width})))
(check-sat)(check-sat-assuming ((distinct x y)))""", ["sat", "unsat"]
