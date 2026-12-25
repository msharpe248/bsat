"""Check effective replies and benchmark classification on the frozen external inputs."""
import argparse
from collections import Counter
from pathlib import Path
import re
import subprocess

import channel_pair
from external import inputs
from holdout import require
from run import LOGIC, classify, source_digest


def compare(control):
    require(source_digest(control) == channel_pair.BASE and source_digest() == channel_pair.SOURCE,
            "use the lesson 71 control and lesson 72 candidate")
    counts = Counter()
    for item, path in inputs():
        def read(root):
            solver = root / "logic/build/release/bsat-smt"
            return subprocess.run([solver, "--simplify", "--cnf-stats", path],
                                  capture_output=True, timeout=30)

        old, new = read(control), read(LOGIC.parent)
        require((old.returncode, old.stderr) == (new.returncode, new.stderr), item["path"])
        if new.returncode == 0:
            require(not new.stderr and new.stdout == old.stdout and
                    re.fullmatch(rb"variables \d+ clauses \d+\n", new.stdout), item["path"])
            counts["same sizes"] += 1
        else:
            require(new.returncode == 1 and not old.stdout and new.stderr.count(b"\n") == 1,
                    item["path"])
            reply = b'(error "' + new.stderr.rstrip(b"\n").replace(b'"', b'""') + b'")\n'
            require(new.stdout == reply, item["path"])
            label = classify(1, old.stdout, old.stderr, False, item["expected"])
            require(classify(1, new.stdout, new.stderr, False, item["expected"]) == label, item["path"])
            counts[label] += 1
    print(dict(counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    compare(parser.parse_args().control)
