"""Check each distinct candidate answer in the paired runs and longer profiles."""
import argparse
from collections import Counter
import json
from pathlib import Path
import tempfile

from fetch import CACHE, REFERENCES, digest
from holdout import ROOT, require
from holdout_run import SOLVER, parallel, save
from holdout_verify import CHECKER, TIME, model, proof, setup
from run import BACKEND, source_digest

PROOF_S = 90


def solved(scores):
    keys = {k for k, runs in scores["rows"].items() if runs[0]["candidate"][0] == "match"}
    return keys | {k for k, p in scores["profiles"].items() if p["candidate"]["outcome"] == "match"}


def run(manifest, scores, output):
    data = json.loads(scores.read_text())
    cases = json.loads(manifest.read_text())
    require(not output.exists() and data["selection"] == digest(manifest) and
            data["sources"] == source_digest() and data["binaries"]["candidate"] == digest(SOLVER) and
            data["backend"] == digest(BACKEND / "bin/libbsat_logic.so"), "candidate mismatch")
    setup()
    z3 = CACHE / "bin/z3"
    require(digest(z3) == json.loads(REFERENCES.read_text())["z3"]["binary_sha256"], "Z3 changed")
    header = dict(scores=digest(scores), runner=digest(Path(__file__)), checker=digest(CHECKER),
                  tools={"z3": digest(z3)}, proof_s=PROOF_S, model_s=TIME)

    def check(i, k):
        path = ROOT / (k + ".smt2")
        require(digest(path) == k, k)
        command = [SOLVER, "--simplify"]
        with tempfile.TemporaryDirectory() as tmp:
            if cases[k][1] == "sat":
                evidence = model(command, path, Path(tmp), {"z3": z3})
            else:
                evidence = proof(command, path, Path(tmp), PROOF_S)
        print(k[:8], evidence[:3], flush=True)
        return k, evidence

    rows = dict(parallel(sorted(solved(data)), check))
    save(output, header, rows=rows)
    print(Counter(row[0] for row in rows.values()))
    require(all(row[0] in ("z3", "drat-trim") for row in rows.values()), "unchecked answer")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("scores", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.manifest, args.scores, args.output)
