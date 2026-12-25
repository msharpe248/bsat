"""Compare full programs and check the premises of the large register shifts separately."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import tempfile

from fetch import digest, references
from gate_study import PROFILE
from holdout import inputs, require
from holdout_run import CORES, SOLVER, parallel, save
from holdout_verify import CHECKER, model, proof, setup, timed
from interval_study import missed_cases
from memory_study import selection as memory
from packed_study import group
from ripple_study import SEARCH_MS, DEADLINE
from run import MEMORY, classify, source_digest

PROOF_S = 90


def selection(cases):
    selected = {c["sha256"]: "search" for c in cases
                if group(c) == "search" and c["expected"] == "unsat"}
    for k in memory():
        selected.setdefault(k, "memory")
    for k in missed_cases(cases):
        selected[k] = "miss"
    return selected


def projections(text, width):
    # Locate the width minus count and the two register reads by their
    # defining operations. Drop the original final assertion and status.
    lines = text.replace("(set-info :status unsat)", "").splitlines()
    def find(pattern, start=0):
        return next(i for i in range(start, len(lines)) if re.search(pattern, lines[i]))

    def name(i):
        return lines[i].split()[1]

    n = name(find(rf"\(_ bv{width} {width}\)\)$"))
    sub = find(rf"\(bvadd {n} e\d+\)\)$")
    k, = re.findall(r"\(bvneg ([ce]\d+)\)", lines[sub - 1])
    require(f"(bvadd {n} {name(sub - 1)})" in lines[sub], "counter")
    direct = find(r"\(bvlshr ", sub)
    data, count = name(direct - 2), name(direct - 1)
    require(f"(bvlshr {data} {count})" in lines[direct] and "(bvand " in lines[direct - 1], "shift")
    other = name(find(r"\(bvor ", direct))
    # Keep the first real top-bit test reachable, without choosing its truth
    # value. This selects the same optional lowering as the full program.
    stop = find(r"\(bvshl ", direct) + 4
    require("Bool (=" in lines[stop], "top bit")
    bit = name(stop)
    prefix = lines[:stop + 1] + [f"(assert (or {bit} (not {bit})))"]
    assertions = [i for i, line in enumerate(prefix) if line.startswith("(assert ")]
    require(len(assertions) == 4, "program assertions")
    for tag, claim in (("data", f"(distinct {data} {other})"),
                       ("count", f"(distinct {count} {k})"),
                       ("bound", f"(bvugt {k} (_ bv31 {width}))"),
                       ("relaxed", f"(distinct {data} {other})")):
        code = prefix.copy()
        if tag == "relaxed":
            del code[assertions[2]]
        yield tag, "\n".join(code + [f"(assert {claim})", "(check-sat)", ""])


def run(previous, scores, output, folder):
    control = json.loads(scores.read_text())
    require(not output.exists() and digest(previous) == control["before"] and
            digest(SOLVER) == control["after"] and source_digest() == control["sources"], "solver pair")
    setup()
    refs = references()
    files = {c["sha256"]: (c, p) for c, p in inputs()}
    chosen = selection([c for c, _ in files.values()])
    scripts = {k: (files[k][1], files[k][0]["expected"]) for k in chosen}
    for key in memory():
        c, script = files[key]
        name = Path(c["path"]).stem
        if name.startswith(("SRL-", "SRLI-")):
            for tag, text in projections(script.read_text(), int(name.split("-")[2])):
                p = folder / f"{name}-{tag}.smt2"
                p.write_text(text)
                scripts[p.stem] = p, "sat" if tag == "relaxed" else "unsat"
    header = dict(scores=digest(scores), sources=source_digest(), runner=digest(Path(__file__)),
                  checker=digest(CHECKER), tools={n: digest(p) for n, p in refs.items()},
                  cores=CORES, search_ms=SEARCH_MS, address_space=MEMORY, deadline_s=DEADLINE,
                  proof_s=PROOF_S)
    commands = {"before": [previous.resolve(), "--simplify"], "after": [SOLVER, "--simplify"]}

    def measure(i, key):
        path, expected = scripts[key]
        row = {}
        if key not in chosen:
            # Independent SMT decision also checks the translation boundary.
            m, out, err, late = timed([refs["bitwuzla"], path], DEADLINE)
            require(not (m["exit"] or late) and out.decode() == expected, (key, out, err[:100]))
            row["reference"] = dict(**m, reply=expected, sha256=digest(path))
        for name in (list(commands)[::(-1 if i % 2 else 1)] if key in chosen else ["after"]):
            argv = commands[name]
            m, out, err, late = timed([*argv, "--cnf-stats", path], DEADLINE)
            counts = re.fullmatch(rb"variables (\d+) clauses (\d+)", out)
            require(counts and not (m["exit"] or err or late), (key, name, err[:100]))
            m, out, err, late = timed([*argv, "--profile", "--sat-ms", str(SEARCH_MS), path], DEADLINE)
            status = classify(m["exit"], out, err, late, expected)
            p = PROFILE.fullmatch(err)
            require(p and (status == "match" or (key in chosen and status == "unknown")),
                    (key, name, status, err[:100]))
            row[name] = dict(**m, reply=out.decode(), outcome=status, variables=int(counts[1]),
                             clauses=int(counts[2]), search_s=float(p[1]), conflicts=int(p[2]),
                             decisions=int(p[3]), propagations=int(p[4]))
        return key, row

    rows = dict(parallel(list(scripts), measure))
    jobs = [(k, n) for k, row in rows.items() for n in commands if row.get(n, {}).get("outcome") == "match"]
    print(Counter((chosen.get(k, "projection"), n) for k, n in jobs), flush=True)

    def check(i, job):
        key, name = job
        path, expected = scripts[key]
        with tempfile.TemporaryDirectory() as tmp:
            result = (proof(commands[name], path, Path(tmp), timeout=PROOF_S) if expected == "unsat"
                      else model(commands[name], path, Path(tmp), refs))
        if result[0] not in ("drat-trim", *refs):
            print(key, name, result, flush=True)
        return key + "-" + name, result

    checked = dict(parallel(jobs, check))
    save(output, header, rows=rows, checked=checked)
    require(all(r[0] in ("drat-trim", *refs) for r in checked.values()), "unchecked answer")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("scores", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        run(args.previous, args.scores, args.output, Path(tmp))
