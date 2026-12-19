"""Check the embedded graph network against CUDA test logits and signed flips."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

from backbone_data import generate
from corpus import dimacs, check_model

ROOT = Path(__file__).resolve().parents[1]
SOLVER = Path(os.getenv("BSAT_AI_SOLVER", ROOT/"bin/bsat"))


def prediction(profile, cnf, path):
    path.write_text(dimacs(90, cnf))
    p = subprocess.run([SOLVER, "--profile", profile, "--training-trace", "--stats",
                        "--preprocess-budget", "0", path], text=True, capture_output=True, timeout=20)
    if p.returncode != 10:
        raise ValueError((p.returncode, p.stderr))
    check_model(90, cnf, p.stdout)
    values = {int(line.split()[2]): float(line.split()[3]) for line in p.stdout.splitlines()
              if line.startswith("c backbone-logit ")}
    row, = [line.split() for line in p.stdout.splitlines() if line.startswith("c backbone-event ")]
    if int(row[2]) != 90 or int(row[3]) != sum(abs(x) > 2.197224577 for x in values.values()):
        raise ValueError("incorrect confidence gate")
    return [values[i] for i in range(1, 91)]


def verify():
    reference = json.loads((ROOT/"ai/results/backbone-reference.json").read_text())
    cnf = generate("planted", 10000, 90)
    flip = lambda v: -v if v % 2 else v
    flipped = [[flip(l) for l in row] for row in cnf]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"sample.cnf"
        for model in ("pooled", "planted", "listcolor"):
            profile = "backbone" if model == "pooled" else "backbone-"+model
            a = prediction(profile, cnf, path)
            b = prediction(profile, flipped, path)
            error = max(abs(a[i]-reference[model][i]) for i in range(90))
            if not error < .0005 or any(abs(a[i]-(-b[i] if i%2 == 0 else b[i])) > 1e-5
                                        for i in range(90)):
                raise ValueError((model, error))
            if model == "pooled" and a != prediction("backbone-random", cnf, path):
                raise ValueError("mask mismatch")
            print(model, "maximum absolute error", error)


if __name__ == "__main__":
    verify()
