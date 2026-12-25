"""Repeat the paired study after preserving DIMACS input IDs across substitutions."""
import argparse
from pathlib import Path

from order_pair import SOURCE as BASE
from shift_pair import PROTOCOLS, measure

SOURCE = "5bbb1a9077ee2cc8844c2c3ef4dcbb08c2405ff4feb3a29cae01a8ab0136364a"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("control", type=Path)
    cli.add_argument("group", choices=[*PROTOCOLS, "recheck"])
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    measure(args.control, args.group, args.output, base=BASE, candidate=SOURCE)
