"""Link a checked translation to the precise CNF and binary DRAT produced by BSAT."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from check_boolean import require
from check_session import verify_session


def validate(script, mapped, cnf, proof, checker):
    # Only the input map is absent from the proof-mode file. No sorting,
    # propagation, clause deletion or variable renaming is permitted.
    require(verify_session(script, [mapped]) == ["unsat"], "source admits a model")
    lines = mapped.encode("ascii").splitlines(keepends=True)
    first = next((i for i, line in enumerate(lines) if not line.startswith(b"c bits ")), len(lines))
    require(cnf.read_bytes() == b"".join(lines[first:]), "certificate CNF differs from export")
    result = subprocess.run([checker, cnf, proof, "-i"], capture_output=True, timeout=30)
    require(result.returncode == 0 and b"s VERIFIED" in result.stdout.splitlines(),
            "DRAT proof rejected")


def run(script, build, checker, flags, controls=False, corrupt_proof=False):
    with tempfile.TemporaryDirectory() as folder:
        cnf, proof = Path(folder)/"query.cnf", Path(folder)/"query.drat"
        def execute(args):
            p = subprocess.run(args, input=script.encode("ascii"), capture_output=True,
                               timeout=30, check=True)
            require(not p.stderr, "unexpected diagnostic")
            return p.stdout.decode("ascii")
        opts = ["--strict-order", *flags]
        stream = execute([build/"test_translation", *opts])
        parts = stream.split("unknown\n")
        require(len(parts) == 2 and not parts[1], "expected a single export")
        mapped = parts[0]
        answer = execute([build/"bsat-smt", *opts, "--proof", cnf, proof])
        require(answer == "unsat\n", "expected UNSAT")
        validate(script, mapped, cnf, proof, checker)
        if controls:
            original = cnf.read_bytes()
            cnf.write_bytes(original+b"\n")
            try:
                validate(script, mapped, cnf, proof, checker)
            except ValueError as error:
                require("CNF differs" in str(error), str(error))
            else:
                raise ValueError("accepted changed certificate CNF")
            cnf.write_bytes(original)
        if corrupt_proof:
            # The plain ripple example needs nontrivial lemmas. A
            # unit-refutable formula would accept a bare empty clause.
            proof.write_bytes(b"a\x00")
            try:
                validate(script, mapped, cnf, proof, checker)
            except ValueError as error:
                require("DRAT proof rejected" in str(error), str(error))
            else:
                raise ValueError("accepted a false DRAT derivation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checker", type=Path)
    parser.add_argument("source", type=Path, nargs="?")
    parser.add_argument("--build", type=Path, default=Path(__file__).resolve().parents[1]/"build/release")
    args = parser.parse_args()
    if args.source:
        scripts = [args.source.read_text()]
    else:
        from test_product_division import identities
        scripts = list(identities())
        scripts.append((Path(__file__).resolve().parents[1]/"examples/proof.smt2").read_text())
    for flags in ([], ["--simplify"]):
        for i, script in enumerate(scripts):
            run(script, args.build, args.checker, flags, controls=i == 0,
                corrupt_proof=not args.source and not flags and i == len(scripts)-1)
        print(f"VERIFIED {len(scripts)} translations, exact CNFs and DRAT proofs", *flags)
