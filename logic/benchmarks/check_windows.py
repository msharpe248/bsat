"""Check the changed window problems and a relaxed variant of each."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile

from fetch import digest
from holdout import ROOT, require
from holdout_run import save
from run import source_digest
from timed import local, setup
from timed_models import constraints, prepare
from word_study import RESULTS, selection


def windows():
    data = json.loads((RESULTS / "border-1-dimacs.json").read_text())
    return [c for group in ("focus", "neighbors") for c in selection(group, "border")
            if c["family"] == "Bruttomesso" and len(set(data["rows"][c["sha256"]])) == 2]


def check(output):
    require(not output.exists(), "use a new output")
    commands = setup(True)
    rows = {}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "query.smt2"

        def run(mode, query, expected=None):
            path.write_bytes(query)
            m, out, err, late = local([*commands[mode], path], 30)
            require(not late and not err and not m["exit"] and (expected is None or out == expected),
                    (mode, m, out[:80], err[:100]))
            return out

        for case in windows():
            key = case["sha256"]
            original = ROOT / (key + ".smt2")
            require(case["expected"] == "unsat" and digest(original) == key, key)
            query, base, _ = prepare(original.read_bytes(), "unsat")
            run("bitwuzla", query, b"unsat")
            # Allow exactly the first comparison of two adjacent slices
            # to succeed, keeping every other mandatory test intact.
            pattern = rb"\(not \(= \(\(_ extract \d+ \d+\) v1\) \(\(_ extract \d+ \d+\) v1\)\)\)"
            match = re.search(pattern, base)
            require(match, "missing mismatch")
            relaxed = base[:match.start()] + match[0][5:-1] + base[match.end():] + b"(check-sat)\n"
            variant, assertions, declarations = prepare(relaxed, "sat")
            fixed = constraints(run("simplify", variant), declarations)
            run("z3", assertions + fixed + b"(check-sat)\n", b"sat")
            rows[key] = dict(original=hashlib.sha256(query).hexdigest(), reference="unsat",
                             variant=hashlib.sha256(variant).hexdigest(), inputs=len(declarations),
                             fixed=digest(path), replay="sat")
            print(Path(case["path"]).name, "verified")
    save(output, dict(sources=source_digest(), runner=digest(Path(__file__)),
                      tools={k: digest(commands[k][0]) for k in ("bitwuzla", "simplify", "z3")}), rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    check(parser.parse_args().output)
