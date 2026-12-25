"""Repeat the paired study after adding assertion retrieval and UNSAT explanations."""
import argparse
from pathlib import Path

from assignment_pair import SOURCE as BASE
from shift_pair import PROTOCOLS, measure

SOURCE = "af345b7cb2580b44b5ba2c692e6d50ba003fc12bb009ab698bdcfde24002853f"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("control", type=Path)
    cli.add_argument("group", choices=[*PROTOCOLS, "recheck"])
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    measure(args.control, args.group, args.output, base=BASE, candidate=SOURCE)
