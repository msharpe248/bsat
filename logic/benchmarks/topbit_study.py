"""Repeat the seven changed shift cases and verify the other 22 circuit sizes."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import tempfile

from fetch import digest
from gate_study import PROFILE
from holdout import inputs, require
from holdout_run import CORES, SOLVER, parallel, save
from holdout_verify import CHECKER, proof, setup, timed
from packed_study import CERTIFICATE, DEADLINE, SEARCH_MS, group
from run import BACKEND, MEMORY, classify, source_digest


def run(previous, pilot, output):
    report = json.loads(pilot.read_text())
    require(not output.exists() and digest(previous) == report["binaries"]["after"]
            and digest(BACKEND / "bin/libbsat_logic.so") == report["backend"], "review control")
    setup()
    require(digest(CHECKER) == report["checker"], "checker changed")
    commands = {"before": previous.resolve(), "after": SOLVER}
    header = dict(pilot=digest(pilot), sources=source_digest(), runner=digest(Path(__file__)),
                  backend=report["backend"], binaries={k: digest(v) for k, v in commands.items()},
                  cores=CORES, checker=digest(CHECKER), address_space=MEMORY, search_ms=SEARCH_MS,
                  deadline_s=DEADLINE, proof_s=CERTIFICATE)
    files = {c["sha256"]: p for c, p in inputs() if group(c) == "search" and c["expected"] == "unsat"}
    require(list(files) == list(report["traces"]), "changed selection")

    def measure(i, key):
        path = files[key]
        m, out, err, late = timed([SOLVER, "--simplify", "--cnf-stats", path], DEADLINE)
        counts = re.fullmatch(rb"variables (\d+) clauses (\d+)", out)
        require(counts and not (m["exit"] or err or late), (key, err[:100]))
        row = dict(variables=int(counts[1]), clauses=int(counts[2]))
        control = report["rows"][key]
        require(all(v == control["expanded"][k] for k, v in row.items()), ("size changed", key))
        if all(v == control["after"][k] for k, v in row.items()):
            return key, row
        row.update(before=[], after=[])
        for trial in range(3):
            for name in list(commands)[::(-1 if (i + trial) % 2 else 1)]:
                cmd = [commands[name], "--simplify", "--profile", "--sat-ms", str(SEARCH_MS), path]
                m, out, err, late = timed(cmd, DEADLINE)
                status = classify(m["exit"], out, err, late, "unsat")
                p = PROFILE.fullmatch(err)
                require(status in ("match", "unknown") and p, (key, status, err[:100]))
                row[name].append(dict(**m, reply=out.decode(), outcome=status, search_s=float(p[1]),
                                      conflicts=int(p[2]), decisions=int(p[3]), propagations=int(p[4])))
        return key, row

    rows = dict(parallel(list(files), measure))
    jobs = [(k, name) for k, row in rows.items() for name in commands
            if any(r["outcome"] == "match" for r in row.get(name, []))]

    def verify(i, job):
        key, name = job
        with tempfile.TemporaryDirectory() as folder:
            result = proof([commands[name], "--simplify"], files[key], Path(folder), timeout=CERTIFICATE)
        print(key[:8], name, result[:3])
        return key + "-" + name, result

    checked = dict(parallel(jobs, verify))
    save(output, header, rows=rows, checked=checked)
    print(Counter(name for _, name in jobs))
    require(all(r[0] == "drat-trim" for r in checked.values()), "unchecked proof")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("pilot", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.previous, args.pilot, args.output)
