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


def configurations(group):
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


def panel(group, host):
    if group in PACKING and host == 0:
        return [i for i, case in enumerate(inputs_for("focus")) if case["family"] == "packing"], 2084, 8
    if host not in (1, 2):
        raise ValueError("host must be 1 or 2")
    ids = range(len(inputs_for(group)))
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


def collect(path, group, host, root, solver, checker, kissat):
    indices, seed, limit = panel(group, host)

    source = "focus" if group in PACKING else group
    lock = Lock()
    workers = 8 if host else 4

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
                if row["mode"] == "entry" and route(text) != selected:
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
        hosts = (0,) if group in PACKING else (1, 2)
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


def report(group, rows):
    limit = panel(group, 0 if group in PACKING else 1)[2]
    print("routes per run", dict(Counter(r["selected"] for r in rows if r["mode"] == "entry")))
    print("mode solved runs SAT UNSAT mean-PAR2")
    solved = {}
    for mode in (*configurations(group), "kissat"):
        batch = [r for r in rows if r["mode"] == mode]
        hits = solved[mode] = {(r["index"], r["host"]) for r in batch if r["status"]}
        times = [r["seconds"] if r["status"] else 2*limit for r in batch]
        print(mode, len(hits), len(batch), *(sum(r["status"] == code for r in batch)
                                          for code in (10, 20)), round(sum(times)/len(times), 3))
    for ref in solved:
        if ref == "entry":
            continue
        print("entry vs", ref, "gains", sorted(solved["entry"] - solved[ref]),
              "losses", sorted(solved[ref] - solved["entry"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=("entry", "wide", "transfer97", *PACKING))
    parser.add_argument("archives", type=Path, nargs="+")
    parser.add_argument("--host", type=int, choices=(1, 2))
    parser.add_argument("--collect", type=Path, nargs=4, metavar=("ROOT", "BSAT", "CHECKER", "KISSAT"))
    args = parser.parse_args()
    if args.group in PACKING and args.host:
        parser.error("the packing panel uses one unpinned local host")
    if args.collect:
        if (not args.host and args.group not in PACKING) or len(args.archives) != 1:
            parser.error("collection needs --host and one new archive")
        collect(args.archives[0], args.group, args.host or 0, *args.collect)
    report(args.group, read(args.group, args.archives, [args.host] if args.host else None))
