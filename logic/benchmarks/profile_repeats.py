"""Profile the lesson 44 repeats and verify the new UNSAT certificates."""
import argparse
import json
from pathlib import Path
import tempfile

from fetch import digest
from gate_repeat import load_cases
from holdout import ROOT, require
from holdout_run import SOLVER, save
import holdout_verify
import timed
from word_study import profile


def measure(output):
    cases = load_cases()
    require(not output.exists(), "choose a new output")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "profile.json"
        profile(path, "load", candidate=True, cases=cases)
        data = json.loads(path.read_text())
        rows = data.pop("rows")
        holdout_verify.setup()
        proofs = {}
        for item in cases:
            if item["expected"] != "unsat":
                continue
            key = item["sha256"]
            with tempfile.TemporaryDirectory() as tmp:
                script = Path(tmp) / "input.smt2"
                script.write_bytes(timed.prepare((ROOT / (key + ".smt2")).read_bytes(), "unsat")[0])
                proofs[key] = holdout_verify.proof([SOLVER, "--simplify"], script, Path(tmp), 60)
                require(proofs[key][0] == "drat-trim", (item["path"], proofs[key]))
        save(output, dict(data, driver=digest(Path(__file__)), checker=digest(holdout_verify.CHECKER)),
             rows=rows, proofs=proofs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    measure(parser.parse_args().output)
