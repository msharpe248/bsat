"""Shared checks for development comparisons on retired SMT samples."""
import json
from pathlib import Path

import calysto_pair
import cutoff_pair
from holdout import MANIFEST, validate
from calysto_study import cases
from fetch import REFERENCES, digest
from growth_study import order
from release import THIRD, check_row, files
from retired_study import groups
import timed_pair
from word_study import selection


class CalystoChecks:
    """Assertions used by the per-study unittest classes."""

    def check_pair_rows(self, pair, previous, *, protocol=THIRD, changed_cnf=(), changed_models=()):
        pins = json.loads(REFERENCES.read_text())
        for key in ("manifest", "cores", "limit_s", "address_space"):
            self.assertEqual(pair[key], protocol[key])
        for name in ("bitwuzla", "z3"):
            self.assertEqual(pair["tools"][name], pins[name]["binary_sha256"])
        items = files(protocol)
        self.assertEqual(list(pair["rows"]), [c["sha256"] for c in items])
        for i, item in enumerate(items):
            trials = pair["rows"][item["sha256"]]
            self.assertEqual(len(trials), 6)
            for j, row in enumerate(trials):
                check_row(item, row, calysto_pair.order(i, j))
                runs = row["runs"]
                self.assertTrue(all(r["outcome"] == "match" for r in runs.values()))
                # check_row independently requires a successful replay for each SAT model.
                if item["sha256"] in changed_models:
                    self.assertEqual(item["expected"], "sat")
                    self.assertNotEqual(runs["before"]["assignment"], runs["after"]["assignment"])
                else:
                    self.assertEqual(runs["before"].get("assignment"), runs["after"].get("assignment"))
        self.assertEqual(set(pair["proofs"]), {c["sha256"] for c in items if c["expected"] == "unsat"})
        for key, proof in pair["proofs"].items():
            self.assertEqual(proof[0], "drat-trim")
            self.assertEqual(len(proof), 5)
            self.assertTrue(all(0 < t <= protocol["proof_s"] for t in proof[1:3]))
            for value in proof[3:]:
                self.assertRegex(value, r"^[a-f0-9]{64}$")
            if key in changed_cnf:
                self.assertNotEqual(proof[3], previous["proofs"][key][3])
            else:
                self.assertEqual(proof[3:], previous["proofs"][key][3:])

    def check_retry_rows(self, data, pair, host, modes):
        self.assertEqual(data["tools"]["z3"], pair["tools"]["z3"])
        self.assertEqual((data["host"], data["cores"]), (host, THIRD["cores"]))
        self.assertEqual(list(data["rows"]), [c["sha256"] for c in cases()])
        for i, item in enumerate(cases()):
            key = item["sha256"]
            trials = data["rows"][key]
            self.assertEqual(len(trials), 6)
            for j, row in enumerate(trials):
                check_row(item, row, order(i, j, modes))
                for run in row["runs"].values():
                    self.assertEqual(run["outcome"], "match")
                    self.assertGreater(run["checkpoint_s"], 0)
                    self.assertEqual(run.get("assignment"), pair["rows"][key][j]["runs"]["after"].get("assignment"))

    def check_wide_rows(self, data, pair, bsat, ref):
        tracked = set(groups()) | {c["sha256"] for stage in (False, True, "gates", "loops", "residual", "border")
                                   for c in selection("focus", stage)}
        self.assertEqual(len(tracked), 130)
        for key in ("host", "sources", "cores", "backend"):
            self.assertEqual(data[key], pair[key])
        self.assertEqual(data["runner"], digest(Path(timed_pair.__file__)))
        self.assertEqual(data["tools"]["simplify"], pair["tools"]["after"])
        totals = timed_pair.summarize(data)
        for name, count in (("simplify", bsat), ("bitwuzla", ref)):
            self.assertEqual((totals[name]["match"], totals[name]["timeout"]), (count, 1024 - count))

        self.assertTrue(tracked <= self.solved(data))

    @staticmethod
    def solved(wide):
        return {k for k, row in wide["rows"].items() if row["runs"]["simplify"]["outcome"] == "match"}

    def check_cutoff_rows(self, data, pair, pair_path, wide, indices, counts):
        items = validate(json.loads(MANIFEST.read_text()))
        self.assertEqual(len(counts), len(indices))
        self.assertEqual(data["pair"], digest(pair_path))
        self.assertEqual(data["runner"], digest(Path(cutoff_pair.__file__)))
        self.assertEqual(data["manifest"], digest(MANIFEST))
        for key in ("host", "cores", "limit_s", "backend"):
            self.assertEqual(data[key], pair[key])
        for name in ("before", "after", "z3"):
            self.assertEqual(data["tools"][name], pair["tools"][name])
        self.assertEqual(data["indices"], indices)
        self.assertEqual(list(data["rows"]), [items[i]["sha256"] for i in data["indices"]])
        for i, expected in zip(data["indices"], counts):
            key = items[i]["sha256"]
            trials = data["rows"][key]
            self.assertEqual(len(trials), 2 * len(THIRD["cores"]))
            for j, row in enumerate(trials):
                check_row(items[i], row, cutoff_pair.order(j))
                self.assertEqual(row["query"], wide["rows"][key]["query"])
                self.assertTrue(all(t["outcome"] in ("match", "timeout") for t in row["runs"].values()))
            self.assertEqual(tuple(sum(t["runs"][n]["outcome"] == "match" for t in trials)
                                   for n in ("before", "after")), expected)
