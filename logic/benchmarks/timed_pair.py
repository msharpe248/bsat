"""One development pass on the retired 1,024 inputs with complete SAT output."""
import argparse
from collections import Counter
import json
from pathlib import Path
import platform

from fetch import REFERENCES, digest
from holdout import MANIFEST, inputs, require, validate
from holdout_run import CORES, parallel, save
from release import check_row
from run import BACKEND, LIMIT, MEMORY, source_digest
import timed

TOOLS = ["simplify", "bitwuzla"]


def order(i):
    return TOOLS if (i // len(CORES) + i % len(CORES)) % 2 == 0 else TOOLS[::-1]


def run(path):
    require(not path.exists(), "choose a new report path")
    commands = timed.setup(False)
    items = [item for item, _ in inputs()]
    header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)),
                  sources=source_digest(), manifest=digest(MANIFEST), limit_s=LIMIT,
                  address_space=MEMORY, file_limit=timed.OUTPUT_LIMIT, cores=CORES, check_s=timed.CHECK_S,
                  backend=digest(BACKEND / "bin/libbsat_logic.so"),
                  tools={n: digest(commands[n][0]) for n in TOOLS + ["z3"]})

    def trial(i, item):
        if i % 96 == 0:
            print(header["host"], i, flush=True)
        return item["sha256"], timed.run_case(item, order(i), commands, timed.linux)

    save(path, header, rows=dict(parallel(items, trial)))


def summarize(report):
    require(report["manifest"] == digest(MANIFEST) and report["limit_s"] == LIMIT
            and report["address_space"] == MEMORY and report["file_limit"] == timed.OUTPUT_LIMIT
            and report["cores"] == CORES and report["check_s"] == timed.CHECK_S, "protocol changed")
    pins = json.loads(REFERENCES.read_text())
    for name in ("bitwuzla", "z3"):
        require(report["tools"][name] == pins[name]["binary_sha256"], "reference changed")
    items = validate(json.loads(MANIFEST.read_text()))
    require(list(report["rows"]) == [item["sha256"] for item in items], "changed selection")
    totals = {name: Counter() for name in TOOLS}
    for i, (item, row) in enumerate(zip(items, report["rows"].values())):
        check_row(item, row, order(i))
        for name, other in (TOOLS, TOOLS[::-1]):
            trial = row["runs"][name]
            status = trial["outcome"]
            counts = totals[name]
            require(status not in ("invalid_model", "disagreement"), item["path"])
            counts[status] += 1
            if status == "match":
                counts[item["expected"]] += 1
                counts["unique"] += row["runs"][other]["outcome"] != "match"
            counts["cost_ns"] += round((trial["wall_s"] if status == "match" else 2 * LIMIT) * 1e9)
    for counts in totals.values():
        counts["par2_s"] = counts["cost_ns"] / (len(items) * 1e9)
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if args.run:
        run(args.report)
    print(summarize(json.loads(args.report.read_text())))
