"""Offline coverage and provenance checks for the register split."""
import hashlib
import json
from pathlib import Path
import unittest

import certify_pcregs
import check_pcregs
from fetch import digest
from holdout_verify import CHECKER_SOURCE
from release import files
from timed import MAC
from word_study import RESULTS


def report(label):
    return json.loads((RESULTS / f"register-1-{label}.json").read_text())


class RegisterTests(unittest.TestCase):
    def test_source(self):
        data = report("source")
        item, = [r for r in files() if "pcregs-unrolled" in r["path"]]
        self.assertEqual((data["original"], data["query"]), (item["sha256"], item["query"]))
        self.assertEqual(data["runner"], digest(Path(check_pcregs.__file__)))
        for tool in ("bitwuzla", "z3"):
            self.assertEqual(data["tools"][tool], MAC[tool])
        self.assertEqual(set(data["rows"]), set(map(str, range(32))))
        self.assertEqual(len({r["query"] for r in data["rows"].values()}), 32)
        for key, row in data["rows"].items():
            pin = f"(assert (= |UNROLL#21592| #b{int(key):05b}))\n".encode()
            self.assertEqual(check_pcregs.pin(int(key)), pin)
            self.assertRegex(row["query"], "^[a-f0-9]{64}$")
            for tool in ("bitwuzla", "simplify"):
                reply, cost = row[tool]
                self.assertEqual(reply, "unsat")
                self.assertTrue(0 < cost <= data["wall_s"])
        self.assertEqual(set(data["controls"]), {"21509", "21519", "21541"})
        for row in data["controls"].values():
            self.assertEqual((row["reply"], row["inputs"]), ("sat", 3436))
            self.assertTrue(0 < row["replay_s"] <= data["wall_s"])
            self.assertTrue(0 < row["wall_s"] <= data["wall_s"])
            for key in ("fixed", "query"):
                self.assertRegex(row[key], "^[a-f0-9]{64}$")

    def test_proofs(self):
        data = report("proofs")
        source = report("source")
        self.assertEqual(data["runner"], digest(Path(certify_pcregs.__file__)))
        self.assertEqual(data["checker_source"], CHECKER_SOURCE)
        self.assertTrue(data["invalid_rejected"])
        self.assertEqual((data["original"], data["sources"]), (source["original"], source["sources"]))
        prior = json.loads((RESULTS / "loops-1-dimacs.json").read_text())
        current = json.loads((RESULTS / "border-1-dimacs.json").read_text())
        self.assertEqual(prior["rows"][data["original"]], [data["before"], data["after"]])
        self.assertEqual(current["rows"][data["original"]], [data["after"]] * 2)
        self.assertNotEqual(data["before"], data["after"])
        self.assertEqual((data["variables"], data["clauses"]), (296112, 935916))
        self.assertEqual((data["serial"], data["first"]), (3263, 276398))
        self.assertEqual(set(data["rows"]), set(source["rows"]))
        for field in ("cnf", "drat"):
            self.assertEqual(len({r[field] for r in data["rows"].values()}), 32)
        for key, row in data["rows"].items():
            self.assertEqual(row["units"], certify_pcregs.units(data["first"], int(key)))
            self.assertEqual([abs(x) for x in row["units"]], list(range(276398, 276403)))
            self.assertEqual(sum(1 << i for i, u in enumerate(row["units"]) if u > 0), int(key))
            self.assertEqual(row["verifier"], "drat-trim")
            self.assertGreater(row["bytes"], 0)
            for field in ("produce_s", "check_s"):
                self.assertTrue(0 < row[field] <= data["wall_s"])
            for field in ("cnf", "drat"):
                self.assertRegex(row[field], "^[a-f0-9]{64}$")

    def test_cached_queries(self):
        # The reports ship without the source archive. Where the cache
        # exists, independently reconstruct every pinned source query.
        if not (check_pcregs.ROOT / (report("source")["original"] + ".smt2")).exists():
            self.skipTest("optional holdout-2 cache absent")
        _, _, base = check_pcregs.original()
        for key, row in report("source")["rows"].items():
            query = base + check_pcregs.pin(int(key)) + b"(check-sat)\n"
            self.assertEqual(hashlib.sha256(query).hexdigest(), row["query"])
