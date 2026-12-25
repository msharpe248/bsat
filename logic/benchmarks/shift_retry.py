"""Retry just the unresolved Bitwuzla controls with a larger time and memory allowance."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from fetch import CACHE, HERE, digest, references
from holdout import inputs, require
from holdout_run import CORES, parallel, save
from run import classify, execute
from shift_controls import prefixes

TIME = 90
MEMORY = 4 * 1024**3


def selection(rows):
    return {(name, tag): data["sha256"] for name, row in rows.items()
            for tag, data in [("full", row), *((k, row[k]) for k in ("input", "result") if k in row)]
            if data["reference"]["reply"] != "unsat"}


def run(controls, output, folder):
    report = json.loads(controls.read_text())
    program = references()["bitwuzla"]
    require(not output.exists() and digest(program) == report["tools"]["bitwuzla"], "setup")
    measure = CACHE / "measure-shift"
    subprocess.run(["cc", "-O2", "-std=c11", HERE / "measure.c", "-o", measure], check=True)
    scripts = {Path(c["path"]).stem: p for c, p in inputs() if c["sha256"] in
               {r["sha256"] for r in report["rows"].values()}}
    chosen = selection(report["rows"])

    def check(i, key):
        name, tag = key
        path = scripts[name]
        if tag != "full":
            code = dict(prefixes(path.read_text()))[tag]
            path = folder / f"{name}-{tag}.smt2"
            path.write_text(code)
        require(digest(path) == chosen[key], key)
        m, out, err, late = execute([program, path], TIME, measure, memory=MEMORY)
        status = classify(m["exit"], out, err, late, "unsat")
        require(out in (b"", b"unsat") and status in ("match", "timeout", "resource"), (key, out, err[:100]))
        print(name, tag, status, m["wall_s"], flush=True)
        return name + "-" + tag, dict(**m, sha256=chosen[key], outcome=status, reply=out.decode())

    header = dict(controls=digest(controls), runner=digest(Path(__file__)), solver=digest(program),
                  limit_s=TIME, address_space=MEMORY, cores=CORES)
    jobs = sorted(chosen, key=lambda k: int(k[0].split("-")[-1]), reverse=True)
    save(output, header, rows=dict(parallel(jobs, check)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("controls", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        run(args.controls, args.output, Path(tmp))
