"""Repeat the paired study after separating sort and term namespaces."""
import argparse
from pathlib import Path

from info_pair import SOURCE as BASE
from shift_pair import PROTOCOLS, measure

SOURCE = "891c216f57c77586f1770f0da542940a5771d1204ec759b3c2f0519ec6bde03d"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("control", type=Path)
    cli.add_argument("group", choices=[*PROTOCOLS, "recheck"])
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    measure(args.control, args.group, args.output, base=BASE, candidate=SOURCE)
