"""Common offline checks for alternating word studies and the external suite."""
from collections import Counter
import json

from external_run import check as external_check
from fetch import digest
from release import PROTOCOL, check_row
from word_study import MODES, RESULTS, STUDIES, selection


class StudyChecks:
    def report(self, label):
        return json.loads((RESULTS / f"{self.stage}-1-{label}.json").read_text())

    def check_pairs(self, host, label, group, expected):
        data = self.report(f"{label}-{host}")
        prev, control, _ = STUDIES[self.stage]
        prior = json.loads((RESULTS / f"{prev}-1-wide-{host}.json").read_text())
        self.assertEqual((data["host"], data["group"], data["control"]), (host, group, control))
        for key in ("manifest", "limit_s", "address_space", "cores"):
            self.assertEqual(data[key], prior[key])
        self.assertEqual(data["tools"]["z3"], prior["tools"]["z3"])
        cases = selection(group, self.stage)
        self.assertEqual(list(data["rows"]), [c["sha256"] for c in cases])
        totals, proofs = Counter(), set()
        for i, case in enumerate(cases):
            key = case["sha256"]
            pair = data["rows"][key]
            self.assertEqual(len(pair), 2)
            for j, trial in enumerate(pair):
                self.assertEqual(trial["query"], prior["rows"][key]["query"])
                check_row(case, trial, MODES[::-1] if (i+j) % 2 else MODES)
                for mode, run in trial["runs"].items():
                    self.assertIn(run["outcome"], ("match", "timeout"))
                    if run["outcome"] == "match":
                        totals[mode] += 1
                        if mode == "after" and case["expected"] == "unsat":
                            proofs.add(key)
        self.assertEqual(tuple(totals[n] for n in MODES), expected)
        self.assertEqual(set(data["proofs"]), proofs)
        for status, produce, check, cnf, drat in data["proofs"].values():
            self.assertEqual(status, "drat-trim")
            self.assertTrue(0 <= produce <= 60 and 0 <= check <= 60)
            for value in (cnf, drat):
                self.assertRegex(value, "^[0-9a-f]{64}$")
        return data

    def test_development(self):
        for host in PROTOCOL["hosts"]:
            dev = self.report(f"dev-{host}")
            external_check(dev)
            self.assertEqual(dev["sources"], self.report("dimacs")["sources"])
            for label, reply, count in (("models", "sat", 188), ("proofs", "unsat", 322)):
                evidence = self.report(f"{label}-{host}")
                self.assertEqual(evidence["candidate"], digest(RESULTS / f"{self.stage}-1-dev-{host}.json"))
                keys = {k for k, r in dev["rows"].items() if r["simplify"][:2] == ["match", reply]}
                self.assertEqual(len(keys), count)
                self.assertEqual(set(evidence["rows"]), keys)
                for row in evidence["rows"].values():
                    if label == "models":
                        self.assertIn(row[0], ("z3", "bitwuzla", "cvc5"))
                    self.assertRegex(row[-1], "^[0-9a-f]{64}$")
