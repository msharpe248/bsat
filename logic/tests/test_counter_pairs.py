"""Check both sides of the wrap boundary with the short counter pass active."""
from itertools import product
from pathlib import Path
import subprocess


def padding():
    # Reach both cutoffs with independent guarded increments. The common
    # previous word can be zero in every satisfying assignment.
    lines = ["(declare-const step Bool)", "(declare-const base (_ BitVec 33))"]
    for i in range(128):
        lines += [f"(declare-const p{i} (_ BitVec 33))",
                  f"(assert (=> step (= (bvsub p{i} base) (_ bv1 33))))",
                  f"(assert (=> (not step) (= p{i} base)))",
                  f"(assert (bvult p{i} (_ bv2 33)))"]
    return "\n".join(lines)


def paired_counts():
    example = (Path(__file__).parents[1] / "examples/counter-pairs.smt2").read_text()
    pre = example.split("; With three")[0] + padding() + "\n"
    lines, answers = [pre], []
    for bits in product((False, True), repeat=4):
        pins = " ".join(g if bit else f"(not {g})" for g, bit in zip("abcd", bits))
        tests = []
        for size, word in ((3, "z"), (4, "w")):
            for bound in (1, 2):
                test = f"(bvult {word} (_ bv{bound} 2))"
                tests.append(test if sum(bits[:size]) % 4 < bound else f"(not {test})")
        lines.append(f"(check-sat-assuming ({pins} {' '.join(tests)}))")
        answers.append("sat")
    lines += ["(check-sat-assuming (a c (bvult z #b10)))", "(check-sat-assuming (b (bvult z #b01)))"]
    yield "\n".join(lines), answers + ["unsat", "unsat"]

    # A false guard without its mandatory copy leaves the final word
    # free. Replacing the missing premise with a different guard, previous
    # word or a premise below a disjunction must not complete the chain.
    copy = "(=> (not c) (= z y))"
    start = "(=> (not a) (= x #b00))"
    lines = [pre.replace(f"(assert {copy})", "").replace(f"(assert {start})", ""),
             "(push 1)", f"(assert {start})", "(assert (and a b (not c) (bvult z #b01)))",
             "(push 1)", f"(assert {copy})", "(check-sat)", "(pop 1)", "(check-sat)",
             "(check-sat-assuming ((=> (not a) (= z y))))",
             "(check-sat-assuming ((=> (not c) (= z w)) (not d)))",
             f"(check-sat-assuming ((or a {copy})))", "(pop 1)",
             f"(check-sat-assuming ((not a) b c {copy} (bvult z #b01)))",
             f"(check-sat-assuming ((not a) b c {copy} {start} (bvult z #b01)))"]
    yield "\n".join(lines), ["unsat", "sat", "sat", "sat", "sat", "sat", "unsat"]


def long_window(program):
    # A left fold longer than the old recursion limit. If the first
    # equation is skipped, the first alternative no longer forces x=y.
    lines = ["(set-logic QF_BV)", "(declare-const x (_ BitVec 1))",
             "(declare-const y (_ BitVec 1))", "(assert (distinct x y))"]
    lines.extend(f"(declare-const w{i} (_ BitVec 1))" for i in range(160))
    chain = [f"(= w{i} w{i+1})" for i in range(159)] + ["(= w159 y)"]
    for first, expected in (("(= x w0)", "unsat"), ("(= y w0)", "sat")):
        choice = f"(or (and {first} {' '.join(chain)}) (and (= x w0) (= w0 y)))"
        script = "\n".join(lines + [f"(assert {choice})", "(check-sat)"])
        p = subprocess.run([program, "--simplify", "--profile"], text=True, capture_output=True,
                           input=script, check=True, timeout=10)
        assert p.stdout.strip() == expected
        if expected == "unsat":
            assert "conflicts 0 decisions 0 propagations 0" in p.stderr
