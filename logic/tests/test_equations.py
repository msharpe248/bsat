"""Positive equations, shared predicates and cycles in a large division circuit."""
from test_models import execute, parse


def network(n):
    lines = ["(set-logic QF_BV)", "(set-option :produce-models true)",
             "(define-sort W () (_ BitVec 96))", "(declare-const flag (_ BitVec 1))"]
    for name in ["x", "d", "q", "r", "z", *(f"a{i}" for i in range(n))]:
        lines.append(f"(declare-const {name} W)")
    lines += ["(assert (= q (bvudiv x d)))",
              "(assert (= r (bvurem (bvadd x (_ bv1 96)) d)))",
              "(assert (= (= flag #b1) (bvult q r)))",
              "(assert (= z (ite (= flag #b1) q r)))"]
    for i in range(n):
        src = "z" if not i else f"a{i-1}"
        lines.append(f"(assert (= a{i} {src}))")
    return "\n".join(lines) + "\n"


def check(program):
    # The two divisions alone exceed the gate cache threshold. The 64th
    # asserted equation enables binary clauses and redirected reads.
    stats = []
    for n in (59, 60):
        raw = execute([program, "--simplify", "--cnf-stats"], network(n) + "(check-sat)")
        stats.append(int(raw.split()[-1]))
    assert stats[1] + 10000 < stats[0], stats

    # A variable shift selects reversed SAT numbering on fresh queries.
    # Request values for both a shifted word and its unshifted input.
    text = network(60) + """
(declare-const shifted W)
(assert (= shifted (bvshl z d)))
"""
    expected = []
    for x, d in ((19, 5), (1, 7), (8, 3), (7, 0)):
        q, r = (x // d, (x + 1) % d) if d else (2**96 - 1, x + 1)
        z = min(q, r)
        text += f"""
(push 1)
(assert (= x (_ bv{x} 96)))
(assert (= d (_ bv{d} 96)))
(assert (= (bvsub a59 z) (_ bv0 96)))
(assert (= z a59))
(assert (=> (distinct a59 z) (= a59 (_ bv100 96))))
(check-sat)
(get-value (q r flag z a0 a59 shifted))
(push 1)
(assert (= a59 (_ bv{z + 1} 96)))
(check-sat)
(pop 1)
(push 1)
(assert (= z (bvadd a59 (_ bv1 96))))
(check-sat)
(pop 2)
"""
        expected.append([q, r, int(q < r), z, z, z, (z << d) % 2**96])
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        answers = parse(execute([program, *flags], text))
        assert len(answers) == len(expected) * 4
        for i, values in enumerate(expected):
            sat, model, clash, cycle = answers[i * 4:i * 4 + 4]
            assert (sat, clash, cycle) == ("sat", "unsat", "unsat")
            assert [int(v[2:], 2) for _, v in model] == values


def cycles():
    # The wide part is satisfiable and folds to constants. Keep the
    # interesting cycle small enough to enumerate every source model.
    text = network(60).replace("(assert (= q", "(assert (= x (_ bv9 96)))(assert (= d (_ bv2 96)))(assert (= q")
    text += """
(declare-const u (_ BitVec 2))
(declare-const v (_ BitVec 2))
(declare-const p (_ BitVec 1))
(declare-const b Bool)
(assert (= (= p #b1) (bvult u v)))
(assert (= b (= p #b1)))
(assert (= v (ite b (bvadd u #b01) (bvsub u #b01))))
(assert (= u (ite b (bvsub v #b01) (bvadd v #b01))))
(assert (or b (= p #b0)))
"""
    expected = []
    for u in range(4):
        for v in range(4):
            for p in range(2):
                text += f"""
(push 1)
(assert (= u #b{u:02b}))
(assert (= v #b{v:02b}))
(assert (= p #b{p}))
(check-sat)
(pop 1)
"""
                ok = (p == (u < v)) and v == (u + (1 if p else -1)) % 4
                expected.append("sat" if ok else "unsat")
    return text, expected
