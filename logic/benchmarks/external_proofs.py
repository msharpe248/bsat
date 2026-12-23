"""Regenerate and verify certificates for the simplified external UNSAT solves."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from external import MANIFEST, inputs
from external_run import check
from fetch import digest
from proofs import SOLVER, verified
from run import source_digest


def verify(candidate, checker):
    report = json.loads(candidate.read_text())
    check(report)
    if source_digest() != report["sources"]:
        raise ValueError("candidate sources have changed")
    rows = {}
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)
        cnf, drat = path / "bad.cnf", path / "bad.drat"
        cnf.write_text("p cnf 2 1\n1 2 0\n")
        drat.write_bytes(b"a\x00")
        if verified(checker, cnf, drat):
            raise ValueError("checker accepted an invalid proof")
    for case, script in inputs():
        key = case["sha256"]
        if report["rows"][key]["simplify"][:2] != ["match", "unsat"]:
            continue
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            cnf, drat = path / "query.cnf", path / "query.drat"
            p = subprocess.run([SOLVER, "--simplify", "--proof", cnf, drat, script],
                               check=True, capture_output=True, timeout=30)
            if p.stdout != b"unsat\n" or p.stderr or not verified(checker, cnf, drat):
                raise ValueError(case["path"])
            rows[key] = [digest(cnf), digest(drat)]
    print("Verified", len(rows), "proofs and rejected one invalid control")
    return dict(manifest=digest(MANIFEST), candidate=digest(candidate), sources=source_digest(),
                solver=digest(SOLVER), checker=digest(checker), runner=digest(Path(__file__)),
                fields=["cnf_sha256", "drat_sha256"], rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("checker", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = verify(args.candidate, args.checker.resolve())
    args.output.write_text(json.dumps(result, indent=2) + "\n")
