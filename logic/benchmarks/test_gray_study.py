"""Audit the diagnostic profiles and the independent release-build comparisons."""
import json
from pathlib import Path
import unittest

from calysto_checks import CalystoChecks
import calysto_pair
from check_release import RESULTS
from fetch import digest
import gray_encoding
import gray_profile
import priority_counts
from release import FOURTH, THIRD, files

SOURCE = "e25178b330aaa827f531641ad3cd2010016e2f0fec7b956ade3f28a66a565aec"


def path(kind, host):
    return RESULTS / f"gray-1-{kind}-{host}.json"


def report(kind, host):
    return json.loads(path(kind, host).read_text())


class GrayTests(CalystoChecks, unittest.TestCase):
    def test_passes(self):
        items = [item for item in files(FOURTH) if item["family"] == "Gray"]
        self.assertEqual(len(items), 20)
        for host in FOURTH["hosts"]:
            profile = report("profile", host)
            self.assertEqual(profile["host"], host)
            self.assertEqual(profile["sources"], gray_profile.BASE)
            self.assertEqual(profile["runner"], digest(Path(gray_profile.__file__)))
            self.assertEqual(profile["manifest"], FOURTH["manifest"])
            self.assertEqual(profile["cores"], FOURTH["cores"])
            self.assertEqual(profile["options"], gray_profile.OPTIONS)
            self.assertEqual(list(profile["rows"]), [item["sha256"] for item in items])
            for i, item in enumerate(items):
                trials = profile["rows"][item["sha256"]]
                modes = list(gray_profile.OPTIONS)
                start = i % len(modes)
                self.assertEqual(list(trials), modes[start:] + modes[:start])
                for mode, row in trials.items():
                    self.assertEqual(row["reply"], item["expected"])
                    self.assertTrue(0 < row["solve_s"] < 10)
                    self.assertIn("search", row["phases"])
                    for t, calls in row["phases"].values():
                        self.assertTrue(0 <= t <= row["solve_s"] + 1e-6 and calls > 0)
                    if mode == "no_symmetry":
                        self.assertNotIn("pre_symmetry", row["phases"])

    def test_stages(self):
        counts = json.loads((RESULTS / "gray-1-counts.json").read_text())["rows"]
        items = [item for item in files(FOURTH) if item["family"] == "Gray"]
        self.assertEqual(SOURCE, gray_encoding.SOURCE)
        for host in FOURTH["hosts"]:
            data = report("encoding", host)
            pair = report("pair", host)
            for key in ("host", "sources", "control", "manifest", "cores"):
                self.assertEqual(data[key], pair[key])
            self.assertEqual(data["runner"], digest(Path(gray_encoding.__file__)))
            self.assertEqual(data["tools"]["original"], pair["tools"]["before"])
            self.assertEqual(data["tools"]["complete"], pair["tools"]["after"])
            self.assertEqual(list(data["rows"]), [item["sha256"] for item in items])
            totals = {}
            for i, item in enumerate(items):
                key = item["sha256"]
                trials = data["rows"][key]
                stages = gray_encoding.STAGES
                j = i % len(stages)
                self.assertEqual(list(trials), stages[j:] + stages[:j])
                self.assertEqual(trials["original"]["counts"], counts[key]["before"])
                self.assertEqual(trials["complete"]["counts"], counts[key]["after"])
                for stage, row in trials.items():
                    self.assertEqual(row["reply"], item["expected"])
                    self.assertTrue(0 <= row["solve_s"] < 10)
                    totals[stage] = totals.get(stage, 0) + row["counts"][1]
                if item["expected"] == "unsat":
                    self.assertEqual(trials["complete"]["solve_s"], 0)
                    self.assertEqual(trials["complete"]["decisions"], 0)
            self.assertEqual(totals, dict(original=28542, gates=27586, sparse=22270, complete=22210))

    def test_translation(self):
        data = json.loads((RESULTS / "gray-1-counts.json").read_text())
        self.assertEqual(data["runner"], digest(Path(priority_counts.__file__)))
        self.assertEqual(data["sources"], SOURCE)
        self.assertEqual(data["control"], gray_profile.BASE)
        self.assertEqual(data["manifests"], [THIRD["manifest"], FOURTH["manifest"]])
        self.assertEqual(data["fields"], ["variables", "clauses"])
        items = files(THIRD) + files(FOURTH)
        previous = json.loads((RESULTS / "priority-1-counts.json").read_text())
        self.assertEqual(list(data["rows"]), [item["sha256"] for item in items])
        totals = [0] * 4
        for item in items:
            key = item["sha256"]
            row = data["rows"][key]
            self.assertEqual(row["before"], previous["rows"][key]["after"])
            if item["family"] != "Gray":
                self.assertEqual(row["after"], row["before"])
                continue
            for before, after in zip(row["before"], row["after"]):
                self.assertTrue(0 < after < before)
            totals = [a+b for a, b in zip(totals, row["before"] + row["after"])]
        self.assertEqual(totals, [8940, 28542, 7128, 22210])

    def test_production(self):
        gray = {c["sha256"] for c in files(FOURTH) if c["family"] == "Gray"}
        changed = {c["sha256"] for c in files(FOURTH)
                   if Path(c["path"]).name in {f"gray-{w}-fault.smt2" for w in (7, 16, 64, 128)}}
        self.assertEqual(len(changed), 4)
        for host in FOURTH["hosts"]:
            pair = report("pair", host)
            older = report("older", host)
            for data, kind, protocol in ((pair, "pair", FOURTH), (older, "older", THIRD)):
                base = json.loads((RESULTS / f"priority-1-{kind}-{host}.json").read_text())
                self.assertEqual(data["host"], host)
                self.assertEqual(data["sources"], SOURCE)
                self.assertEqual(data["control"], gray_profile.BASE)
                self.assertEqual(data["runner"], digest(Path(calysto_pair.__file__)))
                self.assertEqual(data["backend"], base["backend"])
                # drat-trim embeds its absolute source path in an assertion.
                # setup() pins the source. Compare binaries within the same workspace.
                self.assertEqual(data["checker"], pair["checker"])
                self.assertRegex(data["checker"], r"^[0-9a-f]{64}$")
                self.check_pair_rows(data, base, protocol=protocol, changed_cnf=gray, changed_models=changed)
            self.assertEqual(pair["tools"], older["tools"])

    def test_wide(self):
        for host, bsat, ref, gained in (("ai01", 641, 500, [217, 617]), ("ai02", 650, 522, [1020])):
            data = report("wide", host)
            self.check_wide_rows(data, report("pair", host), bsat, ref)
            old = json.loads((RESULTS / f"priority-1-wide-{host}.json").read_text())
            keys = {list(data["rows"])[i] for i in gained}
            self.assertEqual(self.solved(data) - self.solved(old), keys)
            self.assertFalse(self.solved(old) - self.solved(data))

    def test_cutoffs(self):
        for host, counts in (("ai01", [(12, 12), (2, 0), (0, 0), (12, 12), (0, 0), (12, 12), (0, 0)]),
                             ("ai02", [(12, 12), (12, 12), (10, 10), (12, 12), (4, 4), (12, 12), (0, 0)])):
            self.check_cutoff_rows(report("cutoff", host), report("pair", host), path("pair", host),
                                   report("wide", host), [217, 228, 316, 617, 869, 890, 1020], counts)
