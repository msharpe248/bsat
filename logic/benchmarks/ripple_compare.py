"""Compare the complete simplified DIMACS for nearby cases against the pushed baseline."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from encoding_study import FAMILIES
from fetch import HERE, digest
from holdout import inputs, require
from holdout_run import save
from run import BACKEND, LOGIC, source_digest

BASE = "e20bbd501e6446b2f78f54e4c15cf346937b65c8"
DRIVER = HERE / "holdout_dimacs.c"


def selection(files):
    keys = {c["sha256"] for c in files if c["family"] in FAMILIES}
    for host in ("ai01", "ai02"):
        data = json.loads((LOGIC / f"benchmark_results/ripple-1-before-{host}.json").read_text())
        ranked = sorted((r["simplify"]["wall_s"], k) for k, r in data["rows"].items()
                        if r["simplify"]["outcome"] == "match")
        keys.update(k for _, k in ranked[-3:])
    return sorted(keys)


def build(folder, name, lower):
    path, exe = folder / (name + ".c"), folder / name
    path.write_bytes(lower)
    release = LOGIC / "build/release"
    subprocess.run(["cc", "-std=c11", "-O2", "-I", LOGIC / "include", "-I", LOGIC / "src",
                    "-I", BACKEND / "include", DRIVER, path,
                    *(release / "smt" / (s + ".o") for s in ("reader", "names", "compile", "theory", "model")),
                    release / "libbsat_logic.a", "-L", BACKEND / "bin", "-lbsat_logic",
                    "-Wl,-rpath," + str(BACKEND / "bin"), "-lm", "-pthread", "-o", exe], check=True)
    return exe


def fingerprint(exe, path):
    h = hashlib.sha256()
    with subprocess.Popen([exe, "--simplify", path], stdout=subprocess.PIPE) as p:
        for block in iter(lambda: p.stdout.read(1 << 20), b""):
            h.update(block)
        require(p.wait() == 0, path.name)
    return h.hexdigest()


def compare(output, folder):
    require(not output.exists(), "choose a new output path")
    old = subprocess.check_output(["git", "show", BASE + ":logic/src/lower.c"], cwd=LOGIC)
    new = (LOGIC / "src/lower.c").read_bytes()
    before, after = build(folder, "before", old), build(folder, "after", new)
    files = {c["sha256"]: (c, p) for c, p in inputs()}
    header = dict(sources=source_digest(), revision=BASE, runner=digest(Path(__file__)),
                  driver=digest(DRIVER), old_lower=hashlib.sha256(old).hexdigest(),
                  new_lower=hashlib.sha256(new).hexdigest())
    rows = {}
    for k in selection([c for c, _ in files.values()]):
        path = files[k][1]
        rows[k] = [fingerprint(exe, path) for exe in (before, after)]
    save(output, header, rows=rows)
    print(sum(a == b for a, b in rows.values()), "identical out of", len(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    with tempfile.TemporaryDirectory() as tmp:
        compare(parser.parse_args().output, Path(tmp))
