"""Rebuild the second project-separated public sample without running a solver."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

from fetch import CACHE, HERE, MANIFEST as DEV, digest
import holdout
from holdout import EXCLUDE, archive_hash, dev_set, identity, require
from timed_models import prepare

MANIFEST = HERE / "holdout-2.json"
ROOT = CACHE / "holdout-2"
SEED = "bsat-qfbv-holdout-2"
CAP = 10
MAX_BYTES = 8 * 1024**2
PROJECTS = {"2018-Mann": "Mann", "2019-Mann": "Mann", "2019-Wolf-fmbench": "fmbench",
            "20200328-Favaro": "Favaro", "20210312-Bouvier": "Bouvier"}
PRIOR = [DEV, HERE / "external-1.json", holdout.MANIFEST]


def project(path):
    parts = path.split("/")
    if (len(parts) < 4 or parts[:2] != ["non-incremental", "QF_BV"] or
            not path.endswith(".smt2") or EXCLUDE.search(path)):
        return None
    return PROJECTS.get(parts[2])


def rank(path):
    return hashlib.sha256((SEED + "/" + path).encode()).hexdigest()


def header():
    return dict(logic="QF_BV", url=holdout.URL, seed=SEED, cap_per_status=CAP, max_bytes=MAX_BYTES,
                archive_sha256=json.loads(holdout.MANIFEST.read_text())["archive_sha256"],
                prior={p.name: digest(p) for p in PRIOR})


def retired():
    rows = holdout.validate(json.loads(holdout.MANIFEST.read_text()))
    require(not set(PROJECTS.values()).intersection(r["family"] for r in rows), "reused project")
    return rows


def validate(spec):
    fields = spec.copy()
    rows = fields.pop("files")
    require(fields == header(), "changed holdout protocol")
    prior = retired()
    require({r["family"] for r in rows} == set(PROJECTS.values()), "missing project")
    require(rows == sorted(rows, key=lambda r: rank(r["path"])), "changed order")
    for key in ("path", "sha256", "normalized"):
        seen = {r[key] for r in prior}
        for row in rows:
            require(row[key] not in seen, "duplicate " + key)
            seen.add(row[key])
    counts = Counter()
    for r in rows:
        counts[r["family"], r["expected"]] += 1
        require(r["family"] == project(r["path"]) and r["expected"] in ("sat", "unsat")
                and r["license"] and 0 < r["bytes"] <= MAX_BYTES
                and all(re.fullmatch("[a-f0-9]{64}", r[k]) for k in ("sha256", "normalized", "query")),
                r["path"])
    require(max(counts.values()) <= CAP, "quota exceeded")
    return rows


def stage(folder, old_names, project=project, rank=rank, *, require_license=True):
    # Keep archive paths as metadata only. Read just the bounded allowlisted members.
    with subprocess.Popen(["zstd", "-qdc", holdout.ARCHIVE], stdout=subprocess.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdout, mode="r|", bufsize=131072) as archive:
            for entry in archive:
                name = entry.name
                if (not entry.isfile() or entry.size > MAX_BYTES or not project(name)
                        or Path(name).name.casefold() in old_names):
                    continue
                data = archive.extractfile(entry).read()
                source = re.search(rb'\(set-info\s+:source\s+(\|[^|]*\||"(?:""|[^"])*")', data)
                if not source or EXCLUDE.search(source[1].decode(errors="replace")):
                    continue
                labels = re.findall(rb"\(set-info\s+:status\s+(\w+)\s*\)", data)
                license_id = re.search(rb'\(set-info\s+:license\s+"([^"]*)"', data)
                if labels not in ([b"sat"], [b"unsat"]) or (require_license and not license_id) or b"(set-logic QF_BV)" not in data:
                    continue
                with (folder / rank(name)).open("xb") as target:
                    target.write(data)
                yield name, labels[0].decode(), license_id[1].decode() if license_id else "unspecified"
        proc.stdout.read()
        require(proc.wait() == 0, "zstd failed")


def select(folder, project=project, rank=rank, retired=retired, *, require_license=True):
    seen, old_names = dev_set()
    for item in retired():
        seen.add(item["normalized"])
        old_names.add(Path(item["path"]).name.casefold())
    counts, rows = Counter(), []
    for name, expected, license_id in sorted(stage(folder, old_names, project, rank, require_license=require_license), key=lambda r: rank(r[0])):
        key = project(name), expected
        if counts[key] >= CAP:
            continue
        data = (folder / rank(name)).read_bytes()
        normalized = identity(data)
        if normalized in seen:
            continue
        query, _, _ = prepare(data, expected)
        seen.add(normalized)
        counts[key] += 1
        rows.append(dict(path=name, family=key[0], expected=expected, license=license_id,
                         bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), normalized=normalized,
                         query=hashlib.sha256(query).hexdigest()))
    return rows


def rebuild(download=False, freeze=False):
    spec = header()
    require(archive_hash(download) == spec["archive_sha256"], "changed archive")
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        folder = Path(tmp)
        spec["files"] = select(folder)
        rows = validate(spec)
        if freeze:
            with MANIFEST.open("x") as output:
                output.write(json.dumps(spec, indent=2) + "\n")
        else:
            require(spec == json.loads(MANIFEST.read_text()), "selection changed")
        ROOT.mkdir(exist_ok=True)
        for item in rows:
            (folder / rank(item["path"])).replace(ROOT / (item["sha256"] + ".smt2"))
    print(Counter((r["family"], r["expected"]) for r in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="fetch missing SMT-LIB archive")
    args = parser.parse_args()
    rebuild(args.download)
