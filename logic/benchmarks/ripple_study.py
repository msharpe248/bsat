"""Profile explicit adders and three search experiments on retired Linux inputs."""
import argparse
from collections import Counter
import json
from pathlib import Path
import tempfile

from ablate import build
from fetch import digest, references
from gate_study import PROFILE
from holdout import inputs, require
from holdout_run import CORES, SOLVER, parallel, save
from holdout_verify import CHECKER, model, proof, setup, timed
from run import BACKEND, LOGIC, MEMORY, classify, source_digest

SEARCH_MS = 2000
DEADLINE = 20
CERTIFICATE = 30
EDITS = {
    # When the arms agree, propagate the output without deciding the control.
    "consensus": [("return clause(f, -cond, -z, yes)",
                   "return clause(f, -z, yes, no) && clause(f, z, -yes, -no) && clause(f, -cond, -z, yes)")],
    "reverse": [("choose(f, control, b[i], c[i])", "choose(f, -control, c[i], b[i])"),
                ("f->fits_cache ? choose(f, -a[0]", "!f->fits_cache ? choose(f, -a[0]")],
    "majority": [("f->direct_carry = (!compares || symbolic_order) && carries <= SMALL_CACHE;",
                  "f->direct_carry = true;")],
}


def group(case):
    name = Path(case["path"]).stem
    if case["family"] == "log-slicing" and name.startswith(("bvadd_", "bvsub_")):
        return "arithmetic"
    if name.startswith(("SRL-SAFE-", "SRLI-SAFE-", "maxxormaxorand")):
        return "search"


def run(previous, scores, output, folder):
    baseline = json.loads(scores.read_text())
    backend = digest(BACKEND / "bin/libbsat_logic.so")
    require(not output.exists() and digest(previous) == baseline["binary"]
            and backend == baseline["backend"], "check baseline and output")
    setup()
    commands = {"before": previous.resolve(), "after": SOLVER}
    for name, edits in EDITS.items():
        src = (LOGIC / "src/lower.c").read_text()
        for site, replacement in edits:
            require(src.count(site) == 1, f"review site for {name}")
            src = src.replace(site, replacement)
        commands[name] = build(folder, name, src)
    all_inputs = {c["sha256"]: (c, p) for c, p in inputs()}
    files = {k: (group(c), p) for k, (c, p) in all_inputs.items() if group(c) and c["expected"] == "unsat"}
    refs = references()
    require(Counter(g for g, _ in files.values()) == {"arithmetic": 10, "search": 29}, "sample changed")
    header = dict(sources=source_digest(), before=digest(scores), runner=digest(Path(__file__)),
                  backend=backend, binaries={k: digest(v) for k, v in commands.items()}, cores=CORES,
                  checker=digest(CHECKER), address_space=MEMORY, search_ms=SEARCH_MS,
                  deadline_s=DEADLINE, proof_s=CERTIFICATE)

    def measure(i, key):
        category, path = files[key]
        names = ["before", "after"] if category == "arithmetic" else ["after", *EDITS]
        offset = i % len(names)
        row = {}
        for name in names[offset:] + names[:offset]:
            cmd = [commands[name], "--simplify", "--profile", "--sat-ms", str(SEARCH_MS), path]
            m, out, err, late = timed(cmd, DEADLINE)
            result = classify(m["exit"], out, err, late, "unsat")
            profile = PROFILE.fullmatch(err)
            require(result in ("match", "unknown") and profile, (path, name, result, err[:100]))
            row[name] = dict(**m, reply=out.decode(), outcome=result, search_s=float(profile[1]),
                             conflicts=int(profile[2]), decisions=int(profile[3]), propagations=int(profile[4]))
        return key, row

    rows = dict(parallel(list(files), measure))
    jobs = [(k, name) for k, row in rows.items() for name, r in row.items() if r["outcome"] == "match"]

    def verify(i, job):
        k, name = job
        with tempfile.TemporaryDirectory() as tmp:
            result = proof([commands[name], "--simplify"], files[k][1], Path(tmp), timeout=CERTIFICATE)
        rows[k][name]["proof"] = result
        print(k[:8], name, result[:3])

    parallel(jobs, verify)
    # Alternate the builds on the three slowest previous matches. Retain
    # the one-second outcomes separately from longer search diagnostics.
    ranked = sorted((r["simplify"]["wall_s"], k) for k, r in baseline["rows"].items()
                    if r["simplify"]["outcome"] == "match")
    header["tools"] = {name: digest(path) for name, path in refs.items()}

    def repeat(i, key):
        case, path = all_inputs[key]
        expected = case["expected"]
        pair = {"before": [], "after": []}
        for j in range(3):
            for name in list(pair)[::(-1 if (i + j) % 2 else 1)]:
                cmd = [commands[name], "--simplify"]
                m, out, err, late = timed([*cmd, path], 1)
                status = classify(m["exit"], out, err, late, expected)
                require(status in ("match", "timeout") and not err, (path, out, err[:100]))
                diag, reply, trace, expired = timed([*cmd, "--profile", path], DEADLINE)
                profile = PROFILE.fullmatch(trace)
                require(profile and classify(diag["exit"], reply, trace, expired, expected) == "match", path)
                pair[name].append(dict(**m, outcome=status, reply=out.decode(), profile=dict(
                    **diag, reply=reply.decode(), outcome="match", search_s=float(profile[1]),
                    conflicts=int(profile[2]), decisions=int(profile[3]), propagations=int(profile[4]))))
        with tempfile.TemporaryDirectory() as tmp:
            cmd = [SOLVER, "--simplify"]
            pair["checked"] = (proof(cmd, path, Path(tmp), timeout=CERTIFICATE) if expected == "unsat"
                               else model(cmd, path, Path(tmp), refs))
        return key, pair

    repeats = dict(parallel([k for _, k in ranked[-3:]], repeat))
    save(output, header, rows=rows, repeats=repeats)
    require(all(r["checked"][0] in (*refs, "drat-trim") for r in repeats.values()), "unchecked rerun")
    require(all(rows[k][n]["proof"][0] == "drat-trim" for k, n in jobs), "unchecked proof")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("scores", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        run(args.previous, args.scores, args.output, Path(tmp))
