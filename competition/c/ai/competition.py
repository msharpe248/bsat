"""Competition development split and historical paired result audit."""
import argparse
import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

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


def validate_training(rows):
    expected = {(pack, i) for pack, indices in TRAIN.items() for i in indices}
    if len(rows) != len(expected) or {(r["family"], r["index"]) for r in rows} != expected:
        raise ValueError("unexpected competition split")


def inputs(split):
    from compare_pinned import pinned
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
    for name in ("pilot", "extended", "guard-pinned", "misses", "online-pinned",
                 "scaled-pinned", "timetable-bursts", "timetables"):
        parent = ROOT / "ai" if name == "pilot" else ROOT / "ai" / "results"
        file = parent / (name + ".csv")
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


MODES = {
    "competition": ["--profile", "competition"],
    "cache": ["--profile", "competition", "--watch-cache"],
    "race": ["--profile", "race"],
    "hybrid": ["--profile", "hybrid", "--stats"],
    "kissat": [],
}


def compare_case(cfg, item):
    import lzma
    import random
    import tempfile
    from evaluate import routes, trial
    pack, i, case = item
    rng = random.Random(f"race-v1/{pack}/{i}")
    expected = 10 if case["expected"] == "SAT" else 20
    modes = {k: flags for k, flags in MODES.items()
             if not cfg.confirm or k in ("competition", "hybrid", "kissat")}
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "input.cnf"
        path.write_bytes(lzma.decompress(Path(case["abs_path"]).read_bytes()))
        routing = routes(cfg.solver, modes, path)
        for seed in cfg.seeds:
            for mode in rng.sample(list(modes), len(modes)):
                info = {"cover": True} if mode == "hybrid" else None
                status, score = trial(cfg, mode, modes[mode], seed, path, None, None, info)
                if status not in (0, expected):
                    raise ValueError((pack, i, mode, seed, status))
                results.append(dict(family=pack, index=i, seed=seed, mode=mode, status=status,
                                    selected=info["selected"] if info else routing.get(mode),
                                    par2=score))
    return results


def compare(cfg):
    from concurrent.futures import ProcessPoolExecutor, as_completed
    from competition_matrix import digest
    if not cfg.kissat or not cfg.checker or cfg.seconds <= 0 or len(set(cfg.seeds)) != len(cfg.seeds):
        raise ValueError("supply both binaries, distinct seeds and a positive time limit")
    binaries = [Path(p).resolve() for p in (cfg.solver, cfg.kissat, cfg.checker)]
    hashes = [digest(b) for b in binaries]
    print("solver, kissat, checker", *hashes, flush=True)
    # A completed job is one whole formula across all modes and seeds.
    with cfg.output.open("x") as out, ProcessPoolExecutor(cfg.jobs) as pool:
        jobs = [pool.submit(compare_case, cfg, item) for item in inputs(TEST)]
        for i, future in enumerate(as_completed(jobs), 1):
            for row in future.result():
                print(json.dumps(row), file=out)
            out.flush()
            print("checked", i, "of", len(jobs), flush=True)
    if hashes != [digest(b) for b in binaries]:
        raise ValueError("binary changed during run")


def report(cfg):
    from paired import pair, report as summarize, save_csv
    rows = [json.loads(line) for line in cfg.log.read_text().splitlines()]
    grouped, modes = pair(rows)
    expected = {(pack, i, seed) for pack, indices in TEST.items()
                for i in indices for seed in cfg.seeds}
    arms = {"competition", "hybrid", "kissat"} if cfg.confirm else set(MODES)
    if set(grouped) != expected or set(modes) != arms:
        raise ValueError("wrong seed, formula or solver set")
    # These 16 inputs also appeared in the earlier AI profile experiments.
    repeat = {"satcomp-holdout": {0, 5, 6, 13, 23, 29},
              "satcomp-multiseed": {9, 18, 45, 51, 52, 56, 67, 75, 76, 83}}
    summarize(grouped, modes, "kissat", "Overall")
    for flag, title in ((False, "Other inputs"), (True, "Earlier profile inputs")):
        subset = {k: v for k, v in grouped.items() if (k[1] in repeat[k[0]]) == flag}
        summarize(subset, modes, "competition", title)
    save_csv(cfg.output, grouped, modes)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("task", choices=["audit", "measure", "compare", "report"])
    p.add_argument("output", type=Path)
    p.add_argument("--jobs", type=int, default=8)
    p.add_argument("--seconds", type=float, default=4)
    p.add_argument("--seeds", nargs="+", type=int, default=[31, 32])
    p.add_argument("--solver", default="bin/bsat")
    p.add_argument("--kissat")
    p.add_argument("--checker")
    p.add_argument("--log", type=Path)
    p.add_argument("--confirm", action="store_true",
                   help="compare the revised hybrid with competition and Kissat")
    args = p.parse_args()
    if args.task == "audit":
        audit(args.output)
    elif args.task == "report":
        if not args.log:
            p.error("report requires --log")
        report(args)
    elif args.task == "compare":
        compare(args)
    else:
        measure(args.output, args.jobs)
