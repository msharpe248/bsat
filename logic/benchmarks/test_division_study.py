"""Audit the wide division study with the original sample order and input hashes."""
import json
from pathlib import Path
import unittest

from calysto_checks import CalystoChecks
from calysto_study import cases
from check_release import RESULTS
import division_checks
import division_pair
from fetch import digest
from release import FIFTH, THIRD, check_row, files
from watch_retry import order


def path(group, host):
    return RESULTS / f"division-1-{group}-{host}.json"


def report(group, host):
    return json.loads(path(group, host).read_text())


class DivisionTests(CalystoChecks, unittest.TestCase):
    def test_counts(self):
        data = json.loads((RESULTS / "division-1-counts.json").read_text())
        old = json.loads((RESULTS / "labels-1-counts.json").read_text())
        self.assertEqual(data["runner"], digest(Path(division_checks.__file__)))
        self.assertEqual(data["sources"], division_pair.SOURCE)
        self.assertEqual(old["sources"], division_pair.BASE)
        self.assertEqual(data["manifest"], FIFTH["manifest"])
        self.assertEqual(data["fields"], old["fields"])
        self.assertEqual(list(data["rows"]), list(old["rows"]))
        changed = {}
        for item in files(FIFTH):
            key = item["sha256"]
            row, before = data["rows"][key], old["rows"][key]
            if row == before:
                continue
            self.assertEqual([w for w, _ in row["dividers"]], [w for w, _ in before["dividers"]])
            self.assertTrue(all(n >= 0 for _, n in row["dividers"]))
            changed[Path(item["path"]).stem] = (row["variables"], row["clauses"],
                                               sum(n for _, n in row["dividers"]))
        self.assertEqual(changed, {"7b6e4602": (67955, 264313, 129234),
                                   "d4af409b": (111482, 445231, 396206)})

    def test_pairs(self):
        prior = dict(third="gray-1-older", fourth="gray-1-pair", fifth="labels-1")
        changes = {"src_wget_vc18196", "src_wget_vc18756", "src_wget_vc18197", "7b6e4602"}
        for host in FIFTH["hosts"]:
            same = report("third", host)
            for group, protocol in division_pair.PROTOCOLS.items():
                data = report(group, host)
                old = json.loads((RESULTS / f"{prior[group]}-{host}.json").read_text())
                self.assertEqual(data["runner"], digest(Path(division_pair.__file__)))
                self.assertEqual(data["sources"], division_pair.SOURCE)
                self.assertEqual(data["control"], division_pair.BASE)
                self.assertEqual(data["host"], host)
                self.assertEqual(data["backend"], old["backend"])
                self.assertEqual(data["tools"], same["tools"])
                self.assertEqual(data["checker"], same["checker"])
                self.assertRegex(data["checker"], r"^[a-f0-9]{64}$")
                flags = ["--simplify", "--expand-let-names"] if group == "fifth" else ["--simplify"]
                self.assertEqual(data["options"], flags)
                keys = {Path(item["path"]).stem: item["sha256"] for item in files(protocol)}
                self.check_pair_rows(data, old, protocol=protocol,
                                     changed_cnf={keys[name] for name in changes & keys.keys()},
                                     changed_models={keys["d4af409b"]} if group == "fifth" else set())

    def test_calysto(self):
        for host in FIFTH["hosts"]:
            data = report("recheck", host)
            paired = report("third", host)
            self.assertEqual(data["runner"], digest(Path(division_checks.__file__)))
            for k in ("host", "control", "sources", "backend", "cores", "limit_s", "address_space"):
                self.assertEqual(data[k], paired[k])
            self.assertEqual(data["manifest"], THIRD["manifest"])
            for name in ("before", "after", "z3"):
                self.assertEqual(data["tools"][name], paired["tools"][name])
            self.assertEqual(list(data["rows"]), [c["sha256"] for c in cases()])
            for item, trials in zip(cases(), data["rows"].values()):
                self.assertEqual(len(trials), 2 * len(THIRD["cores"]))
                for i, row in enumerate(trials):
                    check_row(item, row, order(i))
                    self.assertTrue(all(r["outcome"] == "match" for r in row["runs"].values()))

    def test_wide(self):
        for host, bsat, ref in (("ai01", 641, 500), ("ai02", 649, 521)):
            data = report("wide", host)
            self.check_wide_rows(data, report("third", host), bsat, ref)
            old = json.loads((RESULTS / f"gray-1-wide-{host}.json").read_text())
            lost = {list(data["rows"])[316]} if host == "ai02" else set()
            self.assertEqual(self.solved(old) - self.solved(data), lost)
            self.assertFalse(self.solved(data) - self.solved(old))

    def test_cutoffs(self):
        for host, counts in (("ai01", [(11, 11), (0, 1), (0, 0), (12, 12), (0, 0), (12, 12), (0, 0)]),
                             ("ai02", [(12, 12), (12, 12), (5, 4), (12, 12), (3, 3), (12, 12), (0, 0)])):
            self.check_cutoff_rows(report("cutoff", host), report("third", host), path("third", host),
                                   report("wide", host), [217, 228, 316, 617, 869, 890, 1020], counts)
