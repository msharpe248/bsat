"""Paired proof-producing trials, measuring child RSS and solver CPU separately."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import csv
import lzma
import os
from pathlib import Path
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from competition import TEST, inputs
from collect import SOLVER
from general_corpus import HOLDOUT, formula
from corpus import dimacs
from validate import checker_verified
from suite_runner import verify_model_streaming

MODES = ("default", "general", "general-hybrid", "hybrid", "assignment", "kissat")
HEAP_MODES = ("default", "heap@0", "horizon-heap", "heap-policy", "kissat")
HEAP_SEEDS = (29, 47)
HORIZON_MODES = ("default", "horizon", "horizon-heap", "kissat")
FIELDS = ("family", "index", "seed", "mode", "expected", "status", "par2", "cpu",
          "rss_kib", "advice", "scored", "phase", "order", "ranked")


def alarm(*_):
    raise TimeoutError


def measure(args, path, limit):
    signal.signal(signal.SIGALRM, alarm)
    with path.open("wb") as out:
        start = time.monotonic()
        with subprocess.Popen(args, stdout=out, stderr=subprocess.STDOUT) as proc:
            try:
                signal.setitimer(signal.ITIMER_REAL, max(.000001, limit-(time.monotonic()-start)))
                if hasattr(os, "waitid"):
                    # Keep the child waitable until the timer is disarmed. An
                    # alarm delivered just as wait4 reaps it loses the rusage
                    # and used to make the timeout handler reap it twice.
                    os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOWAIT)
                    signal.setitimer(signal.ITIMER_REAL, 0)
                _, status, usage = os.wait4(proc.pid, 0)
                signal.setitimer(signal.ITIMER_REAL, 0)
                proc.returncode = os.waitstatus_to_exitcode(status)
                outcome = proc.returncode
            except TimeoutError:
                try:
                    os.kill(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                _, status, usage = os.wait4(proc.pid, 0)
                proc.returncode = os.waitstatus_to_exitcode(status)
                outcome = 0
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
            elapsed = time.monotonic()-start
            if elapsed > limit and outcome in (10, 20):
                outcome = 0
    rss = usage.ru_maxrss // (1024 if sys.platform == "darwin" else 1)
    return outcome, elapsed, usage.ru_utime+usage.ru_stime, rss


def trial(cfg, path, seed, name):
    proof = path.with_suffix(".drat")
    output = path.with_suffix(".out")
    proof.unlink(missing_ok=True)
    kissat_options = getattr(cfg, "kissat_options", {})
    if name == "kissat" or name in kissat_options:
        args = [cfg.kissat, "-s" if getattr(cfg, "kissat_stats", False) else "-q",
                *kissat_options.get(name, ()), f"--seed={seed}", path, proof]
    else:
        profile = ["horizon-heap", "--heap-after=0"] if name == "heap@0" else [name]
        profile = getattr(cfg, "profiles", {}).get(name, profile)
        args = [cfg.solver, "--profile", *profile, "--stats", f"--seed={seed}",
                "--binary-proof", "--proof", proof, path]
    status, elapsed, cpu, rss = measure(args, output, cfg.seconds)
    text = output.read_text(errors="replace")
    if status == 10:
        ok, detail = verify_model_streaming(path, text)
        if not ok:
            raise ValueError((name, seed, detail))
    elif status == 20:
        started = time.monotonic()
        result = subprocess.run([cfg.checker, path, proof], capture_output=True,
                                text=True, timeout=getattr(cfg, "check_timeout", 180))
        cfg.last_check_seconds = time.monotonic() - started
        if not checker_verified(result):
            raise ValueError((name, seed, "proof", result.stdout[-300:], result.stderr[-300:]))
    elif status != 0 or elapsed < cfg.seconds*.99:
        raise ValueError((args, status, text[-400:]))
    if getattr(cfg, "horizon", False) or getattr(cfg, "heap", False):
        match = re.search(r"^c Horizon windows +: (\d+) keep (\d+) heap (\d+) queue (\d+) burst ([\d.]+) seconds", text, re.M)
        if status and name not in ("default", "kissat") and not match:
            raise ValueError((name, "missing telemetry", text[-400:]))
        counts = match.groups() if match and status else ("",)*5
        return dict(seed=seed, mode=name, status=status, par2=round(elapsed, 6) if status else 2*cfg.seconds,
                    cpu=round(cpu, 7), rss_kib=rss, advice=counts[4], keep=counts[0],
                    heap=counts[1], queue=counts[2], burst=counts[3])
    match = re.search(r"^c General advice +: (\d+) scored (\d+) phase (\d+) order (\d+) ranked ([\d.]+) seconds", text, re.M)
    counts = match.groups() if match else ("0",)*5
    return dict(seed=seed, mode=name, status=status, par2=round(elapsed, 6) if status else 2*cfg.seconds,
                cpu=round(cpu, 7), rss_kib=rss, advice=counts[4] if status else "",
                scored=counts[0], phase=counts[1], order=counts[2], ranked=counts[3])


def evaluate(cfg, item):
    family, index, case = item
    known = (10 if case["expected"] == "SAT" else 20) if case else 0
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"input.cnf"
        if case:
            with lzma.open(case["abs_path"]) as source, path.open("wb") as dest:
                shutil.copyfileobj(source, dest)
        else:
            path.write_text(dimacs(*formula(family, index)))
        seeds = HEAP_SEEDS if cfg.heap else (1,) if cfg.horizon else (1, 13)
        for seed in seeds:
            modes = list(HEAP_MODES if cfg.heap else HORIZON_MODES if cfg.horizon else MODES)
            random.Random(f"{family}-{index}-{seed}").shuffle(modes)
            for name in modes:
                row = trial(cfg, path, seed, name)
                if row["status"]:
                    if known and row["status"] != known:
                        raise ValueError((family, index, row))
                    known = row["status"]
                rows.append(dict(family=family, index=index, **row))
    return [dict(expected=known, **r) for r in rows]


def run(cfg):
    cases = list(inputs(TEST))
    if not (cfg.horizon or cfg.heap):
        cases.extend((f, i, None) for f in HOLDOUT for i in range(40000, 40040))
    fields = FIELDS[:-4]+("keep", "heap", "queue", "burst") if cfg.horizon or cfg.heap else FIELDS
    with cfg.output.open("x", newline="") as out, ProcessPoolExecutor(cfg.jobs) as pool:
        writer = csv.DictWriter(out, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        work = {pool.submit(evaluate, cfg, item): item[:2] for item in cases}
        for i, future in enumerate(as_completed(work), 1):
            try:
                rows = future.result()
            except Exception:
                print("failed", work[future], flush=True)
                raise
            writer.writerows(rows)
            out.flush()
            print(i, *work[future], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    experiment = parser.add_mutually_exclusive_group()
    experiment.add_argument("--heap", action="store_true", help="Compare heap policies on TEST with seeds 29 and 47")
    experiment.add_argument("--horizon", action="store_true", help="Compare later-window branching on TEST, seed 1")
    parser.add_argument("--solver", type=Path, default=SOLVER)
    parser.add_argument("--kissat", type=Path, required=True)
    parser.add_argument("--checker", type=Path, required=True)
    parser.add_argument("--seconds", type=float, default=2.)
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("output", type=Path)
    run(parser.parse_args())
