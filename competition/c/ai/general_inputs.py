"""Package only small training inputs from the pinned development split."""
import gzip
import json
import lzma
from pathlib import Path
import sys

from competition import TRAIN, inputs
from validate import parse_cnf


def prepare(directory):
    count = 0
    with gzip.open(directory / "supplement.jsonl.gz", "wt") as out:
        for pack, i, case in inputs(TRAIN):
            with lzma.open(case["abs_path"], "rb") as stream:
                header = next(line for line in stream if line.startswith(b"p cnf"))
                _, _, n, m = header.split()
                if int(n) > 16000 or int(m) > 50000:
                    continue
                cnf = header + stream.read(3000000)
                if len(cnf) >= 3000000:
                    continue
            n, clauses = parse_cnf(cnf.decode())
            if sum(map(len, clauses)) <= 120000:
                print(json.dumps([pack, i, case["expected"], n, clauses]), file=out)
                count += 1
    print("supplement", count)


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))
