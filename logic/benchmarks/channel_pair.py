"""Repeat the paired study after routing regular replies and diagnostics."""
import argparse
from pathlib import Path

from namespace_pair import SOURCE as BASE
from shift_pair import PROTOCOLS, measure

SOURCE = "8750bb7b772372045feb9b31f9c620687af79307960d7cbf4306de632bc60f8c"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("control", type=Path)
    cli.add_argument("group", choices=[*PROTOCOLS, "recheck"])
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    measure(args.control, args.group, args.output, base=BASE, candidate=SOURCE)
