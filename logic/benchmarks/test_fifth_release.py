"""Validate the frozen fifth sample, its independent labels and its paired evidence."""
from collections import Counter
import json
from pathlib import Path
import unittest

import calysto_recheck
from check_release import RESULTS, audit, audit_host
from fetch import digest
import holdout5
from release import FIFTH, FOURTH, THIRD, check_row, files, score


class FifthReleaseTests(unittest.TestCase):
    def test_selection(self):
        items = files(FIFTH)
        self.assertEqual(Counter((x["family"], x["expected"]) for x in items),
                         {("FuzzSMT", "sat"): 10, ("FuzzSMT", "unsat"): 10,
                          ("SMTInterpol", "sat"): 6, ("SMTInterpol", "unsat"): 3})
        self.assertEqual({k for k in FOURTH if FOURTH[k] != FIFTH[k]},
                         {"suite", "manifest", "sources", "strata", "selector"})
        self.assertEqual(FIFTH["strata"], ["FuzzSMT", "SMTInterpol"])
        for field in ("sha256", "query", "normalized", "original"):
            spec = json.loads(holdout5.MANIFEST.read_text())
            spec["files"][0][field] = files(FOURTH)[0]["sha256"]
            with self.assertRaises(ValueError):
                holdout5.validate(spec)
        spec = json.loads(holdout5.MANIFEST.read_text())
        next(x for x in spec["files"] if "gold" in x)["gold"] = "0"*64
        with self.assertRaises(ValueError):
            holdout5.validate(spec)
        self.assertIsNone(holdout5.project("SMTInterpolTest/test/bv/../bvadd01.smt2"))

    def test_gold_and_suffix(self):
        path = "tests/regress/coverage/random/QF_BV/abcd0123.smt2"
        prefix = b"(set-info :source |fuzzsmt|)(set-info :status unknown)(set-logic QF_BV)"
        query = b"(assert true)(check-sat)"
        request = b'(set-option :regular-output-channel "/dev/null")(get-model)'
        self.assertEqual(holdout5.convert(path, prefix + query + request, b"sat\n"),
                         ("sat", b"(set-logic QF_BV)\n(assert true)\n(check-sat)\n"))
        for gold in (None, b"unknown", b"sat\nunsat"):
            with self.assertRaises(ValueError):
                holdout5.convert(path, prefix + query, gold)
        for bad in (prefix + query + query, prefix + request + query, prefix + query + b"(assert false)",
                    prefix.replace(b"unknown", b"sat") + query):
            with self.assertRaises(ValueError):
                holdout5.convert(path, bad, b"sat\n")

    def test_arithmetic_oracles(self):
        for stem, identity in holdout5.IDENTITIES.items():
            self.assertEqual(holdout5.arithmetic(stem, [f"(assert (not {identity}))"]), "unsat")
            with self.assertRaises(ValueError):
                holdout5.arithmetic(stem, [f"(assert {identity})"])
        for stem in holdout5.OVERFLOW:
            signed = stem[2] == "s"
            # Signed four-bit values occupy [-8, 7]. Check the entire truth table.
            assertions = []
            for a in range(16):
                for b in range(16):
                    x, y = (v - 16 if signed and v >= 8 else v for v in (a, b))
                    z = {"add": x+y, "sub": x-y, "mul": x*y}[stem[3:6]]
                    fits = (-8 <= z <= 7) if signed else (0 <= z <= 15)
                    term = f"({stem[:-2]} (_ bv{a} 4) (_ bv{b} 4))"
                    assertions.append(f"(assert (not {term}))" if fits else f"(assert {term})")
            self.assertEqual(holdout5.arithmetic(stem, assertions), "sat")
            with self.assertRaises(ValueError):
                holdout5.arithmetic(stem, [assertions[0].replace("(not ", "").removesuffix(")")])

    def test_core_balance(self):
        jobs = calysto_recheck.schedule()
        seen = Counter()
        n = len(FIFTH["cores"])
        for i, job in enumerate(jobs):
            if job is None:
                continue
            case, slot = job
            self.assertEqual(slot % n, i % n)
            seen[case["sha256"], i % n, calysto_recheck.order(slot)[0]] += 1
        self.assertEqual(len(seen), 240)
        self.assertEqual(set(seen.values()), {1})

    def test_original_comparison(self):
        result = audit(protocol=FIFTH)
        self.assertFalse(result["both_hosts_pass"])
        self.assertEqual(result["consistent_pairwise_wins"]["simplify"], [])
        self.assertEqual(len(result["consistent_pairwise_wins"]["bitwuzla"]), 9)
        for host, data in result["hosts"].items():
            self.assertEqual(data["timing_gates"], {"all": False, "FuzzSMT": False, "SMTInterpol": True})
            self.assertEqual(data["proofs"], {"drat-trim": 13})
            self.assertEqual(Counter(tuple(r[2:]) for r in data["failures"]), {("simplify", "unsupported"): 45})
            for name, expected in zip(FIFTH["tools"], (90, 100, 145, 95, 140)):
                counts = data["groups"]["all"][name]
                self.assertEqual((counts["match"], counts["trials"]), (expected, 145))
            self.assertEqual(data["groups"]["SMTInterpol"]["simplify"]["match"], 45)
            self.assertEqual(data["groups"]["FuzzSMT"]["simplify"]["unsupported"], 45)
            self.assertEqual(data["groups"]["FuzzSMT"]["cvc5"]["input_error"], 45)

    def test_corruption(self):
        data = json.loads((RESULTS / "holdout-5-ai01.json").read_text())
        with self.assertRaises(ValueError):
            audit_host("ai01", RESULTS / "timed-4-ai02.json", data, protocol=FIFTH)
        key = next(iter(data["proofs"]))
        proof = data["proofs"].pop(key)
        with self.assertRaises(ValueError):
            score(data, protocol=FIFTH)
        data["proofs"][key] = proof
        run = next(row[0]["runs"]["simplify"] for row in data["rows"].values()
                   if "replay" in row[0]["runs"]["simplify"])
        run["replay"]["outcome"] = "disagreement"
        with self.assertRaises(ValueError):
            score(data, protocol=FIFTH)

    def test_calysto(self):
        for host in FIFTH["hosts"]:
            data = json.loads((RESULTS / f"gray-1-recheck-{host}.json").read_text())
            baseline = json.loads((RESULTS / f"holdout-5-{host}.json").read_text())
            self.assertEqual(data["runner"], digest(Path(calysto_recheck.__file__)))
            self.assertEqual(data["host"], host)
            self.assertEqual(data["sources"], FIFTH["sources"])
            self.assertEqual(data["control"], calysto_recheck.BASE)
            self.assertEqual(data["manifest"], THIRD["manifest"])
            self.assertEqual(data["backend"], baseline["backend"])
            self.assertEqual(data["tools"]["after"], baseline["tools"]["simplify"])
            self.assertEqual(data["tools"]["z3"], baseline["tools"]["z3"])
            for k in ("cores", "limit_s", "address_space"):
                self.assertEqual(data[k], FIFTH[k])
            items = calysto_recheck.cases()
            self.assertEqual(list(data["rows"]), [item["sha256"] for item in items])
            for case, trials in zip(items, data["rows"].values()):
                self.assertEqual(len(trials), 12)
                for i, row in enumerate(trials):
                    check_row(case, row, calysto_recheck.order(i))
                    self.assertTrue(all(r["outcome"] == "match" for r in row["runs"].values()))

    def test_unused_labels(self):
        from plain_names import plain
        original = b"(assert (! (! true :named term2) :named term3)) ; term2"
        result, count = plain(original)
        self.assertEqual(count, 2)
        self.assertEqual(len(result), len(original))
        self.assertEqual(result.split(), [b"(assert", b"true", b")", b";", b"term2"])
        for suffix in (b"(assert term2)", b"(assert |term2|)", b"(assert (! false :named term3))"):
            with self.assertRaises(ValueError):
                plain(original + b"\n" + suffix)
        with self.assertRaises(ValueError):
            plain(b"(assert (! true :named term3 :other a))")

    def test_compatibility(self):
        import label_recheck
        import plain_names
        import timed
        items = files(FIFTH)
        original_inputs = None
        for host in FIFTH["hosts"]:
            path = RESULTS / f"holdout-5-{host}.json"
            base = json.loads(path.read_text())
            plain = json.loads((RESULTS / f"plain-1-{host}.json").read_text())
            expanded = json.loads((RESULTS / f"labels-1-{host}.json").read_text())
            for data, module in ((plain, plain_names), (expanded, label_recheck)):
                self.assertEqual(data["evaluation"], digest(path))
                self.assertEqual(data["runner"], digest(Path(module.__file__)))
                self.assertEqual(data["host"], host)
                self.assertEqual(data["backend"], base["backend"])
                for k in ("cores", "limit_s", "address_space"):
                    self.assertEqual(data[k], FIFTH[k])
                for k in ("bitwuzla", "z3"):
                    self.assertEqual(data["tools"][k], base["tools"][k])
            self.assertEqual(plain["tools"], base["tools"])
            self.assertEqual(expanded["sources"], label_recheck.SOURCE)
            self.assertEqual(expanded["checker"], base["checker"])
            self.assertEqual(expanded["tools"]["strict"], expanded["tools"]["expanded"])
            self.assertEqual(list(expanded["rows"]), list(base["rows"]))
            self.assertEqual(set(expanded["proofs"]), set(base["proofs"]))
            for key, proof in expanded["proofs"].items():
                self.assertEqual(proof[0], "drat-trim")
                self.assertTrue(all(0 <= t <= FIFTH["proof_s"] for t in proof[1:3]))
                self.assertEqual(proof[3:], base["proofs"][key][3:])
            changed = [c for c in items if base["rows"][c["sha256"]][0]["runs"]["simplify"]["outcome"] == "unsupported"]
            self.assertEqual(len(changed), 9)
            self.assertEqual(list(plain["rows"]), [c["sha256"] for c in changed])
            self.assertEqual(list(plain["inputs"]), list(plain["rows"]))
            self.assertEqual(sum(c["removed"] for c in plain["inputs"].values()), 857)
            if original_inputs is not None:
                self.assertEqual(plain["inputs"], original_inputs)
            original_inputs = plain["inputs"]
            for i, case in enumerate(changed):
                key = case["sha256"]
                self.assertEqual(case["expected"], "sat")
                meta = plain["inputs"][key]
                self.assertNotEqual(meta["query"], case["query"])
                self.assertEqual(len(plain["rows"][key]), 5)
                for j, row in enumerate(plain["rows"][key]):
                    check_row(dict(case, **meta), row, timed.order(i, len(FIFTH["cores"]), j))
                    self.assertTrue(all(r["outcome"] == "match" for r in row["runs"].values()))
            for i, case in enumerate(items):
                key = case["sha256"]
                self.assertEqual(len(expanded["rows"][key]), 6)
                for j, row in enumerate(expanded["rows"][key]):
                    check_row(case, row, label_recheck.order(i, j))
                    runs = row["runs"]
                    self.assertEqual(runs["expanded"]["outcome"], "match")
                    self.assertEqual(runs["bitwuzla"]["outcome"], "match")
                    if key in plain["inputs"]:
                        self.assertEqual(runs["strict"]["outcome"], "unsupported")
                        self.assertIn("enclosing let", runs["strict"]["diagnostic"])
                        self.assertEqual(runs["expanded"]["assignment"],
                                         plain["rows"][key][0]["runs"]["simplify"]["assignment"])
                    else:
                        self.assertEqual(runs["strict"]["outcome"], "match")

    def test_divider_counts(self):
        import label_counts
        data = json.loads((RESULTS / "labels-1-counts.json").read_text())
        self.assertEqual(data["sources"], label_counts.SOURCE)
        self.assertEqual(data["runner"], digest(Path(label_counts.__file__)))
        self.assertEqual(data["manifest"], FIFTH["manifest"])
        self.assertEqual(data["fields"], ["operand_width", "clauses"])
        self.assertEqual(list(data["rows"]), [c["sha256"] for c in files(FIFTH)])
        largest = {}
        for case in files(FIFTH):
            row = data["rows"][case["sha256"]]
            division = sum(n for _, n in row["dividers"])
            self.assertTrue(all(w > 0 and n >= 0 for w, n in row["dividers"]))
            self.assertLessEqual(division, row["clauses"])
            if row["clauses"] > 100000:
                largest[Path(case["path"]).stem] = (row["clauses"], division)
        self.assertEqual(largest, {"7b6e4602": (1552586, 1411943), "d4af409b": (1339371, 1286449)})
