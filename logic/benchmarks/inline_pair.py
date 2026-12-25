"""Repeat the paired study after changing assertion-local name resolution."""
import argparse
from pathlib import Path

from shift_pair import PROTOCOLS, SOURCE as BASE, measure

SOURCE = "0a7d0d9aa7f5824a4018540283efdf4a87336d5fefb48f40c02c118eb6cf6ef0"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("control", type=Path)
    cli.add_argument("group", choices=[*PROTOCOLS, "recheck"])
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    measure(args.control, args.group, args.output, base=BASE, candidate=SOURCE)
