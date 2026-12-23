"""Paired Linux development measurements. Reuse run.py's limits and supervisor."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import platform
import re
import subprocess

from fetch import CACHE, HERE, MANIFEST, REFERENCES, cases, digest, references
from mixed import fingerprint, generate
from run import BACKEND, LIMIT, LOGIC, MEMORY, execute, source_digest

MIXED = "a4d1a397b190f045a46045cd334766e674d76f91efe4a82dfa449f99abbc3dbb"
SOLVER = LOGIC / "build/release/bsat-smt"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def solve(command, path, case):
    row, out, err, late = execute([*command, path])
    reply = out.decode()
    if late:
        reply = "timeout"
    else:
        require(not row["exit"] and not err, (command, path.name, row, out, err))
        valid = case.accepts(reply) if case else reply == "unsat"
        require(valid, (command, path.name, reply))
    return [reply, row["wall_s"], row["cpu_s"], row["rss_kib"]]


def translation(command, path):
    row, out, err, late = execute([*command, "--cnf-stats", path])
    match = re.fullmatch(rb"variables (\d+) clauses (\d+)", out)
    require(not late and not err and not row["exit"] and match, (path, out, err))
    return [int(match[1]), int(match[2]), row["cpu_s"]]


def profile(flags, path):
    row, out, err, late = execute([SOLVER, *flags, "--profile", "--sat-ms", "200", path])
    match = re.fullmatch(rb"search ([\d.]+) conflicts (\d+) decisions (\d+) propagations (\d+)", err)
    require(not late and not row["exit"] and match and out in (b"unknown", b"unsat"),
            (path, row, out, err))
    return [out.decode(), row["cpu_s"], float(match[1]), *map(int, match.groups()[1:])]


def measure(output, cpu, baseline):
    os.sched_setaffinity(0, {cpu})
    public = list(cases())
    refs = references()
    subprocess.run(["cc", "-std=c11", "-O2", HERE / "measure.c", "-o", CACHE / "measure"],
                   check=True)
    problems = list(generate())
    require(fingerprint(problems) == MIXED, "mixed inputs have changed")
    tools = {"baseline": [baseline.resolve()], "simplify": [SOLVER, "--simplify"],
             **{n: [p] for n, p in refs.items()}}
    report = dict(cpu=next(s.split(":", 1)[1].strip() for s in Path("/proc/cpuinfo").read_text()
                           .splitlines() if s.startswith("model name")), core=cpu,
                  kernel=platform.release(), python=platform.python_version(),
                  compiler=subprocess.check_output(["cc", "--version"], text=True).splitlines()[0],
                  wall_s=LIMIT, bytes=MEMORY, mixed=MIXED, public=digest(MANIFEST),
                  sources=source_digest(), backend=digest(BACKEND/"bin/libbsat_logic.so"),
                  binaries={n: digest(cmd[0]) for n, cmd in tools.items()},
                  run_fields=["reply", "wall_s", "cpu_s", "rss_kib"],
                  cnf_fields=["variables", "clauses", "cpu_s"],
                  profile_fields=["reply", "cpu_s", "search_s", "conflicts", "decisions",
                                  "propagations"], rows={})
    for i, (path, case) in enumerate([(p, None) for _, p in public] +
                                    [(CACHE / p.name, p) for p in problems]):
        if case:
            path.write_text(case.text)
        names = list(tools) if case else ["baseline", "simplify"]
        j = i % len(names)
        runs = {n: solve(tools[n], path, case) for n in names[j:] + names[:j]}
        # The stats pass has no SAT model. Only omit the generated model
        # request, leaving the timed input and all assertions untouched.
        stats_path = path
        if case and case.expected == "sat":
            stats_path = CACHE / "translation.smt2"
            stats_path.write_text(case.text.replace("(get-value (x y))\n", ""))
        row = dict(runs=runs, cnf={n: translation(tools[n], stats_path)
                                   for n in ("baseline", "simplify")})
        if not case and any(run[0] == "timeout" for run in runs.values()):
            row["profile"] = [profile([], path), profile(["--simplify"], path)]
        report["rows"][path.name] = row
        if not case or i % 32 == 0:
            print(i, path.name, *(r[0].split()[0] for r in runs.values()), flush=True)
    save(output, report)
    return report


def save(path, report):
    # One line per input keeps changes to individual measurements reviewable.
    fields = {k: v for k, v in report.items() if k != "rows"}
    rows = [f"    {json.dumps(name)}: {json.dumps(row, separators=(',', ':'))}"
            for name, row in report["rows"].items()]
    path.write_text(json.dumps(fields, indent=2)[:-2] + ',\n  "rows": {\n' +
                    ",\n".join(rows) + "\n  }\n}\n")


def verify(data):
    spec = json.loads(MANIFEST.read_text())
    refs = json.loads(REFERENCES.read_text())
    expect = {Path(c["path"]).name: None for c in spec["cases"]}
    mixed = list(generate())
    require(data["public"] == digest(MANIFEST) and data["mixed"] == fingerprint(mixed) == MIXED,
            "incorrect inputs")
    require(data["wall_s"] == LIMIT and data["bytes"] == MEMORY, "incorrect limits")
    for name, ref in refs.items():
        require(data["binaries"][name] == ref["binary_sha256"], name)
    expect.update((p.name, p) for p in mixed)
    require(list(data["rows"]) == list(expect), "missing or reordered inputs")
    totals = Counter()
    for i, (name, problem) in enumerate(expect.items()):
        row = data["rows"][name]
        tools = ["baseline", "simplify"] + (list(refs) if problem else [])
        j = i % len(tools)
        require(list(row["runs"]) == tools[j:] + tools[:j], name)
        group = problem.expected if problem else "public"
        for tool, (reply, wall, cpu, rss) in row["runs"].items():
            require(0 <= wall < float("inf") and 0 <= cpu < float("inf") and rss >= 0, name)
            if reply == "timeout":
                require(wall >= LIMIT, name)
                totals[group, tool, "par2"] += 2 * LIMIT
            else:
                require(wall <= LIMIT and (problem.accepts(reply) if problem else reply == "unsat"),
                        (name, tool, reply))
                totals[group, tool, "valid"] += 1
                totals[group, tool, "par2"] += wall
        for tool in ("baseline", "simplify"):
            variables, clauses, cost = row["cnf"][tool]
            require(variables >= 1 and clauses >= 2 and cost >= 0, name)
            totals[group, tool, "clauses"] += clauses
            totals[group, tool, "variables"] += variables
        if not problem and any(r[0] == "timeout" for r in row["runs"].values()):
            require(len(row["profile"]) == 2, name)
            for reply, cpu, search, *counters in row["profile"]:
                require(reply in ("unknown", "unsat") and 0 <= search <= cpu + .001 and
                        len(counters) == 3 and min(counters) >= 0, name)
    return totals


def show(data):
    totals = verify(data)
    print(data["cpu"])
    for group, count in (("public", 27), ("sat", 128), ("unsat", 128)):
        for tool in data["binaries"]:
            if (group, tool, "par2") not in totals:
                continue
            print(group, tool, totals[group, tool, "valid"], "mean PAR-2",
                  round(totals[group, tool, "par2"] / count, 6),
                  "clauses", totals.get((group, tool, "clauses"), "-"))


def regressions(data):
    """Development alarms. Always inspect per-family changes before promotion."""
    totals = verify(data)
    losses = []
    for name, row in data["rows"].items():
        a, b = (row["runs"][n][0] for n in ("baseline", "simplify"))
        if a != "timeout" and b == "timeout":
            losses.append(f"lost solve on {name}")
    for group in ("sat", "unsat", "public"):
        for metric, ratio in (("clauses", 1.0), ("par2", 1.10)):
            if totals[group, "simplify", metric] > ratio * totals[group, "baseline", metric]:
                losses.append(f"{group} {metric} exceeded {ratio} times baseline")
    return losses


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--baseline", type=Path, help="run against this baseline instead of reading")
    parser.add_argument("--cpu", type=int, default=2)
    args = parser.parse_args()
    data = (measure(args.report, args.cpu, args.baseline) if args.baseline else
            json.loads(args.report.read_text()))
    show(data)
    warnings = regressions(data)
    if warnings:
        raise SystemExit("\n".join(warnings))
