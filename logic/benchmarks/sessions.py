"""Compare repeated and changing scopes. Run on Linux after external_run.py."""
import argparse
import json
import os
from pathlib import Path
from statistics import median
import tempfile

from fetch import CACHE, digest
from run import LOGIC, MEMORY, execute, source_digest


def session(changing, rounds):
    script = ["(set-logic QF_BV)(declare-const x (_ BitVec 8))(declare-const y (_ BitVec 8))",
              "(assert (= (bvadd x y) #x00))"]
    expected = []
    for i in range(rounds):
        v = i % 256 if changing else 1
        script.append(f"(push 1)(assert (= x #x{v:02x}))(check-sat)"
                      f"(check-sat-assuming ((distinct y #x{(-v)%256:02x})))(pop 1)(check-sat)")
        expected.extend([b"sat", b"unsat", b"sat"])
    return "\n".join(script), expected


def benchmark(old, cpu, rounds):
    os.sched_setaffinity(0, {cpu})
    new = LOGIC / "build/release/bsat-smt"
    commands = {"fresh": [new], "previous": [old.resolve(), "--incremental"],
                "current": [new, "--incremental"]}
    report = dict(sources=source_digest(), runner=digest(Path(__file__)), core=cpu,
                  baseline=digest(old), candidate=digest(new), rounds=rounds,
                  address_space=MEMORY, wall_s=30, workloads={})
    order = list(commands)
    for family in ["repeated", "changing"]:
        text, expected = session(family == "changing", rounds)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scope.smt2"
            path.write_text(text)
            rows = {n: [] for n in commands}
            report["workloads"][family] = dict(input=digest(path), queries=len(expected), runs=rows)
            for _ in range(6):
                for name in order:
                    row, out, err, late = execute([*commands[name], path], timeout=30)
                    if late or row["exit"] or err or out.split() != expected:
                        raise ValueError((family, name, row, err[:200]))
                    rows[name].append(row)
                order.append(order.pop(0))
            for name, runs in rows.items():
                print(family, name, round(median(r["wall_s"] for r in runs), 5),
                      max(r["rss_kib"] for r in runs))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--rounds", type=int, default=1000)
    parser.add_argument("--cpu", type=int, default=2)
    args = parser.parse_args()
    result = benchmark(args.baseline, args.cpu, args.rounds)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
