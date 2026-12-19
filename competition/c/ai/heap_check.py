"""Timing sweep first, then a separate two-host test on untouched indices."""
import csv
from functools import partial
import multiprocessing
from pathlib import Path
import sys

from horizon_check import check, FIELDS, TEST_FAMILIES

DELAY = ("default", "heap@0", "heap@256", "horizon-heap", "heap@4096", "heap@9216")
RESTART = ("default", "heap@0", "horizon-heap", "default-reset", "heap@0-reset", "horizon-heap-reset")
FINAL = ("default", "heap@0", "horizon-heap", "heap-policy")
EXTRA = ("decisions", "propagations", "restarts", "learned_literals", "glue_clauses")


def keys(host, experiment):
    if experiment == "heap-restart":
        return [(f, i) for i in range(13000, 13040) for f in TEST_FAMILIES]
    if experiment == "heap-delay":
        return [(f, i) for i in range(11000, 11040) for f in TEST_FAMILIES]
    offset = int(host == "ai02")
    return [(f, i) for i in range(12000+offset, 12080, 2) for f in TEST_FAMILIES]


def run(host, out, experiment):
    tasks = keys(host, experiment)
    modes = {"heap-restart": RESTART, "heap-delay": DELAY, "heap-check": FINAL}[experiment]
    worker = partial(check, modes=modes, details=True)
    with multiprocessing.Pool(8 if host == "ai01" else 10) as pool, (out/"results.csv").open("x") as fp:
        writer = csv.DictWriter(fp, fieldnames=FIELDS+EXTRA, lineterminator="\n")
        writer.writeheader()
        for j, rows in enumerate(pool.imap(worker, tasks), 1):
            writer.writerows(dict(host=host, **r) for r in rows)
            if j % 20 == 0:
                fp.flush()
                print(j, "of", len(tasks))


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]), sys.argv[3])
