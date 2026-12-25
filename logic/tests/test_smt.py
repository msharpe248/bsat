"""Black-box CLI tests. Only the Python standard library is required."""

import os
from pathlib import Path
import random
import select
import subprocess
import sys
import tempfile

from wide_cases import check_words
from test_namespaces import check as check_namespaces
from test_channels import check as check_channels, error_reply
from test_order import check as check_order
from test_info import check as check_info
from test_explanations import check as check_explanations
from test_assignments import check as check_assignments
from test_command_inventory import check as check_inventory
from test_command_names import check as check_command_names
from test_model_names import check as check_model_names
from test_inline_names import check as check_inline_names

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def run(script, *args, error=None, output=None):
    result = subprocess.run(
        [PROGRAM, *args], input=script, text=True, capture_output=True, timeout=20
    )
    if error is None:
        ok = result.returncode == 0 and not result.stderr
    else:
        ok = result.returncode == 1 and error in result.stderr and result.stderr.count("\n") == 1
        reply = error_reply(result.stderr)
        output = (output or "") + reply
    if not ok or (output is not None and output != result.stdout):
        raise AssertionError((script[:400], args, result.returncode, result.stdout, result.stderr))
    return result.stdout


def examples():
    for name, expected in (
        ("assumptions", "sat\n((x #b0110) (even true))\nunsat\nsat\nsat\n((x true))\n"),
        ("closed-label", "sat\n((x #b0010) (next #b0011))\nunsat\n"),
        ("gray", "sat\n((x #b111) (next #b000) (change #b100) ((bvand change #b011) #b000))\nunsat\n"),
        ("proof", "unsat\n"),
        ("unit-chain", "unsat\nsat\n((a false) (b false) (c false))\n"),
        ("metadata", "sat\n"),
        ("carry", f"sat\n((x #b{'1' * 64}) (carry #b1) (low #b{'0' * 64}))\nunsat\n"),
        ("shift", "sat\n((distance #b0001) (logical #b0100) (arithmetic #b1100))\nunsat\n"),
        ("division", "sat\n((x #b1001) (q #b1110) (r #b1111) (m #b0010))\nunsat\n"),
        ("overflow", "sat\n((x #b11111111) ((bvadd x #x01) #b00000000))\nunsat\n"),
        ("scopes", "sat\n((local true) (remote false))\nunsat\nsat\n((local false) (remote true))\n"),
    ):
        path = EXAMPLES / (name + ".smt2")
        run("", path, output=expected)
        run(path.read_text(), "-", output=expected)
    run("", EXAMPLES / "expanded-label.smt2", error="enclosing let", output="")
    run("", "--expand-let-names", EXAMPLES / "expanded-label.smt2", output="sat\n((x #b0010) (sum #b0101))\n")
    run("; empty script", output="")
    run("(check-sat)(exit)(assert false)(check-sat)", output="sat\n")
    run(r'''
        (set-info :smt-lib-version 2.7)
        (set-info :license "a\path ; () | ""quoted""")
        (set-info :source "line one
        line two")
        (set-option :produce-models true)
        (set-info :status unsat)(check-sat)
        (set-info :status sat)(get-value (true))
        (assert false)(check-sat)
    ''', output="sat\n((true true))\nunsat\n")
    run("(check-sat)(push 1)(assert false)(check-sat)(pop 1)(check-sat)", "--cnf-stats",
        output="variables 1 clauses 2\nvariables 2 clauses 5\nvariables 1 clauses 2\n")
    run("(set-option :produce-models true)(check-sat)(get-model)", "--cnf-stats",
        output="variables 1 clauses 2\n", error="state")


def interactive():
    # Waiting for a newline or for a subsequent command here would deadlock a client.
    child = subprocess.Popen([PROGRAM], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        for command, reply in [
            (b"(get-info :name)", b'(:name "BSAT")\n'),
            (b"(set-option :print-success true)", b"success\n"),
            (b"(check-sat)", b"sat\n"),
            (b"(assert false)", b"success\n"),
            (b"(check-sat)", b"unsat\n"),
            (b"(get-info :status)", b"(:status unsat)\n"),
            (b"(get-info :future-flag)", b"unsupported\n"),
        ]:
            child.stdin.write(command)
            child.stdin.flush()
            if not select.select([child.stdout], [], [], 10)[0] or os.read(child.stdout.fileno(), 32) != reply:
                raise AssertionError("missing interactive response")
        child.stdin.write(b"(exit)")
        child.stdin.flush()
        if child.wait(timeout=10) or child.stdout.read() != b"success\n":
            raise AssertionError("interactive exit failed")
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
        child.stdin.close()
        child.stdout.close()


def named_terms():
    # Local scope alone is fine. A closed label may introduce its own
    # inner binding, shadow an outer local, and use declared constants.
    closed = ("(declare-const x Bool)"
              "(assert (let ((p (! x :named right)) (q true)) "
              "(and p (! (let ((q true)) q) :named inner) (! (not false) :named |ok now|))))"
              "(assert (not (and x right inner |ok now|)))(check-sat)")
    # The RHS for b reads the declaration, while the labelled body
    # sees the new value of a. Later references read the saved terms.
    expanded = ("(set-option :produce-models true)(declare-const a (_ BitVec 4))"
                "(assert (= a #x2))(push 1)"
                "(assert (let ((a #x3)(b a)) (= (! (bvadd a b) :named saved) #x5)))"
                "(check-sat)(get-value (a saved))(assert (distinct saved #x5))(check-sat)"
                "(pop 1)(declare-const saved Bool)(assert saved)(check-sat)")
    for flags in ((), ("--simplify",), ("--incremental",), ("--simplify", "--incremental")):
        run(closed, *flags, output="unsat\n")
        run(expanded, *flags, error="enclosing let")
        run(expanded, "--expand-let-names", *flags,
            output="sat\n((a #b0010) (saved #b0101))\nunsat\nsat\n")
    run("(assert (let ((p true)) (! (as p Bool) :named tag)))", error="enclosing let")
    run("(assert (let ((p false)) (! (or true p) :named tag)))", error="enclosing let")
    run("(assert (let ((p true)) (! (let ((p p)) p) :named tag)))", error="enclosing let")
    run("(assert (let ((p true)) (! (and (! true :named j) p) :named k)))", error="enclosing let")
    run("(assert (! (let ((p true)) (! p :named j)) :named k))", error="enclosing let")
    run("(assert (let ((p true)) (and (! true :named tag) p)))(assert tag)(check-sat)", output="sat\n")
    run("(assert (let ((p true)) (and (! p :named tag) (! p :named tag))))",
        "--expand-let-names", error="duplicate name")
    run("(assert (let ((p true)) (! p :named tag)))(assert p)", "--expand-let-names", error="undeclared")
    run("(assert (let ((p true)) (! p :named tag)))(reset-assertions)(assert tag)",
        "--expand-let-names", error="undeclared")
    run("(assert (let ((p true)) (! p :named tag)))(reset)"
        "(assert (let ((p false)) (! p :named tag)))(check-sat)", "--expand-let-names", output="unsat\n")
    # Force multiple name-table reallocations while a label is open.
    many = " ".join(f"(p{i} true)" for i in range(150))
    run(f"(assert (let ((p false)) (! (let ({many}) p149) :named t)))(assert (not t))(check-sat)",
        output="unsat\n")
    run(f"(assert (let ((p true)) (! (let ({many}) p) :named t)))", error="enclosing let")


def semantics():
    run("(get-option :produce-models)(set-option :produce-models true)"
        "(define-const x (_ BitVec 8) (bvadd #x01 #x02))(check-sat)"
        "(get-option :produce-models)(get-value (x))(reset)(get-option :produce-models)",
        output="false\nsat\ntrue\n((x #b00000011))\nfalse\n")
    run('(echo "a""b")', output='"a""b"\n')
    run("(declare-const x Bool)(assert (! x :named fact))(assert (not fact))(check-sat)",
        output="unsat\n")
    run("(define-fun f ((x Bool)) Bool (not x))(assert ((as f Bool) false))(check-sat)",
        output="sat\n")
    run("(assert (= ((as (_ extract 1 0) (_ BitVec 2)) #xf) (as (_ bv3 2) (_ BitVec 2))))"
        "(check-sat)", output="sat\n")
    run("(declare-const x Bool)(assert x)(check-sat)", "--max-wires", "1", output="unknown\n")
    run("(check-sat)", "--sat-ms", "1000", output="sat\n")
    for flags in ((), ("--simplify",), ("--incremental",), ("--simplify", "--incremental")):
        run("(set-option :produce-models true)(declare-const x (_ BitVec 8))"
            "(check-sat-assuming ((= x #x03)))(get-value (x))"
            "(check-sat-assuming ((distinct x x)))(check-sat-assuming ())"
            "(reset-assertions)(declare-const x Bool)(assert (as x Bool))(check-sat)"
            "(get-value (x))(reset)(set-logic QF_UF)(assert false)(check-sat)",
            *flags, output="sat\n((x #b00000011))\nunsat\nsat\nsat\n((x true))\nunsat\n")
        run("(declare-const x (_ BitVec 65))(assert (= x x))(check-sat)", *flags, output="sat\n")
    with tempfile.TemporaryDirectory() as folder:
        cnf, drat = Path(folder) / "query.cnf", Path(folder) / "proof.drat"
        run("(check-sat)", "--proof", cnf, drat, output="sat\n")
        if cnf.exists() or drat.exists():
            raise AssertionError("SAT should not export UNSAT artifacts")
        run("(assert false)(check-sat)", "--proof", cnf, drat, output="unsat\n")
        if "p cnf" not in cnf.read_text() or not drat.read_bytes():
            raise AssertionError("missing proof artifacts")
        run("(assert false)(check-sat)", "--proof", cnf, drat, error="export", output="")
    run("""
        (set-option :produce-models true)
        (push 1)
        (define-fun unused () (_ BitVec 16384) ((_ repeat 16384) #b1))
        (pop 1)
        (check-sat)
        (get-model)
        (get-value (((_ extract 64 63) (_ bv18446744073709551616 65))))
        (get-value (((_ extract 64 63) (_ bv18446744073709551616 65))))
    """, output="sat\n()\n" + "((((_ extract 64 63) (_ bv18446744073709551616 65)) #b10))\n" * 2)
    run("""
        (assert (= ((_ rotate_left 18446744073709551617) #x9) #x3))
        (assert (= ((_ rotate_right 4) #x9) #x9))
        (assert (= ((_ zero_extend 0) #b1) ((_ sign_extend 0) #b1) ((_ repeat 1) #b1)))
        (check-sat)
    """, output="sat\n")
    run("""
        (set-logic QF_BV)
        (set-option :produce-models true)
        (declare-const flag Bool)
        (define-fun add ((x (_ BitVec 4)) (y (_ BitVec 4))) (_ BitVec 4) (bvadd x y))
        (define-fun wraps ((a (_ BitVec 4))) Bool (and flag (bvult (add a #x1) a)))
        (define-fun first ((a Bool) (b Bool)) Bool a)
        (define-fun captured ((ignored Bool)) Bool flag)
        (define-fun swap ((x Bool) (y Bool)) Bool (let ((x y) (y x)) (and x (not y))))
        (assert (let ((flag false)) (wraps #xf)))
        (assert (and (first true false) (captured false) (swap false true)))
        (check-sat)
        (get-value (flag (wraps #x1) (add #x8 #x9)))
        (assert (wraps #x2))
        (check-sat)
    """, output="sat\n((flag true) ((wraps #x1) false) ((add #x8 #x9) #b0001))\nunsat\n")
    run("""
        (declare-const |a| Bool)
        (assert a)
        (assert (=> false true false)) ; right associative
        (assert (= a true (xor true true true)))
        (assert (not (distinct true false true)))
        (assert (distinct #x1 #x2 #x3))
        (assert (not (distinct #x1 #x2 #x1)))
        (assert (= (bvadd #xF #b0001 (_ bv3 4)) #x3))
        (assert (= (bvadd (_ bv18446744073709551615 64) (_ bv1 64)) (_ bv0 64)))
        (assert (let ((a false) (b a)) (let ((a b) (b a)) (and a (not b)))))
        (check-sat)
        (assert (or false false false))
        (check-sat)
    """, output="sat\nunsat\n")
    run("""
        (set-option :produce-models true)
        (declare-const |a ; (b)| Bool)
        (declare-const z (_ BitVec 3))
        (assert |a ; (b)|)
        (check-sat)
        (get-value (z (bvadd z #b001) (ite |a ; (b)| #b1 #b0)))
        (get-value ((not |a ; (b)|) z))
        (get-model)
    """, output="""sat
((z #b000) ((bvadd z #b001) #b001) ((ite |a ; (b)| #b1 #b0) #b1))
(((not |a ; (b)|) false) (z #b000))
(
  (define-fun |a ; (b)| () Bool true)
  (define-fun z () (_ BitVec 3) #b000))
""")
    run("""
        (push 2)(declare-const x Bool)(assert x)(check-sat)
        (pop 1)(declare-const x (_ BitVec 8))(assert (= x #x03))
        (push 2)(assert false)(check-sat)(pop 2)(check-sat)
        (pop 1)(declare-const x Bool)(assert (not x))(check-sat)
    """, output="sat\nunsat\nsat\nsat\n")
    # Replay printed model definitions as source in another process.
    model = run("""(set-option :produce-models true)
        (declare-const x (_ BitVec 8))
        (assert (bvult (bvadd x #x01) x))(check-sat)(get-model)""")
    definitions = model.split("\n", 1)[1].strip()[1:-1]
    run(definitions + "(assert (distinct x #xff))(check-sat)", output="unsat\n")


def invalid():
    cases = [
        (")", "syntax"), ("()", "syntax"), ("((assert) false)", "syntax"),
        ("(assert true", "syntax"), ("(assert ())", "syntax"), ("(assert #b)", "syntax"),
        ("(assert #b02)", "syntax"), ("(assert #xfg)", "syntax"),
        ("(assert |broken)", "syntax"), ("(assert |a\\b|)", "syntax"),
        ("(declare-const 2a Bool)", "syntax"), ("(declare-const let Bool)", "syntax"),
        ("(assert a\x00b)", "syntax"), ("(assert (not))", "arity"),
        ("(assert (and true))", "arity"), ("(assert (ite true true))", "arity"),
        ("(check-sat true)", "arity"), ("(assert #b1)", "sort"),
        ("(assert (and true #b1))", "sort"), ("(assert (= #x0 #b0))", "sort"),
        ("(assert (ite #b1 true false))", "sort"), ("(assert (ite true true #b0))", "sort"),
        ("(assert (bvult #x0 #b0))", "sort"), ("(assert (bvadd true true))", "sort"),
        ("(declare-const a (_ BitVec 0))", "sort"), ("(declare-const a (_ BitVec 01))", "syntax"),
        ("(declare-const a (_ BitVec (x)))", "syntax"),
        ("(declare-const a (_ BitVec 4294967296))", "unsupported"),
        ("(assert (_ bv16 4))", "sort"), ("(assert (_ bv01 4))", "syntax"),
        ("(assert (_ bv18446744073709551616 64))", "sort"),
        ("(assert (_ bv36893488147419103232 65))", "sort"),
        ("(assert (= #x00000000000000000 (_ bv0 64)))", "sort"),
        ("(assert (bvnot true))", "sort"), ("(assert (bvand #b1 #b10))", "sort"),
        ("(assert (bvxnor #b0 #b0 #b0))", "arity"), ("(assert (bvcomp #b0 #b0))", "sort"),
        ("(assert (concat true #b0))", "sort"),
        ("(assert ((_ extract 1 0) #b1))", "sort"),
        ("(assert ((_ extract 0 1) #b11))", "sort"),
        ("(assert ((_ extract 0 0) #b1 #b0))", "arity"),
        ("(assert ((_ extract (0) 0) #b1))", "syntax"),
        ("(assert ((_ extract 0 0) true))", "sort"),
        ("(assert (()))", "unsupported"),
        ("(assert ((_ repeat 0) #b1))", "sort"),
        ("(assert ((_ repeat 2147483648) #b11))", "unsupported"),
        ("(assert ((_ sign_extend 4294967295) #b1))", "unsupported"),
        ("(assert ((_ zero_extend 1 1) #b1))", "arity"),
        ("(assert ((_ rotate_left 00) #x1))", "syntax"),
        ("(assert ((_ rotate_right -1) #x1))", "syntax"),
        ("(set-logic QF_LIA)", "unsupported"), ("(set-logic QF_UF)(assert #b1)", "logic"),
        ("(set-logic QF_BV)(set-logic QF_BV)", "state"),
        ("(set-option bad true)", "syntax"), ("(set-option :produce-models 1)", "syntax"),
        ("(set-info :status)", "arity"), ("(set-info :source ())", "syntax"),
        ('(set-info :status "sat")', "syntax"), ("(set-info :status maybe)", "syntax"),
        ("(set-info :smt-lib-version 3.0)", "unsupported"),
        ("(set-info :other x)", "unsupported"), ('(set-info :notes "oops)', "syntax"),
        ('(assert "true")', "unsupported"), ('(declare-const "x" Bool)', "syntax"),
        ('(assert ("not" false))', "syntax"), ('(set-info :notes "a\0b")', "syntax"),
        ("(assert (bvsub #xff #x00))", "sort"), ("(unknown)", "unsupported"),
        ("(assert (bvsub #b0 #b1 #b0))", "arity"), ("(assert (bvneg true))", "sort"),
        ("(assert (bvslt #x1 #b1))", "sort"), ("(assert (bvuge #x0 #x1 #x2))", "arity"),
        ("(assert (bvashr #x1 #b0))", "sort"), ("(assert (bvshl true true))", "sort"),
        ("(assert (bvlshr #x1))", "arity"), ("(declare-const |bvsub| Bool)", "unsupported"),
        ("(assert (bvmul #x1))", "arity"), ("(assert (bvnego #b0 #b1))", "arity"),
        ("(assert (bvsmulo true true))", "sort"), ("(assert (bvsdivo #b1 #x1))", "sort"),
        ("(assert (bvsdiv #x1 #x2 #x3))", "arity"), ("(assert (bvurem #b1 true))", "sort"),
        ("(assert (bvsmod #b1 #x1))", "sort"),
        ("(declare-fun a (Bool) Bool)", "unsupported"),
        ("(assert x)", "symbol"), ("(declare-const x Bool)(declare-const |x| Bool)", "symbol"),
        ("(push 1)(declare-const y Bool)(pop 1)(assert y)", "symbol"),
        ("(define-fun a () Bool #x0)", "sort"), ("(define-fun a () Bool a)", "symbol"),
        ("(define-fun f ((x Bool) (x Bool)) Bool x)", "symbol"),
        ("(define-fun f ((x Bool)) Bool x)(assert f)", "arity"),
        ("(define-fun f ((x Bool)) Bool x)(assert (f true false))", "arity"),
        ("(define-fun f ((x Bool)) Bool x)(assert (f #b1))", "sort"),
        ("(define-fun f ((x Bool)) Bool x)(assert x)", "symbol"),
        ("(define-fun f ((x Bool)) Bool x)(assert (let ((f true)) (f false)))", "arity"),
        ("(define-fun f ((x Bool)) Bool (f x))", "unsupported"),
        ("(assert (let ((a true) (a false)) a))", "symbol"),
        ("(assert (let ((a true) (b a)) b))", "symbol"),
        ("(assert (let ((a true false)) a))", "syntax"), ("(assert (let () true))", "syntax"),
        ("(push 1)(pop 2)", "scope"), ("(push -1)", "syntax"),
        ("(check-sat-assuming true)", "syntax"), ("(check-sat-assuming (#b1))", "sort"),
        ("(define-const x Bool #x1)", "sort"), ("(define-const x Bool x)", "symbol"),
        ("(get-option :)", "syntax"), ("(declare-const define-const Bool)", "syntax"),
        ("(assert (! true :named a))(declare-const a Bool)", "symbol"),
        ("(push 1)(assert (! true :named a))(pop 1)(assert a)", "symbol"),
        ("(assert (! true :other a))", "unsupported"), ("(echo true)", "syntax"),
        ("(assert (as true (_ BitVec 1)))", "sort"),
        ("(assert ((as bvadd Bool) #x1 #x2))", "sort"),
        ("(assert (as #x0 (_ BitVec 4)))", "syntax"),
        ("(assert ((as not) true))", "arity"),
        ("(get-model)", "state"), ("(set-option :produce-models true)(get-value (x))", "state"),
    ]
    for script, kind in cases:
        run(script + "\n(check-sat)", error=f": {kind}:", output="")
    run(";comment\r\n(assert\n  missing)", error="<stdin>:3:3: symbol:", output="")
    pre = "(set-option :produce-models true)(check-sat)"
    for change in ["(assert true)", "(push 1)", "(declare-const a Bool)", "(push 1)(pop 1)"]:
        run(pre + change + "(get-model)", error=": state:", output="sat\n")
    run(pre + "(get-value (true missing))", error=": symbol:", output="sat\n")
    run(pre + "(assert false)(check-sat)(get-model)", error=": state:", output="sat\nunsat\n")
    return len(cases) + 7


def growth():
    # Adding a second equality should share the product or divider.
    script = (EXAMPLES / "growth.smt2").read_text()
    for width in (4, 8, 16, 32, 64):
        stats = run(script.replace("BitVec 8", f"BitVec {width}"), "--cnf-stats")
        product, repeated, quotient, both, shift = [
            tuple(map(int, line.split()[1::2])) for line in stats.splitlines()
        ]
        for first, second in [(product, repeated), (quotient, both)]:
            if not (second[0] <= first[0] + 2 * width and second[1] <= first[1] + 7 * width):
                raise AssertionError((width, first, second))
        if shift[0] >= product[0]:
            raise AssertionError((width, shift, product))
    run("(assert " + "(not " * 20000 + "true" + ")" * 20001 + "(check-sat)", output="sat\n")
    run("(assert " + "(not " * 20000, error="unclosed", output="")
    bindings = " ".join(f"(x{i} false)" for i in range(512))
    run("(declare-const x0 Bool)(assert x0)(assert (let (" + bindings +
        ") (not x0)))(assert x0)(check-sat)", output="sat\n")
    huge = "|" + "x" * 65536 + "|"
    run(f"(declare-const {huge} Bool)(assert {huge})(check-sat)", output="sat\n")
    # Repeated calls must preserve DAG sharing even during substitution.
    defs = ["(define-fun f0 ((x Bool)) Bool (not x))"]
    for i in range(1, 100):
        defs.append(f"(define-fun f{i} ((x Bool)) Bool (or (f{i-1} x) (f{i-1} x)))")
    run("".join(defs) + "(assert (f99 true))(check-sat)", output="unsat\n")


def histories():
    # Compare every answer in one incremental session to a new process with
    # only the active constraints. Include conflicting and restored scopes.
    rng = random.Random(1024)
    declarations = "(declare-const x (_ BitVec 4))(declare-const a Bool)"
    history, expected, active, marks = [declarations], [], [], []
    for _ in range(48):
        if marks and rng.randrange(3) == 0:
            history.append("(pop 1)")
            del active[marks.pop():]
        else:
            history.append("(push 1)")
            marks.append(len(active))
            term = rng.choice(["a", "(not a)", f"(bvult x #x{rng.randrange(16):x})",
                               f"(= x #x{rng.randrange(16):x})", "(bvult (bvadd x #x2) x)"])
            active.append(f"(assert {term})")
            history.append(active[-1])
        history.append("(check-sat)")
        expected.append(run(declarations + "".join(active) + "(check-sat)"))
    if set(expected) != {"sat\n", "unsat\n"}:
        raise AssertionError("history must exercise both outcomes")
    run("".join(history), output="".join(expected))
    for flags in [("--incremental",), ("--simplify",), ("--incremental", "--simplify")]:
        run("".join(history), *flags, output="".join(expected))


if __name__ == "__main__":
    PROGRAM = sys.argv[1]
    examples()
    interactive()
    named_terms()
    check_inline_names(run)
    check_command_names(run)
    check_model_names(run)
    check_assignments(run)
    check_explanations(run)
    check_inventory(run)
    check_info(run)
    check_order(run)
    check_channels(PROGRAM)
    check_namespaces(run)
    semantics()
    count = invalid()
    growth()
    histories()
    pairs = check_words(run)
    print(f"PASS: {pairs} Python integer comparisons of words and slices")
    print(f"PASS: SMT-LIB files, pipes, scopes, models, {count} errors, deep terms, 48 fresh comparisons")
