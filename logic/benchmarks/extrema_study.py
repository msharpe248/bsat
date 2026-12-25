"""Compare interval and fill rules with a temporary loop guard experiment."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import tempfile

from ablate import build
from fetch import digest
from gate_study import PROFILE
from holdout import inputs, require
from holdout_run import CORES, SOLVER, parallel, save
from holdout_verify import CHECKER, proof, setup, timed
from packed_study import CERTIFICATE, DEADLINE, SEARCH_MS, group
from run import BACKEND, LOGIC, MEMORY, classify, source_digest

# h or (g and not h) = h or g. In the unrolled loop h can itself
# be an OR containing g. Compare actual wires before absorbing g.
SITE = "case OR: out[0] = -conjunction(f, -a[0], -b[0]); break;"
GUARD = """case OR:
        if (f->reduce_words && t->b->op == AND && wires(f, t->b->b)[0] == -a[0]) {
            int other = wires(f, t->b->a)[0];
            if (t->a->op == OR && (wires(f, t->a->a)[0] == other ||
                                   wires(f, t->a->b)[0] == other)) out[0] = a[0];
            else out[0] = -conjunction(f, -a[0], -other);
        } else out[0] = -conjunction(f, -a[0], -b[0]);
        break;"""


def selection(case):
    if case["expected"] != "unsat":
        return None
    if group(case) == "search":
        return "search"
    name = Path(case["path"]).stem
    if name.startswith(("maxand", "minor", "nextpoweroftwo")):
        return "words"
    if name == "mult_ub_8x8_1.sf":
        return "control"


def run(previous, scores, output, tmp):
    control = json.loads(scores.read_text())
    backend = digest(BACKEND / "bin/libbsat_logic.so")
    require(not output.exists() and digest(previous) == control["binary"] and
            backend == control["backend"], "review control")
    setup()
    source = (LOGIC / "src/lower.c").read_text()
    require(source.count(SITE) == 1, "review guard")
    commands = {"before": previous.resolve(), "after": SOLVER,
                "guard": build(tmp, "guard", source.replace(SITE, GUARD))}
    files = {c["sha256"]: (selection(c), p) for c, p in inputs() if selection(c)}
    header = dict(before=digest(scores), sources=source_digest(), runner=digest(Path(__file__)),
                  backend=backend, binaries={k: digest(v) for k, v in commands.items()},
                  cores=CORES, checker=digest(CHECKER), address_space=MEMORY, search_ms=SEARCH_MS,
                  deadline_s=DEADLINE, proof_s=CERTIFICATE)

    def measure(i, key):
        category, path = files[key]
        names = list(commands) if category == "search" else ["before", "after"]
        row = {}
        for name in names[::(-1 if i % 2 else 1)]:
            argv = [commands[name], "--simplify"]
            m, out, err, late = timed([*argv, "--cnf-stats", path], DEADLINE)
            counts = re.fullmatch(rb"variables (\d+) clauses (\d+)", out)
            require(counts and not (m["exit"] or err or late), (key, name, err[:100]))
            m, out, err, late = timed([*argv, "--profile", "--sat-ms", str(SEARCH_MS), path], DEADLINE)
            status = classify(m["exit"], out, err, late, "unsat")
            p = PROFILE.fullmatch(err)
            require(status in ("match", "unknown") and p, (key, name, status, err[:100]))
            row[name] = dict(**m, reply=out.decode(), outcome=status, variables=int(counts[1]),
                             clauses=int(counts[2]), search_s=float(p[1]), conflicts=int(p[2]),
                             decisions=int(p[3]), propagations=int(p[4]))
        return key, row

    rows = dict(parallel(list(files), measure))
    jobs = [(k, name) for k, row in rows.items() for name in row if row[name]["outcome"] == "match"]

    def verify(i, job):
        key, name = job
        with tempfile.TemporaryDirectory() as folder:
            result = proof([commands[name], "--simplify"], files[key][1], Path(folder), timeout=CERTIFICATE)
        print(key[:8], name, result[:3])
        return key + "-" + name, result

    checked = dict(parallel(jobs, verify))
    save(output, header, rows=rows, checked=checked)
    print(Counter((files[k][0], name) for k, name in jobs))
    require(all(r[0] == "drat-trim" for r in checked.values()), "unchecked proof")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("scores", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        run(args.previous, args.scores, args.output, Path(tmp))
