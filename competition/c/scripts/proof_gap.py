"""Compare search counters and binary DRAT output on proof-heavy inputs."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import sha256
import json
import lzma
from pathlib import Path
import re
import subprocess
import tempfile
import time

from propagation import load_case
from suite_runner import checker_verified, verify_model_streaming

PANELS = {"mac": 0, "ai01": 1, "ai02": 2, "schur": 3, "extra": 4}
CAP = 700000
CONTROLS = {f"no-{key}": [f"--{key}=0"] for key in ("shrink", "minimize", "eliminate", "vivify", "factor")}
SEEDS = {1: 1, 2: 2125}
CASES = (("confirm", 13), ("refine", 29), ("transfer97", 78),
         *(("proofgap", i) for i in (2, 6, 0, 1, 3, 4, 5, 7)))
BSAT_CONTROLS = ("no-shrink", "no-minimize", "no-chrono", "no-alternating", "no-inprocess")
OPTIONS = {**{f"bsat-{key}": [f"--{key}"] for key in BSAT_CONTROLS},
           "auto": [], "used": ["--vivify-used"],
           "large": ["--factor-max-variables=8192", "--factor-budget=250000000"],
           "repeat": ["--factor-max-variables=8192", "--factor-budget=250000000", "--factor-repeat"]}
COUNTS = ("conflicts", "decisions", "propagations", "factored", "eliminated")


def settings(case):
    if case == ("confirm", 13):
        return 90, ("auto", "used", "kissat")
    if case[0] == "proofgap" and case[1] not in (2, 6):
        return 15, ("auto", "used", "kissat")
    return 30, ("auto", "used", "large", "repeat", "kissat")


def schedule(host):
    if host == PANELS["extra"]:
        # One pinned core per job on ai02. Alternate which core in a pair
        # runs the second pass. Proof checking can dominate elapsed time.
        for slot, seed in enumerate(range(2126, 2130)):
            for pos, mode in enumerate(("large", "repeat")):
                yield dict(group="transfer97", index=78, host=host, seed=seed,
                           core=2*slot + (pos ^ (slot % 2)), position=pos, mode=mode, limit=30)
        return
    if host == PANELS["schur"]:
        for seed in SEEDS.values():
            modes = ("auto", "bsat-no-inprocess", "bsat-no-alternating")
            for pos, mode in enumerate(modes):
                yield dict(group="confirm", index=13, host=host, seed=seed, core=None,
                           position=pos, mode=mode, limit=90)
        return
    if host == PANELS["mac"]:
        for group, index in CASES[:2]:
            for seed in SEEDS.values():
                modes = ("auto", "used", "kissat") if group == "confirm" else (
                    "auto", "large", "repeat", "kissat")
                if seed != 1:
                    modes = modes[::-1]
                if group == "confirm":
                    modes = (*modes, *CONTROLS, *(f"bsat-{key}" for key in BSAT_CONTROLS))
                for pos, mode in enumerate(modes):
                    yield dict(group=group, index=index, host=0, seed=seed, core=None,
                               position=pos, mode=mode, conflicts_limit=CAP)
        return
    for slot, case in enumerate(CASES):
        limit, modes = settings(case)
        if host == 2:
            modes = modes[::-1]
        for pos, mode in enumerate(modes):
            yield dict(group=case[0], index=case[1], host=host, seed=SEEDS[host],
                       core=slot % 8, position=pos, mode=mode, limit=limit)


def shrink_jobs():
    for group, index in CASES[:3]:
        for seed in SEEDS.values():
            modes = ("base", "level") if seed == 1 else ("level", "base")
            for pos, mode in enumerate(modes):
                yield dict(group=group, index=index, seed=seed, mode=mode, core=None,
                           host=0, position=pos, conflicts_limit=CAP)


def trace(path):
    # A zero byte terminates each DRAT record. An encoded literal
    # cannot contain zero. Count record tags across read boundaries.
    digest = sha256()
    previous = b"\0"
    adds = deletes = records = 0
    with path.open("rb") as fp:
        while block := fp.read(1024*1024):
            digest.update(block)
            records += block.count(b"\0")
            block = previous + block
            adds += block.count(b"\0a")
            deletes += block.count(b"\0d")
            previous = block[-1:]
    if previous != b"\0" or records != adds + deletes:
        raise ValueError("incomplete binary DRAT stream")
    return dict(proof=digest.hexdigest(), size=path.stat().st_size, additions=adds, deletions=deletes)


def added_literals(path):
    # All but the last byte of an encoded literal have the high bit set.
    continuation = bytes(range(128, 256))
    count = 0
    pending = b""
    with path.open("rb") as fp:
        while block := fp.read(1024*1024):
            records = (pending + block).split(b"\0")
            pending = records.pop()
            count += sum(len(r.translate(None, continuation))-1 for r in records if r.startswith(b"a"))
    if pending:
        raise ValueError("truncated proof")
    return count


def solver_timeout(job):
    if job["host"] == 0:
        return 180 if job["conflicts_limit"] <= CAP else 600
    return job["limit"] * 3 + 30


def measure(job, root, solver, checker, kissat, *, options=OPTIONS, counters=None, reference_counters=None,
            force_factor=True):
    group, index = job["group"], job["index"]
    mode, limit = job["mode"], job.get("limit")
    fixed = job["host"] == 0
    other = mode == "kissat" or mode in CONTROLS
    exe = kissat if other else solver
    prefix = [] if job["core"] is None else ["taskset", "-c", str(job["core"])]
    with tempfile.TemporaryDirectory() as folder:
        cnf, proof = Path(folder)/"case.cnf", Path(folder)/"case.drat"
        cnf.write_bytes(lzma.decompress(load_case(group, index, root)))
        budget = f"--conflicts={job['conflicts_limit']}" if fixed else f"--time={limit}"
        # Explicit factoring selects the restricted periodic path. Keep
        # these controls separate from the automatic, timed runs.
        factor = ["--factor"] if force_factor and fixed and group == "refine" else []
        args = (["--statistics", budget, *CONTROLS.get(mode, []), cnf, proof] if other else
                ["--profile", "competition-auto", *options[mode], *factor, "--stats", budget,
                 "--binary-proof", "--proof", proof, cnf])
        cmd = [*prefix, exe, f"--seed={job['seed']}", *args]
        build = sha256(exe.read_bytes()).hexdigest()
        start = time.monotonic()
        p = subprocess.run(cmd, text=True, capture_output=True, timeout=solver_timeout(job))
        elapsed = time.monotonic()-start
        if p.returncode not in (0, 10, 20) or p.stderr:
            raise ValueError((job, p.returncode, p.stderr[-300:]))
        stats = dict(re.findall(r"^c ([^:\n]+?) *: +(\d+)\b", p.stdout, re.M))
        keys = COUNTS if other else ("Conflicts", "Decisions", "Propagations",
                                     "Factoring variables", "Eliminated variables")
        if sha256(exe.read_bytes()).hexdigest() != build:
            raise ValueError(("solver changed during measurement", job))
        row = dict(job, solver=build, status=p.returncode,
                   seconds=round(elapsed, 6), **trace(proof))
        for k, label in zip(COUNTS, keys):
            # A pass which was skipped need not have a statistics line.
            row[k] = int(stats.get(label, "0") if k in ("factored", "eliminated") else stats[label])
        if fixed:
            row["added_literals"] = added_literals(proof)
        if not other:
            row["periodic"] = int(stats["Periodic work"])
            row["learned_literals"] = int(stats["Learned literals"])
            if counters:
                counters(row, stats)
        elif reference_counters:
            reference_counters(row, stats)
        if p.returncode == 20:
            start = time.monotonic()
            checked = subprocess.run([*prefix, checker, cnf, proof], capture_output=True,
                                     text=True, timeout=1200)
            if not checker_verified(checked.stdout, checked.stderr, checked.returncode):
                raise ValueError((job, checked.stdout[-300:], checked.stderr[-300:]))
            row.update(check_seconds=round(time.monotonic()-start, 6),
                       checker=sha256(checker.read_bytes()).hexdigest())
        elif p.returncode == 10:
            if not verify_model_streaming(cnf, p.stdout)[0]:
                raise ValueError(("invalid model", job))
            row["model"] = sha256("\n".join(re.findall("^v .*", p.stdout, re.M)).encode()).hexdigest()
        print(group, index, mode, row["status"], row["seconds"], row["conflicts"], flush=True)
        return row


def collect(path, host, *args, jobs=None, **kwargs):
    def run(batch):
        return [measure(job, *args, **kwargs) for job in batch]

    jobs = list(schedule(host) if jobs is None else jobs)
    batches = ([[j] for j in jobs] if jobs[0]["core"] is None else
               [[j for j in jobs if j["core"] == core] for core in range(8)])
    with gzip.open(path, "xt") as out, ThreadPoolExecutor(8) as pool:
        for batch in pool.map(run, batches):
            for row in batch:
                out.write(json.dumps(row)+"\n")


def validate(rows, host, *, jobs=None, extra_counts=()):
    jobs = schedule(host) if jobs is None else jobs
    expected = {(r["group"], r["index"], r["mode"], r["seed"]): r for r in jobs}
    builds, answers = {}, {}
    for r in rows:
        case = r["group"], r["index"]
        mode, code = r["mode"], r["status"]
        key = (*case, mode, r["seed"])
        job = expected.pop(key, None)
        other = mode == "kissat" or mode in CONTROLS
        if not job or any(r.get(k) != v for k, v in job.items()):
            raise ValueError(("unexpected job", key))
        timeout = solver_timeout(job)
        if (code not in (0, 10, 20) or not 0 < r["seconds"] <= timeout
                or builds.setdefault(other, r["solver"]) != r["solver"]):
            raise ValueError(("invalid measurement", key))
        if code and answers.setdefault(case, code) != code:
            raise ValueError(("conflicting answers", case))
        if not host:
            # Kissat may finish a batch slightly over the conflict limit.
            cap = job["conflicts_limit"]
            if (not code and r["conflicts"] < cap) or (not other and r["conflicts"] > cap):
                raise ValueError(("invalid conflict count", key))
        elif not code and r["seconds"] < r["limit"] - 1:
            raise ValueError(("early stop", key))
        metrics = [*COUNTS, *extra_counts, "size", "additions", "deletions"]
        if not host:
            metrics.append("added_literals")
        if not other:
            metrics.extend(("periodic", "learned_literals"))
        if (any(type(r.get(k)) is not int or r[k] < 0 for k in metrics)
                or 2*(r["additions"]+r["deletions"]) + r.get("added_literals", 0) > r["size"]
                or (code == 20 and not r["additions"])
                or (mode == "no-factor" and r["factored"])
                or (mode == "no-eliminate" and r["eliminated"])):
            raise ValueError(("invalid counters", key))
        hashes = ["solver", "proof"]
        if code == 20:
            hashes.append("checker")
            if (not 0 < r["check_seconds"] <= 1200 or
                    builds.setdefault("checker", r["checker"]) != r["checker"]):
                raise ValueError(("invalid proof check", key))
        if code == 10:
            hashes.append("model")
        fields = set(job) | set(metrics) | set(hashes) | {"status", "seconds"}
        if code == 20:
            fields.add("check_seconds")
        if set(r) != fields or any(not re.fullmatch("[0-9a-f]{64}", r[k]) for k in hashes):
            raise ValueError(("invalid evidence", key))
    if expected or builds.get(True) == builds.get(False):
        raise ValueError("missing runs or inconsistent builds")


def read(path, host, *, jobs=None):
    with gzip.open(path, "rt") as fp:
        rows = list(map(json.loads, fp))
    validate(rows, host, jobs=jobs)
    return rows


def report(rows):
    print("pack index seed mode status seconds conflicts variables-factored variables-eliminated "
          "DRAT-bytes additions deletions mean-added-width check-seconds")
    for r in rows:
        width = (round(r["added_literals"]/r["additions"], 2)
                 if r["additions"] and "added_literals" in r else "-")
        print(*(r[k] for k in ("group", "index", "seed", "mode", "status", "seconds",
                               "conflicts", "factored", "eliminated", "size", "additions", "deletions")),
              width, r.get("check_seconds", "-"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--panel", required=True, choices=(*PANELS, "shrink"),
                        help="mac for fixed conflicts, schur for local timing, extra for more ai02 seeds")
    parser.add_argument("--collect", type=Path, nargs=4, metavar=("ROOT", "BSAT", "CHECKER", "KISSAT"))
    args = parser.parse_args()
    shrink = args.panel == "shrink"
    host = 0 if shrink else PANELS[args.panel]
    jobs = list(shrink_jobs()) if shrink else None
    options = {"base": [], "level": ["--level-minimize"]} if shrink else OPTIONS
    if args.collect:
        collect(args.archive, host, *(p.resolve() for p in args.collect), jobs=jobs, options=options)
    report(read(args.archive, host, jobs=jobs))
