"""Repeat the paired study after adding labels in definitions and assumptions."""
import argparse
from pathlib import Path

from inline_pair import SOURCE as BASE
from shift_pair import PROTOCOLS, measure

SOURCE = "d5af59c1544ab1b8ecf9c5651243839131df771cb11f29c6ee293ea9023d0873"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("control", type=Path)
    cli.add_argument("group", choices=[*PROTOCOLS, "recheck"])
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    measure(args.control, args.group, args.output, base=BASE, candidate=SOURCE)
