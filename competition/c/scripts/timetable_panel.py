"""Compare stable restart delays and ordinary backjumps on SC23 timetables."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re

from entry_panel import MANIFEST, validate_result
from suite_runner import run_one

OPTIONS = {"auto": [], "deep": ["--deep-restarts"], "jumps": ["--no-chrono"],
           "both": ["--deep-restarts", "--no-chrono"]}
SEEDS = {"screen": 1, "ai01": 2141, "ai02": 2142, "wide": 2146}


def panel(host):
    manifest = MANIFEST.with_name("study-wide.json") if host == "wide" else MANIFEST
    return json.loads(manifest.read_text()), 90 if host in ("screen", "wide") else 60


def jobs(host):
    if host == "screen":
        return [[(115, mode, None)] for mode in OPTIONS]
    if host == "wide":
        return [[(i, mode, None)] for i in (36, 37) for mode in ("auto", "both")]
    result = []
    for core, i in enumerate(range(114, 120)):
        order = ("auto", "both")
        if (core + int(host[-1])) % 2:
            order = order[::-1]
        result.append([(i, mode, core) for mode in order])
    return result


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def collect(host, root, binary, checker):
    manifest, limit = panel(host)
    batches = jobs(host)
    data = dict(binary=digest(binary), checker=digest(checker), options=OPTIONS,
                seed=SEEDS[host], limit=limit)

    def measure(job):
        index, mode, core = job
        case = manifest[index]
        src = root / (case["gbd"] + ".cnf.xz")
        if digest(src) != case["sha256"]:
            raise ValueError(src)
        cmd = [str(binary), "--profile", "competition-auto", f"--seed={SEEDS[host]}",
               "--binary-proof", "--stats", "--proof", "{proof}", *OPTIONS[mode], "--", "{input}"]
        if core is not None:
            cmd = ["taskset", "-c", str(core), *cmd]
        instance = dict(abs_path=str(src), rel_path=case["name"], family=case["family"])
        result = run_one(mode, cmd, instance, limit, checker=str(checker), check_timeout=600)
        if core is not None:
            result["core"] = core
        return dict(index=index, **result)

    def batch(work):
        return [measure(job) for job in work]

    with ThreadPoolExecutor(len(batches)) as pool:
        data["rows"] = [row for rows in pool.map(batch, batches) for row in rows]
    if data["binary"] != digest(binary) or data["checker"] != digest(checker):
        raise ValueError("executable changed during measurement")
    return data


def validate(data, host):
    manifest, limit = panel(host)
    if (data["options"] != OPTIONS or data["limit"] != limit or data["seed"] != SEEDS[host]
            or not all(re.fullmatch("[0-9a-f]{64}", data[k]) for k in ("binary", "checker"))):
        raise ValueError("wrong configuration")
    if [(r["index"], r["solver"], r.get("core")) for r in data["rows"]] != [
            job for batch in jobs(host) for job in batch]:
        raise ValueError("wrong timetable jobs")
    verdicts = {}
    for r in data["rows"]:
        if "proof_bytes" not in r or "timed_out" not in r:
            raise ValueError("missing proof or timeout record")
        validate_result(r, manifest[r["index"]], limit, verdicts)
    return verdicts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", choices=SEEDS)
    parser.add_argument("file", type=Path)
    parser.add_argument("--collect", nargs=3, type=Path, metavar=("INPUTS", "SOLVER", "CHECKER"))
    args = parser.parse_args()
    if args.collect:
        data = collect(args.host, *(p.resolve() for p in args.collect))
        validate(data, args.host)
        with gzip.open(args.file, "xt") as fp:
            json.dump(data, fp)
    else:
        with gzip.open(args.file, "rt") as fp:
            data = json.load(fp)
        validate(data, args.host)
    for row in data["rows"]:
        print(row["index"], row["solver"], row["status"], row["seconds"], row["conflicts"])
