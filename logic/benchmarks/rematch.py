"""Compare simplified BSAT and three pinned references on the retired QF_BV sample."""
import argparse
from collections import Counter
import json
from pathlib import Path
import platform
import subprocess
import tempfile

from fetch import CACHE, HERE, REFERENCES, digest, references
from holdout import MANIFEST, inputs, require, validate
from holdout_run import CORES, FIELDS, SOLVER, parallel, save, trial
from holdout_verify import CHECKER, TIME, model, proof, setup
from holdout_certify import EXPORT, build_export
from retired_verify import SLOW
from run import BACKEND, LIMIT, MEMORY, classify, source_digest

TOOLS = ["simplify", "bitwuzla", "cvc5", "z3"]
EXTENDED = 60


def order(i):
    start = (i // len(CORES) + i % len(CORES)) % len(TOOLS)
    return TOOLS[start:] + TOOLS[:start]


def measure(output):
    require(not output.exists(), "choose a new report")
    commands = {"simplify": [SOLVER, "--simplify"], **{n: [p] for n, p in references().items()}}
    subprocess.run(["cc", "-std=c11", "-O2", HERE / "measure.c", "-o", CACHE / "measure"], check=True)
    cpu = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text()
               .splitlines() if line.startswith("model name"))
    header = dict(sources=source_digest(), runner=digest(Path(__file__)), manifest=digest(MANIFEST),
                  tools={n: digest(commands[n][0]) for n in TOOLS}, backend=digest(BACKEND / "bin/libbsat_logic.so"),
                  cpu=cpu, kernel=platform.release(), limit_s=LIMIT, address_space=MEMORY, cores=CORES, fields=FIELDS)

    def compare(i, item):
        case, path = item
        row = {n: trial(commands[n], path, case["expected"]) for n in order(i)}
        if i % 96 == 0:
            print(i, flush=True)
        return case["sha256"], row

    rows = dict(parallel(list(inputs()), compare))
    save(output, header, rows=rows)
    summarize(output)


def summarize(scores):
    report = json.loads(scores.read_text())
    files = validate(json.loads(MANIFEST.read_text()))
    require(report["manifest"] == digest(MANIFEST) and report["fields"] == FIELDS and
            report["limit_s"] == LIMIT and report["address_space"] == MEMORY and report["cores"] == CORES,
            "protocol changed")
    require(list(report["tools"]) == TOOLS, "solver list")
    for name, pin in json.loads(REFERENCES.read_text()).items():
        require(report["tools"][name] == pin["binary_sha256"], name)
    rows = report["rows"]
    require(list(rows) == [c["sha256"] for c in files], "case selection")
    totals = {n: Counter() for n in TOOLS}
    for i, (case, row) in enumerate(zip(files, rows.values())):
        require(list(row) == order(i), "solver order")
        for name, (status, out, code, wall, cpu, rss, err) in row.items():
            require(all(0 <= v < float("inf") for v in (wall, cpu, rss)), "metrics")
            expected = case["expected"]
            require(classify(code, out.encode(), err.encode(), wall > LIMIT, expected) == status, name)
            conflict = "sat" if expected == "unsat" else "unsat"
            require(conflict not in out.splitlines(), ("disagreement", name, case["path"]))
            totals[name][status] += 1
            totals[name]["cost_ns"] += round((wall if status == "match" else 2 * LIMIT) * 1e9)
    for stats in totals.values():
        stats["par2"] = stats["cost_ns"] / (len(rows) * 1e9)
    return totals


def verify(scores, output):
    summarize(scores)
    report = json.loads(scores.read_text())
    require(not output.exists() and source_digest() == report["sources"] and
            digest(SOLVER) == report["tools"]["simplify"] and
            digest(BACKEND / "bin/libbsat_logic.so") == report["backend"], "changed solver or output exists")
    setup()
    slow = json.loads(SLOW.read_text())
    require(digest(build_export()) == slow["source"], "export driver changed")
    refs = references()
    command = [SOLVER, "--simplify"]
    files = {c["sha256"]: (c["expected"], p) for c, p in inputs()}
    header = dict(scores=digest(scores), runner=digest(Path(__file__)), checker=digest(CHECKER),
                  independent=digest(SLOW), exporter=digest(EXPORT), model_s=TIME, proof_s=EXTENDED)

    def certify(i, key):
        expected, path = files[key]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            if expected == "sat":
                result = model(command, path, folder, refs)
            elif key in slow["rows"] and "simplify" in slow["rows"][key]:
                cnf = folder / "query.cnf"
                with cnf.open("wb") as stream:
                    subprocess.run([EXPORT, "--simplify", path], stdout=stream, check=True, timeout=TIME)
                require(digest(cnf) == slow["rows"][key]["simplify"]["cnf"], key)
                result = ["archived", digest(cnf)]
            else:
                result = proof(command, path, folder, timeout=EXTENDED)
        if result[0] not in (*refs, "drat-trim", "archived"):
            print(key, result, flush=True)
        return key, result

    selected = [k for k, row in report["rows"].items() if row["simplify"][0] == "match"]
    rows = dict(parallel(selected, certify))
    save(output, header, rows=rows)
    print(Counter(v[0] for v in rows.values()))
    require(all(v[0] in (*refs, "drat-trim", "archived") for v in rows.values()), "unchecked answer")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scores", type=Path)
    parser.add_argument("--verify", type=Path)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    if args.verify:
        verify(args.scores, args.verify)
    else:
        if not args.summary:
            measure(args.scores)
        for name, stats in summarize(args.scores).items():
            print(name, stats)
