"""Check bounded shift witnesses and forced literals against small exhaustive oracles."""
from itertools import product
from pathlib import Path
import subprocess

from test_models import execute, parse
from test_theories import run

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def guards():
    yield (EXAMPLES / "booth.smt2").read_text(), ["unsat", "sat"]

    # Cross a signed boundary. With no lower bound k=9 is negative at
    # width four and satisfies k <= 3, even though 12-k can equal 3.
    for n in (6, 12):
        for step in (f"(bvsub #x{n:x} k)", f"(bvadd #x{n:x} (bvneg k))"):
            lines = ["""(set-logic QF_BV)
(declare-const k (_ BitVec 4))(declare-const x (_ BitVec 4))
(declare-const p Bool)(declare-const q Bool)
(define-const low Bool (not (bvslt k #x0)))
(define-const high Bool (not (bvslt #x3 k)))
(define-const v (_ BitVec 4) (ite p x k))
(assert (= (bvsub v (bvlshr (bvshl v #x1) #x1)) #x0))"""]
            answers = []
            for i, lo, hi in product(range(16), range(2), range(2)):
                k = (n - i) % 16
                signed = k if k < 8 else k - 16
                allowed = (not lo or signed >= 0) and (not hi or signed <= 3)
                # A free q can bypass either missing bound. Make the
                # remaining upper bound depend on a separate assertion.
                a = "(or (and p low) (and (not p) low))" if lo else "(or low q)"
                b = "(or (not p) high)" if hi else "(or high q)"
                lines.append(f"(check-sat-assuming (p {a} {b} (= {step} #x{i:x})))")
                answers.append("sat" if allowed else "unsat")
            yield "\n".join(lines), answers

    # An equality in just one arm cannot justify unifying two registers.
    for other, answer in (("(= x y)", "unsat"), ("(distinct x y)", "sat"), ("true", "sat")):
        yield f"""(set-logic QF_BV)
(declare-const p Bool)(declare-const x (_ BitVec 4))(declare-const y (_ BitVec 4))
(assert (or (and p (= x y)) (not (or p (not {other})))))
(assert (= x x))
(define-const v (_ BitVec 4) (ite p x y))
(assert (= (bvsub v (bvlshr (bvshl v #x1) #x1)) #x0))
(assert (distinct v x))
(check-sat)(check-sat-assuming (p))(check-sat)""", [answer, "unsat", answer]


def chains():
    # Include discarded bits, zero, repeated shift amounts and negative
    # differences, even though the seed search may skip such candidates.
    ops = {"bvadd": int.__add__, "bvsub": int.__sub__, "bvor": int.__or__}
    for op, second in product(ops, repeat=2):
        lines = ["(set-logic QF_BV)"] + [f"(declare-const {v} (_ BitVec 3))" for v in "abcdmz"]
        lines += [f"(assert (= m ({op} (bvshl #b001 a) (bvshl #b001 b))))",
                  f"(assert (= z ({second} (bvshl m c) (bvshl m d))))"]
        possible = set()
        for a, b, c, d in product(range(4), repeat=4):
            m = ops[op](1 << a, 1 << b) & 7
            z = ops[second](m << c, m << d) & 7
            possible.add((z, a == b))
        answers = []
        for z, same in product(range(8), range(2)):
            condition = "(= a b)" if same else "(distinct a b)"
            lines.append(f"(check-sat-assuming ((= z (_ bv{z} 3)) {condition}))")
            answers.append("sat" if (z, same) in possible else "unsat")
        yield "\n".join(lines), answers


    # Two outputs must use the same intermediate. A 3 and a 5 are
    # both possible from m=1, but shifting and adding a multiple of 2
    # cannot reach either odd target.
    for first, second in ((3, 5), (5, 3)):
        yield f"""(set-logic QF_BV)
(declare-const m (_ BitVec 4))(declare-const z (_ BitVec 4))(declare-const w (_ BitVec 4))
(declare-const a (_ BitVec 4))(declare-const b (_ BitVec 4))
(declare-const c (_ BitVec 4))(declare-const d (_ BitVec 4))
(declare-const e (_ BitVec 4))(declare-const f (_ BitVec 4))
(assert (= m (bvsub (bvshl #x1 a) (bvshl #x1 b))))
(assert (= z (bvadd (bvshl m c) (bvshl m d))))
(assert (= w (bvadd (bvshl m e) (bvshl m f))))
(assert (or (= z #x{first}) (= w #x{first})))
(assert (or (= z #x{second}) (= w #x{second})))
(check-sat)
(check-sat-assuming ((= ((_ extract 0 0) m) #b0)))
(check-sat-assuming ((= z w)))
(check-sat)""", ["sat", "unsat", "unsat", "sat"]


def examples(program):
    read = (EXAMPLES / "guarded-read.smt2").read_text()
    chain = (EXAMPLES / "shift-chain.smt2").read_text()
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        run([program, *flags], read, ["unsat", "sat"])
        replies = parse(execute([program, *flags], chain))
        assert replies[0] == "sat" and replies[2:] == ["unsat", "sat"]
        m, z, a, b, c, d = [int(v[2:], 2) for _, v in replies[1]]
        assert m == ((1 << a) + (1 << b)) % 32 and z == ((m << c) + (m << d)) % 32 == 15
    result = subprocess.run([program, "--simplify", "--profile"], input=chain, text=True,
                            capture_output=True, timeout=10, check=True)
    assert "decisions 0 propagations 0" in result.stderr.splitlines()[0]
