"""Audit the saved growth, checkpoint, paired and wide comparisons."""
import json
from pathlib import Path
import unittest

import calysto_pair
from calysto_study import cases
import checkpoint_pair
import cutoff_pair
from holdout import MANIFEST, validate
from check_release import RESULTS
from fetch import digest, REFERENCES
import growth_study
from release import THIRD, check_row, files
from retired_study import groups
import timed_pair
from word_study import selection


def path(name, host):
    return RESULTS / f"growth-1-{name}-{host}.json"


def report(name, host):
    return json.loads(path(name, host).read_text())


class GrowthTests(unittest.TestCase):
    def test_growth(self):
        for host in THIRD["hosts"]:
            pair = report("pair", host)
            studies = {key: report(key, host) for key in ("modes", "before", "after")}
            for label, d in studies.items():
                self.assertEqual(d["host"], host)
                self.assertEqual(d["runner"], digest(Path(growth_study.__file__)))
                self.assertEqual(d["sources"], pair["sources"] if label == "after" else growth_study.BASE)
                self.assertEqual(d["checker"], pair["tools"]["z3"])
                self.assertEqual(d["fields"], growth_study.FIELDS)
                self.assertEqual(d["cores"], THIRD["cores"])
                self.assertEqual(d["modes"], growth_study.MODES if label == "modes" else ["once", "retry"])
                self.assertEqual(list(d["rows"]), [c["sha256"] for c in cases()])
            total = dict.fromkeys(growth_study.MODES, 0)
            for i, item in enumerate(cases()):
                key = item["sha256"]
                expected = studies["modes"]["rows"][key][0]["runs"]
                initial = expected["double"]["initial"]
                self.assertEqual(initial[2], initial[4])
                self.assertEqual(initial[5:], [0] * 4)
                self.assertGreater(initial[3], 0)
                self.assertLess(expected["compact"]["final"][1], expected["double"]["final"][1])
                for mode, sample in expected.items():
                    total[mode] += sample["final"][1]
                reference = pair["rows"][key][0]["runs"]["after"]
                for label, d in studies.items():
                    trials = d["rows"][key]
                    self.assertEqual(len(trials), 4)
                    for j, row in enumerate(trials):
                        check_row(item, row, growth_study.order(i, j, d["modes"]))
                        for name, run in row["runs"].items():
                            self.assertEqual(run["outcome"], "match")
                            self.assertEqual(run.get("assignment"), reference.get("assignment"))
                            self.assertEqual(run["work"], expected["double"]["work"])
                            self.assertEqual(run["initial"], initial)
                            final = run["final"]
                            self.assertEqual(len(final), len(growth_study.FIELDS))
                            self.assertEqual(final[2], initial[2])
                            self.assertEqual(final[3] + final[5], initial[3])
                            self.assertEqual(final[4] + final[6], initial[4])
                            self.assertGreaterEqual(final[7], final[5])
                            self.assertTrue(all(x >= 0 for x in final))
                            mode = name if label == "modes" else ("compact" if label == "after" else "double")
                            self.assertEqual(final[:-1], expected[mode]["final"][:-1])
                            if name == "retry":
                                self.assertGreater(run["checkpoint_s"], 0)
                                if label == "after":
                                    self.assertEqual(run["rebuilt"], initial)
                                    self.assertEqual(run["retried"][:-1], final[:-1])
                                else:
                                    self.assertEqual(run["rebuilt"][2], 0)
                                    self.assertGreater(run["rebuilt"][0], initial[0])
            self.assertEqual(total["double"] - total["compact"], 12249416)
            self.assertEqual(min(total, key=total.get), "compact")

    def test_pair(self):
        pins = json.loads(REFERENCES.read_text())
        for host in THIRD["hosts"]:
            pair = report("pair", host)
            previous = json.loads((RESULTS / f"watch-1-pair-{host}.json").read_text())
            self.assertEqual(pair["runner"], "83a2fe1b8c656bf953562a53c6527ce042adf091a801d2afef07e4d7c7b9e77b")
            self.assertEqual(pair["host"], host)
            self.assertEqual(pair["control"], previous["sources"])
            self.assertEqual(pair["control"], growth_study.BASE)
            self.assertEqual(pair["sources"], report("pair", "ai01")["sources"])
            for key in ("manifest", "cores", "limit_s", "address_space"):
                self.assertEqual(pair[key], THIRD[key])
            for name in ("bitwuzla", "z3"):
                self.assertEqual(pair["tools"][name], pins[name]["binary_sha256"])
            items = files(THIRD)
            self.assertEqual(list(pair["rows"]), [c["sha256"] for c in items])
            for i, item in enumerate(items):
                trials = pair["rows"][item["sha256"]]
                self.assertEqual(len(trials), 6)
                for j, row in enumerate(trials):
                    check_row(item, row, calysto_pair.order(i, j))
                    runs = row["runs"]
                    self.assertTrue(all(r["outcome"] == "match" for r in runs.values()))
                    self.assertEqual(runs["before"].get("assignment"), runs["after"].get("assignment"))
            self.assertEqual(set(pair["proofs"]), {c["sha256"] for c in items if c["expected"] == "unsat"})
            for key, proof in pair["proofs"].items():
                self.assertEqual(proof[0], "drat-trim")
                self.assertTrue(all(0 < t <= THIRD["proof_s"] for t in proof[1:3]))
                self.assertEqual(proof[3:], previous["proofs"][key][3:])

    def test_checkpoint_pair(self):
        for host in THIRD["hosts"]:
            data = report("retry", host)
            pair = report("pair", host)
            self.assertEqual(data["runner"], "c0acda87904a37050df60eedefa54db0893b2789e9c7a317f4032c22010d3e1b")
            self.assertEqual(data["pair"], digest(path("pair", host)))
            self.assertEqual(data["libraries"]["after"], pair["backend"])
            self.assertEqual(data["tools"]["z3"], pair["tools"]["z3"])
            self.assertEqual((data["host"], data["cores"]), (host, THIRD["cores"]))
            self.assertEqual(list(data["rows"]), [c["sha256"] for c in cases()])
            for i, item in enumerate(cases()):
                key = item["sha256"]
                trials = data["rows"][key]
                self.assertEqual(len(trials), 6)
                for j, row in enumerate(trials):
                    check_row(item, row, growth_study.order(i, j, checkpoint_pair.MODES))
                    for name, run in row["runs"].items():
                        self.assertEqual(run["outcome"], "match")
                        self.assertGreater(run["checkpoint_s"], 0)
                        self.assertEqual(run.get("assignment"), pair["rows"][key][j]["runs"][name].get("assignment"))

    def test_wide_and_cutoffs(self):
        items = validate(json.loads(MANIFEST.read_text()))
        tracked = set(groups()) | {c["sha256"] for stage in (False, True, "gates", "loops", "residual", "border")
                                   for c in selection("focus", stage)}
        self.assertEqual(len(tracked), 130)
        for host, bsat, ref, counts in (("ai01", 641, 501, [(0, 1), (0, 0)]),
                                        ("ai02", 648, 520, [(12, 12), (4, 3)])):
            data = report("wide", host)
            pair = report("pair", host)
            for key in ("host", "sources", "cores", "backend"):
                self.assertEqual(data[key], pair[key])
            self.assertEqual(data["runner"], digest(Path(timed_pair.__file__)))
            self.assertEqual(data["tools"]["simplify"], pair["tools"]["after"])
            totals = timed_pair.summarize(data)
            for name, count in (("simplify", bsat), ("bitwuzla", ref)):
                self.assertEqual((totals[name]["match"], totals[name]["timeout"]), (count, 1024 - count))

            def solved(wide):
                return {k for k, r in wide["rows"].items() if r["runs"]["simplify"]["outcome"] == "match"}

            old = json.loads((RESULTS / f"watch-1-wide-{host}.json").read_text())
            lost = {items[i]["sha256"] for i in (228, 869)} if host == "ai02" else set()
            self.assertTrue(tracked <= solved(data))
            self.assertEqual(solved(data), solved(old) - lost)
            repeats = report("cutoff", host)
            self.assertEqual(repeats["pair"], digest(path("pair", host)))
            self.assertEqual(repeats["runner"], digest(Path(cutoff_pair.__file__)))
            for key in ("host", "cores", "limit_s", "backend", "manifest"):
                self.assertEqual(repeats[key], pair[key] if key != "manifest" else data[key])
            for name in ("before", "after", "z3"):
                self.assertEqual(repeats["tools"][name], pair["tools"][name])
            self.assertEqual(repeats["indices"], [228, 869])
            for index, expected in zip(repeats["indices"], counts):
                item = items[index]
                key = item["sha256"]
                trials = repeats["rows"][key]
                self.assertEqual(len(trials), 2 * len(THIRD["cores"]))
                for j, row in enumerate(trials):
                    check_row(item, row, cutoff_pair.order(j))
                    self.assertEqual(row["query"], data["rows"][key]["query"])
                    self.assertTrue(all(t["outcome"] in ("match", "timeout") for t in row["runs"].values()))
                self.assertEqual(tuple(sum(t["runs"][n]["outcome"] == "match" for t in trials)
                                       for n in ("before", "after")), expected)
