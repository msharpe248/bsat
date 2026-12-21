"""Compare frozen native packages on separate historical inputs."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import mean

from entry_panel import validate_result
from suite_runner import run_one

MANIFEST = Path(__file__).resolve().parents[1] / "benchmark_results/cdcl/separate-inputs.json"
MODES = {"mixed": ("entry", "kissat"), "restart": ("entry", "restart"),
         "holdout": ("entry", "kissat")}
WORKERS = 8
LIMIT = 60


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def manifest(panel):
    return MANIFEST.with_name("holdout-inputs.json") if panel == "holdout" else MANIFEST


def batches(host, panel):
    result = [[] for _ in range(WORKERS)]
    cases = json.loads(manifest(panel).read_text())
    for index, case in enumerate(cases):
        if case["panel"] != panel:
            continue
        core = index % WORKERS
        order = MODES[panel]
        if (index + int(host[-1])) % 2:
            order = order[::-1]
        for pos, mode in enumerate(order):
            result[core].append((index, core, pos, mode, case))
    return result


def collect(root, host, panel):
    paths = {"entry": root / "candidate/competition/c/bin/competition/bsat",
             "wrapper": root / "candidate/run.sh", "archive": root / "entry.tar.gz",
             "checker": root / "checker"}
    if "kissat" in MODES[panel]:
        paths["kissat"] = root / "kissat/build/kissat"
    commands = {"entry": [str(paths["wrapper"]), "{input}", "{proof_dir}"],
                "restart": [str(paths["entry"]), "--profile", "competition-packing",
                            "--deep-restarts", "--no-chrono", "--quiet", "--binary-proof",
                            "--proof", "{proof}", "--", "{input}"],
                "kissat": [str(root / "kissat/build/kissat"), "{input}", "{proof}"]}
    hashes = {k: digest(p) for k, p in paths.items()}
    hashes["manifest"] = digest(manifest(panel))

    def run(batch):
        rows = []
        for index, core, pos, mode, case in batch:
            src = root / (case["gbd"] + ".cnf.xz")
            if digest(src) != case["sha256"]:
                raise ValueError(src)
            instance = dict(abs_path=str(src), rel_path=case["name"], family=case["family"])
            cmd = ["taskset", "-c", str(core), *commands[mode]]
            row = run_one(mode, cmd, instance, LIMIT, checker=str(paths["checker"]),
                          check_timeout=600, save_failures=root / "failures")
            if row["status"] not in ("SAT", "UNSAT", "UNKNOWN"):
                raise ValueError(row)
            rows.append(dict(index=index, core=core, position=pos, **row))
        return rows

    with ThreadPoolExecutor(WORKERS) as pool:
        rows = [r for group in pool.map(run, batches(host, panel)) for r in group]
    if any(digest(p) != hashes[k] for k, p in paths.items()):
        raise ValueError("build changed during measurement")
    return dict(host=host, panel=panel, hashes=hashes, rows=rows, limit=LIMIT)


def validate(data):
    host, panel, hashes = data["host"], data["panel"], data["hashes"]
    if host not in ("ai01", "ai02") or panel not in MODES or data["limit"] != LIMIT:
        raise ValueError("wrong panel")
    keys = {"entry", "wrapper", "archive", "checker", "manifest"}
    if "kissat" in MODES[panel]:
        keys.add("kissat")
    if (set(hashes) != keys or hashes["manifest"] != digest(manifest(panel))
            or not all(re.fullmatch("[0-9a-f]{64}", h) for h in hashes.values())):
        raise ValueError("wrong inputs or executables")
    jobs = [job for batch in batches(host, panel) for job in batch]
    if not jobs or len(jobs) != len(data["rows"]):
        raise ValueError("incomplete panel")
    verdicts = {}
    for row, (i, core, pos, mode, case) in zip(data["rows"], jobs):
        if (row["index"], row["core"], row["position"], row["solver"]) != (i, core, pos, mode):
            raise ValueError("unexpected job")
        validate_result(row, case, LIMIT, verdicts)
    return verdicts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--collect", choices=("ai01", "ai02"))
    parser.add_argument("--panel", choices=MODES, default="mixed")
    args = parser.parse_args()
    if args.collect:
        data = collect(Path.cwd(), args.collect, args.panel)
        validate(data)
        with gzip.open(args.file, "xt") as fp:
            json.dump(data, fp)
    else:
        with gzip.open(args.file, "rt") as fp:
            data = json.load(fp)
        validate(data)
    for mode in MODES[data["panel"]]:
        rows = [r for r in data["rows"] if r["solver"] == mode]
        print(data["host"], mode, "verified", sum(r["verified"] for r in rows),
              "proofs", sum(r["proof_checked"] for r in rows),
              "mean PAR-2", round(mean(r["par2"] for r in rows), 3))
