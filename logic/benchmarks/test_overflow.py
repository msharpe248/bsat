"""Offline checks for the Brummayer paired trials and their certificates."""
from collections import Counter
import json
import unittest

from external_run import check as external_check
from fetch import digest
from release import PROTOCOL, check_row, files
from test_words import report as previous
from timed_pair import summarize
from word_study import MODES, RESULTS, WORDS, selection


def report(stage):
    return json.loads((RESULTS / f"overflow-1-{stage}.json").read_text())


class OverflowTests(unittest.TestCase):
    def test_profiles(self):
        items = selection("focus", True)
        self.assertEqual(len(items), 5)
        for host in PROTOCOL["hosts"]:
            data = report(f"profile-{host}")
            self.assertEqual((data["host"], data["sources"], data["search_ms"]), (host, WORDS, 2000))
            self.assertEqual(list(data["rows"]), [c["sha256"] for c in items])
            for case, row in zip(items, data["rows"].values()):
                fast = case["path"].endswith("0512.smt2")
                self.assertEqual(row["reply"], "unsat" if fast else "unknown")
                phases = [row[k] for k in ("frontend_s", "lower_s", "submit_s", "solve_s")]
                self.assertTrue(min(phases) >= 0 and sum(phases) <= row["cpu_s"] + 0.001)
                if fast:
                    self.assertEqual((row["conflicts"], row["decisions"]), (0, 0))
                    self.assertGreater(row["clauses"], 1900000)
                else:
                    self.assertGreaterEqual(row["solve_s"], 1.99)

    def test_paired(self):
        for host in PROTOCOL["hosts"]:
            old = previous(f"wide-{host}")
            focus = report(f"focus-{host}")
            results = {"pilot": (2, 9) if host == "ai01" else (3, 10),
                       "focus": (3, 10) if host == "ai01" else (2, 10),
                       "neighbors": (100, 106), "others": (0, 0) if host == "ai01" else (2, 2)}
            for tag, expected in results.items():
                data = report(f"{tag}-{host}")
                group = "focus" if tag == "pilot" else tag
                self.assertEqual((data["host"], data["group"], data["control"]), (host, group, WORDS))
                for key in ("manifest", "cores", "limit_s", "address_space"):
                    self.assertEqual(data[key], old[key])
                self.assertEqual(data["tools"]["z3"], old["tools"]["z3"])
                self.assertEqual(data["tools"]["before"], focus["tools"]["before"])
                if tag == "pilot":
                    self.assertNotEqual(data["sources"], focus["sources"])
                else:
                    self.assertEqual(data["sources"], focus["sources"])
                    self.assertEqual(data["tools"], focus["tools"])
                items = selection(group, True)
                self.assertEqual(list(data["rows"]), [c["sha256"] for c in items])
                totals, proofs = Counter(), set()
                for i, case in enumerate(items):
                    key = case["sha256"]
                    pair = data["rows"][key]
                    self.assertEqual(len(pair), 2)
                    for j, trial in enumerate(pair):
                        check_row(case, trial, MODES[::-1] if (i+j) % 2 else MODES)
                        self.assertEqual(trial["query"], old["rows"][key]["query"])
                        for mode, result in trial["runs"].items():
                            self.assertIn(result["outcome"], ("match", "timeout"))
                            if result["outcome"] == "match":
                                totals[mode] += 1
                                if mode == "after" and case["expected"] == "unsat":
                                    proofs.add(key)
                        if group in ("neighbors", "others"):
                            if trial["runs"]["before"]["outcome"] == "match":
                                self.assertEqual(trial["runs"]["after"]["outcome"], "match")
                self.assertEqual(tuple(totals[k] for k in MODES), expected)
                self.assertEqual(set(data["proofs"]), proofs)
                for status, produce, check, cnf, proof in data["proofs"].values():
                    self.assertEqual(status, "drat-trim")
                    self.assertTrue(0 <= produce <= 60 and 0 <= check <= 60)
                    for sha in (cnf, proof):
                        self.assertRegex(sha, "^[0-9a-f]{64}$")

    def test_dimacs(self):
        data = report("dimacs")
        self.assertEqual(data["control"], WORDS)
        groups = [selection(g, True) for g in ("focus", "neighbors", "others")] + [files()]
        self.assertEqual([len(g) for g in groups], [5, 61, 14, 41])
        self.assertEqual(list(data["rows"]), [c["sha256"] for g in groups for c in g])
        changed = {k for k, (a, b) in data["rows"].items() if a != b}
        self.assertEqual([sum(c["sha256"] in changed for c in group) for group in groups], [5, 18, 0, 0])
        self.assertEqual(set(data["repeat"]), {c["sha256"] for c in groups[0]})
        for host in PROTOCOL["hosts"]:
            focus = report(f"focus-{host}")
            self.assertEqual(data["sources"], focus["sources"])
            for key, (before, after) in data["repeat"].items():
                self.assertNotEqual(before, after)
                self.assertEqual(after, focus["proofs"][key][3])

    def test_development(self):
        for host in PROTOCOL["hosts"]:
            dev = report(f"dev-{host}")
            external_check(dev)
            self.assertEqual(dev["sources"], report(f"focus-{host}")["sources"])
            for label, reply, count in (("models", "sat", 188), ("proofs", "unsat", 322)):
                evidence = report(f"{label}-{host}")
                self.assertEqual(evidence["candidate"], digest(RESULTS / f"overflow-1-dev-{host}.json"))
                keys = {k for k, r in dev["rows"].items() if r["simplify"][:2] == ["match", reply]}
                self.assertEqual(len(keys), count)
                self.assertEqual(set(evidence["rows"]), keys)
                for row in evidence["rows"].values():
                    if label == "models":
                        self.assertIn(row[0], ("z3", "bitwuzla", "cvc5"))
                    self.assertRegex(row[-1], "^[0-9a-f]{64}$")

    def test_wide(self):
        from retired_study import groups
        targets = set(groups()) | {c["sha256"] for stage in (False, True) for c in selection("focus", stage)}
        self.assertEqual(len(targets), 114)
        misses = []
        for host, candidate, reference in (("ai01", 605, 501), ("ai02", 616, 521)):
            data = report(f"wide-{host}")
            focus = report(f"focus-{host}")
            self.assertEqual((data["host"], data["sources"]), (host, focus["sources"]))
            self.assertEqual(data["tools"]["simplify"], focus["tools"]["after"])
            totals = summarize(data)
            for name, count in (("simplify", candidate), ("bitwuzla", reference)):
                self.assertEqual(totals[name]["match"], count)
                self.assertEqual(totals[name]["timeout"], 1024 - count)
            rows = data["rows"]
            self.assertTrue(all(rows[k]["runs"]["simplify"]["outcome"] == "match" for k in targets))
            misses.append({k for k, t in rows.items() if t["runs"]["simplify"]["outcome"] == "timeout"
                           and t["runs"]["bitwuzla"]["outcome"] == "match"})
        self.assertEqual(len(misses[0] & misses[1]), 13)
        self.assertTrue(misses[0] & misses[1] <= {c["sha256"] for c in selection("others", True)})

    def test_repeat(self):
        case, = [c for c in selection("neighbors") if c["path"].endswith("/ext_con_024_064_0512.smt2")]
        key = case["sha256"]
        for host in PROTOCOL["hosts"]:
            data = report(f"repeat-{host}")
            focus = report(f"focus-{host}")
            self.assertEqual((data["host"], data["control"], data["sources"]), (host, WORDS, focus["sources"]))
            self.assertEqual(data["tools"], {k: focus["tools"][k] for k in MODES})
            self.assertEqual(set(data["rows"]), {key})
            trials = data["rows"][key]
            self.assertEqual(len(trials), 6)
            query = report(f"wide-{host}")["rows"][key]["query"]
            for j, trial in enumerate(trials):
                self.assertEqual(trial["query"], query)
                check_row(case, trial, MODES[::-1] if j % 2 else MODES)
                self.assertTrue(all(r["outcome"] == "match" for r in trial["runs"].values()))
            proofs = data["proofs"]
            self.assertTrue(all(proofs[n][0] == "drat-trim" for n in MODES))
            self.assertEqual(proofs["before"][3:], proofs["after"][3:])
