"""Offline checks for the word-level rules, including the neighboring cases."""
from collections import Counter
import json
import unittest

from external_run import check as external_check
from fetch import REFERENCES, digest
from release import PROTOCOL, check_row, files
from word_study import BASE, MODES, RESULTS, selection


def report(label):
    return json.loads((RESULTS / f"words-1-{label}.json").read_text())


class WordTests(unittest.TestCase):
    def test_scope(self):
        data = report("dimacs")
        self.assertEqual(data["control"], BASE)
        groups = [selection(g) for g in ("focus", "neighbors", "others")] + [files()]
        self.assertEqual([len(g) for g in groups], [11, 150, 17, 41])
        self.assertEqual(list(data["rows"]), [c["sha256"] for g in groups for c in g])
        changed = {k for k, (a, b) in data["rows"].items() if a != b}
        self.assertEqual(changed.intersection(c["sha256"] for c in groups[0]),
                         {c["sha256"] for c in groups[0] if c["expected"] == "unsat"})
        self.assertEqual(len(changed), 34)
        self.assertFalse(changed.intersection(c["sha256"] for g in groups[2:] for c in g))

    def test_profiles(self):
        for host in PROTOCOL["hosts"]:
            data = report(f"profile-{host}")
            self.assertEqual((data["host"], data["sources"], data["search_ms"]), (host, BASE, 2000))
            self.assertEqual(list(data["rows"]), [c["sha256"] for c in selection("focus")])
            for case, row in zip(selection("focus"), data["rows"].values()):
                self.assertIn(row["reply"], (case["expected"], "unknown"))
                costs = [row[k] for k in ("frontend_s", "lower_s", "submit_s", "solve_s")]
                self.assertTrue(min(costs) >= 0 and sum(costs) <= row["cpu_s"] + 0.001)
                self.assertGreater(row["solve_s"], 1)

    def test_pairs(self):
        for host in PROTOCOL["hosts"]:
            old = json.loads((RESULTS / f"clique-1-wide-{host}.json").read_text())
            totals = {"focus": (0, 22), "neighbors": (284, 286),
                      "others": (0, 0) if host == "ai01" else (3, 2)}
            for group, expected in totals.items():
                data = report(f"{group}-{host}")
                self.assertEqual((data["host"], data["group"], data["sources"], data["control"]),
                                 (host, group, report("dimacs")["sources"], BASE))
                for key in ("manifest", "cores", "limit_s", "address_space"):
                    self.assertEqual(data[key], old[key])
                self.assertEqual(data["tools"]["z3"], json.loads(REFERENCES.read_text())["z3"]["binary_sha256"])
                self.assertEqual(data["tools"], report(f"focus-{host}")["tools"])
                items = selection(group)
                self.assertEqual(list(data["rows"]), [c["sha256"] for c in items])
                matched, proofs = Counter(), set()
                for i, (case, trials) in enumerate(zip(items, data["rows"].values())):
                    key = case["sha256"]
                    self.assertEqual(len(trials), 2)
                    for j, trial in enumerate(trials):
                        self.assertEqual(trial["query"], old["rows"][key]["query"])
                        check_row(case, trial, MODES[::-1] if (i+j) % 2 else MODES)
                        for name, run in trial["runs"].items():
                            self.assertIn(run["outcome"], ("match", "timeout"))
                            if run["outcome"] == "match":
                                matched[name] += 1
                                if name == "after" and case["expected"] == "unsat":
                                    proofs.add(key)
                self.assertEqual(tuple(matched[n] for n in MODES), expected)
                self.assertEqual(set(data["proofs"]), proofs)
                for status, production, verification, cnf, proof in data["proofs"].values():
                    self.assertEqual(status, "drat-trim")
                    self.assertTrue(0 <= production <= 60 and 0 <= verification <= 60)
                    for value in (cnf, proof):
                        self.assertRegex(value, "^[0-9a-f]{64}$")

    def test_development(self):
        for host in PROTOCOL["hosts"]:
            dev = report(f"dev-{host}")
            external_check(dev)
            self.assertEqual(dev["sources"], report("dimacs")["sources"])
            for label, reply, count in (("models", "sat", 188), ("proofs", "unsat", 322)):
                evidence = report(f"{label}-{host}")
                self.assertEqual(evidence["candidate"], digest(RESULTS / f"words-1-dev-{host}.json"))
                keys = {k for k, r in dev["rows"].items() if r["simplify"][:2] == ["match", reply]}
                self.assertEqual(len(keys), count)
                self.assertEqual(set(evidence["rows"]), keys)
                for row in evidence["rows"].values():
                    if label == "models":
                        self.assertIn(row[0], ("z3", "bitwuzla", "cvc5"))
                    self.assertRegex(row[-1], "^[0-9a-f]{64}$")

    def test_wide(self):
        from retired_study import groups
        from timed_pair import summarize
        targets = set(groups()) | {c["sha256"] for c in selection("focus")}
        self.assertEqual(len(targets), 109)
        misses = []
        for host, candidate, reference in (("ai01", 595, 501), ("ai02", 607, 521)):
            data = report(f"wide-{host}")
            self.assertEqual((data["host"], data["sources"]), (host, report("dimacs")["sources"]))
            self.assertEqual(data["tools"]["simplify"], report(f"focus-{host}")["tools"]["after"])
            totals = summarize(data)
            for name, count in (("simplify", candidate), ("bitwuzla", reference)):
                self.assertEqual(totals[name]["match"], count)
                self.assertEqual(totals[name]["timeout"], 1024 - count)
            rows = data["rows"]
            self.assertTrue(all(rows[k]["runs"]["simplify"]["outcome"] == "match" for k in targets))
            misses.append({k for k, t in rows.items() if t["runs"]["simplify"]["outcome"] == "timeout"
                           and t["runs"]["bitwuzla"]["outcome"] == "match"})
        self.assertEqual(len(misses[0] & misses[1]), 19)
        self.assertTrue({c["sha256"] for c in selection("others")} <= misses[0] & misses[1])

    def test_repeat(self):
        case, = [c for c in selection("others") if c["path"].endswith("/smulov3bw0512.smt2")]
        key = case["sha256"]
        for host in PROTOCOL["hosts"]:
            data = report(f"repeat-{host}")
            pairs = report(f"others-{host}")
            self.assertEqual((data["host"], data["control"], data["sources"]), (host, BASE, pairs["sources"]))
            self.assertEqual(data["tools"], {k: pairs["tools"][k] for k in MODES})
            self.assertEqual(set(data["rows"]), {key})
            trials = data["rows"][key]
            self.assertEqual(len(trials), 6)
            for j, trial in enumerate(trials):
                self.assertEqual(trial["query"], pairs["rows"][key][0]["query"])
                check_row(case, trial, MODES[::-1] if j % 2 else MODES)
                self.assertTrue(all(r["outcome"] == "match" for r in trial["runs"].values()))
            proofs = data["proofs"]
            self.assertTrue(all(proofs[k][0] == "drat-trim" for k in MODES))
            self.assertEqual(proofs["before"][3:], proofs["after"][3:])
            self.assertEqual([proofs[n][3] for n in MODES], report("dimacs")["repeat"][key])
