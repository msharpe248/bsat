"""Measure first-checkpoint calibration without using the intervention outcome as a label."""
import argparse
import csv
import math
import multiprocessing
from pathlib import Path
from statistics import mean
import subprocess
import tempfile

from horizon import FIRST, SPAN, SOLVER, dimacs, problem
from stall import FAMILIES
from stall_check import load_generated

AT = FIRST+SPAN
PRIOR = 4379/6059  # Stall fraction of the frozen training windows.


def predict(key):
    family, index, seed = key
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"input.cnf"
        path.write_text(dimacs(*problem(family, index)))
        p = subprocess.run([SOLVER, "--profile", "stall", "--stats", f"--seed={seed}",
                            "-c", str(AT), "--binary-proof", "--proof", path.with_suffix(".drat"),
                            path], text=True, capture_output=True, timeout=120)
    lines = [s.split() for s in p.stdout.splitlines() if s.startswith("c stall ")]
    if p.returncode != 0 or len(lines) != 1 or int(lines[0][2]) != AT:
        raise ValueError((key, "unmatched checkpoint", p.returncode))
    _, _, _, action, scored, logit, *_ = lines[0]
    return (*key, action, scored, logit)


def calibration(path, predictions, replay=False):
    groups = load_generated(path)
    # Restrict to the first decision so all cases have an uninterrupted
    # control history and no selection on the model's earlier decisions.
    controls = {key: g["horizon-heap"] for key, g in groups.items()
                if int(g["horizon-heap"]["conflicts"]) > AT}
    if replay:
        with multiprocessing.Pool(6) as pool, predictions.open("x") as out:
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(("family", "index", "seed", "action", "scored", "logit"))
            writer.writerows(pool.imap(predict, controls))
    errors = []
    with predictions.open() as fp:
        for row in csv.DictReader(fp):
            key = row["family"], int(row["index"]), int(row["seed"])
            if key not in controls:
                raise ValueError((key, "duplicate or unexpected prediction"))
            fixed = controls.pop(key)
            action = int(row["action"])
            logit = float(row["logit"])
            if action not in range(4) or row["scored"] not in ("0", "1") or not math.isfinite(logit):
                raise ValueError((key, "invalid prediction"))
            if action != 1:
                kind = ("keep", "heap", "queue", "burst")[action]
                if row["scored"] == "0" or int(groups[key]["stall"][kind]) != 1:
                    raise ValueError((key, "action mismatch"))
            if row["scored"] == "0":
                continue
            target = int(not fixed["status"] or int(fixed["conflicts"]) > AT+2*SPAN)
            prob = 1/(1+math.exp(-logit))
            errors.append((key[0], target, (prob-target)**2, (PRIOR-target)**2))
    if controls:
        raise ValueError("missing predictions")
    for name, subset in (("all", errors), ("seen families", [r for r in errors if r[0] in FAMILIES]),
                         ("new families", [r for r in errors if r[0] not in FAMILIES])):
        if subset:
            print(name, "scored", len(subset), "stalls", sum(r[1] for r in subset),
                  "Brier", round(mean(r[2] for r in subset), 5),
                  "prior", round(mean(r[3] for r in subset), 5))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("results", type=Path)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("--replay", action="store_true", help="generate first-checkpoint predictions")
    args = parser.parse_args()
    calibration(args.results, args.predictions, args.replay)
