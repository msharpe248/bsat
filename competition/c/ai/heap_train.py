"""Learn the value of one departure from a fixed heap policy."""
from pathlib import Path
import sys

from horizon import SPAN
from horizon_train import fit, read
from cooling import Cooling


def check(rows):
    for row in rows:
        if (row["prefix"] != "1"*len(row["prefix"]) or len(row["prefix"]) > 3
                or row["x"][15:] != [int(bool(row["prefix"])), 0, 0]):
            raise ValueError("expected a heap prefix")
        limit = row["target"]+2*SPAN
        for status, work, conflicts in row["runs"]:
            if conflicts > limit or (not status and conflicts != limit):
                raise ValueError("incorrect continuation budget")


if __name__ == "__main__":
    import torch
    data = read([Path("scratch/heap.jsonl")])
    check(data)
    with Cooling(torch.cuda.synchronize) as guard:
        fit(data, Path(sys.argv[1]), guard, heap=True)
