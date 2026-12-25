"""Rebuild two private phase probes from the final solver and its verified control."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

from eventlog_profile import BASE
from fetch import CACHE, HERE
from holdout import require
from run import source_digest
from scan_control import copy_sources


def measure(control, output, broad):
    require(source_digest(control) == BASE and not output.exists(), "wrong control or existing output")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        copy_sources(folder)
        solve = folder / "logic/src/solve.c"
        if broad:
            test = "f.direct_equations && f.scaled && lean;"
            text = solve.read_text()
            require(text.count(test) == 1, "selection policy changed")
            solve.write_text(text.replace(test, "f.direct_equations;"))
        else:
            shutil.copyfile(control / "logic/src/solve.c", solve)
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True, stdout=subprocess.DEVNULL)
        benchmarks = folder / "logic/benchmarks"
        shutil.copytree(HERE, benchmarks, ignore=shutil.ignore_patterns("__pycache__"))
        (folder / "logic/build/bench").symlink_to(CACHE, target_is_directory=True)
        subprocess.run(["python3", "-B", benchmarks / "eventlog_profile.py", output], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--broad", action="store_true")
    args = parser.parse_args()
    measure(args.control, args.report, args.broad)
