"""Measure the cost of temporary expressions with distinct names and values."""
import argparse
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
import tempfile
import time

from fetch import HERE, digest
from run import BACKEND, LOGIC, source_digest


def workload(family, rounds):
    text = ["(set-logic QF_BV)(set-option :produce-models true)(declare-const x (_ BitVec 16))"]
    answers = []
    if family == "values":
        text.append("(assert (= x #x0000))(check-sat)")
        answers.append("sat")
    for i in range(rounds):
        v = f"#x{i:04x}"
        if family == "scopes":
            text.append(f"(push 1)(declare-const v{i} (_ BitVec 16))"
                        f"(assert (= v{i} {v}))(check-sat)(pop 1)")
            answers.append("sat")
        elif family == "assumptions":
            text.append(f"(check-sat-assuming ((= x {v})))")
            answers.append("sat")
        else:
            text.append(f"(get-value ((bvadd x {v})))")
            answers.append(f"(((bvadd x {v}) #b{i:016b}))")
    return "\n".join(text) + "\n", "\n".join(answers) + "\n"


def supervisor(tmp):
    # On Linux posix_spawn can include Python's high water mark in the
    # child's peak RSS. Fork from the small benchmark helper instead.
    if not sys.platform.startswith("linux"):
        return None
    source = (HERE / "measure.c").read_text()
    needle = "limit(RLIMIT_FSIZE, 65536);"
    if source.count(needle) != 1:
        raise ValueError("review measurement output limit")
    # Up to 65,536 value replies need more space than one SAT reply.
    extended = source.replace(needle, "limit(RLIMIT_FSIZE, 8388608);")
    exe = Path(tmp) / "measure"
    subprocess.run(["cc", "-O2", "-std=c11", "-x", "c", "-", "-o", exe],
                   input=extended, text=True, check=True)
    return exe


def trial(exe, script, expected, helper):
    # Inherit stderr and measure each child separately, including startup.
    with tempfile.TemporaryFile() as out:
        if helper:
            cmd = [helper, "120", str(1024**3), str(out.fileno()), exe, "--incremental", script]
            stats = subprocess.check_output(cmd, pass_fds=(out.fileno(),), timeout=125)
            wall, _, peak, code = stats.split()
            out.seek(0)
            if int(code) or out.read().decode() != expected:
                raise ValueError((exe, script, code))
            return dict(wall_s=round(float(wall), 6), peak_rss_kib=int(peak))
        start = time.monotonic()
        pid = os.posix_spawn(str(exe), [str(exe), "--incremental", str(script)], os.environ,
                             file_actions=[(os.POSIX_SPAWN_DUP2, out.fileno(), 1)])
        _, status, usage = os.wait4(pid, 0)
        wall = time.monotonic() - start
        out.seek(0)
        if status or out.read().decode() != expected:
            raise ValueError((exe, script, status))
    rss = usage.ru_maxrss // 1024 if sys.platform == "darwin" else usage.ru_maxrss
    return dict(wall_s=round(wall, 6), peak_rss_kib=rss)


def control(tmp):
    # Compile an isolated variant from the same sources and release
    # objects. All actual solver flags and CLI calls are identical.
    src = (LOGIC / "src/terms.c").read_text()
    start = src.index("void bl_rewind(")
    end = src.index("void bl_destroy(", start)
    assert src.count("void bl_rewind(") == 1
    source = Path(tmp) / "terms.c"
    source.write_text(src[:start] + "void bl_rewind(bl_context *ctx, size_t mark) {}\n" + src[end:])
    exe = Path(tmp) / "without-reclaim"
    release = LOGIC / "build/release"
    objects = [release / "smt" / (name + ".o") for name in
               ("main", "reader", "names", "compile", "theory", "model")]
    subprocess.run(["cc", "-std=c11", "-O2", "-I", LOGIC / "include", "-I", LOGIC / "src",
                    source, *objects, release / "lower.o", release / "solve.o",
                    "-L", BACKEND / "bin", "-lbsat_logic", "-Wl,-rpath," + str(BACKEND / "bin"),
                    "-lm", "-pthread", "-o", exe], check=True)
    return exe


def compare(before, rounds, trials):
    commands = {"before": before.resolve(), "after": LOGIC / "build/release/bsat-smt"}
    report = dict(platform=platform.platform(), sources=source_digest(), runner=digest(Path(__file__)),
                  tools={k: digest(v) for k, v in commands.items()}, rounds=rounds, trials=trials,
                  workloads={})
    with tempfile.TemporaryDirectory() as tmp:
        helper = supervisor(tmp)
        if helper:
            report["measure"] = digest(HERE / "measure.c")
        for family in ("scopes", "assumptions", "values"):
            script = Path(tmp) / (family + ".smt2")
            text, expected = workload(family, rounds)
            script.write_text(text)
            runs = {k: [] for k in commands}
            report["workloads"][family] = dict(input=digest(script), runs=runs)
            for i in range(trials):
                for key in (list(commands) if i % 2 == 0 else reversed(commands)):
                    runs[key].append(trial(commands[key], script, expected, helper))
            for key, rows in runs.items():
                print(family, key, median(r["wall_s"] for r in rows),
                      max(r["peak_rss_kib"] for r in rows), flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--rounds", type=int, default=8192)
    parser.add_argument("--trials", type=int, default=4)
    args = parser.parse_args()
    if not 1 <= args.rounds <= 65536 or args.trials < 1:
        parser.error("expected 1..65536 rounds and at least one trial")
    with tempfile.TemporaryDirectory() as tmp:
        data = compare(control(tmp), args.rounds, args.trials)
    args.output.write_text(json.dumps(data, indent=2) + "\n")
