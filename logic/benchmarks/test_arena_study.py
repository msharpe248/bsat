"""Audit row lifetimes, the previous build and the two retry comparisons."""
import json
from pathlib import Path
import unittest

import arena_retry
import arena_study
from calysto_checks import CalystoChecks
from calysto_study import cases
import checkpoint_pair
from check_release import RESULTS
from fetch import digest
from growth_study import order
from release import THIRD, check_row


def path(kind, host):
    return RESULTS / f"arena-1-{kind}-{host}.json"


def report(kind, host):
    return json.loads(path(kind, host).read_text())


class ArenaTests(CalystoChecks, unittest.TestCase):
    def test_import(self):
        for host in THIRD["hosts"]:
            data = report("study", host)
            pair = report("pair", host)
            self.assertEqual(data["host"], host)
            self.assertEqual(data["runner"], digest(Path(arena_study.__file__)))
            self.assertEqual(data["sources"], arena_study.BASE)
            self.assertEqual(data["checker"], pair["tools"]["z3"])
            self.assertEqual(data["fields"], arena_study.FIELDS)
            self.assertEqual(data["modes"], list(arena_study.FLAGS))
            self.assertEqual(data["cores"], THIRD["cores"])
            self.assertEqual(list(data["rows"]), [c["sha256"] for c in cases()])
            peaks = dict.fromkeys(data["modes"], 0)
            growths = 0
            for i, item in enumerate(cases()):
                key = item["sha256"]
                trials = data["rows"][key]
                self.assertEqual(len(trials), len(data["modes"]))
                base = trials[0]["runs"]["original"]
                growths += base["loaded"][2]
                for j, row in enumerate(trials):
                    check_row(item, row, order(i, j, data["modes"]))
                    for name, r in row["runs"].items():
                        flags = arena_study.FLAGS[name]
                        self.assertEqual(r["outcome"], "match")
                        self.assertEqual(r.get("assignment"), pair["rows"][key][0]["runs"]["after"].get("assignment"))
                        self.assertEqual(r["work"], base["work"])
                        self.assertGreater(r["submit_s"], 0)
                        self.assertEqual(r["rows_used"], base["rows_used"])
                        self.assertGreaterEqual(r["rows_capacity"], r["rows_used"])
                        self.assertEqual(r["loaded"][2], 0 if "RESERVE" in flags else base["loaded"][2])
                        self.assertEqual(r["loaded"][4], r["rows_used"] // 3 if "REFS" in flags else base["loaded"][4])
                        self.assertEqual(r["loaded"][6], 0)
                        self.assertGreater(r["watched"][6], 0)
                        previous = 0
                        for stage in ("loaded", "watched", "final"):
                            values = r[stage]
                            self.assertEqual(len(values), len(arena_study.FIELDS))
                            self.assertTrue(all(x >= 0 for x in values))
                            self.assertLessEqual(values[0], values[1])
                            self.assertLessEqual(values[3], values[4])
                            for k in (0, 1, 3, 5, 6):
                                self.assertEqual(values[k], base[stage][k])
                            self.assertLessEqual(previous, values[-1])
                            previous = values[-1]
                        self.assertGreaterEqual(r["rss_kib"], previous)
                        peaks[name] = max(peaks[name], r["rss_kib"])
            self.assertEqual(growths, 416)
            self.assertEqual(min(peaks, key=peaks.get), "arena_early")
            self.assertGreater(peaks["refs"], peaks["original"])

    def check_pair(self, kind, sources):
        for host in THIRD["hosts"]:
            pair = report(kind, host)
            previous = json.loads((RESULTS / f"growth-1-pair-{host}.json").read_text())
            self.assertEqual(pair["runner"], "46a6b6bc1d01515da42bafc2637e3030afcd5c9a0ee80b1393188eadaccde13d")
            self.assertEqual(pair["host"], host)
            self.assertEqual(pair["control"], previous["sources"])
            self.assertEqual(pair["control"], arena_study.BASE)
            self.assertEqual(pair["sources"], sources)
            self.check_pair_rows(pair, previous)

    def test_pair(self):
        self.check_pair("pair", arena_retry.BASE)
        self.check_pair("final", "255f92aca7d5b83b1b83394c37c6bc315848dad6a1242199ffa3542c634a5969")

    def check_retries(self, kind, module):
        comparison = "final" if kind == "rebuild" else "pair"
        for host in THIRD["hosts"]:
            data = report(kind, host)
            pair = report(comparison, host)
            runner = ("9a02bf2de737014e863eb703c5bed5f5785708d96a21d99d27ae952e898049f8"
                      if module is checkpoint_pair else digest(Path(module.__file__)))
            self.assertEqual(data["runner"], runner)
            if kind != "probe":
                self.assertEqual(data["pair"], digest(path(comparison, host)))
                self.assertEqual(data["libraries"]["after"], pair["backend"])
            else:
                self.assertEqual(data["sources"], pair["sources"])
                self.assertEqual(data["libraries"]["current"], pair["backend"])
                self.assertEqual(data["candidate"], "0ca953de0ed292ea47dda62f1df3dc1db87721c533a226935d58816b05f9b98c")
            self.check_retry_rows(data, pair, host, module.MODES)

    def test_retries(self):
        self.check_retries("retry", checkpoint_pair)
        self.check_retries("rebuild", checkpoint_pair)

    def test_rebuild_probe(self):
        self.check_retries("probe", arena_retry)

    def test_wide(self):
        self.check_wide("wide", "pair", 502, (228, 869))

    def test_final_wide(self):
        self.check_wide("full", "final", 501, (228, 1020))

    def check_wide(self, kind, comparison, ai01_reference, gained):
        for host, bsat, ref in (("ai01", 641, ai01_reference), ("ai02", 650, 521)):
            data = report(kind, host)
            pair = report(comparison, host)
            self.check_wide_rows(data, pair, bsat, ref)
            old = json.loads((RESULTS / f"growth-1-wide-{host}.json").read_text())
            extra = {list(data["rows"])[i] for i in gained} if host == "ai02" else set()
            self.assertEqual(self.solved(data), self.solved(old) | extra)
