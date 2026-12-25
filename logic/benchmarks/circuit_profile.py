"""Profile the retired circuits on the exact fourth evaluation sources."""
import argparse
from pathlib import Path

from holdout import require
from holdout4 import ROOT
from release import FOURTH, files
from run import source_digest
from word_study import profile


def cases():
    return [item for item in files(FOURTH) if item["family"] in ("Arbiter", "Gray")]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--reuse", action="store_true")
    args = cli.parse_args()
    require(source_digest() == FOURTH["sources"], "expected lesson 57 sources")
    profile(args.output, candidate=True, cases=cases(), root=ROOT, reuse=args.reuse)
