"""Check the Calypto control partitions with Z3 on the original SMT assertions."""
import argparse
import hashlib
import itertools
from pathlib import Path
import subprocess

from fetch import digest
from holdout import ROOT, require
from holdout_run import save
from timed import MAC, setup
from timed_models import prepare
from word_study import selection

LIMIT = 10


def partitions(data):
    _, base, declarations = prepare(data, "unsat")
    controls = [(token, width) for token, width in declarations.values() if 0 < width <= 3]
    require(sum(w for _, w in controls) <= 4, "too many control bits")
    for values in itertools.product(*(range(1 << w) for _, w in controls)):
        assertions = b"".join(b"(assert (= %s (_ bv%d %d)))\n" % (token, v, w)
                              for (token, w), v in zip(controls, values))
        yield list(values), base + assertions + b"(check-sat)\n"


def check(output):
    require(not output.exists(), "use a new output path")
    z3 = setup(True)["z3"]
    rows = {}
    for case in selection("focus", "gates"):
        if case["family"] != "Calypto":
            continue
        key = case["sha256"]
        path = ROOT / (key + ".smt2")
        require(digest(path) == key and case["expected"] == "unsat", key)
        rows[key] = []
        for values, query in partitions(path.read_bytes()):
            p = subprocess.run([*z3, "-in", f"-T:{LIMIT}"], input=query, capture_output=True, timeout=LIMIT+5)
            require(not p.returncode and not p.stderr and p.stdout.strip() in (b"unsat", b"timeout"),
                    (key, values, p.stdout[:64], p.stderr[:64]))
            rows[key].append([values, hashlib.sha256(query).hexdigest(), p.stdout.strip().decode()])
            print(Path(case["path"]).name, values, rows[key][-1][-1], flush=True)
    save(output, dict(runner=digest(Path(__file__)), z3=MAC["z3"], timeout_s=LIMIT), rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    check(parser.parse_args().output)
