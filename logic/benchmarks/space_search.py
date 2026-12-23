"""Give the six memory cases a longer search on the uninstrumented Linux build."""
import argparse
from collections import Counter
from pathlib import Path
import tempfile

from ablate import build
from fetch import digest
from gate_study import PROFILE
from holdout import inputs, require
from holdout_run import SOLVER, parallel, save
from holdout_verify import setup, timed
from memory_study import selection
from run import BACKEND, LOGIC, MEMORY, classify, source_digest

SEARCH_MS = 45000
LIMIT = 60


def run(output, folder):
    require(not output.exists(), "choose a new output path")
    setup()
    # Hold the translated circuit fixed. Only change the SAT creation flags.
    src = (LOGIC / "src/solve.c").read_text()
    site = "bool lean = f.reduce_words && f.count >= 1000000;"
    require(src.count(site) == 1, "review SAT configuration")
    full = build(folder, "ordinary", src.replace(site, "bool lean = false;"))
    files = {c["sha256"]: (c, p) for c, p in inputs()}
    header = dict(sources=source_digest(), runner=digest(Path(__file__)), binary=digest(SOLVER),
                  backend=digest(BACKEND / "bin/libbsat_logic.so"), address_space=MEMORY,
                  limit_s=LIMIT, search_ms=SEARCH_MS, ordinary=digest(full))

    def trial(exe, key):
        case, path = files[key]
        argv = [exe, "--simplify", "--profile", "--sat-ms", str(SEARCH_MS), path]
        row, out, err, late = timed(argv, timeout=LIMIT)
        status = classify(row["exit"], out, err, late, case["expected"])
        require(status in ("match", "unknown", "timeout", "resource"), (path, out, err[:100]))
        profile = PROFILE.fullmatch(err)
        require(profile or status in ("timeout", "resource"), path)
        if profile:
            row.update(search_s=float(profile[1]), conflicts=int(profile[2]),
                       decisions=int(profile[3]), propagations=int(profile[4]))
        elif err:
            row.update(diagnostic=err.replace(str(path).encode(), b"input").decode())
        return dict(**row, reply=out.decode(), outcome=status)

    def sample(i, key):
        modes = [("ordinary", full), ("candidate", SOLVER)]
        if i % 2:
            modes.reverse()
        return key, {name: trial(exe, key) for name, exe in modes}

    rows = dict(parallel(selection(), sample))
    save(output, header, rows=rows)
    for name in ("ordinary", "candidate"):
        print(name, Counter(r[name]["outcome"] for r in rows.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    with tempfile.TemporaryDirectory() as tmp:
        run(parser.parse_args().output, Path(tmp))
