"""Measure the shared misses in retired families and their neighboring inputs."""
import argparse
from collections import Counter
import json
from pathlib import Path
import platform
import re
import tempfile

from fetch import HERE, digest
from holdout import MANIFEST, ROOT, require, validate
from holdout_run import CORES, SOLVER, parallel, save
import holdout_verify
from mask_profile import instrument, SEARCH_MS
from run import LIMIT, MEMORY, source_digest
import timed

BASE = "c4924e7dc81af50ecc4326e8923f5b651c84c84e822b2db2d3011cf3e2da17f3"
WORDS = "675414735f6e73761ea717d688b9ccc319f10dfdeee80ee66a36f5b1b875fed4"
OVERFLOW = "bef16d565c1a4751ed32b7c6e8cd3d9fff418b7b9144a75c3463d6215ca2ae12"
GATES = "d6e23c75e71cd3dc9c4b358d94f42cad05afc4b5dedfb7064d282a46129e51be"
LOOPS = "2c4802c46a2e346c1adb9c3f140f17d78211fcf4cc700e01d3fc697bda8206e3"
RESIDUAL = "03d30833ce1d7e962e1afa0329ad577b8b18a39bf1da6895a93383f2a39c42c2"
LOAD = "30716509e1dbb43097986fe0095cac339c23bc643faff7ebb1c7a3b6f9af4ab4"
RESULTS = HERE.parent / "benchmark_results"
MODES = ["before", "after"]


# The Boolean keys retain the original lesson 39 and 40 call sites.
STUDIES = {False: ("clique", BASE, {"Noetzli", "Bruttomesso"}),
           True: ("words", WORDS, {"Brummayer"}),
           "gates": ("overflow", OVERFLOW, {"Calypto", "ASP"}),
           "loops": ("gates", GATES, {"BMC", "OISC"}),
           "residual": ("loops", LOOPS, {"VS3", "float", "FFT", "Buchwald"}),
           "load": ("residual", RESIDUAL, {"VS3", "float"}),
           "border": ("load", LOAD, {"ASP", "Bruttomesso"})}


def selection(group, stage=False):
    label, base, family = STUDIES[stage]
    items = validate(json.loads(MANIFEST.read_text()))
    common = None
    for host in ("ai01", "ai02"):
        data = json.loads((RESULTS / f"{label}-1-wide-{host}.json").read_text())
        require(data["sources"] == base and data["manifest"] == digest(MANIFEST), "changed comparison")
        missed = {k for k, r in data["rows"].items() if r["runs"]["simplify"]["outcome"] == "timeout"
                  and r["runs"]["bitwuzla"]["outcome"] == "match"}
        common = missed if common is None else common & missed
    if stage == "border":
        # Also include the other previously solved case lost on one host.
        from gate_repeat import load_cases
        common.update(c["sha256"] for c in load_cases() if c["family"] in family)
    if group == "others":
        return [c for c in items if c["family"] not in family and c["sha256"] in common]
    return [c for c in items if c["family"] in family and (c["sha256"] in common) == (group == "focus")]


def profile(output, stage=False, candidate=False, cases=None, *, root=ROOT, reuse=False):
    _, base, _ = STUDIES[stage]
    current = source_digest()
    require(candidate or current == base, "use the previous baseline or --candidate-profile")
    require(not output.exists(), "output exists")
    if cases is None:
        cases = selection("focus", stage)
    commands = timed.setup(False)
    with tempfile.TemporaryDirectory() as folder:
        probe = instrument(Path(folder), frontend=True, reuse=reuse)

        def inspect(i, item):
            key = item["sha256"]
            path = root / (key + ".smt2")
            require(digest(path) == key, key)
            metrics, out, err, late = timed.linux(
                [probe, "--simplify", "--profile", "--sat-ms", str(SEARCH_MS), path], 10)
            match = re.fullmatch(rb"frontend ([\d.]+)\nphases ([\d.]+) ([\d.]+) ([\d.]+) (\d+) (\d+)\n"
                                 rb"search ([\d.]+) conflicts (\d+) decisions (\d+) propagations (\d+)", err)
            require(match and not late and not metrics["exit"] and out in (item["expected"].encode(), b"unknown"),
                    (key, metrics, out[:50], err[:260]))
            return key, dict(**metrics, reply=out.decode(), frontend_s=float(match[1]), lower_s=float(match[2]),
                             submit_s=float(match[3]), solve_s=float(match[4]), variables=int(match[5]),
                             clauses=int(match[6]), search_s=float(match[7]), conflicts=int(match[8]),
                             decisions=int(match[9]), propagations=int(match[10]))

        header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)), sources=current,
                      probe=digest(probe), cores=CORES, search_ms=SEARCH_MS, wall_s=10, address_space=MEMORY)
        if reuse:
            header["force_reuse"] = True
        rows = dict(parallel(cases, inspect))
        if stage in ("residual", "load", "border"):
            # Keep the decision-only profile separate from complete SAT
            # output. Give the latter time to finish and replay exactly
            # what it emitted, outside the scored one-second trial.
            def model_trial(i, item):
                def extended(argv, limit):
                    return timed.linux(argv, 10 if argv[0] == SOLVER else limit)
                trial = timed.run_case(item, ["simplify"], commands, extended, root)
                require(trial["runs"]["simplify"]["outcome"] in ("match", "timeout"), item["path"])
                return item["sha256"], trial

            sat = [item for item in cases if item["expected"] == "sat"]
            header.update(models=dict(parallel(sat, model_trial)), model_wall_s=10,
                          tools={n: digest(commands[n][0]) for n in ("simplify", "z3")})
        save(output, header, rows=rows)
        print(header["host"], Counter(v["reply"] for v in rows.values()))


def measure(control, output, group, stage=False):
    _, base, _ = STUDIES[stage]
    require(source_digest(control) == base and not output.exists(), "control or output")
    commands = timed.setup(False)
    commands.update(before=[control / "logic/build/release/bsat-smt", "--simplify"], after=[SOLVER, "--simplify"])
    holdout_verify.setup()
    items = selection(group, stage)
    header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)), sources=source_digest(),
                  control=base, group=group, manifest=digest(MANIFEST), cores=CORES, limit_s=LIMIT,
                  address_space=MEMORY, checker=digest(holdout_verify.CHECKER),
                  tools={n: digest(commands[n][0]) for n in MODES + ["z3"]})
    rows = {x["sha256"]: [] for x in items}
    for j in range(2):
        def trial(i, item):
            return timed.run_case(item, MODES if (i+j) % 2 == 0 else MODES[::-1], commands, timed.linux)
        for runs, row in zip(rows.values(), parallel(items, trial)):
            runs.append(row)

    def prove(i, item):
        key = item["sha256"]
        if item["expected"] != "unsat" or not any(
                r["runs"]["after"]["outcome"] == "match" for r in rows[key]):
            return None
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "input.smt2"
            script.write_bytes(timed.prepare((ROOT / (key + ".smt2")).read_bytes(), "unsat")[0])
            require(digest(script) == rows[key][0]["query"], key)
            return holdout_verify.proof(commands["after"], script, Path(folder), 60)

    proofs = {k: p for k, p in zip(rows, parallel(items, prove)) if p}
    save(output, header, rows=rows, proofs=proofs)
    for n in MODES:
        print(header["host"], group, n, Counter(t["runs"][n]["outcome"] for trials in rows.values() for t in trials))
    print(Counter(p[0] for p in proofs.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--control", type=Path)
    action.add_argument("--candidate-profile", action="store_true", help="profile the current source tree")
    parser.add_argument("--group", choices=("focus", "neighbors", "others"), default="focus")
    stage = parser.add_mutually_exclusive_group()
    stage.add_argument("--overflow", dest="stage", action="store_true", help="study Brummayer against lesson 39")
    stage.add_argument("--gates", dest="stage", action="store_const", const="gates", help="study Calypto and ASP")
    stage.add_argument("--loops", dest="stage", action="store_const", const="loops", help="study BMC and OISC")
    stage.add_argument("--residual", dest="stage", action="store_const", const="residual",
                       help="study the remaining shared misses after lesson 42")
    stage.add_argument("--load", dest="stage", action="store_const", const="load", help="study VS3 and float")
    stage.add_argument("--border", dest="stage", action="store_const", const="border")
    args = parser.parse_args()
    if args.control:
        measure(args.control.resolve(), args.output, args.group, args.stage)
    else:
        profile(args.output, args.stage, args.candidate_profile)
