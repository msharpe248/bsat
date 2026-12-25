"""Time complete model output on retired QF_BV inputs. Check SAT witnesses separately."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import time

from fetch import CACHE, HERE, digest, references
from holdout import MANIFEST, ROOT, require, validate
from holdout_run import CORES, SOLVER, parallel, save
from run import BACKEND, LIMIT, LOGIC, MEMORY, classify, execute, source_digest
from timed_models import constraints, prepare

TOOLS = ["default", "simplify", "bitwuzla", "cvc5", "z3"]
CHECK_S = 5
OUTPUT_LIMIT = 16 * 1024**2
MEASURE = CACHE / "measure-models"
MAC = {"bitwuzla": "5248dbff1b6fbd7a9742324f16ee1d38f5ed54632bc144596595bbb22d78bda3",
       "cvc5": "01df574e56dd007d8752fc493c1a0297f72e999d56310592e3537ca6b04f476a",
       "z3": "f14c495a26147f522d49e0ee82f875163b36599d39ebbaa8e6559f669f0e56b0"}


def pilot():
    counts = Counter()
    for item in sorted(validate(json.loads(MANIFEST.read_text())), key=lambda r: r["sha256"]):
        key = item["family"], item["expected"]
        if counts[key] < 2:
            counts[key] += 1
            yield item


def order(i, lanes, repeat=0):
    start = (i // lanes + i % lanes + repeat) % len(TOOLS)
    return TOOLS[start:] + TOOLS[:start]


def mac_libs():
    libs, = (LOGIC / "build/references/lib").glob("python*/site-packages/cvc5/.dylibs")
    return libs


def setup(mac):
    if mac:
        for library, expected in [
            ("libgmp.10.dylib", "b0e64103c6757d1a4a9768c323b37f4b0449c55ae5cba1d2e0600f7f00fa8823"),
            ("libmpfr.6.dylib", "96395216a7dec28b19149aa80790c12c1d2f22cc2bf57c7c5f08e83c672c51cb"),
        ]:
            require(digest(mac_libs() / library) == expected, library)
        programs = {n: CACHE / "mac" / n for n in ("bitwuzla", "cvc5")}
        programs["z3"] = LOGIC / "build/references/bin/z3"
        require({n: digest(p) for n, p in programs.items()} == MAC, "macOS executable mismatch")
    else:
        programs = references()
        subprocess.run(["cc", "-std=c11", "-O2", f"-DOUTPUT_LIMIT={OUTPUT_LIMIT}",
                        HERE / "measure.c", "-o", MEASURE], check=True)
    return {"default": [SOLVER], "simplify": [SOLVER, "--simplify"], **{n: [p] for n, p in programs.items()}}


def local(argv, timeout):
    # macOS smoke test only. It has no Linux affinity or address-space controls.
    env = None
    if argv[0].name == "bitwuzla":
        env = dict(os.environ, DYLD_LIBRARY_PATH=str(mac_libs()))
    start = time.monotonic()
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, env=env) as child:
        try:
            out, err = child.communicate(timeout=max(0, timeout - (time.monotonic() - start)))
        except subprocess.TimeoutExpired:
            child.kill()
            out, err = child.communicate()
        elapsed = time.monotonic() - start
    return dict(wall_s=elapsed, exit=child.returncode), out.strip(), err.strip(), elapsed > timeout


def outcome(metrics, out, err, late, expected):
    # Even a failed get-value request must not hide an earlier wrong decision.
    first = out.split(None, 1)[:1]
    if first in ([b"sat"], [b"unsat"]) and first != [expected.encode()]:
        return "disagreement"
    if first == [b"sat"] and not metrics["exit"] and not late and not err:
        return "parse"
    status = classify(metrics["exit"], out, err, late, expected)
    return "diagnostic" if status == "match" and err else status


def run_case(item, sequence, commands, run, root=ROOT):
    path = root / (item["sha256"] + ".smt2")
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == item["sha256"], item["path"])
    query, base, declarations = prepare(data, item["expected"])
    query_digest = hashlib.sha256(query).hexdigest()
    require(item.get("query", query_digest) == query_digest, "changed query")
    results, models = {}, {}
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "input.smt2"
        target.write_bytes(query)
        for name in sequence:
            row, out, err, late = run([*commands[name], target], LIMIT)
            status = outcome(row, out, err, late, item["expected"])
            if status == "parse":
                try:
                    models[name] = constraints(out, declarations)
                    row["assignment"] = hashlib.sha256(models[name]).hexdigest()
                except ValueError as exc:
                    status = "invalid_model"
                    row["problem"] = str(exc)
            if status not in ("match", "parse", "timeout"):
                row["diagnostic"] = (err or out)[:200].decode(errors="replace")
            row.update(outcome=status, output_bytes=len(out))
            results[name] = row
        # Never regenerate a model in a second invocation of its producer.
        for name, fixed in models.items():
            checker = "bitwuzla" if name == "z3" else "z3"
            target.write_bytes(base + fixed + b"(check-sat)\n")
            check, out, err, late = run([*commands[checker], target], CHECK_S)
            status = classify(check["exit"], out, err, late, "sat")
            if b"unsat" in out.splitlines():
                status = "disagreement"
            if status == "match" and err:
                status = "diagnostic"
            check.update(solver=checker, outcome=status)
            verdict = {"match": "match", "disagreement": "invalid_model"}.get(status, "unverified")
            if status != "match":
                check["diagnostic"] = (err or out)[:200].decode(errors="replace")
            results[name].update(outcome=verdict, replay=check)
    return dict(query=query_digest, inputs=len(declarations), runs=results)


def linux(argv, limit):
    return execute(argv, limit, MEASURE)


def measure(output, mac):
    require(not output.exists(), "choose a new report path")
    require(platform.system() == ("Darwin" if mac else "Linux"), "wrong platform")
    commands = setup(mac)
    items = list(pilot())
    header = dict(suite="retired-model-pilot-1", manifest=digest(MANIFEST), sources=source_digest(),
                  runner=digest(Path(__file__)), parser=digest(HERE / "timed_models.py"),
                  started=datetime.now(timezone.utc).isoformat(), platform=platform.platform(),
                  limit_s=LIMIT, check_s=CHECK_S, address_space=None if mac else MEMORY,
                  file_limit=None if mac else OUTPUT_LIMIT, cores=[] if mac else CORES,
                  tools={n: digest(c[0]) for n, c in commands.items()},
                  backend=digest(BACKEND / "bin" / ("libbsat_logic.dylib" if mac else "libbsat_logic.so")))

    if not mac:
        header["host"] = platform.node().split(".")[0]

    def action(i, item):
        if i % 10 == 0:
            print(i, flush=True)
        return run_case(item, order(i, 1 if mac else len(CORES)), commands,
                        local if mac else linux)

    rows = [action(i, r) for i, r in enumerate(items)] if mac else parallel(items, action)
    save(output, header, rows={r["sha256"]: v for r, v in zip(items, rows)})
    for name in TOOLS:
        print(name, Counter(row["runs"][name]["outcome"] for row in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mac-smoke", action="store_true")
    args = parser.parse_args()
    measure(args.output, args.mac_smoke)
