"""Rerun BSAT on the complete retired sample and profile interval programs separately."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import tempfile

from fetch import CACHE, HERE, digest, references
from gate_study import trial as profile
from holdout import inputs, require
from holdout_certify import EXPORT, build_export
from holdout_run import CORES, SOLVER, parallel, save, trial
from holdout_verify import CHECKER, TIME, model, proof, setup
from rematch import EXTENDED, summarize
from retired_verify import SLOW
from run import BACKEND, LIMIT, LOGIC, MEMORY, source_digest


def interval_case(case):
    return (case["family"].startswith("Brummayer") and
            Path(case["path"]).stem.startswith(("min", "max")))


def missed_cases(cases):
    from retired_study import groups
    target = set(groups())
    reports = [json.loads((LOGIC / f"benchmark_results/rematch-1-scores-{host}.json")
                          .read_text())["rows"] for host in ("ai01", "ai02")]
    return [k for c in cases if c["family"] in ("float", "MCM")
            and (k := c["sha256"]) not in target and all(
                rows[k]["simplify"][0] == "timeout" and rows[k]["bitwuzla"][0] == "match"
                for rows in reports)]


def run(scores, previous, output, control_source=None):
    require(not output.exists(), "choose a new output")
    report = json.loads(scores.read_text())
    backend = digest(BACKEND / "bin/libbsat_logic.so")
    require(backend == report["backend"], "changed backend")
    if control_source:
        require(control_source == report["sources"], "control sources differ")
    else:
        summarize(scores)
        require(digest(previous) == report["tools"]["simplify"], "changed control")
    setup()
    refs = references()
    commands = {"before": [previous.resolve(), "--simplify"], "after": [SOLVER, "--simplify"]}
    header = dict(scores=digest(scores), sources=source_digest(), runner=digest(Path(__file__)),
                  before=digest(previous), after=digest(SOLVER), backend=backend, checker=digest(CHECKER),
                  limit_s=LIMIT, address_space=MEMORY, cores=CORES, model_s=TIME, proof_s=EXTENDED,
                  independent=digest(SLOW))
    files = {c["sha256"]: (c, path) for c, path in inputs()}
    subprocess.run(["cc", "-std=c11", "-O2", HERE / "measure.c", "-o", CACHE / "measure"], check=True)

    def decide(i, key):
        case, path = files[key]
        result = trial(commands["after"], path, case["expected"])
        require(result[0] in ("match", "timeout") and result[1] in ("", case["expected"]), (key, result))
        if i % 96 == 0:
            print(i, flush=True)
        return key, result

    rows = dict(parallel(list(files), decide))
    print(Counter(r[0] for r in rows.values()), flush=True)
    slow = json.loads(SLOW.read_text())
    require(digest(build_export()) == slow["source"], "changed exporter")
    header["exporter"] = digest(EXPORT)

    def verify(i, key):
        case, path = files[key]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            if case["expected"] == "sat":
                result = model(commands["after"], path, folder, refs)
            elif key in slow["rows"] and "simplify" in slow["rows"][key]:
                cnf = folder / "query.cnf"
                with cnf.open("wb") as stream:
                    subprocess.run([EXPORT, "--simplify", path], stdout=stream, timeout=TIME, check=True)
                require(digest(cnf) == slow["rows"][key]["simplify"]["cnf"], key)
                result = ["archived", digest(cnf)]
            else:
                result = proof(commands["after"], path, folder, timeout=EXTENDED)
        if result[0] not in (*refs, "drat-trim", "archived"):
            print(key, result, flush=True)
        return key, result

    def compare(i, key):
        case, path = files[key]
        return key, {n: profile(commands[n], path, case["expected"], LIMIT)
                     for n in list(commands)[::(-1 if i % 2 else 1)]}

    if control_source:
        require(list(files) == list(report["rows"]), "control cases differ")
        header["control_source"] = control_source
        sample = missed_cases(c for c, _ in files.values())
    else:
        sample = [k for k, (c, _) in files.items() if interval_case(c)]
    profiles = dict(parallel(sample, compare))
    selected = [k for k, row in rows.items() if row[0] == "match" or
                (k in profiles and profiles[k]["after"]["outcome"] == "match")]
    checked = dict(parallel(selected, verify))
    save(output, header, rows=rows, profiles=profiles, checked=checked)
    print(Counter(r[0] for r in checked.values()))
    require(all(r[0] in (*refs, "drat-trim", "archived") for r in checked.values()), "unchecked answer")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scores", type=Path)
    parser.add_argument("previous", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--control-source", help="profile shared misses against a rebuilt interval control")
    args = parser.parse_args()
    run(args.scores, args.previous, args.output, args.control_source)
