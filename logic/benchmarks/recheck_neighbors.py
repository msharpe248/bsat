"""Repeat family score changes on both hosts, including untimed model or proof checks."""
import argparse
import json
from pathlib import Path
import tempfile

from fetch import digest, references
from gate_study import trial
from holdout import inputs, require
from holdout_run import CORES, SOLVER, parallel, save
from holdout_verify import CHECKER, TIME, model, proof, setup
from run import BACKEND, MEMORY, source_digest


def changes(rows):
    def solved(runs):
        return sum(r["outcome"] == "match" for r in runs) > len(runs) // 2
    return {k for k, pair in rows.items() if solved(pair["before"]) != solved(pair["after"])}


def run(previous, reports, output):
    commands = {"before": previous.resolve(), "after": SOLVER}
    refs = references()
    setup()
    header = dict(sources=source_digest(), runner=digest(Path(__file__)), reports=[digest(p) for p in reports],
                  backend=digest(BACKEND / "bin/libbsat_logic.so"), checker=digest(CHECKER),
                  binaries={k: digest(v) for k, v in commands.items()}, address_space=MEMORY,
                  tools={k: digest(v) for k, v in refs.items()}, cores=CORES, limit_s=1, diagnostic_s=TIME)
    data = [json.loads(p.read_text()) for p in reports]
    require(not output.exists() and any(all(header[k] == r[k] for k in
            ("sources", "backend", "tools", "checker", "address_space", "cores", "limit_s", "diagnostic_s"))
            and all(r["binaries"][k] == v for k, v in header["binaries"].items()) for r in data),
            "review controls")
    selected = sorted(set.union(*(changes(r["rows"]) for r in data)))
    files = {case["sha256"]: (case["expected"], path) for case, path in inputs()}

    def repeat(i, key):
        expected, path = files[key]
        row = {name: [] for name in commands}
        for j in range(3):
            for name in list(commands)[::(-1 if (i + j) % 2 else 1)]:
                cmd = [commands[name], "--simplify"]
                row[name].append([trial(cmd, path, expected, limit) for limit in (1, TIME)])
        for name, program in commands.items():
            with tempfile.TemporaryDirectory() as tmp:
                cmd = [program, "--simplify"]
                evidence = (model(cmd, path, Path(tmp), refs) if expected == "sat"
                            else proof(cmd, path, Path(tmp)))
                require(evidence[0] in (*refs, "drat-trim"), (key, name, evidence))
                row[name + "_checked"] = evidence
        return key, row

    save(output, header, rows=dict(parallel(selected, repeat)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("reports", type=Path, nargs="+")
    args = parser.parse_args()
    run(args.previous, args.reports, args.output)
