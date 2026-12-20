"""Compare fixed invocations, including the automatic competition selector."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import lzma
from pathlib import Path
import random
import re
import subprocess
import tempfile
from threading import Lock

from propagation import load_case
from restart_work import METRICS, SPLIT, inputs_for, measure, order, validate_result

FLAGS = {"default": [], "relations": ["--profile", "relations", "--fast-input"],
         "entry": ["--profile", "competition-auto"]}
ROUTES = {"default", "relations", "direct-walk", "pair-resolution",
          "group-cover", "packing-sweep", "factored"}
PACKING = ("focus", "reordered")
LOCAL_SEEDS = {"confirm": 2105, "confirm-default": 1}
LOCAL = (*PACKING, *LOCAL_SEEDS)
CONFIRM = (*LOCAL_SEEDS, "confirm-linux")


def configurations(group):
    if group == "refine":
        return {"entry": FLAGS["entry"], "search": ["--profile", "competition-search"],
                "selective": ["--profile", "competition-selective"]}
    if group in ("changed", *CONFIRM):
        return {"entry": FLAGS["entry"], "search": ["--profile", "competition-search"]}
    if group in PACKING:
        return dict(FLAGS, sweep=["--profile", "packing-sweep", "--fast-input"])
    return FLAGS


def shuffle_packing(data, seed):
    """Packing inputs have one clause per line and no comments."""
    rng = random.Random(seed)
    header, *clauses = data.splitlines()
    p, cnf, n, m = header.split()
    if (p, cnf) != (b"p", b"cnf") or len(clauses) != int(m):
        raise ValueError(header)
    names = [str(i).encode() for i in range(1, int(n)+1)]
    rng.shuffle(names)
    mapping = {str(i).encode(): name for i, name in enumerate(names, 1)}
    mapping.update({b"-"+lit: b"-"+name for lit, name in mapping.items()})
    for i, line in enumerate(clauses):
        row = line.split()
        if row.pop() != b"0":
            raise ValueError("missing terminator")
        row = [mapping[lit] for lit in row]
        rng.shuffle(row)
        clauses[i] = b" ".join(row + [b"0"])
    rng.shuffle(clauses)
    return header + b"\n" + b"\n".join(clauses) + b"\n"


# All transfer97 inputs solved by at least one mode, with at least one
# wall time above 0.5 seconds at seed 2091. Distribute slow jobs over cores.
EXTENDED = (42, 75, 78, 54, 77, 50, 29, 65,
            51, 52, 53, 60, 69, 38, 79, 17,
            28, 32, 62, 63, 64, 66, 76, 49,
            20, 1, 68)


# All transfer97 inputs whose effective options differ under competition-search.
CHANGED = (21, 22, 40, 41, 43, 73, 74, 78, 42, 75)


def panel(group, host):
    if group in PACKING and host == 0:
        return [i for i, case in enumerate(inputs_for("focus")) if case["family"] == "packing"], 2084, 8
    if group in LOCAL_SEEDS and host == 0:
        return range(len(inputs_for("confirm"))), LOCAL_SEEDS[group], 20
    if host not in (1, 2):
        raise ValueError("host must be 1 or 2")
    if group == "confirm-linux":
        return range(len(inputs_for("confirm"))), 2104+host, 20
    if group == "changed":
        return CHANGED, 2102+host, 40
    if group == "extended":
        return EXTENDED, 2100+host, 40
    ids = range(len(inputs_for(group)))
    if group == "refine":
        return ids, 1 if host == 1 else 2113, 15
    if group == "transfer97":
        return ids[host-1::2], 2091, 15
    if group == "entry":
        return ids[host-1::2], 2081, 30
    if group == "wide":
        return ids, 2081+host, 4
    raise ValueError(group)


def route(text):
    match = re.findall(r"^c route (\S+)$", text, re.M)
    if len(match) != 1 or match[0] not in ROUTES:
        raise ValueError(("invalid route", match))
    return match[0]


def source_pack(group):
    if group in PACKING:
        return "focus"
    if group in ("extended", "changed"):
        return "transfer97"
    return "confirm" if group in CONFIRM else group


def collect(path, group, host, root, solver, checker, kissat):
    indices, seed, limit = panel(group, host)

    source = source_pack(group)
    lock = Lock()
    workers = 8 if host else (6 if group in LOCAL_SEEDS else 4)

    def worker(slot):
        core = slot if host else None
        prefix = ["taskset", "-c", str(core)] if host else []
        for i in indices[slot::workers]:
            def prepare(data):
                return shuffle_packing(data, 7080+i) if group == "reordered" else data

            # A timeout can suppress all stdout. Inspect every route separately
            # and cross-check it with the timed run whenever that finishes.
            with tempfile.TemporaryDirectory() as folder:
                cnf = Path(folder)/"input.cnf"
                cnf.write_bytes(prepare(lzma.decompress(load_case(source, i, root))))
                cmd = [*prefix, solver, *FLAGS["entry"], "--stats",
                       "--features", f"--seed={seed}", cnf]
                selected = route(subprocess.run(cmd, capture_output=True, text=True,
                                                check=True, timeout=30).stdout)

            def check(row, text, stats):
                if row["mode"] in ("entry", "search", "selective") and route(text) != selected:
                    raise ValueError(("route changed", i))

            for r in measure(i, core, seed, root, solver, checker, kissat, source,
                             flags=configurations(group), limit=limit, annotate=check, transform=prepare):
                with lock:
                    out.write(json.dumps(dict(r, host=host, group=group, selected=selected))+"\n")
                    print(i, selected, r["mode"], r["status"], r["seconds"], flush=True)

    with gzip.open(path, "xt") as out, ThreadPoolExecutor(workers) as pool:
        list(pool.map(worker, range(workers)))


def read(group, archives, hosts=None):
    if hosts is None:
        hosts = (0,) if group in LOCAL else (1, 2)
    if len(archives) != len(hosts):
        raise ValueError("supply both archives in host order, or one with --host")
    answers, routes, rows = {}, {}, []
    for host, path in zip(hosts, archives):
        indices, seed, limit = panel(group, host)
        builds = {}
        expected = {(i, mode): (slot % 8 if host else 0, pos)
                    for slot, i in enumerate(indices)
                    for pos, mode in enumerate(order(i, seed, True, configurations(group)))}
        with gzip.open(path, "rt") as fp:
            for r in map(json.loads, fp):
                i, mode = r["index"], r["mode"]
                build = mode == "kissat"
                if (r["host"] != host or r["group"] != group or r["seed"] != seed
                        or expected.pop((i, mode), None) != (r["core"], r["position"])
                        or builds.setdefault(build, r["solver"]) != r["solver"]
                        or type(r["status"]) is not int or type(r["seconds"]) not in (int, float)
                        or r["selected"] not in ROUTES
                        or routes.setdefault(i, r["selected"]) != r["selected"]):
                    raise ValueError(("invalid job", i, mode))
                validate_result(r, True, limit, False, (*METRICS, *SPLIT), True)
                if r["status"] and answers.setdefault(i, r["status"]) != r["status"]:
                    raise ValueError(("inconsistent result", i))
                rows.append(r)
        if expected or builds.get(True) == builds.get(False):
            raise ValueError("incomplete panel or inconsistent builds")
    return rows


def audit(group, root, solver, rows):
    """Check the measured subset against all inputs in its source pack."""
    if group not in ("changed", "refine", *CONFIRM):
        raise ValueError("audit requires a search comparison")
    source = source_pack(group)
    expected = {r["index"]: r["selected"] for r in rows}
    matched = {}
    flags = configurations(group)
    baseline = "mirror-choices=0 chrono=1 factor-max-variables=1024"
    cmd = [solver, "--stats", "--show-profile", "--features"]
    with tempfile.TemporaryDirectory() as folder:
        cnf = Path(folder)/"input.cnf"

        def inspect(options):
            return subprocess.run([*cmd, *options, cnf], text=True, capture_output=True,
                                  timeout=30, check=True).stdout

        for i in range(len(inputs_for(source))):
            cnf.write_bytes(lzma.decompress(load_case(source, i, root)))
            selected = route(inspect(flags["entry"]))
            output = inspect(flags["search"])
            if selected != route(output):
                raise ValueError(("base route differs", i))
            opts, = re.findall(r"^c search (.+)$", output, re.M)
            if group == "refine":
                narrowed = inspect(flags["selective"])
                actual, = re.findall(r"^c search (.+)$", narrowed, re.M)
                if route(narrowed) != selected or selected != expected[i]:
                    raise ValueError(("selective route differs", i))
                if actual not in (baseline, opts) or actual.split()[0] != opts.split()[0]:
                    raise ValueError(("unexpected selective settings", i))
                matched[i] = selected
                print(i, selected, opts, "selective", actual)
            elif opts != baseline:
                restored = inspect([*flags["search"], "--no-mirror-choices", "--chrono",
                                    "--factor-max-variables=1024"])
                if route(restored) != selected or f"c search {baseline}" not in restored.splitlines():
                    raise ValueError(("override failed", i))
                matched[i] = selected
                print(i, selected, opts)
    if expected != matched:
        raise ValueError("measured cases differ from active rules")


def paired_families(group, rows, candidate="search"):
    """Compare only runs with a common answer when summing elapsed time."""
    cases = inputs_for(source_pack(group))
    paired = {(r["index"], r["host"], r["mode"]): r for r in rows}
    families = {}
    for row in rows:
        if row["mode"] == "entry":
            i = row["index"]
            other = paired[i, row["host"], candidate]
            families.setdefault(cases[i]["family"], []).append((row, other))
    for family, pairs in sorted(families.items()):
        common = [(a, b) for a, b in pairs if a["status"] and b["status"]]
        gains = sum(not a["status"] and bool(b["status"]) for a, b in pairs)
        losses = sum(bool(a["status"]) and not b["status"] for a, b in pairs)
        yield (family, len(pairs), gains, losses, len(common),
               round(sum(a["seconds"] for a, _ in common), 3),
               round(sum(b["seconds"] for _, b in common), 3))


def report(group, rows):
    limit = panel(group, 0 if group in LOCAL else 1)[2]
    print("routes per run", dict(Counter(r["selected"] for r in rows if r["mode"] == "entry")))
    print("mode solved runs SAT UNSAT mean-PAR2")
    solved = {}
    for mode in (*configurations(group), "kissat"):
        batch = [r for r in rows if r["mode"] == mode]
        hits = solved[mode] = {(r["index"], r["host"]) for r in batch if r["status"]}
        times = [r["seconds"] if r["status"] else 2*limit for r in batch]
        print(mode, len(hits), len(batch), *(sum(r["status"] == code for r in batch)
                                          for code in (10, 20)), round(sum(times)/len(times), 3))
    candidate = next(mode for mode in ("selective", "search", "entry") if mode in solved)
    for ref in solved:
        if ref == candidate:
            continue
        print(candidate, "vs", ref, "gains", sorted(solved[candidate] - solved[ref]),
              "losses", sorted(solved[ref] - solved[candidate]))
    if candidate != "entry":
        print(f"family pairs gains losses common entry-seconds-common {candidate}-seconds-common")
        for result in paired_families(group, rows, candidate):
            print(*result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=("entry", "wide", "transfer97", "extended",
                                          "changed", "refine", *PACKING, *CONFIRM))
    parser.add_argument("archives", type=Path, nargs="+")
    parser.add_argument("--host", type=int, choices=(1, 2))
    parser.add_argument("--collect", type=Path, nargs=4, metavar=("ROOT", "BSAT", "CHECKER", "KISSAT"))
    parser.add_argument("--audit", type=Path, nargs=2, metavar=("ROOT", "BSAT"))
    args = parser.parse_args()
    if args.group in LOCAL and args.host:
        parser.error("this panel uses one unpinned local host")
    if args.collect:
        if (not args.host and args.group not in LOCAL) or len(args.archives) != 1:
            parser.error("collection needs --host and one new archive")
        collect(args.archives[0], args.group, args.host or 0, *args.collect)
    rows = read(args.group, args.archives, [args.host] if args.host else None)
    if args.audit:
        audit(args.group, *args.audit, rows)
    report(args.group, rows)
