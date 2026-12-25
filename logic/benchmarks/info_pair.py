"""Repeat the paired study after adding solver information and command acknowledgements."""
import argparse
from pathlib import Path

from assertion_pair import SOURCE as BASE
from shift_pair import PROTOCOLS, measure

SOURCE = "0d3067923824ab2510726994ef6d99f59bfc29981c8ebe541234157962953974"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("control", type=Path)
    cli.add_argument("group", choices=[*PROTOCOLS, "recheck"])
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    measure(args.control, args.group, args.output, base=BASE, candidate=SOURCE)
