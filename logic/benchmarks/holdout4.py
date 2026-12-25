"""Rebuild the fourth sample from a pinned archive and two circuit generators."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import tempfile

from fetch import CACHE, HERE, digest
import holdout
import holdout2
import holdout3
from holdout import require

MANIFEST = HERE / "holdout-4.json"
ROOT = CACHE / "holdout-4"
SEED = "bsat-qfbv-holdout-4"
PRIOR = [*holdout3.PRIOR, holdout3.MANIFEST]
# Restrict the remaining archive selection to identifiable utility functions.
# Opaque STP traces share the submitter and are outside this sample.
UTILITIES = frozenset("""
    quoting_options_from_style visible translate_charset input_numbers_option_used
    dev_info_compare errno_rmdir_non_empty yyerror nomoreargs close_stdout_set_file_name
    isbase64 re_node_set_compare is_directory unsigned_file_size initbuffer
    init_tokenbuffer cycle_check_init rpl_re_set_syntax i_ring_init one_argument
    sift_ctx_init free_entry initseq i_ring_empty count_items
""".split())


def project(name):
    parts = name.split("/")
    if (len(parts) != 4 or parts[:3] != ["non-incremental", "QF_BV", "dwp_formulas"] or
            not name.endswith(".smt2") or holdout.EXCLUDE.search(name)):
        return None
    return "DWP" if parts[-1].split(".")[1] in UTILITIES else None


def rank(name):
    return hashlib.sha256(f"{SEED}/{name}".encode()).hexdigest()


def retired():
    return holdout3.retired() + holdout3.validate(json.loads(holdout3.MANIFEST.read_text()))


def header():
    return dict(holdout2.header(), seed=SEED, projects={"dwp_formulas": "DWP"},
                utilities=sorted(UTILITIES), generator=digest(HERE / "circuit_samples.py"),
                prior={p.name: digest(p) for p in PRIOR})


def generated():
    from circuit_samples import generate
    from timed_models import prepare
    for name, family, answer, data in generate():
        query = prepare(data, answer)[0]
        item = dict(path=name, family=family, expected=answer, license="repository",
                    bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
                    normalized=holdout.identity(data), query=hashlib.sha256(query).hexdigest())
        yield item, data


def validate(spec):
    fields = spec.copy()
    rows = fields.pop("files")
    require(fields == header(), "changed protocol")
    require(rows == sorted(rows, key=lambda r: rank(r["path"])), "order")
    old = retired()
    require(not any(r["path"].split("/")[2] in ("dwp_formulas", "stp_samples")
                    for r in old), "related project previously used")
    for key in ("path", "sha256", "normalized", "query"):
        values = {r[key] for r in rows}
        require(len(values) == len(rows) and not values.intersection(
            r[key] for r in old if key in r), "repeated " + key)
    previous = {Path(r["path"]).name.casefold() for r in old}
    for p in PRIOR[:2]:
        prior = json.loads(p.read_text())
        items = prior.get("cases", prior.get("files"))
        previous.update(Path(r["path"]).name.casefold() for r in items)
        require(not {r["sha256"] for r in rows}.intersection(r["sha256"] for r in items), "reused bytes")
    require(not previous.intersection(Path(r["path"]).name.casefold() for r in rows), "reused name")
    circuits = {item["path"]: item for item, _ in generated()}
    for row in rows:
        name = row["path"]
        if name in circuits:
            require(row == circuits.pop(name), "changed circuit")
        else:
            require(row["family"] == project(name) == "DWP", "unexpected group")
        require(row["expected"] in ("sat", "unsat") and row["license"] and
                0 < row["bytes"] <= holdout2.MAX_BYTES, name)
        for key in ("normalized", "sha256", "query"):
            require(len(row[key]) == 64 and len(bytes.fromhex(row[key])) == 32, key)
    counts = Counter((r["family"], r["expected"]) for r in rows)
    require(not circuits and 0 < counts["DWP", "sat"] <= holdout2.CAP and
            0 < counts["DWP", "unsat"] <= holdout2.CAP, "incomplete selection")
    return rows


def rebuild(download=False, freeze=False):
    spec = header()
    require(holdout.archive_hash(download) == spec["archive_sha256"], "archive changed")
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        folder = Path(tmp)
        rows = holdout2.select(folder, project, rank, retired, require_license=False)
        prior, _ = holdout.dev_set()
        for item, data in generated():
            require(item["normalized"] not in prior, "reused circuit")
            (folder / rank(item["path"])).write_bytes(data)
            rows.append(item)
        spec["files"] = sorted(rows, key=lambda r: rank(r["path"]))
        validate(spec)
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
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--download", action="store_true")
    rebuild(cli.parse_args().download)
