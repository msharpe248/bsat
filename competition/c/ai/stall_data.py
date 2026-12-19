"""Validate the two shards. Label complete observation windows, grouped by formula."""
from collections import Counter
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import sys

from horizon_train import gain
from stall import FIRST, SPAN, STEPS, jobs, plan

ARMS = (0, 2, 3)


def check(row):
    key = row["family"], row["index"]
    step, seed = plan(*key)
    end = FIRST + step*SPAN
    limit = end + 2*SPAN
    c, status, history = row["conflicts"], row["status"], row["history"]
    if (row["seed"] != seed or row["target"] != end or status not in (0, 10, 20)
            or c < 0 or c > limit or (not status and c != limit)
            or not re.fullmatch("[0-9a-f]{64}", row["formula"])):
        raise ValueError((key, "invalid control"))
    if not FIRST+(len(history)-1)*SPAN <= c <= FIRST+len(history)*SPAN:
        raise ValueError((key, "missing history"))
    for j, x in enumerate(history):
        if (len(x) != 18 or not all(map(math.isfinite, x))
                or abs(x[2]-math.log1p(FIRST+j*SPAN)/12) > 1e-6
                or x[15:] != [int(j > 0), 0, 0]):
            raise ValueError((key, "non-heap prefix", j))
    if ("runs" in row) != (len(history) > step):
        raise ValueError((key, "missing comparison"))
    if "runs" in row:
        runs = row["runs"]
        if (not re.fullmatch("[0-9a-f]{64}", row["digest"]) or len(runs) != 4
                or runs[1][0] != status or runs[1][2] != c
                or len({r[0] for r in runs if r[0]}) > 1
                or any(s not in (0, 10, 20) or not end <= count <= limit
                       or (not s and count != limit) or w < 0 or not math.isfinite(w)
                       for s, w, count in runs)):
            raise ValueError((key, "invalid comparison"))


def examples(row):
    # Stop at the sampled checkpoint. Later control features would expose
    # the result of the action or provide a truncated observation horizon.
    seq = row["history"]
    for j in STEPS:
        target = FIRST+j*SPAN
        if j >= len(seq) or target > row["target"]:
            break
        x, prev = seq[j], seq[j-1]
        features = x[:15] + [x[k]-prev[k] for k in range(3, 14)]
        stalled = not row["status"] or row["conflicts"] > target+2*SPAN
        rewards = None
        if target == row["target"]:
            runs = row["runs"]
            rewards = [gain(runs[1], runs[a]) for a in ARMS]
        yield dict(family=row["family"], index=row["index"], step=j, x=features,
                   stalled=int(stalled), rewards=rewards, valid=row["index"] % 5 == 4)


def read(folder):
    data, hashes = [], set()
    for host in ("ai01", "ai02"):
        path = folder/f"stall-{host}.jsonl.gz"
        print(host, hashlib.sha256(path.read_bytes()).hexdigest())
        expected = set(jobs(host))
        with gzip.open(path, "rt") as fp:
            for row in map(json.loads, fp):
                key = row["family"], row["index"]
                check(row)
                if key not in expected or row["formula"] in hashes:
                    raise ValueError((key, "duplicate or wrong shard"))
                expected.remove(key)
                hashes.add(row["formula"])
                data.extend(examples(row))
        if expected:
            raise ValueError((host, "incomplete shard", len(expected)))
    for split in (False, True):
        part = [r for r in data if r["valid"] == split]
        matched = [r for r in part if r["rewards"] is not None]
        print("validation" if split else "training", "windows", len(part),
              "stalls", sum(r["stalled"] for r in part), "matched", len(matched),
              "by step", sorted(Counter(r["step"] for r in matched).items()),
              "by family", Counter(r["family"] for r in matched))
    return data


if __name__ == "__main__":
    read(Path(sys.argv[1]))
