"""Checked local comparison on the fresh pack and the separate packing inputs."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace
import json
import lzma
import math
import random
import re
import shutil
import sys
import tempfile

from general_eval import trial
from study import ROOT, digest
from paired import pair, report

SEED = 787
LIMIT = 6
MODES = ("default", "specialists")
PACKING = ("packing-vsids", "packing-sweep")
CHOICES = {"default", "packing-sweep", "factored", "group-cover", "pair-resolution"}


def cases():
    for pack in ("fresh", "focus"):
        manifest = json.loads((ROOT/f"ai/results/study-{pack}.json").read_text())
        for i, case in enumerate(manifest):
            if pack == "fresh" or case["family"] == "packing":
                yield pack, i, case


def run(task):
    folder, solver, checker, pack, i, case, modes = task
    src = folder / (case["gbd"]+".cnf.xz" if pack == "fresh" else case["name"])
    if digest(src) != case["sha256"]:
        raise ValueError(src)
    cfg = SimpleNamespace(solver=solver, seconds=LIMIT, checker=checker, check_timeout=900)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"case.cnf"
        with lzma.open(src) as f, path.open("wb") as out:
            shutil.copyfileobj(f, out)
        order = list(modes)
        random.Random(f"{pack}/{i}/{SEED}").shuffle(order)
        rows = []
        for mode in order:
            result = trial(cfg, path, SEED, mode)
            choice = mode
            if mode == "specialists":
                text = path.with_suffix(".out").read_text(errors="replace")
                match = re.search(r"^c route (\S+)$", text, re.M)
                if not match:
                    raise ValueError(("no selection", i))
                choice = match[1]
            rows.append(dict(pack=pack, index=i, family=case["family"], sha256=case["sha256"],
                             choice=choice, **{k: result[k] for k in
                             ("mode", "seed", "status", "par2", "cpu", "rss_kib")}))
        return rows


def validate(rows):
    plan = {(p, i, m): c for p, i, c in cases()
            for m in (MODES if p == "fresh" else MODES + PACKING)}
    known = {}
    for r in rows:
        c = plan.pop((r["pack"], r["index"], r["mode"]), None)
        if (not c or c["sha256"] != r["sha256"] or c["family"] != r["family"] or
                r["seed"] != SEED or not math.isfinite(r["cpu"]) or r["cpu"] < 0 or r["rss_kib"] <= 0 or
                r["status"] not in (0, 10, 20) or
                r["status"] and known.setdefault(r["sha256"], r["status"]) != r["status"] or
                r["choice"] not in (CHOICES if r["mode"] == "specialists" else {r["mode"]}) or
                not (0 < r["par2"] <= LIMIT if r["status"] else r["par2"] == 2*LIMIT)):
            raise ValueError(r)
    if plan:
        raise ValueError("missing trials")


def analyze(rows):
    validate(rows)
    for pack in ("fresh", "focus"):
        groups, modes = pair((r for r in rows if r["pack"] == pack and r["mode"] in MODES), "default")
        report(groups, modes, "default", pack)
        print("Selections", Counter(g["specialists"]["choice"] for g in groups.values()))
        for key, g in groups.items():
            if g["default"]["status"] != g["specialists"]["status"]:
                print(key, g["specialists"]["choice"], "gain" if g["specialists"]["status"] else "loss")

    groups, modes = pair((r for r in rows if r["mode"] in PACKING), "packing-vsids")
    report(groups, modes, "packing-vsids", "Packing control")


if __name__ == "__main__":
    if len(sys.argv) == 2:
        analyze(json.loads(Path(sys.argv[1]).read_text())["rows"])
    else:
        fresh, focus, solver, checker, output = map(Path, sys.argv[1:])
        rows = []
        for modes, workers in ((MODES, 5), (PACKING, 4)):
            tasks = [(fresh if p == "fresh" else focus, solver, checker, p, i, c, modes)
                     for p, i, c in cases() if modes == MODES or p == "focus"]
            with ProcessPoolExecutor(workers) as pool:
                for batch in pool.map(run, tasks):
                    rows.extend(batch)
        analyze(rows)
        with output.open("x") as f:
            json.dump(dict(solver=digest(solver), checker=digest(checker), rows=rows), f, sort_keys=True)
            f.write("\n")
