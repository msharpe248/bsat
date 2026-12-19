"""Validate N2 event offsets and summarize search behavior without a GPU."""
from collections import Counter
import gzip
import json
from pathlib import Path
import sys
import zlib


def summarize(trace):
    stats = Counter()
    lbds, boundaries = [], []
    last = None
    for line in trace.splitlines():
        if line.startswith(b"c decide "):
            stats["sampled_decisions"] += 1
            stats["positive"] += int(line.split()[4])
        elif line.startswith(b"c jump "):
            _, _, depth, target, _, lbd, *_ = line.split()
            stats["levels"] += int(depth)-int(target)
            lbds.append(int(lbd))
        elif line.startswith(b"c restart "):
            boundaries.append(len(lbds))
        elif line.startswith(b"c checkpoint "):
            _, _, _, stable, stamp = line.split()
            now = float(stamp)
            if last is not None:
                stats["stable_s" if int(stable) else "focused_s"] += now-last
            last = now
    # Matched 8-conflict windows. Descriptive only, with no counterfactual.
    for j, i in enumerate(boundaries):
        left = boundaries[j-1] if j else 0
        right = boundaries[j+1] if j+1 < len(boundaries) else len(lbds)
        if left+8 <= i <= right-8:
            stats["windows"] += 1
            stats["before"] += sum(lbds[i-8:i])
            stats["after"] += sum(lbds[i:i+8])
    stats.update(jumps=len(lbds), restarts=len(boundaries), samples=trace.count(b"c credit "),
                 used=trace.count(b"c credit 1 "))
    return stats


def audit(manifest, directory):
    totals, seen = Counter(), set()
    with gzip.open(manifest, "rt") as rows, (directory/"events.bin").open("rb") as events:
        for line in rows:
            f, i, status, digest, jumps, restarts, samples, used, split, offset, length = json.loads(line)
            if digest in seen or events.tell() != offset:
                raise ValueError((f, i, "duplicate or offset mismatch"))
            seen.add(digest)
            trace = zlib.decompress(events.read(length))
            counts = summarize(trace)
            if [counts[k] for k in ("jumps", "restarts", "samples", "used")] != [jumps, restarts, samples, used]:
                raise ValueError((f, i, "inconsistent trace"))
            totals.update(counts)
            totals.update([split, str(status)])
        if events.read(1):
            raise ValueError("unindexed events")
    for key, count in json.loads((directory/"complete.json").read_text()).items():
        if totals[key] != count:
            raise ValueError(key)
    print(json.dumps(totals, sort_keys=True, indent=2))


if __name__ == "__main__":
    audit(Path(sys.argv[1]), Path("scratch/general"))
