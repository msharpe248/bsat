"""Fresh finite-domain QF_BV evaluation. Generate and label before timing."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile

from fetch import CACHE, HERE, REFERENCES, digest
from run import LIMIT, LOGIC, MEMORY, classify, execute, source_digest, summary


def problems():
    for w in (12, 17, 32, 65, 129):
        mask = (1 << w) - 1
        for bits in (6, 8, 10):
            prefix = (f"(set-logic QF_BV)\n(declare-const x (_ BitVec {bits}))\n"
                      f"(define-fun a () (_ BitVec {w}) ((_ zero_extend {w-bits}) x))\n")
            # Deterministic constants, independent of the solver versions.
            seed = (17*w + 19*bits)**3
            m = (seed | 1) & mask
            k = (seed*13+47) & mask
            prefix += (f"(define-fun b () (_ BitVec {w}) "
                       f"(bvadd (bvmul a (_ bv{m} {w})) (_ bv{k} {w})))\n")
            for family, expr, fn in [
                ("product", "(bvmul b (bvadd b a))", lambda a,b: b*(a+b)),
                ("quotient", "(bvudiv b a)", lambda a,b: b//a if a else mask),
                ("remainder", "(bvurem b (bvxor a b))", lambda a,b: b%(a^b) if a != b else b),
                ("shift", "(bvxor (bvlshr b a) ((_ rotate_left 7) b))",
                 lambda a,b: (b>>a) ^ ((b<<7) | (b>>(w-7)))),
            ]:
                values = [fn(x, (m*x+k) & mask) & mask for x in range(1 << bits)]
                target = values[(seed >> 4) % len(values)]
                for expected in ("sat", "unsat"):
                    if expected == "unsat":
                        while target in values:
                            target = (target+1) & mask
                    script = prefix + f"(assert (= {expr} (_ bv{target} {w})))\n(check-sat)\n(exit)\n"
                    yield dict(family=family, width=w, input_bits=bits, expected=expected,
                               sha256=hashlib.sha256(script.encode()).hexdigest()), script


def manifest(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path, nargs="?")
    args = parser.parse_args()
    cases = list(problems())
    stamp = manifest([row for row, _ in cases])
    if not args.output:
        print(len(cases), stamp)
        return
    if stamp != "6c891d95958d81d63a5bf1f4419a9f95e17f00ca3bee3df992bb01de843d13f8":
        raise SystemExit("evaluation set changed")
    solvers = {"bsat": [LOGIC/"build/release/bsat-smt"],
               "simplified": [LOGIC/"build/release/bsat-smt", "--simplify"]}
    for name, info in json.loads(REFERENCES.read_text()).items():
        exe = CACHE/"bin"/name
        if digest(exe) != info["binary_sha256"]:
            raise SystemExit(f"unexpected {name} executable")
        solvers[name] = [exe]
    core = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {core})
    subprocess.run(["cc", "-std=c11", "-O2", HERE/"measure.c", "-o", CACHE/"measure"], check=True)
    cpu = next(line.split(":",1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
               if line.startswith("model name"))
    report = dict(host=platform.node().split(".")[0], cpu=cpu, core=core, limit_s=LIMIT,
                  address_space_bytes=MEMORY, manifest=stamp, sources=source_digest(),
                  runner=digest(Path(__file__)), binaries={n:digest(v[0]) for n,v in solvers.items()},
                  rows=[])
    order = list(solvers)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"case.smt2"
        for row, script in cases:
            path.write_text(script)
            row["runs"] = {}
            for name in order:
                metrics, out, err, late = execute([*solvers[name], path])
                metrics["outcome"] = classify(metrics["exit"], out, err, late, row["expected"])
                if metrics["outcome"] not in ("match", "timeout", "unknown"):
                    raise SystemExit((name, row["sha256"], metrics, out[:200], err[:200]))
                row["runs"][name] = metrics
            report["rows"].append(row)
            order.append(order.pop(0))
    report["summary"] = {n:summary(report["rows"], n) for n in solvers}
    args.output.write_text(json.dumps(report, indent=2)+"\n")
    print(report["summary"])


if __name__ == "__main__":
    main()
