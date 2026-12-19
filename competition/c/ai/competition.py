"""Competition development split and historical paired result audit."""
import argparse
import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
from compare_pinned import pinned

# Fixed indices into the original sorted manifests. General combinatorial
# problems, planning, scheduling, circuit verification and graph instances.
TRAIN = {
    "satcomp-a89ca16": (0,1,2,5,6,8,10,13,14,16,17,18,19,20,22,23,24,25,26,27,
                        28,30,31,32,34,35,38,40,41,42,44,45,46,47,49,50,52,53,54,
                        55,56,57,58,60,61,65,66,68,69,70,72,73,74,76,77,78,81,83,
                        84,85,86,88,89,90,91,92,93,94,95,96,97,98,99,100,101,102,
                        103,104,105,107,108,109,110,112,113,115,116,118,120,121,
                        122,123,124,125,129,130,131,132,134,135,138,139,141,142,
                        143,144,145,146,147,148,149),
    "satcomp-validation": (0,1,2,3,4,7,8,9,10,12,13,15,17,19,20,21,22,23,24,25,
                           26,27,29,30,31,32,33,34,35,37,38,39,43,44,45,46,49,
                           52,53,54,56,57,58,59),
}
TEST = {
    "satcomp-holdout": (0,3,4,5,6,7,9,11,13,14,15,16,18,19,20,21,22,23,24,25,26,27,29),
    "satcomp-multiseed": (1,3,4,5,7,9,11,12,13,14,15,16,17,18,20,21,23,24,26,27,
                          28,30,31,32,34,35,36,37,38,39,40,42,43,44,45,46,47,48,49,
                          50,51,52,53,54,55,56,57,58,59,60,61,62,64,65,66,67,68,69,
                          70,71,72,73,75,76,77,78,79,80,81,82,83,84,85,87,88,89),
}


def inputs(split):
    for pack, indices in split.items():
        _, cases = pinned(pack)
        for i in indices:
            yield pack, i, cases[i]


def measure_case(item):
    import tempfile
    import lzma
    from measure import timed
    from validate import parse_cnf
    pack, i, case = item
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "input.cnf"
        path.write_bytes(lzma.decompress(Path(case["abs_path"]).read_bytes()))
        n, clauses = parse_cnf(path.read_text())
        row = timed(path, n, clauses, pack, i, limit=1.5)
        expected = 10 if case["expected"] == "SAT" else 20
        if any(status not in (0, expected) for arm in row["runs"].values()
               for status, _, _ in arm):
            raise ValueError((pack, i))
        return dict(family=pack, index=i, **row)


def measure(path, jobs):
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(jobs) as pool, path.open("x") as out:
        for i, row in enumerate(pool.map(measure_case, inputs(TRAIN)), 1):
            print(json.dumps(row), file=out, flush=True)
            if not i % 10:
                print("measured", i, flush=True)


def audit(path):
    from collections import Counter
    # Never combine times from different experiments or different solvers.
    # A miss is a verified Kissat answer against a BSAT timeout at the
    # recorded cutoff. Record both directions and retain mixed outcomes.
    selected = {**TRAIN, **TEST}
    files = ROOT / "benchmark_results"
    data = {}
    for pack, indices in selected.items():
        manifest = json.loads((files / (pack+".json")).read_text())
        cases = sorted(manifest["cases"], key=lambda c: Path(c["path"]).name)
        for i in indices:
            c = cases[i]
            name = Path(c["path"]).name
            data[pack, i] = (name[:32], name[33:].removesuffix(".cnf.xz"), c["expected"])
    stats = {key: Counter() for key in data}
    misses = {key: [] for key in data}

    def record(key, source, bsat, kissat):
        if bsat and kissat:
            result = "both"
        elif bsat:
            result = "bsat_only"
        elif kissat:
            result = "kissat_only"
            misses[key].append(source)
        else:
            result = "neither"
        stats[key][result] += 1

    for file in sorted(files.glob("satcomp-*.json")):
        report = json.loads(file.read_text())
        times = report.get("solved_seconds", {})
        if not {"bsat", "kissat"}.issubset(times):
            continue
        pack = Path(report.get("manifest", "satcomp-a89ca16.json")).stem
        for i in selected[pack]:
            ident = data[pack, i][0]
            for j, seed in enumerate(report.get("solver_seeds", ["default"])):
                def solved(name):
                    t = times[name].get(ident)
                    if "solver_seeds" in report:
                        t = t[j]
                    return t is not None and t <= report["timeout"]
                record((pack, i), f"{file.stem}/{seed}", solved("bsat"), solved("kissat"))

    # Include repeated profile experiments with an explicit fixed baseline.
    # Keep the comparison arm in the provenance for each missed run.
    for name in ("extended", "guard-pinned", "misses", "online-pinned",
                 "scaled-pinned", "timetable-bursts", "timetables"):
        file = ROOT / "ai" / "results" / (name + ".csv")
        with file.open() as fp:
            rows = csv.DictReader(fp)
            if "kissat" not in rows.fieldnames or "family" not in rows.fieldnames:
                continue
            for row in rows:
                if row["family"] not in selected:
                    continue
                key = row["family"], int(row["index"])
                if key not in data:
                    continue
                arm = next((a for a in ("competition", "assignment", "coloring", "keep", "online")
                            if a in row), None)
                if arm:
                    record(key, f"{file.stem}/{arm}/{row['seed']}",
                           row[arm] != "timeout", row["kissat"] != "timeout")
    with path.open("w") as out:
        w = csv.writer(out, lineterminator="\n")
        columns = ["both", "bsat_only", "kissat_only", "neither"]
        w.writerow(["family", "index", "instance", "expected", *columns, "misses"])
        for key, (_, name, expected) in data.items():
            w.writerow([*key, name, expected, *(stats[key][k] for k in columns),
                        " ".join(misses[key])])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("task", choices=["audit", "measure"])
    p.add_argument("output", type=Path)
    p.add_argument("--jobs", type=int, default=8)
    args = p.parse_args()
    if args.task == "audit":
        audit(args.output)
    else:
        measure(args.output, args.jobs)
