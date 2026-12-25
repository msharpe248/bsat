"""Compare complete simplified DIMACS for word studies and the earlier release sample."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile

from fetch import digest
from holdout import ROOT, require
from holdout2 import ROOT as SECOND
from holdout_run import save
from release import files
from ripple_compare import DRIVER, build, fingerprint
from run import LOGIC, source_digest
from word_study import STUDIES, selection


def proof_input(exe, path):
    # The backend proof export starts at the problem line. The frontend
    # additionally prints the source-variable map as leading comments.
    h = hashlib.sha256()
    with subprocess.Popen([exe, "--simplify", path], stdout=subprocess.PIPE) as p:
        line = p.stdout.readline()
        while line.startswith(b"c bits "):
            line = p.stdout.readline()
        require(line.startswith(b"p cnf "), path.name)
        h.update(line)
        for block in iter(lambda: p.stdout.read(1 << 20), b""):
            h.update(block)
        require(p.wait() == 0, path.name)
    return h.hexdigest()


def compare(control, output, stage=False):
    _, base, _ = STUDIES[stage]
    require(not output.exists() and source_digest(control) == base, "wrong output or control")
    header = dict(sources=source_digest(), control=base, driver=digest(DRIVER), runner=digest(Path(__file__)))
    with tempfile.TemporaryDirectory() as tmp:
        programs = [build(Path(tmp), name, (root / "logic/src/lower.c").read_bytes())
                    for name, root in (("before", control), ("after", LOGIC.parent))]
        rows, repeat = {}, {}
        for group in ("focus", "neighbors", "others", "second"):
            items = files() if group == "second" else selection(group, stage)
            for item in items:
                key = item["sha256"]
                path = (SECOND if group == "second" else ROOT) / (key + ".smt2")
                require(digest(path) == key and key not in rows, item["path"])
                rows[key] = [fingerprint(exe, path) for exe in programs]
                if (group == "focus" if stage else item["path"].endswith("/smulov3bw0512.smt2")):
                    repeat[key] = [proof_input(exe, path) for exe in programs]
            print(group, sum(len(set(rows[x["sha256"]])) > 1 for x in items), "changed of", len(items))
    save(output, header, rows=rows, repeat=repeat)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("output", type=Path)
    stage = parser.add_mutually_exclusive_group()
    stage.add_argument("--overflow", dest="stage", action="store_true")
    stage.add_argument("--gates", dest="stage", action="store_const", const="gates")
    stage.add_argument("--loops", dest="stage", action="store_const", const="loops", help="study BMC and OISC")
    stage.add_argument("--residual", dest="stage", action="store_const", const="residual")
    stage.add_argument("--load", dest="stage", action="store_const", const="load")
    stage.add_argument("--border", dest="stage", action="store_const", const="border")
    args = parser.parse_args()
    compare(args.control, args.output, args.stage)
