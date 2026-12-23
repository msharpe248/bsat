"""Offline consistency check and family breakdown for qfbv-dev-1."""
import json
from pathlib import Path
import sys

from fetch import MANIFEST, REFERENCES, digest
from run import LIMIT, MEMORY, classify, summary


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check(report):
    cases = json.loads(MANIFEST.read_text())["cases"]
    refs = json.loads(REFERENCES.read_text())
    names = ["bsat", *refs]
    require(list(report["executables"]) == names, "solver list")
    require(set(report["summary"]) == set(report["sat_control"]) == set(names), "coverage")
    require(report["manifest_sha256"] == digest(MANIFEST), "manifest has changed")
    require(report["references_sha256"] == digest(REFERENCES), "reference pins have changed")
    for name, asset in refs.items():
        require(report["executables"][name] == asset["binary_sha256"], name)
    require(report["limit_s"] == LIMIT and report["address_space_bytes"] == MEMORY, "limits")
    rows = report["rows"]
    require(len(cases) == len(rows), "incomplete run")
    families = {}
    for case, row in zip(cases, rows):
        file = row["file"]
        require(file == Path(case["path"]).name and row["family"] == case["family"]
                and row["expected"] == case["expected"], file)
        require(list(row["runs"]) == names, f"solver order for {file}")
        require("failure" not in row["cnf"], f"translation failed for {file}")
        require(row["cnf"]["variables"] >= 1 and row["cnf"]["clauses"] >= 2, file)
        families.setdefault(row["family"], []).append(row)
        names.append(names.pop(0))
    for name in report["executables"]:
        for row in rows + [dict(file="control", expected="sat", runs=report["sat_control"])]:
            result = row["runs"][name]
            require(all(0 <= result[k] < float("inf") for k in ("wall_s", "cpu_s", "rss_kib")),
                    f"invalid metrics for {name} on {row['file']}")
            outcome = classify(result["exit"], result.get("stdout", "").encode(),
                               result.get("stderr", "").encode(), result["wall_s"] > LIMIT,
                               row["expected"])
            require(result["outcome"] == outcome, f"{name} on {row['file']}")
            require(outcome in ("match", "timeout", "unknown"), f"{name} {outcome} on {row['file']}")
        require(report["sat_control"][name]["outcome"] == "match", name)
        require(report["summary"][name] == summary(rows, name), f"{name} summary")
    return families


if __name__ == "__main__":
    data = json.loads(Path(sys.argv[1]).read_text())
    groups = check(data)
    print("Family", "Cases", *data["executables"], sep="\t")
    for family, rows in [*groups.items(), ("Total", data["rows"])]:
        print(family, len(rows), *(summary(rows, n)["counts"]["match"] for n in data["executables"]),
              sep="\t")
