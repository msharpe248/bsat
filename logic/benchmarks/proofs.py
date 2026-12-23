"""Check binary DRAT for enumerated cases and optionally the public solves."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from compare import LOGIC, SOLVER, MIXED, require
from fetch import cases, digest
from mixed import fingerprint, generate


def verified(checker, cnf, drat):
    result = subprocess.run([checker, cnf, drat, "-i"], capture_output=True, timeout=30)
    return result.returncode == 0 and b"s VERIFIED" in result.stdout.splitlines()


def main(checker, public):
    problems = list(generate())
    require(fingerprint(problems) == MIXED, "unexpected inputs")
    inputs = [(p.name, p.text) for p in problems if p.expected == "unsat"]
    if public:
        recorded = json.loads((LOGIC / "benchmark_results/qfbv-dev-1.json").read_text())
        solved = {r["file"] for r in recorded["rows"] if r["runs"]["bsat"]["outcome"] == "match"}
        inputs.extend((p.name, p.read_text()) for _, p in cases() if p.name in solved)
        require(len(inputs) == 142, "expected 14 additional public solves")
    print("Checker SHA-256", digest(checker))
    for flags in ([], ["--simplify"]):
        count = 0
        for name, text in inputs:
            with tempfile.TemporaryDirectory() as folder:
                cnf, drat = Path(folder) / "in.cnf", Path(folder) / "proof.drat"
                run = subprocess.run([SOLVER, *flags, "--proof", cnf, drat], input=text,
                                     capture_output=True, text=True, check=True, timeout=30)
                require(run.stdout == "unsat\n" and not run.stderr, (name, run))
                require(verified(checker, cnf, drat), name)
                if not count:
                    # An empty clause alone cannot refute this satisfiable CNF.
                    cnf.write_text("p cnf 2 1\n1 2 0\n")
                    drat.write_bytes(b"a\\x00")
                    require(not verified(checker, cnf, drat), "checker accepted invalid certificate")
                count += 1
        print("PASS", flags, count, "verified UNSAT proofs and one rejected control")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checker", type=Path)
    parser.add_argument("--public", action="store_true", help="also check saved public solves")
    args = parser.parse_args()
    main(args.checker.resolve(), args.public)
