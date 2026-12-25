"""Repeat the paired study after checking command order and option timing."""
import argparse
from pathlib import Path

from channel_pair import SOURCE as BASE
from shift_pair import PROTOCOLS, measure

SOURCE = "99ce25588f628cc8dea54ae546dd30e78ca54fc0ec13404922dcb39ffbb4fb92"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("control", type=Path)
    cli.add_argument("group", choices=[*PROTOCOLS, "recheck"])
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    measure(args.control, args.group, args.output, base=BASE, candidate=SOURCE)
