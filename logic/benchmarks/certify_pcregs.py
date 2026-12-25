"""Check a covering set of DRAT proofs for the unchanged PicoRV32 clause body."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from check_pcregs import INDEX, VALUES, WIDTH, original
from fetch import CACHE, digest
from holdout import require
from holdout_run import save
from holdout_verify import CHECKER_SOURCE
from ripple_compare import DRIVER, build, fingerprint
from run import LOGIC, source_digest
from timed import local
from word_study import RESULTS

LIMIT = 90
WORKERS = 3


def units(first, value):
    return [(first + i) * (1 if value & (1 << i) else -1) for i in range(WIDTH)]


def extract(folder):
    item, path, base = original()
    key = item["sha256"]
    before, after = json.loads((RESULTS / "loops-1-dimacs.json").read_text())["rows"][key]
    lower = (LOGIC / "src/lower.c").read_bytes()
    # Disable just the true-arm constant substitution in a private build.
    start = lower.index(b"    /* In ite(x = k, x, y)")
    end = lower.index(b"    /* The reverse walk marks", start)
    control = build(folder, "without", lower[:start] + lower[end:])
    require(fingerprint(control, path) == before, "control did not reproduce lesson 41")
    current = build(folder, "current", lower)
    raw = subprocess.check_output([current, "--simplify", path])
    require(hashlib.sha256(raw).hexdigest() == after, "changed translation")
    # In this flat input, serial @i is the ith declaration. Check the
    # exported width and range. Exhausting all values covers the entire
    # CNF even independently of the source interpretation of these bits.
    names = [line.split()[1] for line in base.splitlines() if line.startswith(b"(declare-fun ")]
    serial = names.index(INDEX) + 1
    comments, payload = raw.split(b"p cnf ")
    first, = [int(parts[2]) for line in comments.splitlines() if (parts := line.split())[:2] == [b"c", b"bits"]
              and parts[3:] == [str(WIDTH).encode(), f"@{serial}".encode()]]
    header, body = payload.split(b"\n", 1)
    variables, clauses = map(int, header.split())
    require(body.count(b"\n") == clauses and 1 <= first <= variables - WIDTH + 1, "bad DIMACS")
    return dict(original=key, before=before, after=after, first=first, serial=serial,
                variables=variables, clauses=clauses, body=hashlib.sha256(body).hexdigest()), body


def certify(solver, output):
    require(not output.exists() and digest(CACHE / "drat-trim.c") == CHECKER_SOURCE, "setup")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        checker = folder / "drat-trim"
        subprocess.run(["cc", "-O2", CACHE / "drat-trim.c", "-o", checker], check=True)
        data, body = extract(folder)
        header = f"p cnf {data['variables']} {data['clauses'] + WIDTH}\n".encode()

        def verified(cnf, drat):
            m, out, _, late = local([checker, cnf, drat, "-i"], LIMIT)
            require(not late and m["exit"] in (0, 1), m)
            return m["exit"] == 0 and b"s VERIFIED" in out.splitlines(), m["wall_s"]

        bad, proof = folder / "bad.cnf", folder / "bad.drat"
        bad.write_bytes(b"p cnf 2 1\n1 2 0\n")
        proof.write_bytes(b"a\x00")
        require(not verified(bad, proof)[0], "accepted invalid proof")

        def trial(value):
            with tempfile.TemporaryDirectory(dir=folder) as td:
                cnf, drat = Path(td) / "case.cnf", Path(td) / "case.drat"
                assignment = units(data["first"], value)
                with cnf.open("wb") as stream:
                    stream.write(header)
                    stream.write(body)
                    for lit in assignment:
                        stream.write(f"{lit} 0\n".encode())
                m, out, err, late = local([solver, "--proof", drat, "--binary-proof", cnf], LIMIT)
                require(not late and m["exit"] == 20 and b"s UNSATISFIABLE" in out.splitlines(),
                        (value, m, err[:120]))
                ok, check = verified(cnf, drat)
                require(ok, (value, "proof rejected"))
                print(value, "verified", flush=True)
                return str(value), dict(units=assignment, cnf=digest(cnf), drat=digest(drat),
                                        bytes=drat.stat().st_size, produce_s=m["wall_s"],
                                        check_s=check, verifier="drat-trim")

        with ThreadPoolExecutor(WORKERS) as pool:
            rows = dict(pool.map(trial, VALUES))
        save(output, dict(**data, runner=digest(Path(__file__)), driver=digest(DRIVER),
                          solver=digest(solver), sources=source_digest(), checker=digest(checker),
                          checker_source=CHECKER_SOURCE, workers=WORKERS, wall_s=LIMIT,
                          invalid_rejected=True), rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("solver", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    certify(args.solver.resolve(), args.output)
