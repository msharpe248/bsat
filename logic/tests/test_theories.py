"""Seeded grammar fuzzing and direct tests of the native theory frontend."""
import argparse
from pathlib import Path
import random
import subprocess

from test_namespaces import compare as compare_namespaces
from test_channels import compare as compare_channels, error_reply
from test_order import compare as compare_order
from test_info import compare as compare_info
from test_explanations import verify as verify_explanations
from test_conflicts import verify as verify_conflicts
from test_recovery import verify as verify_recovery
from test_assignments import compare as compare_assignments
from test_command_names import sequences
from test_model_names import array_pairs, model_pairs
from test_inline_names import chains

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
WORD = "(_ BitVec 2)"
ARRAY = f"(Array {WORD} {WORD})"


def run(command, text, answers, error=None):
    p = subprocess.run(command, text=True, input=text, capture_output=True, timeout=90)
    if error:
        reply = error_reply(p.stderr)
        if (p.returncode != 1 or error not in p.stderr or p.stderr.count("\n") != 1 or
                not p.stdout.endswith(reply) or p.stdout[:-len(reply)].split() != answers):
            raise AssertionError((text, p))
    elif p.returncode or p.stderr or p.stdout.split() != answers:
        actual = p.stdout.split()
        i = next((i for i, (a, b) in enumerate(zip(actual, answers)) if a != b),
                 min(len(actual), len(answers)))
        raise AssertionError((command, i, actual[i:i+6], answers[i:i+6], p.stderr[:500]))


def expression(rng, depth, x):
    if depth == 0 or rng.randrange(4) == 0:
        v = rng.randrange(16)
        return rng.choice([("|x y|", x), (f"#x{v:x}", v), (f"(_ bv{v} 4)", v)])
    a, x1 = expression(rng, depth - 1, x)
    b, x2 = expression(rng, depth - 1, x)
    op, v = rng.choice([("bvadd", x1+x2), ("bvsub", x1-x2), ("bvmul", x1*x2),
                        ("bvxor", x1^x2), ("bvand", x1&x2), ("bvor", x1|x2)])
    sep = rng.choice([" ", "  ", "\n", "\t", " ; () ignored\r\n"])
    return f"({op}{sep}{a} {b})", v & 15


def grammar(rng, i):
    x = rng.randrange(16)
    term, value = expression(rng, rng.randrange(1, 6), x)
    script = f"""(set-logic QF_BV)
(declare-const |x y| (_ BitVec 4))
(assert (= |x y| #x{x:x}))
(assert (let ((v {term})) (= v #x{value ^ (i % 2):x})))
(check-sat)"""
    return script, ["unsat" if i % 2 else "sat"]


def uf(rng, i):
    # Exhaust all interpretations of a unary function on a two-element
    # word domain. The result is allowed to be non-injective.
    x, y = rng.randrange(2), rng.randrange(2)
    depth = rng.randrange(1, 6)
    term = "x"
    for _ in range(depth):
        term = f"(f {term})"
    def possible(a, b):
        v = x
        for _ in range(depth):
            v = (a, b)[v]
        return v == y and (a != b or i % 2)
    sat = any(possible(a, b) for a in range(2) for b in range(2))
    return f"""(set-logic QF_UFBV)
(declare-fun f ((_ BitVec 1)) (_ BitVec 1))
(declare-const x (_ BitVec 1))
(assert (= x #b{x}))
(assert (or (= {term} #b{y}) false))
(assert (or (distinct (f #b0) (f #b1)) {'true' if i % 2 else 'false'}))
(check-sat)""", ["sat" if sat else "unsat"]


def arrays(rng, i):
    x, y, v, w = (rng.randrange(4) for _ in range(4))
    flag = bool(i % 2)
    changes = x == y and v != w and flag
    # Two writes commute exactly when addresses differ or values agree.
    return f"""(set-logic QF_ABV)
(declare-const a {ARRAY})(declare-const i {WORD})(declare-const j {WORD})
(declare-const p Bool)
(assert (= i #b{x:02b}))(assert (= j #b{y:02b}))
(assert (= p {str(flag).lower()}))
(define-fun b () {ARRAY} (store (store a i #b{v:02b}) j #b{w:02b}))
(define-fun c () {ARRAY} (store (store a j #b{w:02b}) i #b{v:02b}))
(push 1)(assert (distinct b (ite p c b)))(check-sat)(pop 1)
(assert (= b (ite p c b)))(check-sat)""", (["sat", "unsat"] if changes else ["unsat", "sat"])


def cases(rng, count):
    yield "(assert (and (! true :named a) a))(check-sat)(assert (not a))(check-sat)", ["sat", "unsat"]
    yield from chains()
    yield from sequences()
    for name in ["arrays", "congruence"]:
        yield (EXAMPLES / (name + ".smt2")).read_text(), ["sat", "unsat", "unsat", "sat"]
    yield f"""(set-logic QF_AUFBV)
(declare-const a {ARRAY})(declare-const b {ARRAY})(declare-const i {WORD})
(declare-fun f ({WORD} Bool) {WORD})
(assert (= a b))(check-sat)
(check-sat-assuming ((distinct (f (select a i) true) (f (select b i) true))))
(check-sat-assuming ((distinct (f (select a i) false) (f (select b i) true))))
(check-sat)""", ["sat", "unsat", "sat", "sat"]
    yield """(set-logic QF_UF)(declare-sort T 0)
(declare-const x T)(declare-const y T)(declare-const z T)(declare-fun f (T) T)
(assert (or (= x y) (= x z)))(assert (distinct (f x) (f y)))(check-sat)
(push 1)(assert (distinct (f x) (f z)))(check-sat)(pop 1)
(assert (= (ite (= x z) x y) z))(check-sat)""", ["sat", "unsat", "sat"]
    yield """(set-logic QF_ABV)
(define-sort Bit () (_ BitVec 1))
(declare-const a (Array Bit Bit))(declare-const b (Array Bit Bit))
(assert (distinct a b))(check-sat)
(assert (= (select a #b0) (select b #b0)))(check-sat)
(assert (= (select a #b1) (select b #b1)))(check-sat)""", ["sat", "sat", "unsat"]
    for i in range(count):
        for generator in [grammar, uf, arrays]:
            yield generator(rng, i)


def local(program):
    for text, error in [
        ("(set-logic QF_UF)(declare-sort T 0)(declare-sort U 0)(declare-const x T)"
         "(declare-const y U)(assert (= x y))", "sort"),
        ("(set-logic QF_UFBV)(declare-sort T 0)(declare-const x T)(assert (= x #x00000000))", "sort"),
        ("(set-logic QF_UF)(declare-sort T 0)(declare-fun f (T) Bool)(assert (f true))", "sort"),
        ("(set-logic QF_ABV)(assert (= (select #x1 #x2) #x0))", "sort"),
        (f"(set-logic QF_ABV)(declare-const a {ARRAY})(assert (= a (store a #b0 #b00)))", "sort"),
        (f"(set-logic QF_ABV)(declare-const a {ARRAY})(assert (= a #b0))", "sort"),
        ("(set-logic QF_UF)(push 1)(declare-sort T 0)(pop 1)(declare-const x T)", "unsupported"),
        ("(assert (! (let ((a true)) (! a :named b)) :named c))", "unsupported"),
        ("(assert (and a (! true :named a)))", "symbol"),
        ("(assert (= (bvredand true) #b1))", "sort"),
        ("(assert (= (bvite #b00 #b1 #b1) #b1))", "sort"),
        ("(assert (= (concat #b0) #b0))", "arity"),
    ]:
        run([program], text, [], error)
    rng = random.Random(107)
    for i in range(16):
        term, _ = expression(rng, 4, 3)
        preamble = "(declare-const |x y| (_ BitVec 4))"
        run([program], f"{preamble}(assert (= {term} #b1))", [], "sort")
        run([program], f"{preamble}(assert (= {term} #x3)", [], "syntax")
    run([program, "--incremental"], """(set-logic QF_UF)
(push 2)(declare-sort T 0)(declare-const v T)(declare-fun f (T) T)
(assert (distinct (f v) v))(check-sat)(pop 1)
(declare-sort T 0)(declare-const v T)(declare-fun f (T) Bool)
(assert (f v))(check-sat)(pop 1)(check-sat)""", ["sat", "sat", "sat"])
    run([program], """(set-info :smt-lib-version 2.5)
(define-sort W () (_ BitVec 4))(define-fun twice ((x W)) W (bvadd x x))
(assert (and (! (= (concat #b1 #b0 #b01) #x9) :named ok)
 (= (bvredxor #x7) (bvredor #x1) (bvredand #xf) #b1)
 (= (bvite #b0 #x0 #x4) (twice #x2))))
(check-sat)(assert (not ok))(check-sat)""", ["sat", "unsat"])
    run([program, "--simplify"], """(declare-const a (_ BitVec 8))
(declare-const b (_ BitVec 8))(declare-const c (_ BitVec 8))
(check-sat-assuming ((distinct (bvmul a (bvadd b c)) (bvadd (bvmul c a) (bvmul a b)))))
(check-sat-assuming ((distinct (bvmul a (bvmul b c)) (bvmul (bvmul c a) b))))
(check-sat-assuming ((distinct (bvmul a (bvmul b c)) (bvmul (bvmul b a) b))))
(reset)(set-option :produce-models true)(declare-const x (_ BitVec 256))
(assert (= (bvmul x (_ bv2 256)) (_ bv4 256)))(check-sat)(get-value (x))
(assert (= x (_ bv3 256)))(check-sat)""", ["unsat", "unsat", "sat", "sat", "((x", "#b" + "0"*254 + "10))", "unsat"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program")
    parser.add_argument("--cases", type=int, default=64)
    parser.add_argument("--seed", type=int, default=47291)
    parser.add_argument("--z3", action="store_true")
    args = parser.parse_args()
    local(args.program)
    scripts, answers = zip(*cases(random.Random(args.seed), args.cases))
    text = "\n(reset)\n".join(scripts) + "\n"
    answers = [answer for group in answers for answer in group]
    run([args.program], text, answers)
    run([args.program, "--incremental", "--simplify"], text, answers)
    if args.z3:
        run(["z3", "-in"], text, answers)
    print(f"PASS {len(scripts)} native scripts with {len(answers)} answers, seed {args.seed}")

    scripts, replies = zip(*model_pairs(), *array_pairs())
    text = "\n(reset)\n".join(scripts) + "\n"
    tokens = "\n".join(replies).split()
    run([args.program], text, tokens)
    run([args.program, "--incremental", "--simplify"], text, tokens)
    if args.z3:
        scripts, replies = zip(*model_pairs(), *array_pairs(expand=True))
        run(["z3", "-in"], "\n(reset)\n".join(scripts) + "\n", "\n".join(replies).split())
    print(f"PASS {len(scripts)} model transitions including all value replies")
    compare_assignments(args.program, args.z3)
    verify_explanations(args.program, args.z3)
    verify_conflicts(args.program, args.z3)
    verify_recovery(run, args.program, args.z3)
    compare_info(run, args.program, args.z3)
    compare_order(run, args.program, args.z3)
    compare_namespaces(run, args.program, args.z3)
    compare_channels(args.program, args.z3)
