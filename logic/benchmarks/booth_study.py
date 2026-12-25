"""Check the original unsigned product and three altered circuits on Linux."""
import argparse
import json
from pathlib import Path
import tempfile

from fetch import digest, references
from gate_study import PROFILE
from holdout import inputs, require
from holdout_run import SOLVER, save
from holdout_verify import CHECKER, TIME, model, setup, timed
from run import MEMORY, source_digest

SEARCH_MS = 3000
DEADLINE = 15


def mutations(text):
    text = text.replace("(set-info :status unsat)", "")
    for tag, lhs, value, other in (
            ("correction", "var11", "(bvmul var2 var9)", "(_ bv0 8)"),
            ("carry", "var132", "((_ extract 1 1) var123)", "#b0"),
            ("overlap", "var68", "(concat (_ bv0 11) var47)", "(concat (_ bv0 11) var42)")):
        eq = f"(assert (= {lhs} {value}))"
        require(text.count(eq) == 1, tag)
        yield tag, text.replace(eq, f"(assert (= {lhs} {other}))")


def run(candidate, previous, output):
    report = json.loads(candidate.read_text())
    require(not output.exists() and report["sources"] == source_digest() and
            (report["before"], report["after"]) == (digest(previous), digest(SOLVER)), "setup")
    setup()
    refs = references()
    case, = [p for c, p in inputs() if Path(c["path"]).name == "mult_ub_8x8_1.sf.smt2"]
    header = dict(scores=digest(candidate), sources=source_digest(), runner=digest(Path(__file__)),
                  checker=digest(CHECKER), tools={k: digest(v) for k, v in refs.items()},
                  address_space=MEMORY, search_ms=SEARCH_MS, deadline_s=DEADLINE, proof_s=TIME)
    rows = {}
    for name, program in (("before", previous.resolve()), ("after", SOLVER)):
        m, out, err, late = timed([program, "--simplify", "--profile", "--sat-ms", str(SEARCH_MS), case],
                                  DEADLINE)
        p = PROFILE.fullmatch(err)
        require(not (late or m["exit"]) and p and out in (b"unsat", b"unknown"), (name, out, err))
        rows[name] = dict(**m, sha256=digest(case), reply=out.decode(), search_s=float(p[1]),
                          conflicts=int(p[2]), decisions=int(p[3]), propagations=int(p[4]))
        print(name, rows[name], flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for tag, source in mutations(case.read_text()):
            path = folder / (tag + ".smt2")
            path.write_text(source)
            evidence = model([SOLVER, "--simplify"], path, folder, refs)
            require(evidence[0] in refs, (tag, evidence))
            rows[tag] = dict(sha256=digest(path), checked=evidence)
    save(output, header, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("previous", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.candidate, args.previous, args.output)
