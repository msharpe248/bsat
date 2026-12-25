"""Confirm complete Newton models in both modes, separately from decision timing."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile

from external_models import fix
from fetch import digest, references
from float_study import PROFILE
from holdout import MANIFEST, ROOT, require
from holdout_run import SOLVER, save
from run import BACKEND, MEMORY, execute, source_digest

DEADLINE = 5


def selection():
    return [c for c in json.loads(MANIFEST.read_text())["files"]
            if c["family"] == "float" and c["expected"] == "sat"
            and Path(c["path"]).name.startswith("newton.")]


def run(output, tmp):
    z3 = references()["z3"]
    header = dict(sources=source_digest(), runner=digest(Path(__file__)), solver=digest(SOLVER),
                  backend=digest(BACKEND / "bin/libbsat_logic.so"), manifest=digest(MANIFEST),
                  z3=digest(z3), address_space=MEMORY, deadline_s=DEADLINE)
    query = tmp / "query.smt2"
    rows = {}
    for c in selection():
        key = c["sha256"]
        path = ROOT / (key + ".smt2")
        require(digest(path) == key, key)
        source = path.read_text()
        query.write_text("(set-option :produce-models true)\n" +
                         source.replace("(check-sat)", "(check-sat)\n(get-model)"))
        row = {}
        for mode, flags in (("fresh", []), ("incremental", ["--incremental"])):
            m, out, err, late = execute([SOLVER, "--simplify", "--profile", *flags, query], DEADLINE)
            p = PROFILE.fullmatch(err)
            require(not (m["exit"] or late) and p and out.startswith(b"sat\n"), (key, mode))
            row[mode] = dict(**m, model=hashlib.sha256(out).hexdigest(), search_s=float(p[1]),
                             conflicts=int(p[2]), decisions=int(p[3]), propagations=int(p[4]))
        require(row["fresh"]["model"] == row["incremental"]["model"], "model mismatch")
        fixed, row["values"] = fix(source.replace("(set-info :status sat)", ""), out.decode())
        query.write_text(fixed)
        m, out, err, late = execute([z3, query], DEADLINE)
        require(not (m["exit"] or late or err) and out == b"sat", (key, err[:100]))
        row["checked"] = dict(**m, reply=out.decode())
        rows[key] = row
    save(output, header, rows=rows)
    print("Checked", len(rows), "model pairs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    with tempfile.TemporaryDirectory() as directory:
        run(parser.parse_args().output, Path(directory))
