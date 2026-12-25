"""Gate and score project-separated samples separately on each Linux host."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import re
import tempfile

from fetch import HERE, REFERENCES, digest
import holdout2
import holdout3
import holdout4
import holdout5
from holdout import MANIFEST, require
from holdout_run import CORES, parallel, save
import holdout_verify
from run import BACKEND, LIMIT, MEMORY, source_digest
import timed
from timed import CHECK_S, OUTPUT_LIMIT, TOOLS, order

PROTOCOL = dict(suite="holdout-2", manifest="814e02328259cc396ad9b202ed4ea310f70d9028c4efdc2379cde22f6184fed8",
                sources="540253bed2e0cd5d3cad73ff2632b3e630835026cf23fbf5f084dda9909e0c39",
                references="37ce8a5f97200607fea82ae6862156316df8c7f1738ef506a20252aac5149bc7",
                measure="202ec20296422aa58b69e59cb97cea20fa21689d66b9190fb8559b6afcbb5ea0",
                hosts=["ai01", "ai02"], tools=["default", "simplify", "bitwuzla", "cvc5", "z3"],
                candidate="simplify", reference="bitwuzla", min_solved_pct=95, max_par2_pct=110,
                repeats=5, cores=[2, 3, 4, 5, 6, 7], limit_s=1, address_space=1073741824,
                file_limit=16777216, check_s=5, proof_s=60)
THIRD = dict(PROTOCOL, suite="holdout-3",
             manifest="bb78b3e637658f6bc8dfecaeed56ff3d6e6ee35bac75b844807bb99b3dec5578",
             sources="b3883d96ca0d94c550f4a4e4ae9d9bcb5b389cf4af00d4661b34a97a5bafbcf8")
FOURTH = dict(PROTOCOL, suite="holdout-4",
              manifest="2b2ca7b6ed7821d4ba13c52db290f08ad73336bd528e70934525fe49310755e2",
              sources="0fba29dd3364605b398dfc241bc4f8709fa3c7dd90d2f5da08960169f0ffc19f",
              selector="f50ecd5204dfdb3d456007f4ef0a2418c3db0e8d92ba785636d831902796a417", strata=["DWP", "generated"])
FIFTH = dict(PROTOCOL, suite="holdout-5",
             manifest="41a0c0badfdf49d27fccf82803d191609c810738eea3bbf6003dfea9c055c622",
             sources="e25178b330aaa827f531641ad3cd2010016e2f0fec7b956ade3f28a66a565aec",
             selector="bdadbb6e63ef4ac03d4c382faad8a691116b4c72642a80454a4be8292f9ca734",
             strata=["FuzzSMT", "SMTInterpol"])
BAD = {"disagreement", "invalid_model"}


def sample(protocol):
    if protocol == FIFTH:
        require(digest(HERE / "holdout5.py") == FIFTH["selector"], "changed fifth selector")
        return holdout5
    if protocol == FOURTH:
        require(digest(HERE / "holdout4.py") == FOURTH["selector"], "changed fourth selector")
        return holdout4
    require(protocol in (PROTOCOL, THIRD), "unknown release protocol")
    return holdout3 if protocol == THIRD else holdout2


def files(protocol=PROTOCOL):
    dataset = sample(protocol)
    require(digest(dataset.MANIFEST) == protocol["manifest"] and
            digest(REFERENCES) == protocol["references"] and digest(HERE / "measure.c") == protocol["measure"],
            "changed inputs or supervisor")
    require((TOOLS, CORES, LIMIT, MEMORY, OUTPUT_LIMIT, CHECK_S) ==
            tuple(protocol[k] for k in ("tools", "cores", "limit_s", "address_space", "file_limit", "check_s")),
            "changed protocol")
    return dataset.validate(json.loads(dataset.MANIFEST.read_text()))


def check_row(item, row, sequence, mac=False):
    require(list(row["runs"]) == sequence and row["inputs"] >= 0
            and re.fullmatch("[0-9a-f]{64}", row["query"]), "query or order")
    if "query" in item:
        require(row["query"] == item["query"], "wrong input")
    for name, run in row["runs"].items():
        for result in [run] + ([run["replay"]] if "replay" in run else []):
            metrics = ["wall_s"] if mac else ["wall_s", "cpu_s", "rss_kib"]
            require(all(0 <= result[k] < float("inf") for k in metrics), "metrics")
        require(run["outcome"] in BAD | {"match", "unverified", "timeout", "resource", "crash",
                "unsupported", "input_error", "invalid_output", "error", "unknown", "diagnostic"},
                "unknown outcome")
        if run["outcome"] != "match":
            continue
        require(not run["exit"] and run["wall_s"] <= LIMIT and "diagnostic" not in run, "invalid match")
        if item["expected"] == "sat":
            replay = run["replay"]
            require(re.fullmatch("[0-9a-f]{64}", run["assignment"]) and run["output_bytes"] > 3
                    and replay["solver"] == ("bitwuzla" if name == "z3" else "z3")
                    and replay["outcome"] == "match" and replay["wall_s"] <= CHECK_S
                    and not replay["exit"], "unchecked model")
        else:
            require(run["output_bytes"] == 5 and "assignment" not in run and "replay" not in run,
                    "unexpected UNSAT output")


def check_pilot(report, mac=False, *, protocol=PROTOCOL):
    require(report["suite"] == "retired-model-pilot-1" and report["manifest"] == digest(MANIFEST)
            and report["sources"] == protocol["sources"] and report["limit_s"] == LIMIT
            and report["check_s"] == CHECK_S and report["cores"] == ([] if mac else CORES)
            and report["address_space"] == (None if mac else MEMORY)
            and report["file_limit"] == (None if mac else OUTPUT_LIMIT), "wrong pilot")
    pins = timed.MAC if mac else {n: p["binary_sha256"] for n, p in json.loads(REFERENCES.read_text()).items()}
    require(all(report["tools"][n] == pin for n, pin in pins.items()), "changed references")
    rows = report["rows"]
    items = list(timed.pilot())
    require(list(rows) == [r["sha256"] for r in items], "pilot selection")
    passed = Counter()
    for i, (item, row) in enumerate(zip(items, rows.values())):
        check_row(item, row, order(i, 1 if mac else len(CORES)), mac)
        for name, run in row["runs"].items():
            require(run["outcome"] in {"match", "timeout", "resource", "unknown"}, (name, run))
            if run["outcome"] == "match":
                passed[name, item["expected"]] += 1
    require(all(passed[n, s] for n in TOOLS for s in ("sat", "unsat")), "missing positive control")
    return passed


def measure(pilot_path, output, *, protocol=PROTOCOL):
    dataset = sample(protocol)
    host = platform.node().split(".")[0]
    require(platform.system() == "Linux" and host in protocol["hosts"], "expected a release host")
    require(not output.exists() and source_digest() == protocol["sources"], "output exists or sources changed")
    items = files(protocol)
    pilot = json.loads(pilot_path.read_text())
    check_pilot(pilot, protocol=protocol)
    commands = timed.setup(False)
    hashes = {n: digest(cmd[0]) for n, cmd in commands.items()}
    backend = digest(BACKEND / "bin/libbsat_logic.so")
    require(pilot["host"] == host and pilot["tools"] == hashes and pilot["backend"] == backend and
            pilot["runner"] == digest(HERE / "timed.py") and pilot["parser"] == digest(HERE / "timed_models.py"),
            "pilot used different binaries or scripts")
    holdout_verify.setup()
    header = dict(protocol=protocol, host=host, platform=platform.platform(), pilot=digest(pilot_path),
                  tools=hashes, backend=backend, checker=digest(holdout_verify.CHECKER),
                  runner=digest(Path(__file__)), started=datetime.now(timezone.utc).isoformat())
    rows = {item["sha256"]: [] for item in items}
    for repeat in range(protocol["repeats"]):
        def trial(i, item):
            return timed.run_case(item, order(i, len(CORES), repeat), commands, timed.linux, dataset.ROOT)
        for key, result in zip(rows, parallel(items, trial)):
            rows[key].append(result)

    # Proof generation is rerun once per distinct candidate UNSAT after all timing.
    def proof(i, item):
        key = item["sha256"]
        if item["expected"] != "unsat" or not any(
                row["runs"]["simplify"]["outcome"] == "match" for row in rows[key]):
            return None
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            script = folder / "input.smt2"
            original = (dataset.ROOT / (key + ".smt2")).read_bytes()
            script.write_bytes(timed.prepare(original, "unsat")[0])
            require(digest(script) == item["query"], "proof input changed")
            return holdout_verify.proof(commands["simplify"], script, folder, protocol["proof_s"])

    proofs = {k: p for k, p in zip(rows, parallel(items, proof)) if p}
    save(output, header, rows=rows, proofs=proofs)


def score(report, *, protocol=PROTOCOL):
    items = files(protocol)
    require(report["protocol"] == protocol and report["host"] in protocol["hosts"], "protocol or host")
    for name, pin in json.loads(REFERENCES.read_text()).items():
        require(report["tools"][name] == pin["binary_sha256"], "reference binary")
    require(list(report["rows"]) == [r["sha256"] for r in items], "selection")
    groups, failures, needed = {}, [], set()
    for i, item in enumerate(items):
        key = item["sha256"]
        trials = report["rows"][key]
        require(len(trials) == protocol["repeats"], "missing repetitions")
        for j, row in enumerate(trials):
            check_row(item, row, order(i, len(CORES), j))
            winners = [n for n, r in row["runs"].items() if r["outcome"] == "match"]
            if item["expected"] == "unsat" and "simplify" in winners:
                needed.add(key)
            for name, result in row["runs"].items():
                status = result["outcome"]
                error = status in ("unverified", "invalid_output")
                if protocol in (THIRD, FOURTH, FIFTH):
                    error = status not in ("match", "timeout", "resource", "unknown")
                if status in BAD or (name == "simplify" and error):
                    failures.append([key, j, name, status])
                cost = result["wall_s"] if status == "match" else 2 * LIMIT
                labels = ["all", item["family"], item["expected"], f"pass-{j + 1}"]
                if protocol == FOURTH and item["family"] != "DWP":
                    labels.append("generated")
                for group in labels:
                    counts = groups.setdefault(group, {}).setdefault(name, Counter())
                    counts[status] += 1
                    counts["trials"] += 1
                    counts["cpu_s"] += result["cpu_s"]
                    counts["replay_s"] += result.get("replay", {}).get("wall_s", 0)
                    counts["cost_ns"] += round(cost * 1e9)
                    counts["unique"] += winners == [name]
                    counts["peak_kib"] = max(counts["peak_kib"], result["rss_kib"])
    require(set(report["proofs"]) == needed, "incomplete proof accounting")
    for key, proof in report["proofs"].items():
        if proof[0] != "drat-trim":
            failures.append([key, proof[0]])
        else:
            require(len(proof) == 5 and all(0 <= v <= protocol["proof_s"] for v in proof[1:3]) and
                    all(re.fullmatch("[0-9a-f]{64}", v) for v in proof[3:]), "bad proof record")
    for group in groups.values():
        for counts in group.values():
            counts["par2_s"] = counts["cost_ns"] / (counts["trials"] * 1e9)

    def qualifies(group):
        candidate = group[protocol["candidate"]]
        ref = group[protocol["reference"]]
        return (ref["match"] > 0 and 100 * candidate["match"] >=
                protocol["min_solved_pct"] * ref["match"] and 100 * candidate["cost_ns"] <=
                protocol["max_par2_pct"] * ref["cost_ns"])

    gates = {name: qualifies(groups[name]) for name in ["all", *protocol.get("strata", [])]}
    passed = not failures and all(gates.values())
    result = dict(host=report["host"], performance_gate=passed, failures=failures, groups=groups)
    if "strata" in protocol:
        result["timing_gates"] = gates
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--run-after", type=Path, metavar="LINUX_PILOT")
    stage = parser.add_mutually_exclusive_group()
    stage.add_argument("--third", action="store_true", help="evaluate holdout-3")
    stage.add_argument("--fourth", action="store_true", help="evaluate holdout-4")
    stage.add_argument("--fifth", action="store_true", help="evaluate holdout-5")
    args = parser.parse_args()
    protocol = FIFTH if args.fifth else FOURTH if args.fourth else THIRD if args.third else PROTOCOL
    if args.run_after:
        measure(args.run_after, args.report, protocol=protocol)
    print(json.dumps(score(json.loads(args.report.read_text()), protocol=protocol), indent=2))
