"""Independently check the original multiplication query and faulty variants."""
import argparse
import hashlib
from pathlib import Path
import tempfile

from fetch import digest
from holdout import ROOT, require
from holdout_run import save
from run import source_digest
from timed import local, setup
from timed_models import constraints, prepare
from word_study import selection


def variants(source):
    _, base, _ = prepare(source, "unsat")
    # The original assertions fix each of these guards to true. Break
    # one route at a time, leaving all other equations in place.
    for name, guard in (
        ("low", b"(= c-3-in-1-loc (_ bv3 5))"),
        ("high", b"(= c-4-in-0-loc (_ bv3 5))"),
        ("load", b"(= c-3-in-0-loc (bvadd c-1-loc (_ bv1 5)))"),
    ):
        original = b"(=> " + guard + b" "
        require(base.count(original) == 1, name)
        yield name, base.replace(original, b"(=> (not " + guard + b") ") + b"(check-sat)\n"
    product = b"(bvmul symbolic-c-3-in-0 symbolic-c-3-in-1)"
    require(base.count(product) == 1, "product")
    yield "increment", base.replace(product, b"(bvadd (_ bv1 32) " + product + b")") + b"(check-sat)\n"


def check(output):
    require(not output.exists(), "use a fresh output file")
    commands = setup(True)
    case, = [c for c in selection("focus", "residual") if c["family"] == "Buchwald"]
    path = ROOT / (case["sha256"] + ".smt2")
    require(digest(path) == case["sha256"], "source changed")

    def run(mode, script):
        m, out, err, late = local([*commands[mode], script], 15)
        require(not late and not err and not m["exit"], (mode, m, err[:120]))
        return out

    require(run("bitwuzla", path) == b"unsat", "original")
    rows = {}
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "variant.smt2"
        for label, content in variants(path.read_bytes()):
            query, base, declarations = prepare(content, "sat")
            script.write_bytes(query)
            fixed = constraints(run("simplify", script), declarations)
            script.write_bytes(base + fixed + b"(check-sat)\n")
            require(run("z3", script) == b"sat", label)
            rows[label] = dict(query=hashlib.sha256(query).hexdigest(), fixed=digest(script),
                               inputs=len(declarations), replay="sat")
    save(output, dict(sources=source_digest(), runner=digest(Path(__file__)), original=case["sha256"],
                      reference="unsat", tools={k: digest(commands[k][0]) for k in ("bitwuzla", "simplify", "z3")}),
         rows=rows)
    print("Bitwuzla confirmed the original and Z3 confirmed", len(rows), "counterexamples")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    check(parser.parse_args().output)
