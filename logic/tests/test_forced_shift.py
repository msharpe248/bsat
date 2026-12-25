"""Test when a nonzero logical shift contradicts a required distance."""
from pathlib import Path

from test_theories import run


def boundary(width):
    word = f"(_ BitVec {width})"
    lines = ["(set-logic QF_BV)", f"(declare-const k {word})", f"(declare-const x {word})",
             f"(declare-const y {word})", "(declare-const p Bool)"]
    answers = []

    def bv(v):
        return f"(_ bv{v} {width})"

    def query(conditions, sat):
        lines.append(f"(check-sat-assuming ({conditions}))")
        answers.append("sat" if sat else "unsat")

    zero = bv(0)
    for op in ("bvshl", "bvlshr", "bvashr"):
        shifted = f"({op} x k)"
        nz = f"(not (= {shifted} {zero}))"
        limit = f"(= k {bv(width)})"
        logical = op != "bvashr"
        # x is free. A negative value can keep the arithmetic shift
        # nonzero for every distance, including one past the last bit.
        for d in sorted({0, width-1, width, width+1, 1 << (width-1), (1 << width)-1}):
            eq = f"(= {bv(d)} k)"
            query(f"{nz} {eq}", d < width or not logical)
            query(f"(distinct #b0 (ite {eq} #b1 #b0)) (distinct {zero} {shifted})",
                  d < width or not logical)
        # The shifted expression, the binding or both can be optional.
        for guard in (f"(or {limit} p)", f"(=> p {limit})", f"(ite p {limit} true)",
                      f"(not (= (ite {limit} #b0 #b1) #b0))", f"(= {limit} p)"):
            query(f"{nz} {guard}", True)
        query(f"{limit} (or {nz} p)", True)
        query(f"{limit} (not (= {shifted} {bv(1 << (width-1))}))", True)
        # No value is forced by an unanchored cycle. An independent
        # zero choice for y would incorrectly force all ones for k.
        query(f"{nz} (= k (bvnot y)) (= y (bvnot k))", True)
        query(f"{nz} (= k (bvadd y {bv(1)})) (= y {bv(width-1)})", not logical)
        # Reusing the same terms after pop must recover the model.
        lines += ["(push 1)", f"(assert {limit})", f"(assert {nz})", "(check-sat)", "(pop 1)"]
        answers.append("unsat" if logical else "sat")
        query(f"{nz} (= k {zero})", True)
    return "\n".join(lines), answers


def check(program):
    example = (Path(__file__).parents[1] / "examples/wide-shift-conflict.smt2").read_text()
    cases = [(example, ["sat", "sat", "unsat"])]
    cases.extend(boundary(n) for n in (63, 64, 65, 124, 129))
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        for script, answers in cases:
            run([program, *flags], script, answers)
    print(f"PASS: {sum(len(a) for _, a in cases)} shift bounds and conditional bindings per mode")
