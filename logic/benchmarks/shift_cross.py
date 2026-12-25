"""Ask another independent solver about the five outstanding shift queries."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess

from fetch import CACHE, HERE, digest, references
from holdout import MANIFEST, ROOT, require
from holdout_run import save
from run import LOGIC, classify, execute

TIME = 90
MEMORY = 2 * 1024**3
CORES = list(range(8, 13))


def selection():
    def pending(host):
        path = LOGIC / f"benchmark_results/split-1-reference-{host}.json"
        return {k: r["sha256"] for k, r in json.loads(path.read_text())["rows"].items()
                if r["outcome"] == "timeout"}
    jobs = pending("ai01")
    require(jobs == pending("ai02") and len(jobs) == len(CORES), "unresolved controls")
    return jobs


def prepare(folder):
    from shift_controls import prefixes
    jobs = selection()
    folder.mkdir()
    for name, key in jobs.items():
        if name.endswith("-full"):
            continue
        stem, tag = name.rsplit("-", 1)
        case, = [c for c in json.loads(MANIFEST.read_text())["files"] if Path(c["path"]).stem == stem]
        source = ROOT / (case["sha256"] + ".smt2")
        require(digest(source) == case["sha256"], stem)
        path = folder / (key + ".smt2")
        path.write_text(dict(prefixes(source.read_text()))[tag])
        require(digest(path) == key, tag)
    (folder / "selection.json").write_text(json.dumps(jobs, indent=2) + "\n")


def run(folder, tool, output):
    require(not output.exists(), "choose a fresh output")
    jobs = json.loads((folder / "selection.json").read_text())
    program = references()[tool]
    measure = CACHE / "measure-cross"
    subprocess.run(["cc", "-std=c11", "-O2", HERE / "measure.c", "-o", measure], check=True)
    header = dict(tool=tool, solver=digest(program), runner=digest(Path(__file__)),
                  limit_s=TIME, address_space=MEMORY, cores=CORES)

    def check(item):
        i, (name, key) = item
        os.sched_setaffinity(0, {CORES[i]})
        path = (ROOT if name.endswith("-full") else folder) / (key + ".smt2")
        require(digest(path) == key, name)
        m, out, err, late = execute([program, path], TIME, measure, memory=MEMORY)
        status = classify(m["exit"], out, err, late, "unsat")
        require(b"sat" not in out.splitlines(), (name, out[:100]))
        print(name, status, m["wall_s"], flush=True)
        return name, dict(**m, sha256=key, outcome=status, reply=out.decode(errors="replace")[:100],
                          diagnostic=err.decode(errors="replace")[:300])

    with ThreadPoolExecutor(len(CORES)) as pool:
        rows = dict(pool.map(check, enumerate(jobs.items())))
    save(output, header, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--run", choices=["z3", "cvc5"])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.run:
        if not args.output:
            parser.error("--run requires --output")
        run(args.folder, args.run, args.output)
    else:
        prepare(args.folder)
