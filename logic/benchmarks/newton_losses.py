"""Alternate the two builds on every loss against the last full development run."""
import argparse
import json
from pathlib import Path

from fetch import digest
from holdout import inputs, require
from holdout_run import CORES, SOLVER, parallel, save, trial
from run import BACKEND, LIMIT, LOGIC, MEMORY, source_digest

REPEATS = 6


def selection():
    folder = LOGIC / "benchmark_results"
    keys = set()
    for host in ("ai01", "ai02"):
        def rows(study):
            return json.loads((folder / f"{study}-{host}.json").read_text())["rows"]
        before = rows("columns-1-candidate")
        after = rows("newton-1-scores")
        keys.update(k for k, r in before.items() if r[0] == "match" and after[k]["simplify"][0] != "match")
    return sorted(keys)


def run(manifest, previous, output):
    keys = json.loads(manifest.read_text())
    cases = {c["sha256"]: (path, c["expected"]) for c, path in inputs()}
    programs = {"previous": previous.resolve(), "candidate": SOLVER}
    header = dict(sources=source_digest(), runner=digest(Path(__file__)), sample=digest(manifest),
                  binaries={n: digest(p) for n, p in programs.items()}, backend=digest(BACKEND / "bin/libbsat_logic.so"),
                  cores=CORES, address_space=MEMORY, limit_s=LIMIT, repeats=REPEATS)

    def measure(i, k):
        path, expected = cases[k]
        runs = []
        for j in range(REPEATS):
            pair = {}
            for n in list(programs)[::(-1 if (i+j) % 2 else 1)]:
                r = trial([programs[n], "--simplify"], path, expected)
                require(r[0] in ("match", "timeout") and r[1] in ("", expected), (k, r))
                pair[n] = r
            runs.append(pair)
        return k, runs

    rows = dict(parallel(keys, measure))
    save(output, header, rows=rows)
    for key, pairs in rows.items():
        print(key[:8], {n: sum(r[n][0] == "match" for r in pairs) for n in programs})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--run", type=Path, nargs=2, metavar=("PREVIOUS", "OUTPUT"))
    args = parser.parse_args()
    if args.run:
        run(args.manifest, *args.run)
    else:
        with args.manifest.open("x") as stream:
            stream.write(json.dumps(selection()) + "\n")
