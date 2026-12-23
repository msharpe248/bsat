"""Run holdout-1 on Linux or recompute its scores offline."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import subprocess

from fetch import CACHE, HERE, REFERENCES, digest, references
from holdout import MANIFEST, inputs, require, validate
from run import BACKEND, LIMIT, LOGIC, MEMORY, classify, execute, source_digest

PREVIOUS = LOGIC.parent / "previous"
SOLVER = LOGIC / "build/release/bsat-smt"
TOOLS = ["previous", "default", "simplify", "bitwuzla", "cvc5", "z3"]
CORES = list(range(2, 8))
FIELDS = ["outcome", "stdout", "exit", "wall_s", "cpu_s", "rss_kib", "diagnostic"]
PROTOCOL = dict(reference="cvc5", min_solved_pct=95, max_par2_pct=110, repeat_stride=16,
                cores=CORES, wall_s=1.0, address_space=1073741824, file_limit=65536,
                previous="b116348cd5521456ea9e1da1a12a69eda235bae9",
                previous_sources="c4d533c2f3f6a63abdd8cdfa2b8430a71e7b0da9acccec316ba919a5142bae96",
                sources="553df76f62c610878620e90f71c5ac91c0e200e23f04b29691f759e35e018cdf")


def order(i, repeat):
    start = (i // len(CORES) + i % len(CORES) + int(repeat)) % len(TOOLS)
    return TOOLS[start:] + TOOLS[:start]


def parallel(items, action):
    # Each thread launches at most one child at a time. Linux inherits
    # the calling thread's affinity across fork and exec.
    def shard(slot):
        os.sched_setaffinity(0, {CORES[slot]})
        for i in range(slot, len(items), len(CORES)):
            result[i] = action(i, items[i])

    result = [None] * len(items)
    with ThreadPoolExecutor(len(CORES)) as pool:
        list(pool.map(shard, range(len(CORES))))
    return result


def trial(command, path, expected):
    m, out, err, late = execute([*command, path])
    status = classify(m["exit"], out, err, late, expected)
    streams = [s.replace(str(path).encode(), b"input").decode(errors="replace") for s in (out, err)]
    return [status, streams[0], m["exit"], m["wall_s"], m["cpu_s"], m["rss_kib"], streams[1]]


def setup():
    require(source_digest() == PROTOCOL["sources"] and
            source_digest(PREVIOUS) == PROTOCOL["previous_sources"], "solver sources changed")
    require(LIMIT == PROTOCOL["wall_s"] and MEMORY == PROTOCOL["address_space"], "limits")
    commands = {"previous": [PREVIOUS / "logic/build/release/bsat-smt"], "default": [SOLVER],
                "simplify": [SOLVER, "--simplify"], **{k: [v] for k, v in references().items()}}
    require(list(commands) == TOOLS, "reference order")
    subprocess.run(["cc", "-std=c11", "-O2", HERE / "measure.c", "-o", CACHE / "measure"], check=True)
    for name, command in commands.items():
        control = trial(command, LOGIC / "examples/metadata.smt2", "sat")
        require(control[0] == "match", (name, control))
    return commands


def save(path, header, **sections):
    # One line per case for small, reviewable diffs.
    with path.open("x") as stream:
        stream.write(json.dumps(header, indent=2)[:-2])
        for key, rows in sections.items():
            stream.write(',\n  "' + key + '": {\n')
            stream.write(",\n".join(f'    "{k}": ' + json.dumps(v, separators=(",", ":"))
                                    for k, v in rows.items()))
            stream.write("\n  }")
        stream.write("\n}\n")


def measure(output):
    require(not output.exists(), "choose a new output path")
    commands = setup()
    files = list(inputs())
    cpu = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text()
               .splitlines() if line.startswith("model name"))
    header = dict(started=datetime.now(timezone.utc).isoformat(), cpu=cpu, kernel=platform.release(),
                  compiler=subprocess.check_output(["cc", "--version"], text=True).splitlines()[0],
                  protocol=PROTOCOL, manifest=digest(MANIFEST), backend=digest(BACKEND / "bin/libbsat_logic.so"),
                  harness={f: digest(HERE / f) for f in ("measure.c", "run.py", "holdout.py", "holdout_run.py")},
                  tools={k: digest(cmd[0]) for k, cmd in commands.items()}, fields=FIELDS)

    def batch(items, repeat):
        def run_case(i, item):
            case, path = item
            row = {n: trial(commands[n], path, case["expected"]) for n in order(i, repeat)}
            if i % 96 == 0:
                print("repeat" if repeat else "primary", i, flush=True)
            return case["sha256"], row
        return dict(parallel(items, run_case))

    rows = batch(files, False)
    repeats = batch(files[::PROTOCOL["repeat_stride"]], True)
    save(output, header, rows=rows, repeats=repeats)


def check(report):
    files = validate(json.loads(MANIFEST.read_text()))
    require(report["manifest"] == digest(MANIFEST) and report["protocol"] == PROTOCOL
            and report["fields"] == FIELDS, "manifest or protocol changed")
    tools = report["tools"]
    require(list(tools) == TOOLS and tools["default"] == tools["simplify"], "tools")
    for name, pin in json.loads(REFERENCES.read_text()).items():
        require(tools[name] == pin["binary_sha256"], name)
    for section, items in (("rows", files), ("repeats", files[::PROTOCOL["repeat_stride"]])):
        rows = report[section]
        require(list(rows) == [r["sha256"] for r in items], section)
        for i, (case, row) in enumerate(zip(items, rows.values())):
            require(list(row) == order(i, section == "repeats"), "solver order")
            for name, (status, out, code, wall, cpu, rss, err) in row.items():
                require(all(0 <= v < float("inf") for v in (wall, cpu, rss)), "metrics")
                expected = case["expected"]
                outcome = classify(code, out.encode(), err.encode(), wall > LIMIT, expected)
                require(status == outcome, (case["path"], name, status, outcome))
                # A conflicting reply disqualifies even if it arrived late or the process failed.
                conflict = "unsat" if expected == "sat" else "sat"
                require(conflict not in out.splitlines(), ("disagreement", name, case["path"]))
    return files


def summarize(rows):
    totals = {n: Counter() for n in TOOLS}
    for row in rows:
        matched = {n for n in TOOLS if row[n][0] == "match"}
        for name, (status, out, _, wall, cpu, rss, _) in row.items():
            counts = totals[name]
            counts[out if status == "match" else status] += 1
            counts["solved"] += name in matched
            counts["unique"] += matched == {name}
            counts["cost_ns"] += round((wall if status == "match" else 2 * LIMIT) * 1e9)
            counts["cpu_s"] += cpu
            counts["peak_kib"] = max(counts["peak_kib"], rss)
            counts["gained"] += name in matched and "default" not in matched
            counts["lost"] += name not in matched and "default" in matched
    for counts in totals.values():
        counts["par2"] = counts["cost_ns"] / (len(rows) * 10**9)
    return totals


def meets_bar(totals, name):
    ref, test = totals[PROTOCOL["reference"]], totals[name]
    return (100 * test["solved"] >= PROTOCOL["min_solved_pct"] * ref["solved"] and
            100 * test["cost_ns"] <= PROTOCOL["max_par2_pct"] * ref["cost_ns"])


def display(report):
    files = check(report)
    rows = list(report["rows"].values())
    totals = summarize(rows)
    for name, counts in totals.items():
        print(name, dict(counts), "performance bar", meets_bar(totals, name))
    print("Family", "N", *TOOLS, "+simplify", "-simplify", sep="\t")
    for family in sorted({r["family"] for r in files}):
        group = [row for item, row in zip(files, rows) if item["family"] == family]
        stats = summarize(group)
        print(family, len(group), *(stats[n]["solved"] for n in TOOLS),
              stats["simplify"]["gained"], stats["simplify"]["lost"], sep="\t")
    subset = [report["rows"][k] for k in report["repeats"]]
    again = list(report["repeats"].values())
    a, b = summarize(subset), summarize(again)
    for n in TOOLS:
        changes = sum(x[n][0] != y[n][0] for x, y in zip(subset, again))
        print(n, "changed", changes, "PAR-2", round(a[n]["par2"], 6), round(b[n]["par2"], 6))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if args.run:
        measure(args.output)
    display(json.loads(args.output.read_text()))
