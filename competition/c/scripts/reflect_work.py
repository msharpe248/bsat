"""Compare one fixed reflection profile with automatic routing and Kissat."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import lzma
from pathlib import Path
import re
import subprocess
import tempfile
from threading import Lock

from entry_work import FLAGS, ROUTES, inputs_for, load_case, route
from restart_work import METRICS, SPLIT, measure, order, validate_result

PACKS = ("transfer97", "confirm", "entry", "wide")
MODES = {"entry": FLAGS["entry"], "reflect": ["--profile", "competition-reflect"]}
SEED = 1
LIMIT = 12
LONG_LIMIT = 90
# All enabled inputs from the two earlier 12-second panels.
LONG = (("transfer97", (41, 42, 43)), ("confirm", range(8, 18)),
        ("entry", (14,)), ("wide", (22, 38, 39)), ("refine", range(13)))
MIRROR = ("Mirror pairs", "Mirror conflicts", "Mirror model")


def representatives():
    """One input per family, chosen without using results or timings."""
    first = {}
    for group in (*PACKS, "refine"):
        for i, case in enumerate(inputs_for(group)):
            key = case["family"]
            candidate = (case["gbd"], group, i)
            if key not in first or candidate < first[key]:
                first[key] = candidate
    return [(g, i) for _, g, i in sorted(first.values())]


def settings(long, broad):
    if broad:
        return 2125, 60, dict(MODES, focused=[*FLAGS["entry"], "--chrono-mode=focused"])
    return SEED, LONG_LIMIT if long else LIMIT, MODES


def panel(host, long=False, broad=False):
    if broad:
        if long or host not in (1, 2):
            raise ValueError("family comparison requires a Linux host")
        # Reserve one worker for the expensive channel proof checks.
        channel = ("entry", 24)
        cases = representatives()
        cases.remove(channel)
        cases.extend(("refine", i) for i in range(13) if ("refine", i) not in cases)
        jobs = cases[host-1::2]
        if host == 2:
            return [jobs[slot::7] for slot in range(7)] + [[channel]]
        return [jobs[slot::8] for slot in range(8)]
    if long:
        if host not in (1, 2):
            raise ValueError("long comparison requires a Linux host")
        jobs = [(g, i) for g, indices in LONG for i in indices][host-1::2]
    elif host == 0:
        jobs = [("refine", i) for i in range(len(inputs_for("refine")))]
        return [jobs[slot::6] for slot in range(6)]
    elif host in (1, 2):
        cases = [(g, i) for g in PACKS for i in range(len(inputs_for(g)))]
        jobs = cases[host-1::2]
    else:
        raise ValueError(host)
    return [jobs[slot::8] for slot in range(8)]


def inspect(cnf, solver, seed=SEED):
    def profile(flags):
        return subprocess.run([solver, *flags, "--stats", "--show-profile", "--features",
                               f"--seed={seed}", cnf], text=True, capture_output=True,
                              timeout=30, check=True).stdout
    auto = route(profile(MODES["entry"]))
    text = profile(MODES["reflect"])
    enabled, = re.findall(r"^c search mirror-choices=([01]) chrono=1 factor-max-variables=1024$", text, re.M)
    if route(text) != auto:
        raise ValueError("base route changed")
    return auto, int(enabled)


def collect(path, host, root, solver, checker, kissat, long=False, broad=False):
    seed, limit, modes = settings(long, broad)
    jobs = panel(host, long, broad)
    lock = Lock()

    workers = len(jobs)

    def worker(slot):
        core = slot if host else None
        for group, i in jobs[slot]:
            with tempfile.TemporaryDirectory() as folder:
                cnf = Path(folder)/"input.cnf"
                cnf.write_bytes(lzma.decompress(load_case(group, i, root)))
                selected, enabled = inspect(cnf, solver, seed)

            def check(row, text, stats):
                if row["mode"] == "focused" and "c Chronological mode: focused" not in text.splitlines():
                    raise ValueError(("focused mode missing", group, i))
                if route(text) != selected:
                    raise ValueError(("route changed", group, i))
                for k in MIRROR:
                    row[k] = int(stats[k]) if enabled and row["mode"] == "reflect" else 0

            for row in measure(i, core, seed, root, solver, checker, kissat, group,
                               flags=modes, limit=limit, annotate=check):
                if long or broad:
                    row["limit"] = limit
                with lock:
                    out.write(json.dumps(dict(row, host=host, group=group,
                                              selected=selected, enabled=enabled))+"\n")
                    print(group, i, row["mode"], row["status"], row["seconds"], flush=True)

    with gzip.open(path, "xt") as out, ThreadPoolExecutor(workers) as pool:
        list(pool.map(worker, range(workers)))


def read(paths, hosts=(1, 2), long=False, broad=False):
    seed, limit, modes = settings(long, broad)
    if len(paths) != len(hosts):
        raise ValueError("need one archive per host, in host order")
    answers, selections, rows = {}, {}, []
    for host, path in zip(hosts, paths):
        expected = {(group, i, mode): (slot if host else 0, position)
                    for slot, jobs in enumerate(panel(host, long, broad))
                    for group, i in jobs
                    for position, mode in enumerate(order(i, seed, True, modes))}
        builds = {}
        with gzip.open(path, "rt") as fp:
            for row in map(json.loads, fp):
                case = row["group"], row["index"]
                mode = row["mode"]
                key = (*case, mode)
                build = mode == "kissat"
                enabled = row["enabled"]
                selection = row["selected"], enabled
                if (row["host"] != host or row["seed"] != seed
                        or row.get("limit", LIMIT) != limit or (long and not enabled)
                        or expected.pop(key, None) != (row["core"], row["position"])
                        or row["selected"] not in ROUTES or enabled not in (0, 1)
                        or selections.setdefault(case, selection) != selection
                        or builds.setdefault(build, row["solver"]) != row["solver"]):
                    raise ValueError(("invalid job", key))
                validate_result(row, True, limit, False, (*METRICS, *SPLIT, *MIRROR), True)
                code = row["status"]
                if code and answers.setdefault(case, code) != code:
                    raise ValueError(("contradictory answers", case))
                if code and not build:
                    pairs, conflicts, found = (row[k] for k in MIRROR)
                    if ((not enabled or mode != "reflect") and (pairs or conflicts or found)
                            or found not in (0, 1) or conflicts > 350000
                            or found and (not pairs or code != 10)):
                        raise ValueError(("invalid reflection counters", key))
                rows.append(row)
        if expected or builds.get(True) == builds.get(False):
            raise ValueError("missing jobs or inconsistent builds")
    return rows


def report(rows):
    limit = rows[0].get("limit", LIMIT)
    solved = {}
    print("mode solved total SAT UNSAT mean-PAR2")
    modes = [*MODES]
    if any(r["mode"] == "focused" for r in rows):
        modes.append("focused")
    for mode in (*modes, "kissat"):
        batch = [r for r in rows if r["mode"] == mode]
        hits = solved[mode] = {(r["group"], r["index"]) for r in batch if r["status"]}
        times = [r["seconds"] if r["status"] else 2*limit for r in batch]
        print(mode, len(hits), len(batch), *(sum(r["status"] == code for r in batch)
                                          for code in (10, 20)), round(sum(times)/len(times), 3))
    for mode in modes[1:]:
        for ref in ("entry", "kissat"):
            print(mode, "vs", ref, "gains", sorted(solved[mode] - solved[ref]),
                  "losses", sorted(solved[ref] - solved[mode]))
    print("enabled by pack", dict(Counter(r["group"] for r in rows
                                          if r["mode"] == "reflect" and r["enabled"])))
    print("checked mirror models", sorted((r["group"], r["index"]) for r in rows
                                          if r.get("Mirror model")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path, nargs="+")
    parser.add_argument("--host", type=int, choices=(0, 1, 2),
                        help="0 for the unpinned refine sample, 1 or 2 for the broad run")
    parser.add_argument("--collect", type=Path, nargs=4, metavar=("ROOT", "BSAT", "CHECKER", "KISSAT"))
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--broad", action="store_true", help="60 seconds across 53 families plus Schur controls")
    choice.add_argument("--long", action="store_true", help="90 seconds on all 30 enabled inputs")
    args = parser.parse_args()
    if args.collect:
        if args.host is None or len(args.archives) != 1:
            parser.error("collection requires --host and one new archive")
        collect(args.archives[0], args.host, *args.collect, long=args.long, broad=args.broad)
    hosts = [args.host] if args.host is not None else (1, 2)
    rows = read(args.archives, hosts, long=args.long, broad=args.broad)
    if args.broad:
        cases = set(representatives())
        for label, main in (("Family representatives", True), ("Additional Schur inputs", False)):
            print(label)
            report([r for r in rows if ((r["group"], r["index"]) in cases) == main])
    else:
        report(rows)
