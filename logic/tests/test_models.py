"""Exercise total models and optionally check their definitions with Z3."""
import argparse
from collections import defaultdict
from pathlib import Path
import random
import re
import subprocess

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def execute(command, script):
    p = subprocess.run(command, input=script, capture_output=True, text=True, timeout=90)
    if p.returncode or p.stderr:
        raise AssertionError((command, p.returncode, p.stderr[:500], p.stdout[-500:]))
    return p.stdout


def parse(text):
    # Model responses use symbols, numerals and lists. Quoted symbols can
    # contain parentheses and spaces. No string literals in these requests.
    stack = [[]]
    for token in re.findall(r"[()]|[|][^|]*[|]|[^()\s|]+", text):
        if token == "(":
            stack.append([])
        elif token == ")":
            value = stack.pop()
            stack[-1].append(value)
        else:
            stack[-1].append(token)
    assert len(stack) == 1
    return stack[0]


def sexpr(term):
    return term if isinstance(term, str) else "(" + " ".join(map(sexpr, term)) + ")"


def replay(sorts, model, pairs, facts):
    # Restore the abstract value names that a model response may introduce.
    # Different values of the same sort must remain distinct.
    labels = defaultdict(set)
    def collect(term):
        if isinstance(term, list):
            if term[0:1] == ["as"] and term[1].startswith("@"):
                labels[term[2]].add(term[1])
            for child in term:
                collect(child)
    collect(model)
    collect(pairs)
    lines = ["(reset)", "(set-logic ALL)", sorts]
    for sort, names in labels.items():
        for name in sorted(names):
            lines.append(f"(declare-const {name} {sort})")
        if len(names) > 1:
            lines.append("(assert (distinct " + " ".join(sorted(names)) + "))")
    # Replace the original declarations with the concrete definitions.
    # The positive check guards against a vacuous negative check.
    lines.extend(sexpr(d) for d in model)
    lines.append("(check-sat)")
    values = [f"(= {sexpr(t)} {sexpr(v)})" for t, v in pairs]
    lines.append("(assert (not (and " + " ".join(facts + values) + ")))")
    lines.append("(check-sat)")
    return "\n".join(lines)


def problems(rng, count):
    yield ("QF_UF", "(declare-sort |Item sort| 0)(declare-sort Dest 0)",
           """(declare-const x |Item sort|)(declare-const y |Item sort|)
(declare-fun |map to| (|Item sort|) Dest)(declare-fun ok (Dest) Bool)
(declare-fun unused (Dest) Dest)(declare-const @bsat!1!0 Dest)""",
           ["(distinct x y)", "(ok (|map to| x))", "(not (ok (|map to| y)))"],
           ["x", "y", "(|map to| x)", "(unused (|map to| y))",
            "(ok (|map to| (ite false x y)))", "(unused (unused (|map to| x)))"])
    yield ("QF_ABV", "", """(declare-const a (Array (_ BitVec 1) (_ BitVec 1)))
(declare-const b (Array (_ BitVec 1) (_ BitVec 1)))""",
           ["(= (select a #b1) (select b #b1))", "(distinct a b)"],
           ["a", "b", "(select b #b0)", "(= (store b #b0 (select a #b0)) a)"])
    yield ("QF_ABV", "", """(declare-const x (_ BitVec 8))
(declare-const a (Array (_ BitVec 65) (_ BitVec 8)))""",
           ["(= x #x2a)", "(= a ((as const (Array (_ BitVec 65) (_ BitVec 8))) x))"],
           ["a", "(select a (_ bv42 65))", "(store a (_ bv1 65) #x00)",
            "(= a ((as const (Array (_ BitVec 65) (_ BitVec 8))) #x00))"])
    yield ("QF_ABV", "", "(declare-const a (Array (_ BitVec 1) (_ BitVec 1)))",
           ["(= a ((as const (Array (_ BitVec 1) (_ BitVec 1))) #b1))",
            "(= a (store (store ((as const (Array (_ BitVec 1) (_ BitVec 1))) #b0) #b0 #b1) #b1 #b1))"],
           ["a", "(select a #b0)"])
    # Model definitions and abstract value qualifications retain the sort
    # even when the corresponding term is a constant or function.
    yield ("QF_UF", "(declare-sort |Item type| 0)(define-sort F () |Item type|)",
           "(declare-const |Item type| F)(declare-fun F (F) |Item type|)",
           ["(distinct |Item type| (F |Item type|))", "(= (F (F |Item type|)) |Item type|)"],
           ["|Item type|", "(as |Item type| F)", "(F |Item type|)", "(F (F |Item type|))"])
    yield ("QF_ABV", "(define-sort I () (_ BitVec 4))(define-sort A () (Array I I))",
           "(declare-const I I)(declare-const A A)",
           ["(= I #x7)", "(= (select A I) #x9)"],
           ["I", "A", "(select (as A A) (as I I))", "(select A #x0)"])
    for i in range(count):
        index = rng.choice([2, 4, 9, 65])
        width = rng.choice([1, 4, 8, 65, 129])
        word = f"(_ BitVec {width})"
        addr = f"(_ BitVec {index})"
        array = f"(Array {addr} {word})"
        a, b = rng.sample(range(1 << min(8, index)), 2)
        x = f"(_ bv{a} {index})"
        y = f"(_ bv{b} {index})"
        val = f"(_ bv{rng.randrange(1, 1 << width)} {width})"
        flag = str(bool(i % 2)).lower()
        decls = f"""(declare-const ram {array})(declare-const out {array})
(declare-const i {addr})(declare-const j {addr})(declare-const flag Bool)
(declare-fun fetch ({addr} Bool) {word})(declare-fun next ({addr}) {addr})"""
        facts = [f"(= i {x})", "(= i j)", f"(= flag {flag})", f"(= (next i) {y})",
                 f"(= (select ram i) {val})", "(= (fetch j flag) (select ram j))",
                 "(= (fetch i flag) (fetch j flag))",
                 "(= out (store ram (next j) (fetch i flag)))",
                 "(distinct ram out)"]
        terms = ["ram", "out", "(ite flag out ram)", "(next j)", f"(next {y})",
                 f"(fetch {x} {flag})", "(fetch (next i) (not flag))",
                 "(select (store out j (select ram i)) (next i))",
                 "(= (store ram (next i) (select out (next j))) out)",
                 f"(store (store out {x} {val}) i (select ram {y}))",
                 f"(= ram (store ram {y} {val}))"]
        yield "QF_AUFBV", "", decls, facts, terms


def check_models(program, count, z3):
    inputs = list(problems(random.Random(3121), count))
    scripts = []
    for logic, sorts, declarations, facts, terms in inputs:
        script = [f"(set-logic {logic})", "(set-option :produce-models true)", sorts, declarations]
        script += [f"(assert {fact})" for fact in facts[:-1]]
        script += [f"(check-sat-assuming ({facts[-1]}))", "(get-model)",
                   "(get-value (" + " ".join(facts + terms) + "))", "(get-model)"]
        scripts.append("\n".join(script))
    for flags in ([], ["--incremental", "--simplify"]):
        result = parse(execute([program, *flags], "\n(reset)\n".join(scripts)))
        assert len(result) == 4 * len(inputs)
        checks = []
        for i, (_, sorts, declarations, facts, terms) in enumerate(inputs):
            answer, model, pairs, again = result[4*i:4*i+4]
            assert answer == "sat" and model == again, (i, model, again)
            assert [d[1] for d in model] == [d[1] for d in parse(declarations)]
            assert [pair[0] for pair in pairs] == parse("\n".join(facts + terms))
            assert all(v == "true" for _, v in pairs[:len(facts)]), (i, pairs)
            if logic == "QF_ABV":
                # Array-only definitions, including constant arrays, should
                # be valid input to a fresh native solver.
                query = ["(set-logic QF_ABV)", sorts, *map(sexpr, model),
                         "(assert (not (and " + " ".join(facts) + ")))", "(check-sat)"]
                assert execute([program, *flags], "\n".join(query)) == "unsat\n"
            checks.append(replay(sorts, model, pairs, facts))
        if z3:
            replies = execute(["z3", "-in"], "\n".join(checks)).splitlines()
            assert len(replies) == 2 * len(checks)
            for i, query in enumerate(checks):
                assert replies[2*i:2*i+2] == ["sat", "unsat"], (i, query)
            # A changed value must permit a counterexample.
            bad = checks[0].replace("(distinct x y)", "(= x y)", 1)
            assert execute(["z3", "-in"], bad).split() == ["sat", "sat"]
    print(f"PASS {len(inputs)} theory models per mode" + (" with independent Z3 replay" if z3 else ""))


def lifetime_checks(program):
    # A table resize inside a pushed scope must preserve the bucket order
    # used for undo. Reuse vacated IDs for different operations and widths.
    script = ["""(set-logic QF_AUFBV)(set-option :produce-models true)
(define-sort A () (Array (_ BitVec 8) (_ BitVec 8)))
(declare-const a A)(check-sat)(get-model)
(declare-const x (_ BitVec 8))(assert (= x #x03))
(declare-fun f ((_ BitVec 8)) (_ BitVec 8))
(assert (= (f x) #x2a))(assert (= (select a x) (f x)))
(push 3)"""]
    script.extend(f"(declare-const t{i} (_ BitVec 129))" for i in range(512))
    script += ["""(assert (= t511 (_ bv1 129)))(check-sat)
(get-value ((bvadd t511 t511)))(pop 1)
(declare-const t511 Bool)(assert t511)(check-sat)(pop 2)"""]
    for i in range(40):
        script.append(f"""(check-sat-assuming ((= (f #x04) #x{i:02x})))
(get-value ((f #x04) (select (store a #x04 (f #x04)) x)))
(get-value (((_ zero_extend 121) (f #x04))))
(get-value ((bvnot (f #x04))))""")
    script.append("(check-sat)(get-value ((f #x04) (f x) (select a x)))")
    replies = parse(execute([program, "--incremental", "--simplify"], "\n".join(script)))
    assert replies[0] == "sat" and replies[2] == replies[4] == "sat"
    assert sexpr(replies[1][0][-1]) == "((as const (Array (_ BitVec 8) (_ BitVec 8))) #b00000000)"
    assert replies[3][0][1] == "#b" + format(2, "0129b")
    for i in range(40):
        answer, simple, wide, flipped = replies[5+4*i:9+4*i]
        assert answer == "sat"
        assert [v for _, v in simple] == [f"#b{i:08b}", "#b00101010"]
        assert wide[0][1] == f"#b{i:0129b}"
        assert flipped[0][1] == f"#b{255-i:08b}"
    assert replies[-2] == "sat"
    assert [v for _, v in replies[-1]] == ["#b00000000", "#b00101010", "#b00101010"]


def sessions(program):
    example = (EXAMPLES / "models.smt2").read_text()
    reply = parse(execute([program, "--incremental"], example))
    assert reply[0] == reply[3] == "sat"
    assert [v for _, v in reply[2]] == ["#b00000111", "#b00000000", "#b00101010", "true"]
    assert reply[4][0][1] == "#b00000000"
    script = """(set-logic QF_UFBV)(set-option :produce-models true)
(declare-fun f ((_ BitVec 2)) (_ BitVec 2))
(check-sat)(get-value ((f #b01)))
(push 1)(assert (= (f #b01) #b10))
(check-sat-assuming ((= (f #b10) #b11)))
(get-value ((f (f #b01)) (f #b10)))
(check-sat)(get-value ((f #b10)))(pop 1)
(check-sat)(get-value ((f #b01)))
(check-sat-assuming ((= (f #b01) #b11)))(reset-assertions)
(declare-fun f (Bool) Bool)(check-sat)(get-value ((f true)))"""
    reply = parse(execute([program, "--incremental", "--simplify"], script))
    assert [v for r in reply if isinstance(r, list) for _, v in r] == [
        "#b00", "#b11", "#b11", "#b00", "#b00", "false"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program")
    parser.add_argument("--cases", type=int, default=24)
    parser.add_argument("--z3", action="store_true")
    args = parser.parse_args()
    lifetime_checks(args.program)
    sessions(args.program)
    check_models(args.program, args.cases, args.z3)
