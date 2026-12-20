"""Paired proof-checked regression for the packaged solver and pinned Kissat."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
import re

from suite_runner import run_one

MANIFEST = Path(__file__).resolve().parents[1] / "ai/results/study-baseline.json"
LIMITS = (10, 60)
INDICES = range(1, 144, 6)


def inputs():
    manifest = json.loads(MANIFEST.read_text())
    return {index: manifest[index] for index in INDICES}


def collect(host, root, limit):
    paths = {"entry": root / "candidate/competition/c/bin/competition/bsat",
             "kissat": root / "kissat/build/kissat", "checker": root / "checker",
             "archive": root / "entry.tar.gz", "wrapper": root / "candidate/run.sh"}
    hashes = {k: sha256(p.read_bytes()).hexdigest() for k, p in paths.items()}
    commands = {"entry": [str(paths["wrapper"]), "{input}", "{proof_dir}"],
                "kissat": [str(paths["kissat"]), "{input}", "{proof}"]}
    cases = inputs()

    def pair(j):
        index, case = j
        src = root / (case["gbd"] + ".cnf.xz")
        if sha256(src.read_bytes()).hexdigest() != case["sha256"]:
            raise ValueError(src)
        instance = dict(abs_path=str(src), rel_path=case["name"], family=case["family"])
        core = (index // 6) % 6
        order = ("entry", "kissat") if (index // 6 + int(host[-1])) % 2 else ("kissat", "entry")
        for pos, solver in enumerate(order):
            cmd = ["taskset", "-c", str(core), *commands[solver]]
            row = run_one(solver, cmd, instance, limit, checker=str(paths["checker"]), check_timeout=600)
            if row["status"] not in ("SAT", "UNSAT", "UNKNOWN"):
                raise ValueError(row)
            yield dict(index=index, core=core, position=pos, **row)

    def batch(core):
        return [row for item in cases.items() if (item[0] // 6) % 6 == core for row in pair(item)]

    with ThreadPoolExecutor(6) as pool:
        rows = [r for group in pool.map(batch, range(6)) for r in group]
    if any(sha256(paths[k].read_bytes()).hexdigest() != digest for k, digest in hashes.items()):
        raise ValueError("candidate changed during run")
    return dict(host=host, limit=limit, hashes=hashes, rows=rows)


def validate_result(r, case, limit, verdicts):
    i, s = r["index"], r["solver"]
    status = r["status"]
    solved = status in ("SAT", "UNSAT")
    if limit == 60 or "proof_bytes" in r:
        size = r["proof_bytes"]
        if (r["timed_out"] != (status == "UNKNOWN")
                or (size is None and status == "UNSAT")
                or (size is not None and (type(size) is not int or size < 0))):
            raise ValueError("invalid proof or timeout record")
    if (r["path"] != case["name"] or r["family"] != case["family"]
            or (not solved and status != "UNKNOWN") or r["verified"] != solved
            or r["proof_checked"] != (status == "UNSAT")
            or (solved and verdicts.setdefault(i, status) != status)
            or not math.isfinite(r["seconds"]) or r["seconds"] <= 0
            or (solved and r["seconds"] > limit)
            or r["par2"] != (r["seconds"] if solved else 2*limit)):
        raise ValueError(("invalid run", i, s))


def validate(data):
    cases = inputs()
    limit = data["limit"]
    if data["host"] not in ("ai01", "ai02") or limit not in LIMITS:
        raise ValueError("wrong panel")
    hashes = data["hashes"]
    if (set(hashes) != {"entry", "kissat", "checker", "archive", "wrapper"}
            or not all(re.fullmatch("[0-9a-f]{64}", h) for h in hashes.values())):
        raise ValueError("missing or malformed build hashes")
    expected = {(i, s) for i in cases for s in ("entry", "kissat")}
    verdicts = {}
    for r in data["rows"]:
        i, s = r["index"], r["solver"]
        if (i, s) not in expected:
            raise ValueError("unexpected job")
        expected.remove((i, s))
        if (r["core"] != (i // 6) % 6
                or r["position"] != ((i // 6 + int(data["host"][-1]) + (s == "entry")) % 2)):
            raise ValueError("wrong core or order")
        validate_result(r, cases[i], limit, verdicts)
    if expected:
        raise ValueError("missing runs")
    return verdicts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--collect", choices=("ai01", "ai02"))
    parser.add_argument("--limit", type=int, choices=LIMITS, default=10)
    args = parser.parse_args()
    if args.collect:
        data = collect(args.collect, Path.cwd(), args.limit)
        validate(data)
        with gzip.open(args.file, "xt") as out:
            json.dump(data, out)
    else:
        with gzip.open(args.file, "rt") as inp:
            data = json.load(inp)
        validate(data)
    for solver in ("entry", "kissat"):
        rows = [r for r in data["rows"] if r["solver"] == solver]
        print(data["host"], solver, "verified", sum(r["verified"] for r in rows),
              "proofs", sum(r["proof_checked"] for r in rows),
              "mean PAR-2", round(sum(r["par2"] for r in rows)/len(rows), 3))
