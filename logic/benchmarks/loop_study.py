"""Measure the isolated shift recurrence and profile the last Booth multiplier."""
import argparse
from pathlib import Path
import sys
import tempfile

from fetch import digest
from gate_study import PROFILE
from holdout import inputs, require
from holdout_run import CORES, SOLVER, parallel, save
from holdout_verify import CHECKER, proof, setup, timed
from run import BACKEND, LOGIC, MEMORY, classify, source_digest

sys.path.insert(0, str(LOGIC / "tests"))
from test_shift_loop import loop

WIDTHS = (64, 128, 256, 512)
SEARCH_MS = 3000
DEADLINE = 30
PROOF_S = 90


def query(w, skip):
    return "\n".join(loop(w, skip) + [f"(assert (bvule k (_ bv31 {w})))",
                                      "(assert (not same))", "(check-sat)"]) + "\n"


def run(output, folder):
    require(not output.exists(), "choose a new report")
    setup()
    paths = {}
    for w in WIDTHS:
        for skipped in (False, True):
            path = folder / f"{w}-{'prefix' if skipped else 'full'}.smt2"
            path.write_text(query(w, w-31 if skipped else 0))
            paths[path.stem] = path
    booth, = [p for c, p in inputs() if Path(c["path"]).name == "mult_ub_8x8_1.sf.smt2"]
    paths["booth"] = booth
    header = dict(sources=source_digest(), runner=digest(Path(__file__)), solver=digest(SOLVER),
                  generator=digest(LOGIC / "tests/test_shift_loop.py"), checker=digest(CHECKER),
                  backend=digest(BACKEND / "bin/libbsat_logic.so"), cores=CORES,
                  search_ms=SEARCH_MS, address_space=MEMORY, deadline_s=DEADLINE, proof_s=PROOF_S)
    cmd = [SOLVER, "--simplify"]

    def measure(i, key):
        path = paths[key]
        m, out, err, late = timed([*cmd, "--cnf-stats", path], DEADLINE)
        require(not (m["exit"] or err or late), (key, err[:100]))
        _, n, _, c = out.split()
        m, out, err, late = timed([*cmd, "--profile", "--sat-ms", str(SEARCH_MS), path], DEADLINE)
        status = classify(m["exit"], out, err, late, "unsat")
        p = PROFILE.fullmatch(err)
        require(status in ("match", "unknown") and p, (key, status, err[:100]))
        row = dict(**m, reply=out.decode(), outcome=status, variables=int(n), clauses=int(c),
                   sha256=digest(path), search_s=float(p[1]), conflicts=int(p[2]),
                   decisions=int(p[3]), propagations=int(p[4]))
        print(key, status, c, p[1], flush=True)
        return key, row

    rows = dict(parallel(list(paths), measure))

    def check(i, key):
        with tempfile.TemporaryDirectory() as tmp:
            result = proof(cmd, paths[key], Path(tmp), timeout=PROOF_S)
        print(key, result[:3], flush=True)
        return key, result

    checked = dict(parallel([k for k, r in rows.items() if r["outcome"] == "match"], check))
    save(output, header, rows=rows, checked=checked)
    require(all(r[0] == "drat-trim" for r in checked.values()), "unchecked answer")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    with tempfile.TemporaryDirectory() as tmp:
        run(parser.parse_args().output, Path(tmp))
