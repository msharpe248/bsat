"""Check the complete simplified CNF for all 41 retired inputs."""
import argparse
from pathlib import Path
import tempfile

from fetch import digest
from holdout import require
from holdout2 import ROOT
from holdout_run import save
from mask_profile import BASE
from release import files
from ripple_compare import DRIVER, build, fingerprint
from run import LOGIC, source_digest


def compare(control, output):
    require(not output.exists() and source_digest(control) == BASE, "wrong output or control")
    header = dict(sources=source_digest(), control=BASE, driver=digest(DRIVER), runner=digest(Path(__file__)))
    with tempfile.TemporaryDirectory() as tmp:
        programs = [build(Path(tmp), name, (root / "logic/src/lower.c").read_bytes())
                    for name, root in (("before", control), ("after", LOGIC.parent))]
        rows = {}
        for item in files():
            key = item["sha256"]
            path = ROOT / (key + ".smt2")
            require(digest(path) == key, item["path"])
            rows[key] = [fingerprint(exe, path) for exe in programs]
    save(output, header, rows=rows)
    print(sum(a != b for a, b in rows.values()), "changed translations")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    compare(args.control, args.output)
