"""Audit the bounded counter, window and source-level shift evidence."""
from collections import Counter
import json
from pathlib import Path
import unittest

import check_shift_parts
from check_windows import windows
from fetch import digest
from release import PROTOCOL, check_row, files
from retired_study import groups
from timed import MAC
from timed_pair import summarize
from word_checks import StudyChecks
from word_study import LOAD, RESULTS, selection


class BorderTests(StudyChecks, unittest.TestCase):
    stage = "border"

    def test_translations(self):
        data = self.report("dimacs")
        focus = selection("focus", self.stage)
        near = selection("neighbors", self.stage)
        self.assertEqual((len(focus), len(near), selection("others", self.stage)), (2, 158, []))
        self.assertEqual(data["control"], LOAD)
        self.assertEqual(list(data["rows"]), [c["sha256"] for c in focus + near + files()])
        self.assertEqual(set(data["repeat"]), {c["sha256"] for c in focus})
        changed = {k for k, (a, b) in data["rows"].items() if a != b}
        self.assertEqual(len(changed), 18)
        self.assertEqual(Counter(c["family"] for c in focus + near if c["sha256"] in changed),
                         {"Bruttomesso": 5, "ASP": 13})
        for host, counts in (("ai01", (143, 155)), ("ai02", (150, 163))):
            batch = self.check_pairs(host, "focus", "focus", (4, 4))
            neighbors = self.check_pairs(host, "neighbors", "neighbors", counts)
            self.assertEqual(batch["sources"], data["sources"])
            for field in ("sources", "tools", "checker"):
                self.assertEqual(batch[field], neighbors[field])
            self.assertEqual(len(neighbors["proofs"]), 47)
            for key, proof in batch["proofs"].items():
                before, after = data["repeat"][key]
                self.assertNotEqual(before, after)
                self.assertEqual(proof[3], after)
            gained = []
            for key, trials in neighbors["rows"].items():
                a, b = [sum(t["runs"][mode]["outcome"] == "match" for t in trials)
                        for mode in ("before", "after")]
                self.assertLessEqual(a, b)
                if not a and b == 2:
                    gained.append(key)
            self.assertEqual(len(gained), 6)
            self.assertTrue(set(gained) <= changed)

    def test_profiles(self):
        for host in PROTOCOL["hosts"]:
            before = json.loads((RESULTS / f"load-1-breakdown-{host}.json").read_text())
            data = self.report(f"after-{host}")
            batch = self.report(f"focus-{host}")
            self.assertEqual((data["host"], data["sources"], data["search_ms"]), (host, batch["sources"], 2000))
            self.assertEqual(data["tools"]["simplify"], batch["tools"]["after"])
            self.assertEqual(set(data["rows"]), set(batch["rows"]))
            for c in selection("focus", self.stage):
                k = c["sha256"]
                old, row = before["rows"][k], data["rows"][k]
                self.assertEqual(row["reply"], c["expected"])
                self.assertGreater(old["solve_s"], row["solve_s"])
                if c["family"] == "ASP":
                    self.assertEqual((old["clauses"], row["clauses"]), (226938, 127140))
                    self.assertEqual((old["propagations"], row["propagations"]), (4395965, 1596118))
                    check_row(c, data["models"][k], ["simplify"])
                    self.assertEqual(data["models"][k]["runs"]["simplify"]["outcome"], "match")
                else:
                    self.assertEqual(old["clauses"], row["clauses"])
                    self.assertEqual([row[f] for f in ("submit_s", "solve_s", "conflicts", "propagations")],
                                     [0] * 4)

    def test_source(self):
        data = self.report("source")
        self.assertEqual(data["sources"], self.report("dimacs")["sources"])
        self.assertEqual(set(data["rows"]), {c["sha256"] for c in windows()})
        self.assertEqual(len(data["rows"]), 5)
        for tool in ("bitwuzla", "z3"):
            self.assertEqual(data["tools"][tool], MAC[tool])
        for key, row in data["rows"].items():
            self.assertEqual((row["reference"], row["replay"]), ("unsat", "sat"))
            self.assertGreater(row["inputs"], 0)
            self.assertNotEqual(row["variant"], row["original"])
            self.assertRegex(row["fixed"], "^[0-9a-f]{64}$")
            self.assertEqual(row["original"], self.report("wide-ai01")["rows"][key]["query"])

    def test_wide(self):
        tracked = set(groups()) | {c["sha256"] for s in (False, True, "gates", "loops", "residual", self.stage)
                                   for c in selection("focus", s)}
        self.assertEqual(len(tracked), 130)
        misses = []
        for host, wins, ref, unique in (("ai01", 641, 500, 4), ("ai02", 650, 522, 6)):
            data = self.report(f"wide-{host}")
            batch = self.report(f"focus-{host}")
            self.assertEqual((data["host"], data["sources"]), (host, batch["sources"]))
            self.assertEqual(data["tools"]["simplify"], batch["tools"]["after"])
            totals = summarize(data)
            for name, count in (("simplify", wins), ("bitwuzla", ref)):
                self.assertEqual((totals[name]["match"], totals[name]["timeout"]), (count, 1024 - count))
            prev = json.loads((RESULTS / f"load-1-wide-{host}.json").read_text())
            solved = {k for k, r in data["rows"].items() if r["runs"]["simplify"]["outcome"] == "match"}
            self.assertTrue(tracked <= solved)
            self.assertTrue({k for k, r in prev["rows"].items()
                             if r["runs"]["simplify"]["outcome"] == "match"} <= solved)
            misses.append({k for k, r in data["rows"].items()
                           if r["runs"]["bitwuzla"]["outcome"] == "match"} - solved)
            self.assertEqual(len(misses[-1]), unique)
        self.assertFalse(set.intersection(*misses))

    def test_shift_obligations(self):
        data = self.report("shifts")
        self.assertEqual(data["solver"], MAC["bitwuzla"])
        self.assertEqual(data["runner"], digest(Path(check_shift_parts.__file__)))
        self.assertEqual(data["wall_s"], 30)
        self.assertEqual({k: v["sha256"] for k, v in data["rows"].items()}, check_shift_parts.selection())
        tags = ({"input", "complete", "addresses", "inverted"} |
                {f"count-{k}" for k in range(32)} | {f"address-{k}" for k in range(0, 128, 4)})
        for key, row in data["rows"].items():
            if key.endswith("-result"):
                self.assertEqual(row["follows_from"], key.removesuffix("-result") + "-full")
                self.assertIn(row["follows_from"], data["rows"])
                continue
            self.assertEqual(set(row["checks"]), tags)
            for tag, check in row["checks"].items():
                self.assertEqual(check["reply"], "sat" if tag == "inverted" else "unsat")
                self.assertTrue(0 < check["wall_s"] <= data["wall_s"])
                self.assertRegex(check["query"], "^[0-9a-f]{64}$")
