"""Regenerate models and proofs for the two current modes, outside decision timing."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

from external_models import fix
from fetch import CACHE, HERE, digest, references
from holdout import inputs, require
from holdout_run import SOLVER, check, parallel, save
from run import BACKEND, execute, source_digest

MODES = ("default", "simplify")
CHECKER_SOURCE = "d834b649f437e091597f5347f259b9f681087f89ca0844d0cee250a1a1a0c2ee"
CHECKER = CACHE / "drat-trim"
MEASURE = CACHE / "measure-evidence"
FILE_LIMIT = 256 * 1024**2
TIME = 5
FIELDS = ["verdict", "produce_s", "check_s", "values_or_cnf_sha256", "model_or_drat_sha256"]


def timed(command, timeout=TIME):
    return execute(command, timeout=timeout, measure=MEASURE)


def proof_check(cnf, drat, timeout=TIME):
    m, out, _, late = timed([CHECKER, cnf, drat, "-i"], timeout)
    ok = not m["exit"] and not late and b"s VERIFIED" in out.splitlines()
    return ok, m


def setup():
    source = CACHE / "drat-trim.c"
    require(digest(source) == CHECKER_SOURCE, "checker source")
    subprocess.run(["cc", "-O2", source, "-o", CHECKER], check=True)
    subprocess.run(["cc", "-O2", "-std=c11", f"-DOUTPUT_LIMIT={FILE_LIMIT}",
                    HERE / "measure.c", "-o", MEASURE], check=True)
    with tempfile.TemporaryDirectory() as tmp:
        cnf, drat = Path(tmp) / "bad.cnf", Path(tmp) / "bad.drat"
        cnf.write_text("p cnf 2 1\n1 2 0\n")
        drat.write_bytes(b"a\x00")
        accepted, metrics = proof_check(cnf, drat)
        require(not accepted and metrics["wall_s"] <= TIME and metrics["exit"] in (0, 1),
                ("negative control", metrics))


def proof(command, script, folder, timeout=TIME):
    cnf, drat = folder / "query.cnf", folder / "query.drat"
    m, out, err, late = timed([*command, "--proof", cnf, drat, script], timeout)
    require(out != b"sat", "inconsistent proof rerun")
    if m["exit"] or err or late or out != b"unsat":
        return ["production_failed", m["wall_s"], 0, None, None]
    ok, metrics = proof_check(cnf, drat, timeout)
    return ["drat-trim" if ok else "unverified", m["wall_s"], metrics["wall_s"],
            digest(cnf), digest(drat)]


def model(command, script, folder, refs):
    text = script.read_text()
    query = folder / "query.smt2"
    query.write_text("(set-option :produce-models true)\n" +
                     text.replace("(check-sat)", "(check-sat)\n(get-model)"))
    m, out, err, late = timed([*command, query])
    require(not out.startswith(b"unsat"), "inconsistent model rerun")
    if m["exit"] or err or late:
        return ["production_failed", m["wall_s"], 0, None, None]
    # Drop the expected status so the checker can report a conflicting answer.
    fixed, count = fix(re.sub(r"\(set-info\s+:status\s+sat\s*\)", "", text), out.decode())
    query.write_text(fixed)
    cost, verdict = 0, "unverified"
    for name in ("z3", "cvc5", "bitwuzla"):
        metrics, reply, _, late = timed([refs[name], query])
        cost += metrics["wall_s"]
        if b"unsat" in reply.splitlines():
            verdict = "rejected"
            break
        if not metrics["exit"] and not late and reply == b"sat":
            verdict = name
            break
    return [verdict, m["wall_s"], cost, count, hashlib.sha256(out).hexdigest()]


def matches(row):
    return [n for n in MODES if row[n][0] == "match"]


def verify(scores, output):
    report = json.loads(scores.read_text())
    check(report)
    require(not output.exists(), "choose a new output path")
    require(report["protocol"]["sources"] == source_digest() and
            digest(SOLVER) == report["tools"]["default"] and
            digest(BACKEND / "bin/libbsat_logic.so") == report["backend"], "changed solver")
    refs = references()
    setup()
    header = dict(scores=digest(scores), runner=digest(Path(__file__)), checker=digest(CHECKER),
                  checker_source=CHECKER_SOURCE, model_parser=digest(HERE / "external_models.py"),
                  file_limit=FILE_LIMIT, timeout_s=TIME, fields=FIELDS)

    def verify_case(i, item):
        case, script = item
        key = case["sha256"]
        row = {}
        for mode in matches(report["rows"][key]):
            command = [SOLVER] + (["--simplify"] if mode == "simplify" else [])
            with tempfile.TemporaryDirectory() as tmp:
                if case["expected"] == "unsat":
                    result = proof(command, script, Path(tmp))
                else:
                    result = model(command, script, Path(tmp), refs)
            if result[0] in ("production_failed", "unverified", "rejected"):
                print(case["path"], mode, result, flush=True)
            row[mode] = result
        if i % 96 == 0:
            print(i, flush=True)
        return key, row

    save(output, header, rows=dict(parallel(list(inputs()), verify_case)))


def check_evidence(scores, evidence, retries=None):
    report = json.loads(scores.read_text())
    files = check(report)
    require(evidence["scores"] == digest(scores) and evidence["checker_source"] == CHECKER_SOURCE
            and evidence["timeout_s"] == TIME and evidence["file_limit"] == FILE_LIMIT
            and evidence["fields"] == FIELDS, "evidence protocol")
    rows = evidence["rows"]
    require(list(rows) == list(report["rows"]), "coverage")
    totals = {m: Counter() for m in MODES}
    for case, (key, row) in zip(files, rows.items()):
        require(list(row) == matches(report["rows"][key]), ("coverage", key))
        for mode, (verdict, produce, cost, first, second) in row.items():
            require(all(0 <= v < float("inf") for v in (produce, cost)), "timing")
            limit = (retries or {}).get((key, mode), TIME)
            if verdict == "production_failed":
                require(case["expected"] == "unsat" and produce > limit and cost == 0
                        and first is None and second is None, ("proof export", key))
                totals[mode]["export_timeout"] += 1
                totals[mode]["timeout_s"] += produce
                continue
            require(produce <= limit and re.fullmatch("[a-f0-9]{64}", second or ""), key)
            if case["expected"] == "sat":
                require(verdict in ("z3", "cvc5", "bitwuzla") and isinstance(first, int)
                        and first >= 0, ("model", key))
            else:
                require(verdict == "drat-trim" and cost <= limit and re.fullmatch("[a-f0-9]{64}", first),
                        ("proof", key))
            totals[mode][verdict] += 1
            totals[mode][case["expected"] + "_produce_s"] += produce
            totals[mode][case["expected"] + "_check_s"] += cost
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scores", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if args.run:
        verify(args.scores, args.output)
    print(check_evidence(args.scores, json.loads(args.output.read_text())))
