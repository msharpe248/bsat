"""Check the clause import study against the prior build and the timed runs."""
import json
from pathlib import Path
import unittest

import calysto_pair
from calysto_study import cases
from check_release import RESULTS
from fetch import REFERENCES, digest
from release import THIRD, check_row, files
from retired_study import groups
import timed_pair
import watch_retry
import watch_study
from word_study import selection


def report(mode, host, study="watch"):
    return json.loads((RESULTS / f"{study}-1-{mode}-{host}.json").read_text())


class WatchStudyTests(unittest.TestCase):
    def test_capacity(self):
        for host in THIRD["hosts"]:
            data = report("modes", host)
            pair = report("pair", host)
            self.assertEqual(data["runner"], digest(Path(watch_study.__file__)))
            self.assertEqual(data["fields"], watch_study.FIELDS)
            self.assertEqual(data["checker"], pair["tools"]["z3"])
            for key in ("host", "sources", "cores"):
                self.assertEqual(data[key], pair[key])
            self.assertEqual(list(data["rows"]), [c["sha256"] for c in cases()])
            larger = set()
            for i, item in enumerate(cases()):
                trials = data["rows"][item["sha256"]]
                self.assertEqual(len(trials), len(watch_study.MODES))
                work, models = set(), set()
                for j, row in enumerate(trials):
                    check_row(item, row, watch_study.order(i, j))
                    initial, final = {}, {}
                    for name, run in row["runs"].items():
                        self.assertEqual(run["outcome"], "match")
                        self.assertGreater(run["submit_s"], 0)
                        work.add(tuple(run["work"]))
                        models.add(run.get("assignment"))
                        for stage, table in (("initial", initial), ("final", final)):
                            values = run[stage]
                            self.assertEqual(len(values), len(watch_study.FIELDS))
                            table[name] = dict(zip(watch_study.FIELDS, values))
                            self.assertTrue(all(v >= 0 for v in values))
                    baseline = initial["original"]
                    both = initial["both"]
                    self.assertLess(both["watches"], baseline["watches"])
                    self.assertLess(both["input"], baseline["input"])
                    self.assertLess(initial["compact"]["watches"], baseline["watches"])
                    for name, sample in initial.items():
                        for key in ("used_input", "watch_count", "binary_watches", "arena", "references", "variables"):
                            self.assertEqual(sample[key], baseline[key])
                        pooled = name in ("pool", "both")
                        self.assertEqual(sample["pool_entries"], both["watch_count"] if pooled else 0)
                        self.assertEqual(sample["input"], both["used_input"] if name in ("both", "input")
                                         else baseline["input"])
                        self.assertEqual(sample["total"] - sample["watches"] - sample["input"],
                                         baseline["total"] - baseline["watches"] - baseline["input"])
                    self.assertEqual(initial["pool"]["watches"], both["watches"])
                    self.assertEqual(initial["input"]["watches"], baseline["watches"])
                    if final["both"]["total"] > final["original"]["total"]:
                        larger.add(Path(item["path"]).name)
                self.assertEqual((len(work), len(models)), (1, 1))
            self.assertEqual(larger, {"src_wget_vc18196.smt2", "src_wget_vc18197.smt2"})

    def test_pair(self):
        pins = json.loads(REFERENCES.read_text())
        for host in THIRD["hosts"]:
            data = report("pair", host)
            previous = report("pair", host, "eventlog")
            self.assertEqual(data["host"], host)
            self.assertEqual(data["runner"], "601148ea8d1fc3acd3a420bf3455a203d9481153d7bf06b8f15ad4d0ab312041")
            self.assertEqual(data["control"], watch_study.BASE)
            self.assertEqual(data["control"], previous["sources"])
            self.assertEqual(data["sources"], report("pair", "ai01")["sources"])
            # The pinned drat-trim source embeds its absolute build path.
            checkers = {"ai01": "24ad52c4669a2d935b316324c03a0ea45c627389d84d39a48c4b50839256dd9e",
                        "ai02": "0c45c7db7e7ecb3d7e3002b56e8ca64c06c56a253203821e3ece7527a9b5a943"}
            self.assertEqual(data["checker"], checkers[host])
            for key in ("manifest", "cores", "limit_s", "address_space"):
                self.assertEqual(data[key], THIRD[key])
            for name in ("z3", "bitwuzla"):
                self.assertEqual(data["tools"][name], pins[name]["binary_sha256"])
            items = files(THIRD)
            self.assertEqual(list(data["rows"]), [c["sha256"] for c in items])
            for i, item in enumerate(items):
                trials = data["rows"][item["sha256"]]
                self.assertEqual(len(trials), 6)
                for j, row in enumerate(trials):
                    check_row(item, row, calysto_pair.order(i, j))
                    runs = row["runs"]
                    self.assertTrue(all(t["outcome"] == "match" for t in runs.values()))
                    self.assertEqual(runs["before"].get("assignment"), runs["after"].get("assignment"))
            self.assertEqual(set(data["proofs"]), {c["sha256"] for c in items if c["expected"] == "unsat"})
            for key, proof in data["proofs"].items():
                self.assertEqual(proof[0], "drat-trim")
                self.assertTrue(all(0 < t <= THIRD["proof_s"] for t in proof[1:3]))
                self.assertEqual(proof[3:], previous["proofs"][key][3:])

    def test_wide(self):
        tracked = set(groups()) | {c["sha256"] for stage in (False, True, "gates", "loops", "residual", "border")
                                   for c in selection("focus", stage)}
        self.assertEqual(len(tracked), 130)
        for host, bsat, ref in (("ai01", 641, 501), ("ai02", 650, 520)):
            data = report("wide", host)
            pair = report("pair", host)
            for key in ("host", "sources", "cores", "backend"):
                self.assertEqual(data[key], pair[key])
            self.assertEqual(data["runner"], digest(Path(timed_pair.__file__)))
            self.assertEqual(data["tools"]["simplify"], pair["tools"]["after"])
            totals = timed_pair.summarize(data)
            for name, count in (("simplify", bsat), ("bitwuzla", ref)):
                self.assertEqual((totals[name]["match"], totals[name]["timeout"]), (count, 1024 - count))
            solved = {k for k, row in data["rows"].items() if row["runs"]["simplify"]["outcome"] == "match"}
            self.assertTrue(tracked <= solved)
            previous = report("wide", host, "eventlog")
            old = {k: row["runs"]["simplify"] for k, row in previous["rows"].items()
                   if row["runs"]["simplify"]["outcome"] == "match"}
            self.assertTrue(solved <= old.keys())
            lost = old.keys() - solved
            self.assertEqual(lost, {watch_retry.target()["sha256"]} if host == "ai01" else set())
            for k in lost:
                self.assertGreater(old[k]["wall_s"], 0.9999)

    def test_repeat(self):
        case = watch_retry.target()
        key = case["sha256"]
        for host in THIRD["hosts"]:
            repeat = report("repeat", host)
            pair = report("pair", host)
            self.assertEqual(repeat["runner"], digest(Path(watch_retry.__file__)))
            for field in ("host", "sources", "control", "backend", "cores", "limit_s"):
                self.assertEqual(repeat[field], pair[field])
            for name in ("before", "after", "z3"):
                self.assertEqual(repeat["tools"][name], pair["tools"][name])
            self.assertEqual(repeat["input"], key)
            trials = repeat["rows"][key]
            self.assertEqual(len(trials), 4 * len(THIRD["cores"]))
            models = set()
            query = report("wide", host)["rows"][key]["query"]
            for i, row in enumerate(trials):
                check_row(case, row, watch_retry.order(i))
                self.assertEqual(row["query"], query)
                for run in row["runs"].values():
                    self.assertEqual(run["outcome"], "match")
                    models.add(run["assignment"])
            self.assertEqual(len(models), 1)
