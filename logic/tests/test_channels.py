"""Check the session protocol, including scripts that request file access."""
import os
from pathlib import Path
import subprocess
from time import monotonic, sleep
from tempfile import TemporaryDirectory

REG = ":regular-output-channel"
DIAG = ":diagnostic-output-channel"
EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
ON = "(set-option :print-success true)"


def error_reply(diagnostic):
    return '(error "' + diagnostic.rstrip("\n").replace('"', '""') + '")\n'


def change(key, name):
    return f'(set-option {key} "' + name.replace('"', '""') + '")'


def check(program):
    program = Path(program).resolve()
    with TemporaryDirectory() as folder:
        root = Path(folder)
        flags = ["--output-dir", root]

        def run(script, *args, code=0):
            p = subprocess.run([program, *args], input=script, cwd=root, text=True,
                               capture_output=True, timeout=10)
            assert p.returncode == code, p
            return p.stdout, p.stderr

        # Driver failures precede the first command, so there is no reply.
        out, err = run("", "missing.smt2", code=1)
        assert not out and "missing.smt2" in err
        out, err = run("", "--output-dir", "missing", code=1)
        assert not out and "missing" in err
        out, err = run("", *flags, "--proof", "query", "proof", code=2)
        assert not out and "usage:" in err
        for key, default in [(REG, "stdout"), (DIAG, "stderr")]:
            get = f"(get-option {key})"
            script = ON + get + change(key, default) + change(key, "off") + get
            assert run(script) == (f'success\n"{default}"\nsuccess\nunsupported\n"{default}"\n', "")
            assert not (root / "off").exists()
            out, err = run(f"(set-option {key} stdout)(check-sat)", code=1)
            assert "expected a string" in err and out == error_reply(err)

        # An error is the final reply, even after a previously valid check.
        for bad in ["(assert x)(check-sat)", "(assert", '(echo "oops', "bad"]:
            out, err = run("(check-sat)\n" + bad, code=1)
            assert err.startswith("<stdin>:2:") and out == "sat\n" + error_reply(err)
        script = root / 'a"\nb.smt2'
        script.write_text("(assert x)")
        out, err = run("", script.name, code=1)
        assert err == 'a"\\x0ab.smt2:1:9: symbol: undeclared name\n' and out == error_reply(err)

        regular = root / 'a"b'
        regular.write_text("prefix\n")
        switch = change(REG, regular.name)
        queries = f"(get-option {REG})(get-option {DIAG})"
        assert run(ON + switch + queries + "(reset-assertions)" + change(REG, "stdout") +
                   switch + "(reset)" + queries, *flags) == ('success\nsuccess\n"stdout"\n"stderr"\n', "")
        assert regular.read_text() == 'prefix\nsuccess\n"a""b"\n"stderr"\nsuccess\nsuccess\n'

        assert run(change(REG, "echo") + '(echo "a""b")', *flags) == ("", "")
        assert (root / "echo").read_text() == '"a""b"\n'

        # Exercise every printer through the same transcript as the inventory test.
        inventory = (EXAMPLES / "command-inventory.smt2").read_text()
        models = ('(set-logic ALL)(set-option :produce-models true)(declare-sort T 0)'
                  '(declare-const x T)(declare-fun f (T) (_ BitVec 4))'
                  '(declare-const a (Array (_ BitVec 4) (_ BitVec 4)))'
                  '(assert (= (select a #x1) (f x)))(check-sat)')
        for i, (prefix, body, extra) in enumerate([
                ("", inventory.split("(reset)")[0], []),
                (models, "(get-model)(get-value (x (f x) a))", []),
                ("", "(check-sat)", ["--cnf-stats"])]):
            name = f"transcript{i}"
            expected, err = run(prefix + body, *extra)
            first, _ = run(prefix, *extra)
            assert not err and run(prefix + change(REG, name) + body, *flags, *extra) == (first, "")
            assert first + (root / name).read_text() == expected

        # Routing applies to profiles and scanner errors too. Full reset
        # restores both destinations, while assertion reset preserves them.
        redirect = change(REG, "results") + change(DIAG, "log")
        out, err = run(redirect + "(reset-assertions)" + queries + "(check-sat)\n(", *flags,
                       "--profile", code=1)
        assert not out and not err
        profile, message = (root / "log").read_text().splitlines(keepends=True)
        assert profile.startswith("search ") and "unclosed parenthesis" in message
        assert (root / "results").read_text() == '"results"\n"log"\nsat\n' + error_reply(message)
        out, err = run(redirect + "(reset)" + queries + "(pop 1)", *flags, code=1)
        assert "scope" in err and out == '"stdout"\n"stderr"\n' + error_reply(err)

        assert run("", *flags, EXAMPLES / "channels.smt2") == (
            'success\nsuccess\n"details.txt"\nsuccess\n', "")
        assert (root / "answers.txt").read_text() == "success\n" * 5 + "sat\n((x true))\n"
        assert (root / "details.txt").read_text() == ""

        # Observe the reply while the child's stdin and output file are
        # both open. Closing either would hide a missing per-command flush.
        with subprocess.Popen([program, *flags], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) as child:
            try:
                child.stdin.write(change(REG, "live") + "(check-sat)")
                child.stdin.flush()
                end = monotonic() + 10
                live = root / "live"
                while not live.exists() or live.read_text() != "sat\n":
                    assert child.poll() is None and monotonic() < end, "missing file reply"
                    sleep(0.01)
                child.stdin.write("\n(assert x)")
                child.stdin.flush()
                assert child.wait(timeout=10) == 1
                assert child.stdout.read() == ""
                message = child.stderr.read()
                assert "undeclared" in message and live.read_text() == "sat\n" + error_reply(message)
            finally:
                if child.poll() is None:
                    child.kill()

        # A failed replacement reports on the previous channels.
        (root / "link").symlink_to(regular)
        os.link(regular, root / "hard")
        os.mkfifo(root / "fifo")
        for name in ["", ".", "..", "../escape", str(root / "absolute"), "link", "hard", "fifo"]:
            out, err = run(change(REG, "safe") + change(REG, name), *flags, code=1)
            assert not out and "cannot open" in err
            assert (root / "safe").read_text().splitlines(keepends=True)[-1] == error_reply(err)
        source = change(REG, script.name) + "(check-sat)"
        script.write_text(source)
        out, err = run("", *flags, script, code=1)
        assert "cannot open" in err and out == error_reply(err) and script.read_text() == source
        assert run((change(REG, 'loop') + change(REG, "stdout")) * 2048 +
                   ON + change(REG, "loop") + "(exit)", *flags) == ("success\n", "")
        assert (root / "loop").read_text() == "success\nsuccess\n"
    print("PASS SMT-LIB error replies, channel switches, resets and file boundaries")


def compare(program, z3):
    """A client tracks each reply using only commands sent so far."""
    script = [ON, "(set-option :produce-models true)", "(set-logic QF_BV)",
              "(declare-const x Bool)"]
    console = ["success"] * len(script)
    expected = {}
    for i in range(64):
        name = f"reply-{i}"
        term = "x" if i % 2 else "(not x)"
        value = "true" if i % 2 else "false"
        script += [f"(check-sat-assuming ({term}))", change(REG, name), "(get-value (x))",
                   "(get-info :assertion-stack-levels)", change(REG, "stdout")]
        console += ["sat", "success"]
        expected[name] = f'success\n((x {value}))\n(:assertion-stack-levels 0)\n'
    commands = [[Path(program).resolve()], [Path(program).resolve(), "--incremental", "--simplify"]]
    if z3:
        commands.append(["z3", "-in"])
    for command in commands:
        with TemporaryDirectory() as folder:
            if command[0] != "z3":
                command += ["--output-dir", folder]
            result = subprocess.run(command, cwd=folder, input="\n".join(script) + "\n",
                                    capture_output=True, text=True, timeout=20)
            assert not result.returncode and not result.stderr and result.stdout.splitlines() == console, result
            assert {p.name: p.read_text() for p in Path(folder).iterdir()} == expected, command
    print("PASS 64 model queries with channel changes between check and value")
