"""Audit an evaluation together with the same-host pilots and compare both hosts offline."""
import argparse
from collections import Counter
from datetime import datetime
import json

from fetch import HERE, digest
from holdout import require
from release import PROTOCOL, THIRD, FOURTH, FIFTH, check_pilot, files, score
from timed import TOOLS

RESULTS = HERE.parent / "benchmark_results"


# Preserve the historical runner identities after extending the protocol.
RUNNER_4 = "5e0738b872769132170847969b18b89900e776c8181f2c9b2cf7250e04e3904d"
RUNNER_3 = "1b6dccc17aeb73feab8f03a15c741d01f8e17898a07efe9a4fc65f33fbcc348d"
RUNNER_2 = "f88e51e2a5a66e9c2c5b1797794ef09e10c7a8163038dad25171639748ac6aa5"


def audit_host(host, pilot_path, report, *, protocol=PROTOCOL):
    pilot = json.loads(pilot_path.read_text())
    passed = check_pilot(pilot, protocol=protocol)
    runner = {"holdout-2": RUNNER_2, "holdout-3": RUNNER_3, "holdout-4": RUNNER_4,
              "holdout-5": digest(HERE / "release.py")}
    require(host == pilot["host"] == report["host"] and report["pilot"] == digest(pilot_path),
            "wrong host or pilot")
    require(pilot["runner"] == digest(HERE / "timed.py") and
            pilot["parser"] == digest(HERE / "timed_models.py") and
            report["runner"] == runner[protocol["suite"]], "runner mismatch")
    require(datetime.fromisoformat(pilot["started"]) < datetime.fromisoformat(report["started"]),
            "pilot must precede the evaluation")
    require(all(report[key] == pilot[key] for key in ("tools", "backend", "platform"))
            and report["tools"]["default"] == report["tools"]["simplify"],
            "changed executable or platform")
    result = score(report, protocol=protocol)
    distinct = {name: Counter() for name in TOOLS}
    for trials in report["rows"].values():
        require(len({row["inputs"] for row in trials}) == 1, "inconsistent input count")
        for name in TOOLS:
            runs = [row["runs"][name] for row in trials]
            distinct[name][sum(r["outcome"] == "match" for r in runs)] += 1
            for run in runs:
                # A late contradictory reply still disqualifies the run.
                if run["outcome"] != "disagreement":
                    require((run["wall_s"] > protocol["limit_s"]) == (run["outcome"] == "timeout"),
                            "timeout accounting")
                if "replay" in run:
                    replay = run["replay"]["outcome"]
                    status = {"match": "match", "disagreement": "invalid_model"}.get(replay, "unverified")
                    require(run["outcome"] == status, "inconsistent replay verdict")
    result.update(pilot={n: passed[n, "sat"] + passed[n, "unsat"] for n in TOOLS},
                  matches_per_case=distinct, proofs=Counter(p[0] for p in report["proofs"].values()))
    return result


def audit(folder=RESULTS, *, protocol=PROTOCOL):
    suite = protocol["suite"]
    pilot = {"holdout-2": "timed-1", "holdout-3": "timed-2", "holdout-4": "timed-3", "holdout-5": "timed-4"}[suite]
    hosts = protocol["hosts"]
    reports = {h: json.loads((folder / f"{suite}-{h}.json").read_text()) for h in hosts}
    results = {h: audit_host(h, folder / f"{pilot}-{h}.json", reports[h], protocol=protocol) for h in hosts}
    candidate, reference = protocol["candidate"], protocol["reference"]
    consistent = {n: [] for n in (candidate, reference)}
    for item in files(protocol):
        key = item["sha256"]
        trials = [trial for report in reports.values() for trial in report["rows"][key]]
        require(len({row["inputs"] for row in trials}) == 1, "different input counts across hosts")
        for name, other in ((candidate, reference), (reference, candidate)):
            if all(t["runs"][name]["outcome"] == "match" and
                   t["runs"][other]["outcome"] != "match" for t in trials):
                consistent[name].append(item["path"])
    return dict(both_hosts_pass=all(r["performance_gate"] for r in results.values()),
                consistent_pairwise_wins=consistent, hosts=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    stage = parser.add_mutually_exclusive_group()
    stage.add_argument("--third", action="store_true")
    stage.add_argument("--fourth", action="store_true")
    stage.add_argument("--fifth", action="store_true")
    args = parser.parse_args()
    protocol = FIFTH if args.fifth else FOURTH if args.fourth else THIRD if args.third else PROTOCOL
    print(json.dumps(audit(protocol=protocol), indent=2))
