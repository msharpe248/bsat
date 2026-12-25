"""Exhaust the watched register on the pinned PicoRV32 source, with faulty controls."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import tempfile

from fetch import digest
from holdout import require
from holdout2 import ROOT
from holdout_run import save
from release import files
from run import source_digest
from timed import local, setup
from timed_models import constraints, prepare

LIMIT = 30
WORKERS = 3
INDEX = b"|UNROLL#21592|"
WIDTH = 5
VALUES = range(1 << WIDTH)
READS = ((21509, 21499), (21519, 21499), (21541, 21503))


def original():
    item, = [c for c in files() if c["path"].endswith("/picorv32-pcregs-unrolled-nomem.smt2")]
    path = ROOT / (item["sha256"] + ".smt2")
    require(digest(path) == item["sha256"] and item["expected"] == "unsat", "source")
    query, base, _ = prepare(path.read_bytes(), "unsat")
    require(hashlib.sha256(query).hexdigest() == item["query"], "query")
    require(base.count(b"(declare-fun " + INDEX + b" () (_ BitVec 5))") == 1, "register sort")
    return item, path, base


def pin(value):
    require(value in VALUES, "bad register")
    return b"(assert (= " + INDEX + f" #b{value:05b}))\n".encode()


def check(output):
    require(not output.exists(), "choose a new output")
    item, _, base = original()
    commands = setup(True)

    def run(tool, script):
        metrics, out, err, late = local([*commands[tool], script], LIMIT)
        require(not late and not err and not metrics["exit"], (tool, metrics, err[:120]))
        return metrics["wall_s"], out

    def trial(value):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "query.smt2"
            script.write_bytes(base + pin(value) + b"(check-sat)\n")
            row = dict(query=digest(script))
            for tool in ("bitwuzla", "simplify"):
                seconds, out = run(tool, script)
                require(out == b"unsat", (tool, value, out[:120]))
                row[tool] = [out.decode(), seconds]
            print(value, "checked", flush=True)
            return str(value), row

    with ThreadPoolExecutor(WORKERS) as pool:
        rows = dict(pool.map(trial, VALUES))

    # Invert one compared word at a time. Preserve the conditions
    # that enable the comparison and require a concrete failing trace.
    controls = {}
    for left, right in READS:
        pair = f"(= |UNROLL#{left}| |UNROLL#{right}|)".encode()
        bad = f"(= (bvnot |UNROLL#{left}|) |UNROLL#{right}|)".encode()
        require(base.count(pair) == 1, "comparison")
        variant = base.replace(pair, bad) + pin(1) + b"(check-sat)\n"
        query, body, inputs = prepare(variant, "sat")
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "control.smt2"
            script.write_bytes(query)
            seconds, out = run("simplify", script)
            fixed = constraints(out, inputs)
            script.write_bytes(body + fixed + b"(check-sat)\n")
            replay, answer = run("z3", script)
            require(answer == b"sat", (left, answer[:120]))
            controls[str(left)] = dict(query=hashlib.sha256(query).hexdigest(), inputs=len(inputs),
                                       fixed=digest(script), reply="sat", wall_s=seconds, replay_s=replay)
            print(left, "mutation verified", flush=True)

    save(output, dict(original=item["sha256"], query=item["query"], sources=source_digest(),
                      runner=digest(Path(__file__)), workers=WORKERS, wall_s=LIMIT,
                      tools={k: digest(commands[k][0]) for k in ("bitwuzla", "simplify", "z3")}),
         rows=rows, controls=controls)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    check(parser.parse_args().output)
