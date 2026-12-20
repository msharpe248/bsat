"""Keep automatic grid placement fixed while comparing the two CDCL fallbacks."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import sha256
import json
import lzma
from pathlib import Path
import re
from statistics import mean
import subprocess
import tempfile

from entry_panel import MANIFEST, validate_result
from entry_work import shuffle_packing
from suite_runner import run_one


OPTIONS = {"default": [], "vsids": ["--no-inprocess", "--no-alternating", "--no-phase-saving",
                                    "--var-decay=.70", "--equiv", "--equiv-budget=20000000"]}


def panel(group):
    if group == "baseline":
        return json.loads(MANIFEST.read_text()), range(6, 12), 60, 6
    if group == "focus":
        cases = json.loads(MANIFEST.with_name("study-focus.json").read_text())
        return cases, [i for i, c in enumerate(cases) if c["family"] == "packing"], 30, 7
    raise ValueError("unknown pack")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def order(i):
    return list(OPTIONS)[::-1 if i % 2 else 1]


def audit(root, solver):
    """Compare named profile output with the controls on every baseline and focus packing input."""
    def inspect(job):
        group, case = job
        name = case["gbd"] + ".cnf.xz" if group == "baseline" else case["name"]
        src = root / group / name
        if digest(src) != case["sha256"]:
            raise ValueError(src)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "input.cnf"
            path.write_bytes(lzma.decompress(src.read_bytes()))

            def show(profile, *options):
                cmd = [solver, "--features", "--show-profile", "--profile", profile, *options, path]
                out = subprocess.check_output(cmd, text=True, timeout=30)
                return [s for s in out.splitlines() if s.startswith(("c route ", "c profile ", "c features "))]

            control = show("competition-auto")
            packing = "c route packing-sweep" in control
            target = show("competition-auto", *OPTIONS["vsids"]) if packing else control
            if len(target) != 3 or show("competition-packing") != target:
                raise ValueError(("profile mismatch", src))
            return packing

    jobs = [("baseline", case) for case in panel("baseline")[0]]
    cases, indices, _, _ = panel("focus")
    jobs.extend(("focus", cases[i]) for i in indices)
    with ThreadPoolExecutor(4) as pool:
        count = sum(pool.map(inspect, jobs))
    print("packing", count, "other", len(jobs) - count)


def collect(root, solver, checker, seed, permutation, group):
    manifest, indices, limit, workers = panel(group)
    data = dict(binary=digest(solver), checker=digest(checker), options=OPTIONS,
                seed=seed, limit=limit, group=group)
    data["permutation"] = permutation

    def pair(i):
        case = manifest[i]
        src = root / (case["gbd"] + ".cnf.xz" if group == "baseline" else case["name"])
        if digest(src) != case["sha256"]:
            raise ValueError(src)
        if permutation:
            raw = shuffle_packing(lzma.decompress(src.read_bytes()), permutation + i)
            src = Path(work) / f"{i}.cnf"
            src.write_bytes(raw)
        instance = dict(abs_path=str(src), rel_path=case["name"], family=case["family"])
        for pos, mode in enumerate(order(i)):
            cmd = [str(solver), "--profile", "competition-auto", f"--seed={seed}", "--stats",
                   "--binary-proof", "--proof", "{proof}", *OPTIONS[mode], "--", "{input}"]
            result = run_one(mode, cmd, instance, limit, checker=str(checker), check_timeout=600)
            yield dict(index=i, position=pos, **result)

    with tempfile.TemporaryDirectory() as work, ThreadPoolExecutor(workers) as pool:
        data["rows"] = [r for rows in pool.map(lambda i: list(pair(i)), indices) for r in rows]
    if data["binary"] != digest(solver) or data["checker"] != digest(checker):
        raise ValueError("executables changed")
    return data


def validate(data):
    manifest, indices, limit, _ = panel(data.get("group", "baseline"))
    if (data["options"] != OPTIONS or data["limit"] != limit
            or not all(re.fullmatch("[0-9a-f]{64}", data[k]) for k in ("binary", "checker"))):
        raise ValueError("unexpected configuration")
    verdicts = {}
    jobs = [(i, pos, mode) for i in indices for pos, mode in enumerate(order(i))]
    if [(r["index"], r["position"], r["solver"]) for r in data["rows"]] != jobs:
        raise ValueError("unexpected schedule")
    for row in data["rows"]:
        if "proof_bytes" not in row or "timed_out" not in row:
            raise ValueError("missing proof or timeout record")
        validate_result(row, manifest[row["index"]], limit, verdicts)
    return verdicts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, nargs="?")
    parser.add_argument("--audit", type=Path, nargs=2, metavar=("PACK_ROOT", "SOLVER"))
    parser.add_argument("--collect", type=Path, nargs=3, metavar=("INPUTS", "SOLVER", "CHECKER"))
    parser.add_argument("--group", choices=("baseline", "focus"), default="baseline")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--permutation", type=int, default=0,
                        help="Shuffle variables, clauses and literals with this seed plus the case index")
    args = parser.parse_args()
    if args.audit:
        if args.file or args.collect:
            parser.error("use --audit on its own")
        audit(*args.audit)
        raise SystemExit(0)
    if not args.file:
        parser.error("supply an archive path")
    if args.collect:
        data = collect(*(p.resolve() for p in args.collect), args.seed, args.permutation, args.group)
        validate(data)
        with gzip.open(args.file, "xt") as fp:
            json.dump(data, fp)
    else:
        with gzip.open(args.file, "rt") as fp:
            data = json.load(fp)
        validate(data)
    for r in data["rows"]:
        print(r["index"], r["solver"], r["status"], r["seconds"], r["proof_bytes"])
    for mode in OPTIONS:
        rows = [r for r in data["rows"] if r["solver"] == mode]
        print(mode, "verified", sum(r["verified"] for r in rows),
              "proofs", sum(r["proof_checked"] for r in rows),
              "mean PAR-2", round(mean(r["par2"] for r in rows), 3))
