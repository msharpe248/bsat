"""Compare full SAT encodings for every score change in a paired experiment."""
import argparse
import json
from pathlib import Path
import tempfile

from fetch import digest
from holdout import inputs, require
from holdout_run import save
from ripple_compare import DRIVER, build, fingerprint
from run import LOGIC, source_digest


def selection(pairs):
    changed = set()
    for scores, candidate in pairs:
        before = json.loads(scores.read_text())
        after = json.loads(candidate.read_text())
        require(after["scores"] == digest(scores), "report pairing")
        changed.update(k for k, row in after["rows"].items()
                       if row[0] != (before["rows"][k]["simplify"] if "tools" in before else before["rows"][k])[0])
    return sorted(changed)


def compare(control, output, folder, stage):
    paths = LOGIC / "benchmark_results"
    prefix = {"rematch": "extrema", "scan": "rematch", "split": "scan", "columns": "split"}[stage]
    start = "rematch-1-scores" if stage == "rematch" else f"{prefix}-1-candidate"
    end = f"{stage}-1-candidate"
    pairs = [(paths / f"{start}-{h}.json", paths / f"{end}-{h}.json")
             for h in ("ai01", "ai02")]
    require(not output.exists(), "choose a new output")
    current = LOGIC / "src/lower.c"
    for scores, candidate in pairs:
        require(json.loads(candidate.read_text())["sources"] == source_digest(), "candidate changed")
        old = json.loads((paths / f"{prefix}-1-dimacs.json").read_text())
        require(json.loads(scores.read_text())["sources"] == old["sources"] and
                digest(control) == old["new_lower"], "control changed")
    old = build(folder, "control", control.read_bytes())
    new = build(folder, "current", current.read_bytes())
    files = {c["sha256"]: p for c, p in inputs()}
    header = dict(sources=source_digest(), old_lower=digest(control), new_lower=digest(current),
                  runner=digest(Path(__file__)), driver=digest(DRIVER),
                  reports=[[digest(p) for p in pair] for pair in pairs])
    rows = {k: [fingerprint(old, files[k]), fingerprint(new, files[k])] for k in selection(pairs)}
    save(output, header, rows=rows)
    print(sum(a == b for a, b in rows.values()), "identical out of", len(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("output", type=Path)
    stage = parser.add_mutually_exclusive_group()
    stage.add_argument("--scan", dest="stage", action="store_const", const="scan", default="rematch")
    stage.add_argument("--split", dest="stage", action="store_const", const="split")
    stage.add_argument("--columns", dest="stage", action="store_const", const="columns")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        compare(args.control, args.output, Path(tmp), args.stage)
