"""Repeat the paired study after packing labels and adding get-assignment."""
import argparse
from pathlib import Path

from model_label_pair import SOURCE as BASE
from shift_pair import PROTOCOLS, measure

SOURCE = "fa3408486c79d5d36c671cc6ad4308a9a6d1ad664c70e8ee2c67dcdc287d1f7a"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("control", type=Path)
    cli.add_argument("group", choices=[*PROTOCOLS, "recheck"])
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    measure(args.control, args.group, args.output, base=BASE, candidate=SOURCE)
