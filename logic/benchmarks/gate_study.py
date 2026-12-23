"""Isolate gate rewrites on the retired holdout. Use temporary Linux binaries."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import tempfile

from ablate import build
from fetch import CACHE, HERE, digest
from holdout import inputs, require
from holdout_run import SOLVER, check, parallel, save
from run import BACKEND, LOGIC, MEMORY, classify, execute, source_digest

SCORES = [LOGIC / f"benchmark_results/holdout-1-{h}.json" for h in ("ai01", "ai02")]
PROFILE = re.compile(rb"search ([\d.]+) conflicts (\d+) decisions (\d+) propagations (\d+)")


def selection():
    reports = [json.loads(p.read_text()) for p in SCORES]
    files = check(reports[0])
    check(reports[1])
    for case in files:
        key = case["sha256"]
        pair = [r["rows"][key] for r in reports]
        if all(r["default"][0] == "match" and r["simplify"][0] != "match" for r in pair):
            yield key, "loss"
        elif case["family"] in ("PSPACE", "Brummayer") and all(
                r["default"][0] != "match" and r["simplify"][0] == "match" for r in pair):
            yield key, "gain"


def variants(source):
    hit = "if (g->result) return g->result;"
    fold = re.compile(r"(if \(f->cache\) \{\n)(        if \((?:x ==|cond ==).*?)(        g = lookup\(f, (AND|XOR|ITE),)", re.S)
    require(source.count(hit) == 3 and [m[4] for m in fold.finditer(source)] == ["AND", "XOR", "ITE"],
            "review gate sites")
    yield "no-sharing", source.replace(hit, "")
    for gate in ("AND", "XOR", "ITE", "all"):
        def disable(m):
            return m[1] + m[3] if gate in ("all", m[4]) else m[0]
        yield "no-fold-" + gate, fold.sub(disable, source)
    yield "word-only", fold.sub(r"\1\3", source).replace(hit, "")


def trial(argv, path, expected, timeout):
    m, out, err, late = execute([*argv, "--profile", path], timeout=timeout)
    status = classify(m["exit"], out, err, late, expected)
    require(out in (b"", expected.encode()) and status in ("match", "timeout", "resource", "error"),
            (path, out, err[:100]))
    profile = PROFILE.fullmatch(err)
    require(status != "match" or profile, path)
    row = dict(**m, reply=out.decode(), outcome=status)
    if profile:
        row.update(search_s=float(profile[1]), conflicts=int(profile[2]),
                   decisions=int(profile[3]), propagations=int(profile[4]))
    elif err:
        row["error"] = err.replace(str(path).encode(), b"input").decode()
    return row


def run(output, folder):
    require(not output.exists(), "choose a new output path")
    subprocess.run(["cc", "-std=c11", "-O2", HERE / "measure.c", "-o", CACHE / "measure"], check=True)
    commands = {"default": [SOLVER], "simplify": [SOLVER, "--simplify"]}
    for name, src in variants((LOGIC / "src/lower.c").read_text()):
        commands[name] = [build(folder, name, src), "--simplify"]
    header = dict(scores=[digest(p) for p in SCORES], sources=source_digest(), runner=digest(Path(__file__)),
                  backend=digest(BACKEND / "bin/libbsat_logic.so"), address_space=MEMORY,
                  binaries={name: digest(cmd[0]) for name, cmd in commands.items()})
    files = {c["sha256"]: (c, path) for c, path in inputs()}
    selected = dict(selection())
    rows = {k: {name: {"runs": []} for name in commands} for k in selected}
    jobs = [(k, n) for label in ("loss", "gain") for k in selected if selected[k] == label for n in commands]

    def measure(i, job):
        key, name = job
        case, path = files[key]
        argv = commands[name]
        stats = rows[key][name]
        loss = selected[key] == "loss"
        if loss:
            m, out, err, late = execute([*argv, "--cnf-stats", path], timeout=5)
            cnf = re.fullmatch(rb"variables (\d+) clauses (\d+)", out)
            require(cnf and not m["exit"] and not err and not late, name)
            stats.update(variables=int(cnf[1]), clauses=int(cnf[2]))
        for _ in range(3 if loss else 1):
            stats["runs"].append(trial(argv, path, case["expected"], 5 if loss else 1))
        if loss:
            print(key[:8], name, stats["clauses"], stats["runs"][0].get("conflicts"),
                  [round(r["wall_s"], 3) for r in stats["runs"]], flush=True)

    parallel(jobs, measure)
    save(output, header, rows=rows)
    for name in commands:
        print(name, Counter(rows[k][name]["runs"][0]["outcome"] for k in rows if selected[k] == "gain"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    with tempfile.TemporaryDirectory() as temp:
        run(parser.parse_args().output, Path(temp))
