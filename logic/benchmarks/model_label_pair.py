"""Repeat the paired study after adding labels in get-value."""
import argparse
from pathlib import Path

from command_pair import SOURCE as BASE
from shift_pair import PROTOCOLS, measure

SOURCE = "0e273e7573d1de7ea55073e1459d015ff1ba381aa34e4c041a73c3db981f50f3"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("control", type=Path)
    cli.add_argument("group", choices=[*PROTOCOLS, "recheck"])
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    measure(args.control, args.group, args.output, base=BASE, candidate=SOURCE)
