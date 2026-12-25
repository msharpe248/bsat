"""Freeze and reproduce a third project-separated QF_BV sample without solver results."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import tempfile

from fetch import CACHE, HERE, digest
import holdout
import holdout2
from holdout import require

MANIFEST = HERE / "holdout-3.json"
ROOT = CACHE / "holdout-3"
SEED = "bsat-qfbv-holdout-3"
PROJECTS = {"crafted": "Crafted", "bench_ab": "Engler", "spear": "Calysto"}
PRIOR = [*holdout2.PRIOR, holdout2.MANIFEST]


def project(name):
    parts = name.split("/")
    if len(parts) < 4 or parts[:2] != ["non-incremental", "QF_BV"]:
        return None
    if not name.endswith(".smt2") or holdout.EXCLUDE.search(name):
        return None
    return PROJECTS.get(parts[2])


def rank(name):
    return hashlib.sha256(f"{SEED}/{name}".encode()).hexdigest()


def retired():
    return holdout2.retired() + holdout2.validate(json.loads(holdout2.MANIFEST.read_text()))


def header():
    return dict(holdout2.header(), seed=SEED, projects=PROJECTS,
                prior={p.name: digest(p) for p in PRIOR})


def validate(spec):
    data = spec.copy()
    rows = data.pop("files")
    require(data == header(), "changed protocol")
    old = retired()
    require(not any(project(item["path"]) for item in old), "project overlap")
    require(rows == sorted(rows, key=lambda r: rank(r["path"])), "order")
    require({r["family"] for r in rows} == set(PROJECTS.values()), "missing group")
    require(not {r["family"] for r in old}.intersection(PROJECTS.values()), "family overlap")
    require(not {Path(r["path"]).name.casefold() for r in old}.intersection(
        Path(r["path"]).name.casefold() for r in rows), "reused name")
    for field in ("path", "sha256", "normalized", "query"):
        values = {r[field] for r in rows}
        require(len(values) == len(rows) and not values.intersection(
            r[field] for r in old if field in r), field)
    for r in rows:
        require(project(r["path"]) == r["family"] and r["license"] and
                0 < r["bytes"] <= holdout2.MAX_BYTES and r["expected"] in ("sat", "unsat"), r["path"])
        for key in ("normalized", "sha256", "query"):
            require(len(r[key]) == 64 and len(bytes.fromhex(r[key])) == 32, key)
    counts = Counter((r["family"], r["expected"]) for r in rows)
    require(max(counts.values()) <= holdout2.CAP, "quota")
    return rows


def rebuild(download=False, freeze=False):
    spec = header()
    require(holdout.archive_hash(download) == spec["archive_sha256"], "archive changed")
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        folder = Path(tmp)
        spec["files"] = holdout2.select(folder, project, rank, retired, require_license=False)
        rows = validate(spec)
        if freeze:
            with MANIFEST.open("x") as out:
                out.write(json.dumps(spec, indent=2) + "\n")
        else:
            require(spec == json.loads(MANIFEST.read_text()), "selection changed")
        ROOT.mkdir(exist_ok=True)
        for item in rows:
            (folder / rank(item["path"])).replace(ROOT / (item["sha256"] + ".smt2"))
    print(digest(MANIFEST), Counter((r["family"], r["expected"]) for r in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    rebuild(parser.parse_args().download)
