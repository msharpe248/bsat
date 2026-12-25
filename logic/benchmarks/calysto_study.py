"""Compare search work on the retired Calysto group with a private probe."""
import argparse
from pathlib import Path

from holdout import require
from holdout3 import ROOT
from release import THIRD, files
from run import source_digest
from word_study import profile


def cases():
    return [item for item in files(THIRD) if item["family"] == "Calysto"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reuse", action="store_true", help="force the reusable SAT configuration")
    args = parser.parse_args()
    require(source_digest() == THIRD["sources"], "profile the frozen solver")
    profile(args.output, candidate=True, cases=cases(), root=ROOT, reuse=args.reuse)
