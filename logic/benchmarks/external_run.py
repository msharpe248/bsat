"""Measure the frozen external suite or validate an existing report offline."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import platform
import subprocess

from external import CACHE, MANIFEST, inputs
from fetch import HERE, REFERENCES, digest, references
from run import BACKEND, LIMIT, LOGIC, MEMORY, classify, execute, source_digest


def run(output, candidate, cpu):
    os.sched_setaffinity(0, {cpu})
    files = list(inputs())
    subprocess.run(["cc", "-std=c11", "-O2", HERE / "measure.c", "-o", CACHE / "measure"], check=True)
    solver = LOGIC / "build/release/bsat-smt"
    commands = {"original": [solver], "simplify": [solver, "--simplify"]}
    if not candidate:
        commands = {"baseline": [solver], **{n: [p] for n, p in references().items()}}
    model = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text()
                 .splitlines() if line.startswith("model name"))
    report = dict(manifest=digest(MANIFEST), cpu=model, kernel=platform.release(), core=cpu,
                  sources=source_digest(), backend=digest(BACKEND / "bin/libbsat_logic.so"),
                  runner=digest(Path(__file__)), measure=digest(HERE / "measure.c"),
                  compiler=subprocess.check_output(["cc", "--version"], text=True).splitlines()[0],
                  tools={name: digest(argv[0]) for name, argv in commands.items()},
                  wall_s=LIMIT, address_space=MEMORY,
                  fields=["outcome", "stdout", "exit", "wall_s", "cpu_s", "rss_kib", "diagnostic"],
                  rows={})
    names = list(commands)
    for i, (case, path) in enumerate(files):
        runs = report["rows"][case["sha256"]] = {}
        for name in names:
            metrics, out, err, late = execute([*commands[name], path])
            status = classify(metrics["exit"], out, err, late, case["expected"])
            diag = err.replace(str(path).encode(), b"input")[:180].decode(errors="replace")
            runs[name] = [status, out[:256].decode(errors="replace"), metrics["exit"],
                          metrics["wall_s"], metrics["cpu_s"], metrics["rss_kib"], diag]
            if status not in ("match", "timeout"):
                print(i, name, status, case["path"], diag[:100], flush=True)
        names.append(names.pop(0))
    rows = report.pop("rows")
    lines = [f'    "{key}": {json.dumps(row, separators=(",", ":"))}' for key, row in rows.items()]
    output.write_text(json.dumps(report, indent=2)[:-2] + ',\n  "rows": {\n' +
                      ",\n".join(lines) + "\n  }\n}\n")


def check(report):
    def require(condition, message):
        if not condition:
            raise ValueError(message)
    files = json.loads(MANIFEST.read_text())["files"]
    require(report["manifest"] == digest(MANIFEST) and report["wall_s"] == LIMIT
            and report["address_space"] == MEMORY, "input or limits changed")
    refs = json.loads(REFERENCES.read_text())
    names = list(report["tools"])
    require(names in (["baseline", *refs], ["original", "simplify"]), "tool list")
    if "baseline" in names:
        for n in refs:
            require(report["tools"][n] == refs[n]["binary_sha256"], n)
    require(len(files) == 512 and list(report["rows"]) == [c["sha256"] for c in files], "inputs")
    totals = {n: Counter() for n in names}
    for case, row in zip(files, report["rows"].values()):
        require(list(row) == names, case["path"])
        for n, (result, out, code, wall, cpu, rss, err) in row.items():
            require(0 <= wall < float("inf") and 0 <= cpu < float("inf") and rss >= 0, n)
            status = classify(code, out.encode(), err.encode(), wall > LIMIT, case["expected"])
            require(status == result, (case["path"], status, result))
            totals[n][case["expected"] if status == "match" else status] += 1
            totals[n]["cost"] += wall if result == "match" else 2 * LIMIT
        names.append(names.pop(0))
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--run", choices=["baseline", "candidate"])
    parser.add_argument("--cpu", type=int, default=2)
    args = parser.parse_args()
    if args.run:
        run(args.report, args.run == "candidate", args.cpu)
    totals = check(json.loads(args.report.read_text()))
    for tool, counts in totals.items():
        cost = counts.pop("cost")
        print(tool, dict(counts), "PAR-2", None if counts["disagreement"] else round(cost / 512, 6))
    if any(c["disagreement"] or c["crash"] for c in totals.values()):
        raise SystemExit(1)
