"""Same-prefix continuation trials. Never mix different search prefixes."""
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import random
import resource
import subprocess
import tempfile
import time

from collect import SOLVER
from corpus import dimacs
from measure import FAMILIES, instance, validate

ACTIONS = ("keep", "vsids", "lrb", "bursts", "reuse")
CAP = .40


def collect_one(key):
    family, index = key
    n, clauses = instance(family, index)
    rng = random.Random(f"continuation/{family}/{index}")
    rows, answers = [], set()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "input.cnf"
        path.write_text(dimacs(n, clauses))
        for seed in (1, 2):
            prefix, runs = None, {}
            for action in rng.sample(ACTIONS, len(ACTIONS)):
                cmd = [SOLVER, "--profile", "online", "--continuation", action,
                       "--stats", "--seed", str(seed), "-t", str(CAP),
                       "--binary-proof", "--proof", path.with_suffix(".drat"), path]
                before = resource.getrusage(resource.RUSAGE_CHILDREN)
                start = time.monotonic()
                p = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
                wall = time.monotonic() - start
                after = resource.getrusage(resource.RUSAGE_CHILDREN)
                cpu = after.ru_utime-before.ru_utime + after.ru_stime-before.ru_stime
                validate(n, clauses, p)
                if p.returncode:
                    answers.add(p.returncode)
                line = next((s for s in p.stdout.splitlines() if s.startswith("c prefix ")), None)
                if line is None:
                    # This seed never got to choose. Exclude the entire block.
                    if prefix is not None and p.returncode:
                        raise ValueError((key, seed, "inconsistent early answer"))
                    break
                if f"c continuation {action}" not in p.stdout.splitlines():
                    raise ValueError((key, seed, "requested action unavailable", action))
                if prefix is not None and prefix != line:
                    raise ValueError((key, seed, "different prefixes"))
                prefix = line
                runs[action] = [p.returncode, cpu, wall]
            else:
                rows.append(dict(family=family, index=index, seed=seed, limit=CAP,
                                 prefix=list(map(float, prefix.split()[2:])), runs=runs))
    if len(answers) > 1:
        raise ValueError((key, "contradictory results"))
    return rows


def collect(host):
    first = {"ai01": 0, "ai02": 120}[host]
    keys = [(f, i) for i in range(first, first+120) for f in FAMILIES]
    output = Path("scratch/online.jsonl")
    count = 0
    with ProcessPoolExecutor(8) as pool, output.with_suffix(".tmp").open("w") as log:
        for i, rows in enumerate(pool.map(collect_one, keys), 1):
            for row in rows:
                print(json.dumps(row), file=log)
                count += 1
            if i % 80 == 0:
                log.flush()
                print(i, "formulas,", count, "matched prefixes", flush=True)
    output.with_suffix(".tmp").replace(output)
    if not count:
        raise ValueError("no continuations reached")


def features(rows, start):
    # Regenerate the original DIMACS only for the static-feature control.
    cache = {}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "input.cnf"
        for row in rows:
            key = row["family"], row["index"]
            if not start <= key[1] < start+120:
                raise ValueError("unexpected split")
            if key not in cache:
                path.write_text(dimacs(*instance(*key)))
                output = subprocess.check_output([SOLVER, "-q", "--features", path], text=True)
                cache[key] = list(map(float, output.split()[2:]))
    return {"online": [r["prefix"] for r in rows],
            "static": [cache[r["family"], r["index"]] for r in rows]}


def export_bounds(rows, path):
    """Append coordinate ranges from training only, in prefix feature order."""
    columns = list(zip(*(r["prefix"] for r in rows)))
    if len(columns) != 12 or any(len(r["prefix"]) != 12 for r in rows):
        raise ValueError("unexpected prefix dimensions")
    with path.open("a") as fp:
        for name, bound in [("min", min), ("max", max)]:
            print(f"static const float ai_online_{name}[12] = {{", file=fp)
            for j in range(0, 12, 4):
                print("    " + ", ".join(f"{bound(c):.9e}f" for c in columns[j:j+4]) + ",", file=fp)
            print("};", file=fp)


def costs(rows):
    return [[r["runs"][a][1] if r["runs"][a][0] else 2*r["limit"]
             for a in ACTIONS] for r in rows]


def policy(n):
    from torch import nn
    return nn.Sequential(nn.Linear(n, 12), nn.Tanh(), nn.Linear(12, len(ACTIONS)))


def fit_online(rows, guard):
    import torch
    from learn import tensor
    inputs = features(rows, 0)
    guard.check()
    # Center within each matched block. Log damping limits the influence
    # of cutoffs and the 2 ms offset suppresses noise on very short solves.
    y = (tensor(costs(rows)) + .002).log()
    target = y.mean(1, keepdim=True) - y
    models = {}
    for name, values in inputs.items():
        x = tensor(values)
        net = policy(x.shape[1]).cuda()
        opt = torch.optim.AdamW(net.parameters(), lr=.025)
        for epoch in range(400):
            guard.check()
            opt.zero_grad()
            loss = (net(x) - target).square().mean()
            loss.backward()
            opt.step()
        print(name, "loss", loss.item(), "reference", net(tensor(
            [(i+1)/16 for i in range(x.shape[1])])).tolist())
        models[name] = net
    return models


def score(checkpoint):
    import torch
    rows = [json.loads(s) for s in Path("scratch/online.jsonl").read_text().splitlines()]
    weights = torch.load(checkpoint, map_location="cpu", weights_only=True)
    choices = {a: [i]*len(rows) for i, a in enumerate(ACTIONS)}
    for name, values in features(rows, 120).items():
        net = policy(len(values[0]))
        net.load_state_dict(weights[name])
        with torch.no_grad():
            choices[name] = net(torch.tensor(values)).argmax(1).tolist()
    times = costs(rows)
    print("policy,solved,total,cpu_par2," + ",".join(ACTIONS))
    for name, indices in choices.items():
        solved = sum(bool(r["runs"][ACTIONS[i]][0]) for r, i in zip(rows, indices))
        total = sum(t[i] for t, i in zip(times, indices))
        print(name, solved, len(rows), round(total, 4),
              *(indices.count(i) for i in range(len(ACTIONS))), sep=",")


if __name__ == "__main__":
    import sys
    if sys.argv[1] == "score":
        score(sys.argv[2])
    else:
        collect(sys.argv[1])
