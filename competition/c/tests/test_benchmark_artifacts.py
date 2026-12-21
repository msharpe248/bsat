import csv
import gzip
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import hashlib
from benchmark import digest, worker
from validate import checker_verified


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from suite_runner import run_one, checker_verified as wide_verified
from acceptance_gate import checker_verified as gate_verified
import compare_pinned
import pass_work
import search_gaps
import structure_work
import schur_work
import loss_controls
import logistics_work
import factor_selection
import proof_gap
import clause_quality
import block_diagnostics
import entry_panel
import entry_recheck
import separate_panel
import scheduling_panel
import packing_fallback
import timetable_panel
import unsat_search
import matrix_work
import entry_work
import tuning_work
import reflect_work
import grid_work
import propagation
import input_work
import color_proofs
import schur_trace
import fetch_corpora
import suite_runner


class CompetitionEvidenceTests(unittest.TestCase):
    root = Path(__file__).resolve().parents[1] / 'benchmark_results'

    def load(self, name):
        return json.loads((self.root / name).read_text())

    def sha(self, name):
        return hashlib.sha256((self.root / name).read_bytes()).hexdigest()

    def test_packaged_entry_comparisons(self):
        verdicts = {}
        wrappers = set()
        builds = {}
        runs = [(host, limit) for host in ("ai01", "ai02") for limit in (10, 60)]
        for host, limit in runs:
            prefix = "package-60" if limit == 60 else "package"
            with gzip.open(self.root / "cdcl" / f"{prefix}-{host}.json.gz", "rt") as fp:
                panel = json.load(fp)
            self.assertEqual((panel["host"], panel["limit"]), (host, limit))
            self.assertEqual(builds.setdefault(host, panel["hashes"]), panel["hashes"])
            self.assertEqual(panel["hashes"]["archive"],
                             "cf542df6cfcab428cd0a4c28df3007680241e4368bc4c35b2cb4be216a3f7ef1")
            wrappers.add(panel["hashes"]["wrapper"])
            for index, status in entry_panel.validate(panel).items():
                self.assertEqual(verdicts.setdefault(index, status), status)
            if limit == 60:
                bad = dict(panel["rows"][0], proof_bytes=-1)
                with self.assertRaisesRegex(ValueError, "invalid proof"):
                    entry_panel.validate(dict(panel, rows=[bad] + panel["rows"][1:]))
            with self.assertRaisesRegex(ValueError, "missing runs"):
                entry_panel.validate(dict(panel, rows=panel["rows"][:-1]))
            next(r for r in panel["rows"] if r["status"] == "UNSAT")["proof_checked"] = False
            with self.assertRaisesRegex(ValueError, "invalid run"):
                entry_panel.validate(panel)
        self.assertEqual(len(wrappers), 1)

    def test_packing_fallback_keeps_answers_across_orders(self):
        base = self.root / "cdcl"
        answers = {}
        for label, seed, permutation in (("", 1, 0), ("-reordered", 1, 10080),
                                         ("-ai01", 2135, 0), ("-ai02", 2135, 10080),
                                         ("-focus-ai01", 2136, 0), ("-focus-ai02", 2136, 11080)):
            with gzip.open(base / f"packing-fallback{label}.json.gz", "rt") as fp:
                data = json.load(fp)
            group = "focus" if label.startswith("-focus") else "baseline"
            self.assertEqual(data.get("group", "baseline"), group)
            self.assertEqual((data["seed"], data.get("permutation", 0)), (seed, permutation))
            if "-ai" in label:
                with gzip.open(base / f"package-{label[-4:]}.json.gz", "rt") as fp:
                    hashes = json.load(fp)["hashes"]
                self.assertEqual(data["binary"], hashes["entry"])
                self.assertEqual(data["checker"], hashes["checker"])
            for index, status in packing_fallback.validate(data).items():
                self.assertEqual(answers.setdefault((group, index), status), status)
            data["rows"].reverse()
            with self.assertRaisesRegex(ValueError, "unexpected schedule"):
                packing_fallback.validate(data)

    def test_satlib_entry_checks(self):
        with gzip.open(self.root / "cdcl" / "entry-satlib.json.gz", "rt") as fp:
            data = json.load(fp)
        self.assertEqual(data["package"],
                         "4d3c7723a4468c98982f61230f282fa4022ac46c63e8832163e62b13ef8ce3a9")
        rows = data["runs"]
        self.assertEqual(len(rows), 511)
        self.assertEqual(len({r["sha256"] for r in rows}), len(rows))
        self.assertEqual(len({r["path"] for r in rows}), len(rows))
        self.assertEqual(sum(r["verified"] for r in rows), 507)
        self.assertEqual(sum(r["proof_checked"] for r in rows), 164)
        for r in rows:
            self.assertRegex(r["sha256"], r"^[0-9a-f]{64}$")
            self.assertFalse(Path(r["path"]).is_absolute())
            self.assertIn(r["status"], ("SAT", "UNSAT", "UNKNOWN"))
            self.assertEqual(r["verified"], r["status"] != "UNKNOWN")
            self.assertEqual(r["proof_checked"], r["status"] == "UNSAT")
            self.assertEqual(r["timed_out"], not r["verified"])
            self.assertEqual(r["par2"], r["seconds"] if r["verified"] else 10)
            if not r["verified"]:
                self.assertEqual(r["family"], "gcp-large")

    def test_tabu_coloring_comparison(self):
        hashes = {}
        for host in ("ai01", "ai02"):
            with gzip.open(self.root / "cdcl" / f"tabu-{host}.json.gz", "rt") as fp:
                data = json.load(fp)
            self.assertEqual((data["host"], data["limit"]), (host, 5))
            self.assertEqual(data["archive"],
                             "b5285ffa6c3c224e810df54619fe2a86d0b19163ea1e84090f296b2768d81408")
            paths = sorted({r["path"] for r in data["rows"]})
            self.assertEqual(len(paths), 28)
            expected = set()
            for i, path in enumerate(paths):
                family = path.split("/")[0]
                self.assertEqual(family, "flat100-239" if i < 12 else
                                 "flat200-479" if i < 24 else "gcp-large")
                for seed in ((1, 2149, 2150) if family == "gcp-large" else (2149,)):
                    order = ("base", "tabu")
                    if (i + seed + int(host[-1])) % 2:
                        order = order[::-1]
                    for pos, mode in enumerate(order):
                        expected.add((path, seed, mode, pos, i % 4))
            for row in data["rows"]:
                path = row["path"]
                self.assertEqual(row["family"], path.split("/")[0])
                key = (path, row["seed"], row["solver"], row["position"], row["core"])
                self.assertIn(key, expected)
                expected.remove(key)
                self.assertRegex(row["sha256"], r"^[0-9a-f]{64}$")
                self.assertEqual(hashes.setdefault(path, row["sha256"]), row["sha256"])
                self.assertIn(row["status"], ("SAT", "UNKNOWN"))
                self.assertEqual(row["verified"], row["status"] == "SAT")
                self.assertEqual(row["timed_out"], not row["verified"])
                self.assertEqual(row["par2"], row["seconds"] if row["verified"] else 10)
            self.assertFalse(expected)
            for mode, solved in (("base", 24), ("tabu", 32)):
                rows = [r for r in data["rows"] if r["solver"] == mode]
                self.assertEqual(sum(r["verified"] for r in rows), solved)
                self.assertTrue(all(r["verified"] for r in rows if r["family"] != "gcp-large"))
        self.assertEqual(len(set(hashes.values())), 28)

    def test_matched_automatic_profiles(self):
        verdicts = {}
        for host, binary in (
            ("ai01", "ab0e6dbe851188cb3c95d7dc4278ae1b493404436ebe311c5b20c774b90b5936"),
            ("ai02", "8b81c5ef420314b317ec7e3cf7a6ca8454c070ce7de728ffec9d3c6aa8cc9eed"),
        ):
            with gzip.open(self.root / "cdcl" / f"profiles-60-{host}.json.gz", "rt") as fp:
                data = json.load(fp)
            self.assertEqual((data["host"], data["limit"], data["profiles"]), (host, 60, True))
            self.assertEqual(data["hashes"]["archive"],
                             "9d3f4fe0fef530b7b2fb59c72fd799be444190a4327a3a4ec5b89ca6af6c1ac1")
            self.assertEqual(data["hashes"]["entry"], binary)
            for i, status in entry_panel.validate(data).items():
                self.assertEqual(verdicts.setdefault(i, status), status)
            with self.assertRaisesRegex(ValueError, "build hashes"):
                entry_panel.validate(dict(data, profiles=False))
            data["rows"][0]["position"] ^= 1
            with self.assertRaisesRegex(ValueError, "wrong core or order"):
                entry_panel.validate(data)

    def test_selected_entry_matches_profile_gains(self):
        base = self.root / "cdcl"
        for host in ("ai01", "ai02"):
            with gzip.open(base / f"package-60-{host}.json.gz", "rt") as fp:
                original = json.load(fp)
            with gzip.open(base / f"selected-60-{host}.json.gz", "rt") as fp:
                selected = json.load(fp)
            self.assertEqual((selected["host"], selected["limit"]), (host, 60))
            self.assertEqual(selected["hashes"]["archive"],
                             "4d3c7723a4468c98982f61230f282fa4022ac46c63e8832163e62b13ef8ce3a9")
            for key in ("checker", "kissat"):
                self.assertEqual(selected["hashes"][key], original["hashes"][key])
            entry_panel.validate(selected)
            before = {(r["solver"], r["index"]): r["status"] for r in original["rows"]}
            after = {(r["solver"], r["index"]): r["status"] for r in selected["rows"]}
            self.assertEqual(before["entry", 7], "UNKNOWN")
            before["entry", 7] = "UNSAT"
            self.assertEqual(after, before)

    def test_separate_panels(self):
        base = self.root / "cdcl"
        manifest = self.load("cdcl/separate-inputs.json")
        self.assertEqual(self.sha("cdcl/separate-inputs.json"),
                         "c7f66200dd0160d8f0d9f42de198c21b22ad247eabb0c9a547126bece6d91e77")
        for key in ("name", "gbd", "sha256"):
            self.assertEqual(len({case[key] for case in manifest}), 35)
        verdicts = {}
        for host in ("ai01", "ai02"):
            with gzip.open(base / f"selected-60-{host}.json.gz", "rt") as fp:
                reference = json.load(fp)["hashes"]
            for name, count in (("mixed", 26), ("restart", 9)):
                with gzip.open(base / f"separate-{name}-{host}.json.gz", "rt") as fp:
                    data = json.load(fp)
                self.assertEqual((data["host"], data["panel"], data["limit"]), (host, name, 60))
                self.assertEqual(len(data["rows"]), 2*count)
                for key, value in reference.items():
                    if key != "kissat" or name == "mixed":
                        self.assertEqual(data["hashes"][key], value)
                for index, status in separate_panel.validate(data).items():
                    self.assertEqual(verdicts.setdefault(index, status), status)
                with self.assertRaisesRegex(ValueError, "incomplete panel"):
                    separate_panel.validate(dict(data, rows=data["rows"][:-1]))
                with self.assertRaisesRegex(ValueError, "unexpected job"):
                    separate_panel.validate(dict(data, host="ai01" if host == "ai02" else "ai02"))
                with self.assertRaisesRegex(ValueError, "wrong inputs"):
                    separate_panel.validate(dict(data, hashes=dict(data["hashes"], checker="")))

    def test_holdout_selection(self):
        cases = self.load("cdcl/holdout-inputs.json")
        self.assertEqual(self.sha("cdcl/holdout-inputs.json"),
                         "ce6caa643bbc451bd335749b25a2d432d14ea4f7b8fc0a1a59749815500a634d")
        self.assertEqual(len(cases), 24)
        self.assertEqual(len({r["family"] for r in cases}), 24)
        self.assertTrue(all(r["panel"] == "holdout" and r["size"] <= 4000000 for r in cases))
        previous = self.load("cdcl/separate-inputs.json")
        for path in (self.root.parent / "ai/results").glob("study-*.json"):
            study = json.loads(path.read_text())
            if isinstance(study, list):
                previous.extend(r for r in study if isinstance(r, dict))
        for key in ("name", "sha256", "gbd"):
            values = {case[key] for case in cases}
            self.assertEqual(len(values), 24)
            self.assertFalse(values.intersection(r.get(key) for r in previous))
        for host in ("ai01", "ai02"):
            jobs = separate_panel.batches(host, "holdout")
            self.assertEqual([len(batch) for batch in jobs], [6]*8)
            self.assertEqual({i for batch in jobs for i, *_ in batch}, set(range(24)))

    def test_adaptive_mixed_panel(self):
        for host in ("ai01", "ai02"):
            with gzip.open(self.root / f"cdcl/adaptive-60-{host}.json.gz", "rt") as fp:
                development = json.load(fp)
            with gzip.open(self.root / f"cdcl/selected-60-{host}.json.gz", "rt") as fp:
                packing = json.load(fp)
            self.assertEqual((development["host"], development["limit"]), (host, 60))
            entry_panel.validate(development)
            selected = {(r["index"], r["solver"]): r["status"] for r in packing["rows"]}
            self.assertEqual(selected[115, "entry"], "UNKNOWN")
            selected[115, "entry"] = "SAT"
            self.assertEqual({(r["index"], r["solver"]): r["status"]
                              for r in development["rows"]}, selected)
            with gzip.open(self.root / f"cdcl/separate-mixed-{host}.json.gz", "rt") as fp:
                before = json.load(fp)
            with gzip.open(self.root / f"cdcl/separate-adaptive-{host}.json.gz", "rt") as fp:
                after = json.load(fp)
            self.assertEqual((after["host"], after["panel"]), (host, "mixed"))
            self.assertEqual(development["hashes"],
                             {k: v for k, v in after["hashes"].items() if k != "manifest"})
            self.assertEqual(after["hashes"]["archive"],
                             "d18cea3ca0a9da653eb4158d5e57cbf98082c2bf6a132086928f805178327955")
            for key in ("kissat", "checker", "manifest"):
                self.assertEqual(before["hashes"][key], after["hashes"][key])
            verdicts = separate_panel.validate(before)
            for index, status in separate_panel.validate(after).items():
                self.assertEqual(verdicts.setdefault(index, status), status)
            changes = [(a["index"], a["status"], b["status"])
                       for a, b in zip(before["rows"], after["rows"])
                       if a["solver"] == "entry" and a["status"] != b["status"]]
            self.assertEqual(changes, [(3, "UNKNOWN", "SAT")])

    def test_adaptive_holdout(self):
        verdicts = {}
        for host, solves in (("ai01", 9), ("ai02", 10)):
            with gzip.open(self.root / f"cdcl/separate-holdout-{host}.json.gz", "rt") as fp:
                data = json.load(fp)
            with gzip.open(self.root / f"cdcl/adaptive-60-{host}.json.gz", "rt") as fp:
                development = json.load(fp)
            self.assertEqual((data["host"], data["panel"]), (host, "holdout"))
            self.assertEqual(development["hashes"],
                             {k: v for k, v in data["hashes"].items() if k != "manifest"})
            for index, status in separate_panel.validate(data).items():
                self.assertEqual(verdicts.setdefault(index, status), status)
            for mode, n in (("entry", solves), ("kissat", 12)):
                rows = [r for r in data["rows"] if r["solver"] == mode]
                self.assertEqual(sum(r["verified"] for r in rows), n)

    def test_linux_graph_budget(self):
        with gzip.open(self.root / "cdcl/adaptive-wide-macos.json.gz", "rt") as fp:
            mac = json.load(fp)
        graphs = {Path(r["path"]).name: r["sha256"] for r in mac["results"]["trial"]
                  if r["family"] == "gcp-large"}
        self.assertEqual(len(graphs), 4)
        for host in ("ai01", "ai02"):
            with gzip.open(self.root / f"cdcl/adaptive-graphs-{host}.json.gz", "rt") as fp:
                panel = json.load(fp)
            with gzip.open(self.root / f"cdcl/adaptive-60-{host}.json.gz", "rt") as fp:
                prior = json.load(fp)["hashes"]
            self.assertEqual((panel["host"], panel["limit"]), (host, 5))
            self.assertEqual(panel["hashes"]["archive"], mac["hashes"]["archive"])
            self.assertEqual(panel["hashes"]["base"], prior["entry"])
            for key in ("checker", "kissat", "wrapper"):
                self.assertEqual(panel["hashes"][key], prior[key])
            jobs = set()
            for i, name in enumerate(sorted(graphs)):
                order = ["base", "entry", "kissat"]
                offset = (i + int(host[-1])) % 3
                for pos, mode in enumerate(order[offset:] + order[:offset]):
                    jobs.add((i, pos, mode, name))
            for row in panel["rows"]:
                name, mode = row["path"], row["solver"]
                jobs.remove((row["core"], row["position"], mode, name))
                self.assertEqual(graphs[name], row["sha256"])
                case = dict(name=name, family="gcp-large")
                entry_panel.validate_result(dict(row, index=row["core"]), case, 5, {})
                solved = mode == "entry" or (mode == "base" and name in ("g125.18.cnf", "g250.15.cnf"))
                self.assertEqual(row["status"], "SAT" if solved else "UNKNOWN")
            self.assertFalse(jobs)

    def test_wide_budget_recheck(self):
        directory = self.root / "cdcl"
        verdicts = {}
        for host in ("ai01", "ai02"):
            with gzip.open(directory / f"adaptive-recheck-{host}.json.gz", "rt") as fp:
                data = json.load(fp)
            with gzip.open(directory / f"adaptive-graphs-{host}.json.gz", "rt") as fp:
                builds = json.load(fp)["hashes"]
            self.assertEqual(data["host"], host)
            self.assertEqual(data["hashes"], {k: builds[k] for k in ("entry", "archive", "wrapper", "checker")})
            self.assertEqual(len(data["rows"]), 74)
            changes = entry_recheck.compare(data, directory)
            packing = [("blockpuzzle_5x12_s6_free3.cnf.xz", "UNSAT", "UNKNOWN")]
            self.assertEqual(changes, {"development": packing if host == "ai01" else [],
                                       "mixed": [], "holdout": []})
            for row in data["rows"]:
                if row["verified"]:
                    key = row["panel"], row["index"]
                    self.assertEqual(verdicts.setdefault(key, row["status"]), row["status"])
            with self.assertRaisesRegex(ValueError, "incomplete"):
                entry_recheck.validate(dict(data, rows=data["rows"][1:]))
            with self.assertRaisesRegex(ValueError, "unexpected"):
                entry_recheck.validate(dict(data, rows=data["rows"] + data["rows"][:1]))
            with self.assertRaisesRegex(ValueError, "incompatible reference"):
                entry_recheck.compare(dict(data, hashes=dict(data["hashes"], checker="0"*64)), directory)

    def test_packing_timeout_repeat(self):
        with gzip.open(self.root / "cdcl/adaptive-packing-ai01.json.gz", "rt") as fp:
            repeat = json.load(fp)
        with gzip.open(self.root / "cdcl/adaptive-graphs-ai01.json.gz", "rt") as fp:
            builds = json.load(fp)["hashes"]
        self.assertEqual((repeat["host"], repeat["limit"], repeat["checker"]),
                         ("ai01", 90, builds["checker"]))
        self.assertEqual(len(repeat["rows"]), 2)
        case = entry_panel.inputs()[7]
        for i, row in enumerate(repeat["rows"]):
            mode = ("base", "entry")[i]
            self.assertEqual((row["index"], row["solver"], row["core"]), (7, mode, i))
            self.assertEqual(row["entry"], builds[mode])
            entry_panel.validate_result(row, case, 90, {7: "UNSAT"})
            self.assertTrue(row["proof_checked"])
            self.assertEqual(row["proof_bytes"], 91402900)

    def test_post_evaluation_trials(self):
        with gzip.open(self.root / "cdcl/adaptive-followup-macos.json.gz", "rt") as fp:
            data = json.load(fp)
        with gzip.open(self.root / "cdcl/adaptive-wide-macos.json.gz", "rt") as fp:
            hashes = json.load(fp)["hashes"]
        self.assertEqual((data["entry"], data["archive"]), (hashes["entry"], hashes["archive"]))
        choices = ["--no-alternating --vsids", "--no-alternating --vmtf",
                   "--random-bursts --reason-bump=both", "--stable-conflicts --no-chrono --reuse-rank",
                   "--no-reuse-trail --no-chrono"]
        expected = {("misses", panel, i, 1, mode)
                    for panel, indices in (("holdout", (0, 2, 6, 16)), ("mixed", (5, 17)))
                    for i in indices for mode in choices}
        expected.update(("grace", "holdout", 0, seed, mode)
                        for seed in (1, 2159, 2160, 2161) for mode in ("entry", choices[1]))
        expected.update(("older", panel, i, 1, mode)
                        for panel, indices in (("holdout", (2, 6, 7)), ("mixed", (1, 5, 6)))
                        for i in indices for mode in ("entry", choices[-1]))
        cases = {"mixed": self.load("cdcl/separate-inputs.json"),
                 "holdout": self.load("cdcl/holdout-inputs.json")}
        verdicts = {panel: {} for panel in cases}
        for row in data["rows"]:
            trial, panel, i = row["trial"], row["panel"], row["index"]
            expected.remove((trial, panel, i, row["seed"], row["solver"]))
            self.assertEqual(row["limit"], 48 if trial == "misses" else 60)
            self.assertEqual(row["workers"], 3 if trial == "grace" else 6)
            entry_panel.validate_result(row, cases[panel][i], row["limit"], verdicts[panel])
        self.assertFalse(expected)

    def test_pcmax_branching(self):
        with gzip.open(self.root / "cdcl/adaptive-pcmax-macos.json.gz", "rt") as fp:
            data = json.load(fp)
        cases = {"baseline": range(72, 78), "wide": (22, 23), "separate": (20,)}
        expected = set()
        for source, indices in cases.items():
            for i in indices:
                for seed in ((1, 2154, 2155) if i in (20, 22) else (1,)):
                    for solver in ("entry", "vsids"):
                        expected.add((source, i, seed, solver))
        manifests = {"separate": self.load("cdcl/separate-inputs.json")}
        for key in ("wide", "baseline"):
            manifests[key] = json.loads((self.root.parent / f"ai/results/study-{key}.json").read_text())
        for row in data["rows"]:
            src, i = row["source"], row["index"]
            expected.remove((src, i, row["seed"], row["solver"]))
            entry_panel.validate_result(row, manifests[src][i], 60, {})
            solved = i == 22 or (i == 20 and row["seed"] != 2154 and row["solver"] == "vsids")
            self.assertEqual(row["status"], "UNSAT" if solved else "UNKNOWN")
        self.assertFalse(expected)

    def test_adaptive_color_panel(self):
        with gzip.open(self.root / "cdcl/adaptive-color-macos.json.gz", "rt") as fp:
            data = json.load(fp)
        with gzip.open(self.root / "cdcl/adaptive-wide-macos.json.gz", "rt") as fp:
            wide = json.load(fp)
        self.assertEqual(data["hashes"]["archive"],
                         "d18cea3ca0a9da653eb4158d5e57cbf98082c2bf6a132086928f805178327955")
        self.assertEqual(wide["hashes"]["archive"],
                         "dddd5c8a56335289d14fa7de1472da4950e028d1ee7c9327636a791cc2af79c9")
        self.assertEqual(wide["hashes"]["base"], data["hashes"]["entry"])
        self.assertEqual(wide["hashes"]["kissat"], data["hashes"]["kissat"])
        inputs, solved = self.check_color_panel(data)
        other, revised = self.check_color_panel(wide)
        self.assertEqual(other, inputs)
        self.assertEqual(len(solved["base"]), 200)
        self.assertEqual(solved["base"], solved["kissat"])
        self.assertEqual(solved["trial"], solved["base"] | {
            "satlib-hard/gcp-large/g125.18.cnf", "satlib-hard/gcp-large/g250.15.cnf"})
        self.assertEqual(revised["kissat"], solved["kissat"])
        self.assertEqual(revised["base"], solved["trial"])
        self.assertEqual(revised["trial"], set(inputs))

    def check_color_panel(self, data):
        self.assertEqual((data["workers"], data["timeout"]), (4, 5))
        self.assertEqual(set(data["results"]), {"base", "trial", "kissat"})
        inputs = {}
        solved = {}
        for name, rows in data["results"].items():
            self.assertEqual(len(rows), 204)
            self.assertEqual(len({r["path"] for r in rows}), 204)
            solved[name] = set()
            for row in rows:
                path = row["path"]
                self.assertEqual(inputs.setdefault(path, row["sha256"]), row["sha256"])
                self.assertEqual(row["solver"], name)
                self.assertIn(row["status"], ("SAT", "UNKNOWN"))
                self.assertEqual(row["verified"], row["status"] == "SAT")
                self.assertEqual(row["timed_out"], not row["verified"])
                self.assertEqual(row["par2"], row["seconds"] if row["verified"] else 10)
                if row["verified"]:
                    solved[name].add(path)
        self.assertEqual(len(inputs), 204)
        return inputs, solved

    def test_fresh_scheduling_selection(self):
        cases = scheduling_panel.inputs("fresh")
        self.assertEqual(self.sha("cdcl/fresh-inputs.json"),
                         "ce1d41181e8013585b58ca72c60e2f124727e3b1629bcbd8fe483b95b49f1fcd")
        self.assertEqual(len(cases), 12)
        self.assertEqual(len({c["family"] for c in cases}), 12)
        past = scheduling_panel.source("separate") + scheduling_panel.source("holdout")
        for f in (self.root.parent / "ai/results").glob("study-*.json"):
            study = json.loads(f.read_text())
            if isinstance(study, list):
                past.extend(r for r in study if isinstance(r, dict))
        for key in ("name", "gbd", "sha256"):
            values = {r[key] for r in cases}
            self.assertEqual(len(values), 12)
            self.assertFalse(values.intersection(c.get(key) for c in past))

    def test_scheduling_trials(self):
        directory = self.root / "cdcl"
        verdicts = {}
        for host in ("ai01", "ai02"):
            with gzip.open(directory / f"adaptive-recheck-{host}.json.gz", "rt") as fp:
                base = json.load(fp)["hashes"]
            for name in ("pilot", "older", "fresh"):
                with gzip.open(directory / f"scheduling-{name}-{host}.json.gz", "rt") as fp:
                    data = json.load(fp)
                self.assertEqual((data["host"], data["panel"]), (host, name))
                hashes = dict(checker=base["checker"], base=base["entry"],
                              base_archive=base["archive"], base_wrapper=base["wrapper"])
                if name == "fresh":
                    with gzip.open(directory / f"adaptive-graphs-{host}.json.gz", "rt") as fp:
                        kissat = json.load(fp)["hashes"]["kissat"]
                    hashes.update(kissat=kissat, entry_wrapper=base["wrapper"],
                                  entry=data["hashes"]["entry"],
                                  entry_archive="90fc2d128c613c50962982000700a4d178db29432001a06f92ba882bc332d985")
                    self.assertNotEqual(hashes["entry"], hashes["base"])
                    self.assertEqual(len(data["rows"]), 36)
                self.assertEqual(data["hashes"], hashes)
                scheduling_panel.validate(data)
                for row in data["rows"]:
                    if row["verified"]:
                        self.assertEqual(verdicts.setdefault(row["sha256"], row["status"]), row["status"])
                with self.assertRaisesRegex(ValueError, "incomplete"):
                    scheduling_panel.validate(dict(data, rows=data["rows"][:-1]))
                with self.assertRaisesRegex(ValueError, "unexpected job"):
                    scheduling_panel.validate(dict(data, rows=list(reversed(data["rows"]))))
                with self.assertRaisesRegex(ValueError, "invalid build"):
                    scheduling_panel.validate(dict(data, hashes={}))

    def test_scheduling_screen(self):
        with gzip.open(self.root / "cdcl/scheduling-screen-macos.json.gz", "rt") as fp:
            data = json.load(fp)
        with gzip.open(self.root / "cdcl/adaptive-wide-macos.json.gz", "rt") as fp:
            previous = json.load(fp)
        self.assertEqual(data["base"], previous["hashes"]["entry"])
        colors = {Path(r["path"]).name for r in previous["results"]["trial"]}
        for mode in ("base", "trial"):
            self.assertEqual(set(data["coloring"][mode]), colors)
            self.assertTrue(all(0 < t <= 5 for t in data["coloring"][mode].values()))
        expected = {(i, seed, mode) for i in (3, 5, 6, 14, 17, 20) for seed in (2162, 2163)
                    for mode in ("base", "local", "ternary", "both")}
        counters = {}
        for row in data["micro"]:
            key = row["case"], row["seed"]
            expected.remove((*key, row["mode"]))
            values = tuple(row[c] for c in ("Propagations", "Conflicts", "Decisions",
                                              "Restarts", "Deleted clauses", "Reused levels"))
            self.assertEqual(counters.setdefault(key, values), values)
            self.assertGreater(row["CPU time"], 0)
        self.assertFalse(expected)
        old = scheduling_panel.inputs("older")
        expected = {(i, "--fast-input " + flags) for i in (0, 2, 3, 4, 6, 7)
                    for flags in ("--profile diversify --no-chrono --no-reuse-trail",
                                  "--no-reuse-trail --no-chrono", "--profile diversify --no-chrono")}
        verdicts = {}
        for row in data["diversity"]:
            expected.remove((row["index"], row["solver"]))
            entry_panel.validate_result(row, old[row["index"]], 60, verdicts)
        self.assertFalse(expected)

    def test_scheduling_seed_trials(self):
        with gzip.open(self.root / "cdcl/scheduling-screen-macos.json.gz", "rt") as fp:
            screen = json.load(fp)
        with gzip.open(self.root / "cdcl/scheduling-seeds-macos.json.gz", "rt") as fp:
            data = json.load(fp)
        for key in ("base", "entry"):
            self.assertEqual(data[key], screen[key])
        self.assertEqual(data["limit"], 60)
        cases = scheduling_panel.inputs("older")
        expected = {(i, seed, mode) for i in (0, 2, 6, 7) for seed in (2167, 2168)
                    for mode in ("base", "entry", "fixed")}
        verdicts = {}
        for row in data["rows"]:
            expected.remove((row["index"], row["seed"], row["solver"]))
            entry_panel.validate_result(row, cases[row["index"]], 60, verdicts)
        self.assertFalse(expected)

    def test_scheduling_regression(self):
        verdicts = {}
        for host in ("ai01", "ai02"):
            results = scheduling_panel.regression(self.root / "cdcl", host)
            self.assertEqual(set(results), {"base", "entry", "kissat"})
            for rows in results.values():
                self.assertEqual(len(rows), 74)
                for key, row in rows.items():
                    if row["verified"]:
                        self.assertEqual(verdicts.setdefault(key, row["status"]), row["status"])

    def test_scheduling_followup(self):
        with gzip.open(self.root / "cdcl/scheduling-followup-macos.json.gz", "rt") as fp:
            data = json.load(fp)
        with gzip.open(self.root / "cdcl/scheduling-screen-macos.json.gz", "rt") as fp:
            self.assertEqual(data["entry"], json.load(fp)["entry"])
        self.assertEqual(data["limit"], 60)
        cases = scheduling_panel.inputs("fresh")
        modes = {row["solver"] for row in data["rows"]}
        self.assertEqual(len(modes), 17)
        expected = {(i, mode) for i in (1, 7) for mode in modes}
        verdicts = {}
        for row in data["rows"]:
            expected.remove((row["index"], row["solver"]))
            entry_panel.validate_result(row, cases[row["index"]], 60, verdicts)
        self.assertFalse(expected)
        for i in ("1", "7"):
            samples = data["samples"][i]
            self.assertEqual([round(float(r["cpu"])) for r in samples], [5, 30, 60])
            for r in samples:
                self.assertLessEqual(float(r["propagation"]), float(r["cpu"]))
                self.assertLessEqual(int(r["stable_restarts"]), int(r["restarts"]))

    def test_scheduling_watch_writes(self):
        with gzip.open(self.root / "cdcl/scheduling-writes-macos.json.gz", "rt") as fp:
            data = json.load(fp)
        with gzip.open(self.root / "cdcl/scheduling-screen-macos.json.gz", "rt") as fp:
            self.assertEqual(data["entry"], json.load(fp)["entry"])
        self.assertNotEqual(data["entry"], data["no_swap"])
        caps = {1: 18000, 7: 18000, 3: 24000, 5: 24000, 6: 24000,
                14: 80000, 17: 12000, 20: 80000}
        expected = {(i, seed, mode) for i in caps for seed in (2170, 2171)
                    for mode in ("entry", "no_swap")}
        digests = {}
        for row in data["rows"]:
            i = row["index"]
            expected.remove((i, row["seed"], row["mode"]))
            self.assertEqual(row["panel"], "fresh" if i in (1, 7) else "separate")
            self.assertEqual(digests.setdefault(i, row["sha256"]), row["sha256"])
            self.assertEqual(row["cap"], caps[i])
            self.assertEqual(int(row["stats"]["Conflicts"]), caps[i])
            self.assertTrue(0 < float(row["stats"]["Inclusive phase propagate"])
                            <= float(row["stats"]["CPU time"]))
        self.assertFalse(expected)

    def test_choice_queue_trials(self):
        folder = self.root / "cdcl"
        verdicts = {"priority": {}, "transfer": {}}
        for host in ("ai01", "ai02"):
            with gzip.open(folder / f"scheduling-fresh-{host}.json.gz", "rt") as fp:
                base = json.load(fp)["hashes"]
            builds = set()
            for panel in ("priority", "transfer"):
                with gzip.open(folder / f"queue-{panel}-{host}.json.gz", "rt") as fp:
                    data = json.load(fp)
                builds.add((data["source"], data["trial"]))
                self.assertEqual(data["host"], host)
                for key in ("entry", "checker"):
                    self.assertEqual(data[key], base[key])
                if panel == "priority":
                    cases = scheduling_panel.inputs("fresh")
                    jobs = [(k, (1, 7)[k % 2], k // 2 if host == "ai01" else 6 - k // 2)
                            for k in range(14)]
                    limit = 120
                else:
                    cases = scheduling_panel.inputs("older")
                    jobs = []
                    for i in range(8):
                        order = (0, 2, 5)
                        j = (i + int(host[-1])) % 3
                        jobs.extend((i, i, mode) for mode in order[j:] + order[:j])
                    limit = 60
                self.assertEqual(data["limit"], limit)
                self.assertEqual(len(data["rows"]), len(jobs))
                for row, (core, i, mode) in zip(data["rows"], jobs):
                    self.assertEqual((row["core"], row["index"], row["solver"]), (core, i, str(mode)))
                    entry_panel.validate_result(row, cases[i], limit, verdicts[panel])
            self.assertEqual(len(builds), 1)

    def test_choice_queue_selection(self):
        previous = [c for k in ("separate", "holdout", "fresh") for c in scheduling_panel.source(k)]
        for path in (self.root.parent / "ai/results").glob("study-*.json"):
            study = json.loads(path.read_text())
            if isinstance(study, list):
                previous.extend(r for r in study if isinstance(r, dict))
        for name, count, digest in (
                ("queue", 11, "7e730d6f0211b835c19c3f7935fba9a9b64e64c6d8692b4f37efd7588714e38f"),
                ("mixed-queue", 15, "6a5d9d2e3fd5fe4cd41dca831f41091433966b15866acb415a5a250fbf00069c")):
            self.assertEqual(self.sha(f"cdcl/{name}-inputs.json"), digest)
            cases = scheduling_panel.source(name)
            self.assertEqual(len(cases), count)
            for key in ("name", "gbd", "sha256"):
                values = {r[key] for r in cases}
                self.assertEqual(len(values), count)
                self.assertTrue(values.isdisjoint(c.get(key) for c in previous))
            previous.extend(cases)
        self.assertEqual(len({c["family"] for c in cases}), 15)
        self.assertEqual(scheduling_panel.inputs("queue")[11:],
                         [scheduling_panel.inputs("fresh")[i] for i in (1, 7)])

    def test_choice_queue_evaluation(self):
        folder = self.root / "cdcl"
        verdicts = {}
        with gzip.open(folder / "queue-screen-macos.json.gz", "rt") as fp:
            archive = json.load(fp)["hashes"]["archive"]
        self.assertEqual(archive, "aa772dee5c9b0ea7d487520534351e0d897cc70f1d3c1a46a8240d3a66a1c9c3")
        for host in ("ai01", "ai02"):
            with gzip.open(folder / f"scheduling-fresh-{host}.json.gz", "rt") as fp:
                prior = json.load(fp)["hashes"]
            with gzip.open(folder / f"queue-evaluation-{host}.json.gz", "rt") as fp:
                data = json.load(fp)
            self.assertEqual((data["host"], data["panel"]), (host, "queue"))
            hashes = data["hashes"]
            self.assertEqual(hashes["entry_archive"], archive)
            self.assertNotEqual(hashes["entry"], prior["entry"])
            for key in ("checker", "kissat", "entry_wrapper"):
                self.assertEqual(hashes[key], prior[key])
            for suffix in ("", "_archive", "_wrapper"):
                self.assertEqual(hashes["base" + suffix], prior["entry" + suffix])
            scheduling_panel.validate(data)
            for row in data["rows"]:
                if row["verified"]:
                    self.assertEqual(verdicts.setdefault(row["sha256"], row["status"]), row["status"])
            with self.assertRaisesRegex(ValueError, "incomplete"):
                scheduling_panel.validate(dict(data, rows=data["rows"][:33]))
            with gzip.open(folder / f"queue-mixed-{host}.json.gz", "rt") as fp:
                mixed = json.load(fp)
            self.assertEqual((mixed["host"], mixed["panel"]), (host, "mixed-queue"))
            self.assertEqual(mixed["hashes"], {k: v for k, v in hashes.items()
                                               if not k.startswith("base")})
            scheduling_panel.validate(mixed)
            for row in mixed["rows"]:
                if row["verified"]:
                    self.assertEqual(verdicts.setdefault(row["sha256"], row["status"]), row["status"])
            wrong = dict(mixed, rows=[dict(mixed["rows"][0], sha256="0"*64), *mixed["rows"][1:]])
            with self.assertRaisesRegex(ValueError, "unexpected job"):
                scheduling_panel.validate(wrong)

    def test_choice_queue_screen(self):
        with gzip.open(self.root / "cdcl/queue-screen-macos.json.gz", "rt") as fp:
            data = json.load(fp)
        with gzip.open(self.root / "cdcl/scheduling-screen-macos.json.gz", "rt") as fp:
            self.assertEqual(data["hashes"]["entry"], json.load(fp)["entry"])
        self.assertEqual(data["limit"], 60)
        cases = scheduling_panel.inputs("fresh")
        verdicts = {}
        for name in ("paired", "walk", "boost", "priority"):
            modes = {r["solver"] for r in data[name]}
            seeds = (2172, 2173) if name == "priority" else (None,)
            self.assertEqual(len(modes), 2 if name == "priority" else 6)
            expected = {(i, m, seed) for i in (1, 7) for m in modes for seed in seeds}
            for row in data[name]:
                expected.remove((row["index"], row["solver"], row.get("seed")))
                entry_panel.validate_result(row, cases[row["index"]], 60, verdicts)
            self.assertFalse(expected)
        expected = {(group, i, c["name"]) for group in ("older", "fresh", "queue")
                    for i, c in enumerate(scheduling_panel.inputs(group))
                    if group != "queue" or i < 11}
        for group, i, name, active in data["audit"]:
            expected.remove((group, i, name))
            self.assertIsInstance(active, bool)
        self.assertFalse(expected)
        expected = {(case, seed, mode) for seed in (2175, 2176)
                    for case in ("fresh1", "fresh7", "older0", "older2", "older6", "older7")
                    for mode in ("--choice-queue", "--no-choice-queue")}
        for row in data["workload"]:
            expected.remove((row["case"], row["seed"], row["mode"]))
            self.assertEqual(row["Conflicts"], 5000)
            for key in ("Decisions", "Propagations", "Literal inspections", "CPU time"):
                self.assertGreater(row[key], 0)
        self.assertFalse(expected)
        for i in (1, 7):
            for mode in ("entry", "stable-conflicts", "deep-restarts"):
                samples = data["samples"][f"{i}-{mode}"]
                self.assertEqual([round(float(s["cpu"])) for s in samples], [5, 30])

    def test_choice_queue_followup(self):
        folder = self.root / "cdcl"
        with gzip.open(folder / "queue-followup-macos.json.gz", "rt") as fp:
            data = json.load(fp)
        with gzip.open(folder / "queue-screen-macos.json.gz", "rt") as fp:
            hashes = json.load(fp)["hashes"]
        self.assertEqual((data["entry"], data["archive"]), (hashes["queue"], hashes["archive"]))
        with gzip.open(folder / "scheduling-screen-macos.json.gz", "rt") as fp:
            colors = set(json.load(fp)["coloring"]["trial"])
        for r in data["graphs"]:
            colors.remove(r["path"])
            self.assertTrue(r["status"] == "SAT" and r["verified"] and 0 < r["seconds"] <= 5)
        self.assertFalse(colors)
        for key, panel, indices, count, seeds in (
                ("extension", "queue", range(3), 3, (None,)),
                ("guarded", "queue", range(4, 8), 4, (None,)),
                ("variance", "fresh", (1, 7), 2, range(2177, 2185)),
                ("mixedseed", "mixed-queue", (0, 12), 8, (None,))):
            cases = scheduling_panel.inputs(panel)
            limit = 120 if key == "mixedseed" else 60
            modes = {r["solver"] for r in data[key]}
            self.assertEqual(len(modes), count)
            if key == "mixedseed":
                self.assertEqual(modes, {f"--seed={i}" for i in range(2185, 2193)})
            expected = {(i, mode, seed) for i in indices for seed in seeds for mode in modes}
            verdicts = {}
            for r in data[key]:
                expected.remove((r["index"], r["solver"], r.get("seed")))
                entry_panel.validate_result(r, cases[r["index"]], limit, verdicts)
            self.assertFalse(expected)
        expected = {(p, i, c["name"]) for p, i, _, c in entry_recheck.jobs("ai01")}
        expected.update(("mixed-queue", i, c["name"])
                        for i, c in enumerate(scheduling_panel.inputs("mixed-queue")))
        for panel, i, name, active in data["reg-audit"] + data["mixed-audit"]:
            expected.remove((panel, i, name))
            self.assertIsInstance(active, bool)
        self.assertFalse(expected)

    def test_choice_queue_regression(self):
        verdicts = {}
        for host in ("ai01", "ai02"):
            runs = scheduling_panel.regression(self.root / "cdcl", host, queue=True)
            self.assertEqual(set(runs), {"entry", "base", "kissat"})
            for rows in runs.values():
                self.assertEqual(len(rows), 74)
                for key, r in rows.items():
                    if r["verified"]:
                        self.assertEqual(verdicts.setdefault(key, r["status"]), r["status"])
            changes = set()
            for key, old in runs["base"].items():
                current = runs["entry"][key]
                if old["verified"]:
                    self.assertEqual(current["status"], old["status"])
                elif current["verified"]:
                    changes.add(key)
            expected = {("mixed", 5), ("mixed", 6)}
            if host == "ai01":
                expected.update({("holdout", 2), ("holdout", 16)})
            self.assertEqual(changes, expected)

    def test_timetable_controls(self):
        for host in ("screen", "ai01", "ai02", "wide"):
            with gzip.open(self.root / "cdcl" / f"timetable-{host}.json.gz", "rt") as fp:
                data = json.load(fp)
            verdicts = timetable_panel.validate(data, host)
            self.assertTrue(all(s == "SAT" for s in verdicts.values()))
            with self.assertRaisesRegex(ValueError, "wrong timetable jobs"):
                timetable_panel.validate(dict(data, rows=data["rows"][1:]), host)
            if host in ("ai01", "ai02"):
                data["rows"][0]["core"] = 8
                with self.assertRaisesRegex(ValueError, "wrong timetable jobs"):
                    timetable_panel.validate(data, host)

    def test_disjoint_and_balanced(self):
        seen = set()
        for name in ('a89ca16', 'large', 'scpc'):
            records = self.load(f'satcomp-{name}.json')['cases']
            seen.update(Path(r['path']).name[:32] for r in records)
        for name, per_class in [('satcomp-holdout', 5), ('satcomp-validation', 10),
                                ('satcomp-multiseed', 15)]:
            with self.subTest(name=name):
                records = self.load(name + '.json')['cases']
                self.assertEqual(len(records), compare_pinned.PACKS[name])
                for track in fetch_corpora.SATCOMP_TRACKS:
                    for verdict in ('SAT', 'UNSAT'):
                        self.assertEqual(sum(r['path'].startswith(track + '/') and
                                             r['expected'] == verdict for r in records), per_class)
                for row in records:
                    key = Path(row['path']).name[:32]
                    self.assertNotIn(key, seen)
                    seen.add(key)
                    self.assertRegex(row['sha256'], '^[a-f0-9]{64}$')

    def test_pass_work(self):
        def load_rows(name):
            with gzip.open(self.root / 'cdcl' / (name + '.jsonl.gz'), 'rt') as src:
                return list(map(json.loads, src))

        groups = {g: pass_work.inputs_for(g) for g in ('baseline', 'wide', 'fresh', 'final')}
        ids = set()
        work = load_rows('pass-work-mac')
        pass_work.validate(work, None, False)
        panels = [(None, False)]
        for shard in range(2):
            for prefix, wide in [('pass', False), ('pass-wide', True)]:
                rows = load_rows(f'{prefix}-ai0{shard+1}')
                pass_work.validate(rows, shard, wide)
                panels.append((shard, wide))
        for shard, wide in panels:
            for group, index in pass_work.cases(shard, wide):
                key = groups[group][index]['gbd']
                self.assertNotIn(key, ids)
                ids.add(key)
        self.assertEqual(len(ids), 144 + 38 + 23)
        with self.assertRaises(ValueError):
            pass_work.validate(work[:-1], None, False)
        with self.assertRaises(ValueError):
            pass_work.validate(work + work[:1], None, False)
        work[0]['Final literals'] = work[0]['Analyzed literals'] + 1
        with self.assertRaises(ValueError):
            pass_work.validate(work, None, False)

    def test_color_certificates(self):
        rows = color_proofs.read(self.root / "cdcl" / "choice-proofs.jsonl.gz")
        self.assertEqual(len(rows), 45)
        proofs = {}
        for r in rows:
            self.assertEqual(r["status"], 20)
            key = r["group"], r["index"], r["permutation"]
            proofs.setdefault(key, {})[r["mode"]] = r
        for cases in proofs.values():
            self.assertEqual(cases["compact"]["proof"], cases["combined"]["proof"])
            self.assertLess(cases["compact"]["proof_bytes"], cases["before"]["proof_bytes"])

    def test_combined_panels(self):
        answers = {}
        for test, count in (("combined", 2260), ("early", 1130), ("x9", 64)):
            paths = [self.root / "cdcl" / f"choice-{test}-ai0{i}.jsonl.gz" for i in (1, 2)]
            rows = matrix_work.read(paths, test)
            self.assertEqual(len(rows), count)
            for row in rows:
                if row["status"]:
                    self.assertEqual(answers.setdefault(row["index"], row["status"]), row["status"])
            if test != "early":
                continue
            batch = [r for r in rows if r["host"] == 1]
            match = next(r for r in batch if r.get("Color core width", 0) > 30)
            self.assertEqual(match["Conflicts"], 0)
            for change in ({"Color core width": 65}, {"checker": "z"*64},
                           {"proof_bytes": 0}, {"check_seconds": -1}):
                with self.assertRaises(ValueError):
                    matrix_work.validate([dict(r, **change) if r is match else r for r in batch], 1, test)
            with self.assertRaises(ValueError):
                matrix_work.validate([dict(r, proof_bytes=1) if not r["status"] else r
                                      for r in batch], 1, test)

    def test_broad_reflection(self):
        base = self.root / "cdcl"
        cases = set(reflect_work.representatives())
        self.assertEqual(len(cases), 53)
        self.assertEqual(len({entry_work.inputs_for(g)[i]["family"] for g, i in cases}), 53)
        paths = [base / f"broad-ai0{h}.jsonl.gz" for h in (1, 2)]
        rows = reflect_work.read(paths, broad=True)
        self.assertEqual(len(rows), 264)
        self.assertEqual({(r["group"], r["index"]) for r in rows} - cases,
                         {("refine", i) for i in range(13)})
        self.check_inactive_reflection(rows)
        old = reflect_work.read([base / f"reflect-ai0{h}.jsonl.gz" for h in (1, 2)])
        old.extend(reflect_work.read([base / "reflect-mac.jsonl.gz"], [0]))
        routes = {(r["group"], r["index"]): (r["selected"], r["enabled"]) for r in old}
        answers = {}
        for r in old + rows:
            key = r["group"], r["index"]
            self.assertEqual(routes[key], (r["selected"], r["enabled"]))
            if r["status"]:
                self.assertEqual(answers.setdefault(key, r["status"]), r["status"])
        with self.assertRaises(ValueError):
            reflect_work.read(paths, long=True)

    def test_long_reflection(self):
        base = self.root / "cdcl"
        old = reflect_work.read([base / f"reflect-ai0{h}.jsonl.gz" for h in (1, 2)])
        old.extend(reflect_work.read([base / "reflect-mac.jsonl.gz"], [0]))
        selected = {(r["group"], r["index"]): r["selected"] for r in old if r["enabled"]}
        self.assertEqual(len(selected), 30)
        paths = [base / f"long-ai0{h}.jsonl.gz" for h in (1, 2)]
        rows = reflect_work.read(paths, long=True)
        self.assertEqual(len(rows), 90)
        self.assertEqual({(r["group"], r["index"]): r["selected"] for r in rows}, selected)
        answers = {}
        for r in old + rows:
            if r["status"]:
                key = (r["group"], r["index"])
                self.assertEqual(answers.setdefault(key, r["status"]), r["status"], key)
        with self.assertRaises(ValueError):
            reflect_work.read(paths)

    def test_focused_atco(self):
        all_cases = {(g, i) for g in (*reflect_work.PACKS, "refine")
                     for i, case in enumerate(entry_work.inputs_for(g)) if case["family"] == "atco"}
        self.assertEqual(set(tuning_work.EXTRA_ATCO), all_cases - set(tuning_work.ATCO))
        self.assertEqual(len(tuning_work.EXTRA_ATCO), 14)
        self.assertTrue(set(tuning_work.EXTRA_ATCO).isdisjoint(tuning_work.ATCO))
        answers, builds = {}, set()
        for panel in tuning_work.FOCUS:
            rows = tuning_work.read(self.root / f"cdcl/{panel}-mac.jsonl.gz", panel)
            self.assertEqual(len(rows), 56)
            for r in rows:
                builds.add(r["solver"])
                if r["status"]:
                    key = r["group"], r["index"]
                    self.assertEqual(answers.setdefault(key, r["status"]), r["status"])
                    self.assertLessEqual(r["chrono"], r["Conflicts"])
        self.assertEqual(len(builds), 1)

    def test_gripper_backtracks(self):
        path = self.root / "cdcl/gripper-ai01.jsonl.gz"
        rows = tuning_work.read(path, "gripper")
        self.assertEqual(len(rows), 12)
        self.assertEqual({r["core"] for r in rows}, set(range(6)))
        self.assertEqual({r["status"] for r in rows if r["status"]}, {10, 20})
        with self.assertRaises(ValueError):
            tuning_work.read(path, "focus")

    def test_phase_backtracks(self):
        base = self.root / "cdcl"
        builds = set()
        for panel in tuning_work.PHASES:
            rows = tuning_work.read(base / f"{panel}-mac.jsonl.gz", panel)
            self.assertEqual(len(rows), 32)
            self.assertEqual({r["status"] for r in rows if r["status"]}, {10})
            for r in rows:
                builds.add(r["solver"])
                if r["status"]:
                    self.assertLessEqual(r["chrono"], r["Conflicts"])
        self.assertEqual(len(builds), 1)

    def test_proof_gap(self):
        base = self.root / "cdcl"
        answers = {}
        cases = entry_work.inputs_for("proofgap")
        self.assertEqual(len({r["gbd"] for r in cases}), 8)
        self.assertEqual({i for i, r in enumerate(cases) if r["family"] == "logistics"}, {2, 6})
        for group in (*reflect_work.PACKS, "refine", "combined", "baseline", "fresh"):
            old = entry_work.inputs_for(group)
            for field in ("sha256", "name", "gbd"):
                self.assertTrue({r[field] for r in cases}.isdisjoint(r[field] for r in old))
        counts = {"mac": 34, "ai01": 41, "ai02": 41, "schur": 6, "extra": 8}
        builds = {}
        for name, count in counts.items():
            host = proof_gap.PANELS[name]
            rows = proof_gap.read(base / f"proof-gap-{name}.jsonl.gz", host)
            self.assertEqual(len(rows), count)
            for r in rows:
                if r["mode"] in proof_gap.OPTIONS:
                    machine = {"extra": "ai02", "schur": "mac"}.get(name, name)
                    self.assertEqual(builds.setdefault(machine, r["solver"]), r["solver"])
                if r["status"]:
                    key = r["group"], r["index"]
                    self.assertEqual(answers.setdefault(key, r["status"]), r["status"])
            with self.assertRaises(ValueError):
                proof_gap.validate(rows[1:], host)
            with self.assertRaises(ValueError):
                proof_gap.validate(rows + rows[:1], host)
            bad = dict(rows[0], additions=rows[0]["size"]+1)
            with self.assertRaises(ValueError):
                proof_gap.validate([bad, *rows[1:]], host)
            proof = next((r for r in rows if r["status"] == 20), None)
            if proof:
                with self.assertRaises(ValueError):
                    proof_gap.validate([dict(r, check_seconds=0) if r is proof else r for r in rows], host)

    def test_block_diagnostics(self):
        base = self.root / "cdcl"
        rows = block_diagnostics.read(base / "block-diagnostics.jsonl.gz")
        previous = {}
        for panel in ("width", "passes", "holdout"):
            for r in clause_quality.read(base / f"quality-{panel}.jsonl.gz", panel):
                previous[r["group"], r["mode"], r["seed"]] = r["proof"]
        matches = 0
        for r in rows:
            key = r["group"], r["mode"], r["seed"]
            if key in previous:
                self.assertEqual(r["proof"], previous[key], key)
                matches += 1
            if r["group"] == "confirm":
                self.assertEqual(bool(r["startup_bve_calls"]), r["mode"] in ("plain", "skip"))
                self.assertEqual(bool(r["periodic_bve_calls"]), r["mode"] in ("plain", "startup-off", "initial-off"))
        self.assertEqual(matches, 22)
        plain = {r["seed"]: r["proof"] for r in rows if r["mode"] == "plain"}
        skipped = {r["seed"]: r["proof"] for r in rows if r["mode"] == "skip"}
        self.assertEqual(plain, skipped)
        for r in block_diagnostics.read(base / "block-long.jsonl.gz", long=True):
            self.assertEqual(r["solver"], rows[0]["solver"])
            self.assertEqual(r["eliminated"], 0)

    def test_selective_elimination(self):
        base = self.root / "cdcl"
        original = block_diagnostics.read(base / "block-diagnostics.jsonl.gz")
        previous = {(r["group"], r["mode"], r["seed"]): r["proof"] for r in original}
        rows = block_diagnostics.read(base / "block-detail.jsonl.gz", detail=True)
        transfer = block_diagnostics.read(base / "block-transfer.jsonl.gz", transfer=True)
        self.assertEqual(len({r["solver"] for r in rows + transfer}), 1)
        off = {(r["index"], r["seed"]): r["proof"] for r in rows if r["mode"] == "both-off"}
        matches = 0
        for r in rows:
            key = r["group"], r["mode"], r["seed"]
            if key in previous:
                self.assertEqual(r["proof"], previous[key])
                matches += 1
            if r["mode"] == "preserve":
                self.assertGreater(r["bve_skipped"], 0)
                self.assertEqual(r["proof"], off[r["index"], r["seed"]])
        self.assertEqual(matches, 18)
        self.assertTrue(any(r["bve_skipped"] and r["eliminated"] for r in transfer))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.gz"
            with gzip.open(path, "wt") as fp:
                for r in rows:
                    print(json.dumps(dict(r, lower_cached=r["lower_cached"] + 1)), file=fp)
            with self.assertRaisesRegex(ValueError, "rejection counters"):
                block_diagnostics.read(path, detail=True)

    def test_changed_benchmark_binary(self):
        job = next(block_diagnostics.schedule(timed=True))
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "solver"
            exe.write_bytes(b"original")

            def replace_build(cmd, **kwargs):
                exe.write_bytes(b"rebuild")
                return subprocess.CompletedProcess(cmd, 0, "", "")

            data = proof_gap.lzma.compress(b"p cnf 1 1\n1 0\n")
            with patch.object(proof_gap, "load_case", return_value=data), \
                    patch.object(subprocess, "run", side_effect=replace_build):
                with self.assertRaisesRegex(ValueError, "solver changed"):
                    proof_gap.measure(job, Path(tmp), exe, None, None, options=block_diagnostics.OPTIONS)

    def test_block_decisions_and_deadline(self):
        base = self.root / "cdcl"
        detail = block_diagnostics.read(base / "block-detail.jsonl.gz", detail=True)
        timed = block_diagnostics.read(base / "block-timed.jsonl.gz", timed=True)
        previous = {r["seed"]: r for r in detail if r["group"] == "refine"}
        rows = block_diagnostics.read(base / "block-decisions.jsonl.gz", decisions=True)
        self.assertEqual(len(timed), 4)
        solved = [(r["mode"], r["seed"], r["status"]) for r in timed if r["status"]]
        self.assertEqual(solved, [("preserve", 2125, 20)])
        for r in rows:
            if r["mode"] == "repeat":
                for key in ("proof", *block_diagnostics.CAUSES):
                    self.assertEqual(r[key], previous[r["seed"]][key])
            self.assertGreater(r["lower_no_reason"], 0)
            self.assertEqual(r["lower_decision"], r["lower_no_reason"])
            if r["mode"] == "plain":
                self.assertEqual(r["lower_auxiliary"], 0)
                self.assertEqual(r["auxiliary_decisions"], 0)

    def test_schur_timed_followup(self):
        base = self.root / "cdcl"
        original = block_diagnostics.read(base / "block-timed.jsonl.gz", timed=True)
        path = base / "block-timed-followup.jsonl.gz"
        rows = block_diagnostics.read(path, timed="followup")
        with self.assertRaisesRegex(ValueError, "unexpected job"):
            block_diagnostics.read(path, timed=True)
        self.assertEqual({r["solver"] for r in rows}, {original[0]["solver"]})
        self.assertEqual({(r["seed"], r["mode"]) for r in rows},
                         {(seed, mode) for seed in (2126, 2127) for mode in ("plain", "preserve")})
        checker = next(r["checker"] for r in original if r["status"] == 20)
        for r in rows:
            self.assertEqual(r["limit"], 120)
            if r["status"]:
                self.assertEqual(r["status"], 20)
                self.assertEqual(r["checker"], checker)

    def test_schur_linux(self):
        base = self.root / "cdcl"
        panels = []
        for host in ("ai01", "ai02"):
            rows = block_diagnostics.read(base / f"block-{host}.jsonl.gz", timed=host)
            self.assertEqual({r["core"] for r in rows}, set(range(8)))
            self.assertEqual({r["seed"] for r in rows}, {2127, 2129, 2130, 2131})
            self.assertEqual(block_diagnostics.paired_outcomes(rows)["neither"], 4)
            panels.append({(r["seed"], r["mode"]): r["core"] for r in rows})
        self.assertEqual(panels[0], {k: v ^ 1 for k, v in panels[1].items()})

    def test_schur_conflict_replay(self):
        base = self.root / "cdcl"
        timed = block_diagnostics.read(base / "block-timed.jsonl.gz", timed=True)
        original = next(r for r in timed if r["status"] == 20)
        rows = block_diagnostics.read(base / "block-replay.jsonl.gz", replay=True)
        self.assertEqual({r["solver"] for r in rows}, {original["solver"]})
        pairs = {(r["seed"], r["mode"]): r for r in rows}
        self.assertEqual(set(pairs), {(seed, mode) for seed in range(2125, 2129)
                                      for mode in ("plain", "preserve")})
        self.assertEqual({key for key, r in pairs.items() if r["status"]},
                         {(2125, "preserve"), (2127, "preserve")})
        self.assertNotEqual(pairs[2125, "preserve"]["proof"], original["proof"])
        for r in rows:
            self.assertEqual(r["conflicts_limit"], 4_000_000)
            if not r["status"]:
                self.assertEqual(r["conflicts"], r["conflicts_limit"])
            else:
                self.assertEqual(r["status"], 20)
                self.assertEqual(r["checker"], original["checker"])

    def test_schur_family_panel(self):
        base = self.root / "cdcl"
        previous = block_diagnostics.read(base / "block-replay.jsonl.gz", replay=True)
        rows = block_diagnostics.read(base / "block-schur.jsonl.gz", schur=True)
        self.assertEqual({r["solver"] for r in rows}, {previous[0]["solver"]})
        self.assertEqual({(r["index"], r["mode"]) for r in rows},
                         {(i, mode) for i in range(120, 126) for mode in ("plain", "preserve")})
        for r in rows:
            self.assertEqual((r["seed"], r["conflicts_limit"]), (2126, 4_000_000))
        self.assertEqual(block_diagnostics.paired_outcomes(rows),
                         {"both": 0, "plain-only": 0, "preserve-only": 1, "neither": 5})
        solved = [(r["index"], r["mode"], r["status"]) for r in rows if r["status"]]
        self.assertEqual(solved, [(121, "preserve", 10)])
        followup = block_diagnostics.read(base / "block-confirm121.jsonl.gz", confirm121=True)
        self.assertEqual({r["solver"] for r in followup}, {rows[0]["solver"]})
        self.assertEqual({(r["index"], r["seed"]) for r in followup},
                         {(121, seed) for seed in (2127, 2128, 2129)})
        self.assertEqual(block_diagnostics.paired_outcomes(followup)["both"], 3)
        for r in followup:
            self.assertEqual(r["status"], 10)
            self.assertEqual(r["conflicts_limit"], 4_000_000)
        with self.assertRaisesRegex(ValueError, "incomplete pair"):
            block_diagnostics.paired_outcomes(rows[1:])
        with self.assertRaisesRegex(ValueError, "duplicate mode"):
            block_diagnostics.paired_outcomes(rows + rows[:1])

    def test_clause_quality(self):
        base = self.root / "cdcl"
        traces = {(r["index"], r["seed"]): r["proof"] for r in proof_gap.read(
            base / "shrink-replay-mac.jsonl.gz", 0, jobs=proof_gap.shrink_jobs())
                  if r["mode"] == "base"}
        builds = set()
        for panel in clause_quality.PANELS:
            name = "mac" if panel == "comparison" else panel
            rows = clause_quality.read(base / f"quality-{name}.jsonl.gz", panel)
            if panel == "stages":
                earlier = clause_quality.read(base / "quality-width.jsonl.gz", "width")
                traces_by_mode = {(r["mode"], r["seed"]): r["proof"] for r in earlier
                                  if r["group"] == "refine"}
                for r in rows:
                    if r["mode"] in ("kissat", "repeat"):
                        self.assertEqual(r["proof"], traces_by_mode[r["mode"], r["seed"]])
                ref = next(r for r in rows if r["mode"] == "kissat")
                block, recursive, _, units = clause_quality.removals(ref)
                self.assertEqual(block + recursive, ref["literals_shrunken"] + ref["literals_minimized"])
                self.assertEqual(units, 0)
                bad = dict(ref, literals_minshrunken=ref["literals_shrunken"] + 1)
                with self.assertRaises(ValueError):
                    clause_quality.validate([bad if r is ref else r for r in rows], panel)
            if panel == "width":
                ref = next(r for r in rows if r["mode"] == "kissat")
                for changes in ({"literals_learned": 0}, {"literals_deduced": 1},
                                {"conflicts": 199999}):
                    with self.assertRaises(ValueError):
                        clause_quality.validate([dict(r, **changes) if r is ref else r for r in rows], panel)
            if panel == "comparison":
                for change in ({"Recursive removed": 0}, {"Shrink successes": 10**9}):
                    with self.assertRaises(ValueError):
                        clause_quality.validate([{**rows[0], **change}, *rows[1:]], panel)
            for row in rows:
                if row["mode"] != "kissat" and row["mode"] not in proof_gap.CONTROLS:
                    builds.add(row["solver"])
                if row["mode"] == "base":
                    self.assertEqual(row["proof"], traces[row["index"], row["seed"]])
                if panel == "suite" and row["status"] == 20:
                    self.assertIn("checker", row)
        self.assertEqual(len(builds), 1)

    def test_shrink_replay(self):
        base = self.root / "cdcl"
        rows = proof_gap.read(base / "shrink-replay-mac.jsonl.gz", 0, jobs=proof_gap.shrink_jobs())
        old = unsat_search.read(base / "unsat-matrix-mac.jsonl.gz", 0)
        baseline = {(r["group"], r["seed"]): r for r in rows if r["mode"] == "base"}
        self.assertEqual(len(baseline), 6)
        for r in rows:
            ref = baseline[r["group"], r["seed"]]
            self.assertEqual(r["status"], 0)
            for key in r.keys() - {"mode", "position", "seconds"}:
                self.assertEqual(r[key], ref[key], key)
        for r in old:
            if r["mode"] == "base":
                ref = baseline[r["group"], r["seed"]]
                for key in ref.keys() - {"solver", "position", "seconds"}:
                    self.assertEqual(r[key], ref[key], key)

    def test_unsat_search(self):
        base = self.root / "cdcl"
        for host, name in enumerate(("mac", "ai01", "ai02")):
            old = {(r["group"], r["seed"]): r
                   for r in proof_gap.read(base / f"proof-gap-{name}.jsonl.gz", host)
                   if r["mode"] == "auto"}
            builds = set()
            for tight in (False, True) if host else (False,):
                panel = "tight" if tight else "matrix"
                rows = unsat_search.read(base / f"unsat-{panel}-{name}.jsonl.gz", host, tight)
                self.assertEqual(len(rows), 16 if tight else 24 if host else 52)
                for r in rows:
                    builds.add(r["solver"])
                    if r["mode"] != "base" or tight:
                        continue
                    control = old[r["group"], r["seed"]]
                    self.assertEqual(control["status"], r["status"])
                    # A timeout can leave a different trace on each timed run.
                    if not host or r["status"] == 20:
                        for field in ("proof", "conflicts", "propagations", "decisions"):
                            self.assertEqual(control[field], r[field])
                with self.assertRaises(ValueError):
                    unsat_search.validate(rows[1:], host, tight)
                with self.assertRaises(ValueError):
                    unsat_search.validate(rows + rows[:1], host, tight)
                for changes in ({"Glue deleted": rows[0]["Glue candidates"] + 1},
                                {"Restarts": -1}, {"Search work": 3.5}):
                    with self.assertRaises(ValueError):
                        unsat_search.validate([{**rows[0], **changes}, *rows[1:]], host, tight)
                control = next(r for r in rows if r["mode"] == "base")
                with self.assertRaises(ValueError):
                    unsat_search.validate([{**r, "Glue candidates": 1} if r is control else r
                                           for r in rows], host, tight)
            self.assertEqual(len(builds), 1)

    def test_drat_trace_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"trace"
            # End one record exactly at the read boundary. The multibyte
            # literal is one literal, and deleted literals are excluded.
            path.write_bytes(b"a" + b"\x02"*(2**20-2) + b"\0d\x03\0a\x80\x01\0a\0")
            stats = proof_gap.trace(path)
            self.assertEqual((stats["additions"], stats["deletions"]), (3, 1))
            self.assertEqual(proof_gap.added_literals(path), 2**20-1)
            for data in (b"a\x02", b"d\x03\0z\x02\0"):
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    proof_gap.trace(path)

    def test_factor_selection(self):
        base = self.root / "cdcl"
        timed = factor_selection.read(base / "selection-timed.jsonl.gz")
        fixed = factor_selection.read(base / "selection-fixed.jsonl.gz", fixed=True)
        shuffled = factor_selection.read(base / "selection-permuted.jsonl.gz", fixed=True, shuffled=True)
        self.assertEqual((len(timed), len(fixed), len(shuffled)), (72, 32, 32))
        rows = timed + fixed + shuffled
        self.assertEqual(len({r["solver"] for r in rows}), 1)
        answers = {}
        for r in rows:
            key = r["group"], r["index"]
            if r["status"]:
                self.assertEqual(answers.setdefault(key, r["status"]), r["status"])
            if r["fixed"] or r["status"]:
                self.assertGreater(r["Factoring variables"], 0)
        for seed in factor_selection.SEEDS:
            net = {r["mode"]: r["Factoring deleted"] - r["Factoring added"] for r in fixed
                   if r["group"] == "refine" and r["seed"] == seed and r["ceiling"] == 1024}
            self.assertGreater(net["refine"], net["base"])
        with self.assertRaises(ValueError):
            factor_selection.read(base / "selection-fixed.jsonl.gz")
        with self.assertRaises(ValueError):
            factor_selection.read(base / "selection-permuted.jsonl.gz", fixed=True)

    def test_logistics_controls(self):
        rows = logistics_work.read(self.root / "cdcl/logistics-controls.jsonl.gz")
        self.assertEqual(len(rows), 18)
        self.assertEqual({(r["mode"], r["seed"]) for r in rows if r["status"]},
                         {("kissat", 1), ("no-eliminate", 1), ("no-eliminate", 2113)})
        for r in rows:
            if r["mode"] in logistics_work.BSAT:
                counts = {"auto": 1024, "skip": 0, "double": 2048, "full": 3179}
                self.assertEqual(r["factored"], counts[r["mode"]])

    def test_loss_controls(self):
        rows = loss_controls.read(self.root / "cdcl/loss-controls.jsonl.gz")
        self.assertEqual(len(rows), 27)
        for row in rows:
            if row["mode"] == "default":
                self.assertIn(row["status"], (10, 20))
            elif row["mode"] == "stable":
                self.assertEqual(row["status"], 0)

    def test_square_covers(self):
        rows = grid_work.read(self.root / "cdcl/cover-squares.jsonl.gz", cover=True)
        self.assertEqual(len(rows), 8)
        for row in rows:
            if row["mode"] == "cover":
                self.assertEqual(row["status"], 20)
                self.assertEqual(row["Conflicts"], 0)
            else:
                self.assertEqual(row["status"], 0)

    def test_grid_search(self):
        rows = grid_work.read(self.root / "cdcl/packing-grid.jsonl.gz")
        self.assertEqual(len(rows), 104)
        for seed in grid_work.ORDERS:
            placed = {r["index"] for r in rows if r["permutation"] == seed and
                      r["mode"] == "grid" and r.get("placed")}
            self.assertEqual(placed, {4, 7, 8, 10, 11})

    def check_entry_manifest(self, group, count, families, checksum):
        manifest = self.root.parent / f"ai/results/study-{group}.json"
        self.assertEqual(hashlib.sha256(manifest.read_bytes()).hexdigest(), checksum)
        cases = entry_work.inputs_for(group)
        self.assertEqual(len(cases), count)
        self.assertEqual(len({r["family"] for r in cases}), families)
        for key in ("gbd", "name", "sha256"):
            values = {r[key] for r in cases}
            self.assertEqual(len(values), count)
            for path in manifest.parent.glob("study-*.json"):
                if path != manifest:
                    data = json.loads(path.read_text())
                    if isinstance(data, list):
                        self.assertTrue(values.isdisjoint(r.get(key) for r in data
                                                         if isinstance(r, dict)), (path, key))

    def test_transfer97(self):
        self.check_entry_manifest("transfer97", 97, 35,
                                  "174d78e9ccdbf5d3de159dcbfdb1da7042d9f310b6e9d2a30375a18b405a74d9")
        base = self.root / "cdcl"
        rows = entry_work.read("transfer97", [base / f"transfer97-ai0{h}.jsonl.gz" for h in (1, 2)])
        self.assertEqual(len(rows), 388)
        with gzip.open(base / "transfer97-recheck.jsonl.gz", "rt") as fp:
            a, b = map(json.loads, fp)
        self.assertEqual([a["mode"], b["mode"]], ["relations", "entry"])
        for r in (a, b):
            self.assertEqual((r["index"], r["seed"], r["status"]), (54, 2091, 20))
            entry_work.validate_result(r, True, 45, False, (*entry_work.METRICS, *entry_work.SPLIT), True)
        linux = next(r for r in rows if r["index"] == 54 and r["mode"] == "relations")
        self.assertEqual(linux["proof"], a["proof"])
        for key in ("solver", "proof", *entry_work.METRICS, *entry_work.SPLIT):
            self.assertEqual(a[key], b[key], key)

    def test_reflection_comparison(self):
        base = self.root / "cdcl"
        data = [r for pack in reflect_work.PACKS for r in entry_work.inputs_for(pack)]
        for key in ("gbd", "name", "sha256"):
            self.assertEqual(len({r[key] for r in data}), 195)
        self.assertEqual(len({r["family"] for r in data}), 53)
        rows = reflect_work.read([base / f"reflect-ai0{h}.jsonl.gz" for h in (1, 2)])
        self.assertEqual(len(rows), 585)
        self.assertEqual(len([r for r in rows if r["mode"] == "reflect" and r["enabled"]]), 17)
        self.check_inactive_reflection(rows)

    def check_inactive_reflection(self, rows):
        paired = {(r["group"], r["index"]): r for r in rows if r["mode"] == "entry"}
        for r in rows:
            if r["mode"] != "reflect":
                continue
            old = paired[r["group"], r["index"]]
            if not r["enabled"] and r["status"] and old["status"]:
                for key in ("model", "proof", *entry_work.METRICS, *entry_work.SPLIT):
                    self.assertEqual(r[key], old[key], (r["group"], r["index"], key))

    def test_sign_controls(self):
        for panel in ("signs", "signs-shuffled"):
            rows = tuning_work.read(self.root / f"cdcl/{panel}-mac.jsonl.gz", panel)
            self.assertEqual(len(rows), 20)
            self.assertEqual({r["status"] for r in rows if r["status"]}, {10})
            self.assertEqual({(r["group"], r["index"]) for r in rows}, set(tuning_work.SIGNS))

    def test_selective_routing(self):
        base = self.root / "cdcl"
        rows = entry_work.read("refine", [base / f"refine-ai0{h}.jsonl.gz" for h in (1, 2)])
        self.assertEqual(len(rows), 248)
        jobs = {(r["index"], r["host"], r["mode"]): r for r in rows}
        for r in rows:
            if r["mode"] != "selective" or not r["status"]:
                continue
            # Only the three dense logistics inputs changed actions.
            ref = "entry" if r["index"] in (27, 28, 29) else "search"
            previous = jobs[r["index"], r["host"], ref]
            if previous["status"]:
                for key in ("model", "proof", *entry_work.METRICS, *entry_work.SPLIT):
                    self.assertEqual(r[key], previous[key], (r["index"], r["host"], key))
        for panel in ("signs", "signs-shuffled"):
            for row in tuning_work.read(base / f"{panel}-mac.jsonl.gz", panel):
                if row["group"] == "refine" and row["status"]:
                    for host in (1, 2):
                        for mode in (*entry_work.configurations("refine"), "kissat"):
                            self.assertIn(jobs[row["index"], host, mode]["status"], (0, row["status"]))

    def test_fresh_reflection(self):
        base = self.root / "cdcl"
        rows = reflect_work.read([base / "reflect-mac.jsonl.gz"], [0])
        self.assertEqual(len(rows), 93)
        self.assertEqual({r["index"] for r in rows if r["enabled"]}, set(range(13)))
        self.check_inactive_reflection(rows)
        linux = entry_work.read("refine", [base / f"refine-ai0{h}.jsonl.gz" for h in (1, 2)])
        selected, answers = {}, {}
        for r in rows + linux:
            i = r["index"]
            self.assertEqual(selected.setdefault(i, r["selected"]), r["selected"])
            if r["status"]:
                self.assertEqual(answers.setdefault(i, r["status"]), r["status"])

    def test_refine_manifest(self):
        self.check_entry_manifest("refine", 31, 3,
                                  "e0e5891ba8e374bd362f696f1f7e2f128a17d7b22f8ab763fd0f5d6b66871e7d")

    def test_reordered_jump_controls(self):
        rows = tuning_work.read(self.root / "cdcl/reordered-mac.jsonl.gz", "reordered")
        self.assertEqual(len(rows), 24)
        jobs = {(r["group"], r["index"], r["seed"], r["mode"]): r for r in rows}
        for g, i in tuning_work.MIXED:
            for seed in tuning_work.SEEDS:
                a, b = (jobs[g, i, seed, mode] for mode in ("jump", "selective"))
                self.assertEqual(a["status"], 10)
                for key in ("model", "proof", *entry_work.METRICS, *entry_work.SPLIT):
                    self.assertEqual(a[key], b[key], (g, i, seed, key))

    def test_tuning_controls(self):
        rows = tuning_work.read(self.root / "cdcl/tuning-mac.jsonl.gz")
        self.assertEqual(len(rows), 42)
        for case in tuning_work.MIXED:
            trial = [r for r in rows if (r["group"], r["index"]) == case]
            self.assertEqual({r["status"] for r in trial}, {10})
            for seed in tuning_work.SEEDS:
                self.assertEqual(len({r["Startup work"] for r in trial if r["seed"] == seed}), 1)
        for r in rows:
            if r["status"] == 20:
                self.assertEqual((r["group"], r["index"]), ("transfer97", 78))
                self.assertGreater(r["Factoring deleted"], r["Factoring added"])

    def test_competition_search(self):
        self.check_entry_manifest("confirm", 24, 5,
                                  "a6414e7688e833b4c5c0ae0405d552b61bf88ec261fa3c2c661697a82cdef596")
        base = self.root / "cdcl"
        answers, routes, builds = {}, {}, {}
        for group, size in (("transfer97", 388), ("extended", 216), ("changed", 60),
                            ("confirm", 72), ("confirm-default", 72), ("confirm-linux", 144)):
            hosts = ["mac"] if group in entry_work.LOCAL else ["ai01", "ai02"]
            rows = entry_work.read(group, [base / f"{group}-{h}.jsonl.gz" for h in hosts])
            self.assertEqual(len(rows), size)
            if group == "transfer97":
                solved = {r["index"] for r in rows if r["status"]}
                slow = {r["index"] for r in rows if r["seconds"] > 0.5}
                self.assertEqual(set(entry_work.EXTENDED), solved & slow)
            if group == "changed":
                summary = {family: counts[:4] for family, *counts
                           in entry_work.paired_families(group, rows)}
                # Number of pairs, search gains, search losses and common solves.
                self.assertEqual(summary["Schur"], [6, 1, 0, 2])
                self.assertEqual(summary["atco"], [6, 1, 0, 2])
                self.assertEqual(summary["logistics"], [2, 0, 0, 2])
            for r in rows:
                case = entry_work.source_pack(group), r["index"]
                self.assertEqual(routes.setdefault(case, r["selected"]), r["selected"], case)
                if r["status"]:
                    self.assertEqual(answers.setdefault(case, r["status"]), r["status"], case)
                if r["mode"] == "kissat":
                    version = "prior-kissat" if group == "transfer97" else "kissat"
                else:
                    version = "old" if group in ("transfer97", "extended") else "new"
                key = version, r["host"]
                self.assertEqual(builds.setdefault(key, r["solver"]), r["solver"], key)
        for r in loss_controls.read(base / "loss-controls.jsonl.gz"):
            if r["status"]:
                self.assertEqual(answers["transfer97", r["index"]], r["status"])

    def test_competition_auto(self):
        self.check_entry_manifest("entry", 28, 28,
                                  "860461191a6d07e5ad1ed163dc5733e79a9007bc4d7b0cdc2b2a24354bdc9cd4")
        base = self.root / "cdcl"
        builds, routes, packing = {}, set(), {}
        for group, label, count in (("entry", "fresh", 112), ("wide", "wide", 368),
                                    ("focus", "focus", 65), ("reordered", "reordered", 65)):
            hosts = ("mac",) if group in entry_work.PACKING else ("ai01", "ai02")
            paths = [base / f"entry-{label}-{host}.jsonl.gz" for host in hosts]
            rows = entry_work.read(group, paths)
            self.assertEqual(len(rows), count)
            for r in rows:
                key = r["host"], r["mode"] == "kissat"
                self.assertEqual(builds.setdefault(key, r["solver"]), r["solver"])
                routes.add(r["selected"])
                if group in entry_work.PACKING:
                    self.assertEqual(r["selected"], "packing-sweep")
                    if r["status"]:
                        self.assertEqual(packing.setdefault(r["index"], r["status"]), r["status"])
        self.assertEqual(routes, entry_work.ROUTES)

    def test_entry_archive_rejects_changes(self):
        source = self.root / "cdcl/entry-reordered-mac.jsonl.gz"
        rows = entry_work.read("reordered", [source])
        with tempfile.TemporaryDirectory() as folder:
            bad = Path(folder) / "changed.gz"
            for change in (dict(selected="default"), dict(status="0"), dict(seed=0), rows[1]):
                with gzip.open(bad, "wt") as fp:
                    fp.write(json.dumps(dict(rows[0], **change)) + "\n")
                    for r in rows[1:]:
                        fp.write(json.dumps(r) + "\n")
                with self.assertRaisesRegex(ValueError, "invalid job"):
                    entry_work.read("reordered", [bad])

    def test_adaptive_choice_walk(self):
        manifest = self.root.parent / "ai/results/study-walk-controls.json"
        self.assertEqual(hashlib.sha256(manifest.read_bytes()).hexdigest(),
                         "4a81ed9de97acd93dca8c5cb63c04dcb4f3942c8725a88660e905988790c6d19")
        controls = matrix_work.inputs_for("walk-controls")
        self.assertEqual(len(controls), 40)
        self.assertEqual(sum(r["family"] == "connm" for r in controls), 29)
        answers = {}
        for test, count in (("walk", 200), ("walk-transfer", 400),
                            ("fixed-profile", 276), ("walk-long", 60)):
            paths = [self.root / "cdcl" / f"choice-{test}-ai0{i}.jsonl.gz" for i in (1, 2)]
            rows = matrix_work.read(paths, test)
            self.assertEqual(len(rows), count)
            for r in rows:
                if r["status"]:
                    key = r["group"], r["index"]
                    self.assertEqual(answers.setdefault(key, r["status"]), r["status"])
            if test not in ("walk", "walk-transfer"):
                continue
            off = {(r["index"], r["seed"]): r for r in rows if r["mode"] == "off"}
            cuts = [r for r in rows if r["mode"] == "adaptive" and r.get("Choice stalled")]
            self.assertTrue(cuts)
            for r in cuts:
                ref = off[r["index"], r["seed"]]
                for key in ("status", "model", "proof", *matrix_work.METRICS, *matrix_work.SPLIT):
                    self.assertEqual(ref[key], r[key])
            hit = cuts[0]
            batch = [r for r in rows if r["host"] == hit["host"]]
            with self.assertRaisesRegex(ValueError, "invalid choice walk"):
                matrix_work.validate([dict(r, **{"Choice moves": 1}) if r is hit else r
                                      for r in batch], hit["host"], test)

    def test_ordered_lbd(self):
        signatures = {}
        for host in (1, 2):
            path = self.root / "cdcl" / f"ordered-lbd-ai0{host}.csv.gz"
            with gzip.open(path, "rt") as f:
                rows = list(csv.DictReader(f))
            with patch("builtins.print"):
                propagation.report(rows, broad=True, ordered_lbd=True)
            for row in rows:
                sig = [row[k] for k in ("status", "model", "proof", *propagation.COUNTS)]
                self.assertEqual(signatures.setdefault(row["index"], sig), sig)
            rows[0]["ordered_lbd"] = str(1 - int(rows[0]["ordered_lbd"]))
            with self.assertRaises(ValueError):
                propagation.report(rows, broad=True, ordered_lbd=True)
        self.assertEqual(len(signatures), 144)

    def test_other_families(self):
        root = self.root / "cdcl"
        pack = matrix_work.inputs_for("combined")
        skip = {pack[i]["family"] for i in matrix_work.MISSES}
        expected = {i for i, r in enumerate(pack) if r["family"] not in skip}
        self.assertEqual(len(expected), 515)
        self.assertEqual(len({pack[i]["family"] for i in expected}), 55)
        answers, hosts, builds = {}, {}, {}
        for test, count in (("families", 2060), ("family-repeat", 440),
                            ("orders", 60), ("family-check", 1545),
                            ("color-clock", 160), ("family-final", 1545)):
            paths = [root / f"choice-{test}-ai0{i}.jsonl.gz" for i in (1, 2)]
            rows = matrix_work.read(paths, test)
            self.assertEqual(len(rows), count)
            indices = {r["index"] for r in rows}
            self.assertTrue(indices <= expected)
            for r in rows:
                if test in ("orders", "family-check", "color-clock", "family-final"):
                    version = "before" if test in ("orders", "family-check") else "after"
                    key = version, r["host"], r["mode"] == "kissat"
                    self.assertEqual(builds.setdefault(key, r["solver"]), r["solver"])
                if r["status"]:
                    self.assertEqual(answers.setdefault(r["index"], r["status"]), r["status"])
            if test == "families":
                self.assertEqual(indices, expected)
                hosts = {r["index"]: r["host"] for r in rows}
                batch = [r for r in rows if r["host"] == 1]
                hit = next(r for r in batch if r.get("Guarded width"))
                for change in ({"Guarded width": 193}, {"Order reductions": -1}):
                    with self.assertRaisesRegex(ValueError, "invalid relation counters"):
                        matrix_work.validate([dict(r, **change) if r is hit else r for r in batch], 1, test)
            elif test in ("family-check", "family-final"):
                self.assertEqual(indices, expected)
                for r in rows:
                    self.assertEqual(r["host"] == hosts[r["index"]], test == "family-final")
            elif test == "color-clock":
                self.assertEqual(indices, {i for i in expected if pack[i]["family"] == "sgen"})
                compared = {}
                for r in rows:
                    if r["mode"] in ("default", "relations"):
                        key = r["index"], r["seed"]
                        result = r["status"], r["model"], r["proof"], r.get("Conflicts")
                        self.assertEqual(compared.setdefault(key, result), result)
                self.assertEqual(len(compared), 40)
            elif test == "orders":
                self.assertEqual(indices, {i for i in expected if pack[i]["family"] == "gt-"})
                for r in rows:
                    if r["mode"] == "relations":
                        self.assertEqual((r["status"], r["Conflicts"]), (20, 0))
                        self.assertGreater(r["Order reductions"], 0)
            else:
                self.assertEqual(len(indices), 55)
                self.assertEqual(len({pack[i]["family"] for i in indices}), 55)
                base = {(r["host"], r["index"]): r for r in rows if r["mode"] == "default"}
                for r in rows:
                    if r["mode"] != "fast":
                        continue
                    ref = base[r["host"], r["index"]]
                    if ref["status"] and r["status"]:
                        for key in ("model", "proof", *matrix_work.METRICS, *matrix_work.SPLIT):
                            self.assertEqual(ref[key], r[key])

        sizes = {}
        for machine in ("mac", "ai01", "ai02"):
            rows = input_work.read(root / f"input-{machine}.jsonl.gz")
            self.assertEqual(len(rows), 2*len(expected))
            self.assertEqual({r["index"] for r in rows}, expected)
            for r in rows:
                self.assertEqual(sizes.setdefault(r["index"], r["size"]), r["size"])

    def test_kissat_misses(self):
        def load(test, n):
            paths = [self.root / "cdcl" / f"choice-{test}-ai0{i}.jsonl.gz" for i in (1, 2)]
            rows = matrix_work.read(paths, test)
            self.assertEqual(len(rows), n)
            return rows

        original = load("combined", 2260)
        answers, solved = {}, {}
        for r in original:
            if r["status"]:
                answers[r["index"]] = r["status"]
                solved.setdefault(r["mode"], set()).add(r["index"])
        misses = set(matrix_work.MISSES)
        self.assertEqual(misses, solved["kissat"] - solved["combined"])
        for test, count in (("misses", 198), ("recovery", 198), ("neighbors", 270),
                            ("remaining", 320), ("fallback", 264), ("outside", 800)):
            rows = load(test, count)
            for r in rows:
                if r["status"]:
                    self.assertEqual(answers.setdefault(r["index"], r["status"]), r["status"])
            indices = {r["index"] for r in rows}
            if test == "neighbors":
                self.assertEqual(len(indices), 45)
                self.assertTrue(indices.isdisjoint(misses))
            elif test == "outside":
                self.assertEqual(len(indices), 100)
                self.assertTrue(indices.isdisjoint(misses))
                pack = matrix_work.inputs_for("combined")
                self.assertEqual(len({pack[i]["family"] for i in indices}), 60)
            elif test == "remaining":
                self.assertEqual(indices, {291, 521})
            else:
                self.assertEqual(indices, misses)
            if test == "recovery":
                batch = [r for r in rows if r["host"] == 1]
                model = next(r for r in batch if r.get("walk_model"))
                for change in ({"route": "default"}, {"Support model": 1}, {"Pair resolvents": 1}):
                    with self.assertRaises(ValueError):
                        matrix_work.validate([dict(r, **change) if r is model else r
                                              for r in batch], 1, test)

    def test_combined_sample(self):
        path = self.root.parent / "ai/results/study-combined.json"
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                         "37f487ca9ff7c2b14abd4edaaff3fcf3645de4264b248b312480ae559a7a835c")
        cases = matrix_work.inputs_for("combined")
        self.assertEqual(len(cases), 565)
        self.assertEqual(len({r["family"] for r in cases}), 60)
        for field in ("gbd", "sha256", "name"):
            values = {r[field] for r in cases}
            self.assertEqual(len(values), len(cases))
            for p in path.parent.glob("study-*.json"):
                if p != path:
                    previous = json.loads(p.read_text())
                    self.assertTrue(values.isdisjoint(r.get(field) for r in previous
                                                      if isinstance(r, dict)), p)

    def test_choice_transfer_sample(self):
        path = self.root.parent / "ai/results/study-transfer.json"
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                         "9ab0e8df3f822b977c8c1db58fca89cd97aacc000535089f0ac5f1c618df8196")
        coloring = path.with_name("study-coloring.json")
        self.assertEqual(hashlib.sha256(coloring.read_bytes()).hexdigest(),
                         "4c4f039212d4e2d4ad84c9c6162723fb23fd4db87e3651610be19bed2c9798c3")
        cases = matrix_work.inputs_for("transfer")
        self.assertEqual(len(cases), 123)
        self.assertEqual(len({r["family"] for r in cases}), 32)
        cases += matrix_work.inputs_for("coloring")
        self.assertEqual(len(cases), 133)
        for field in ("gbd", "sha256"):
            sample = {r[field] for r in cases}
            self.assertEqual(len(sample), len(cases))
            for prev in path.parent.glob("study-*.json"):
                if prev not in (path, coloring):
                    self.assertTrue(sample.isdisjoint(row.get(field) for row in json.loads(prev.read_text())
                                                      if isinstance(row, dict)), prev)
        self.assertEqual(len(matrix_work.original_cases("transfer")), 24)

    def test_choice_panels(self):
        answers, gains, forced = {}, set(), []
        for test, count in (("matrix", 196), ("repeat", 48), ("mirror", 96), ("confirm", 96),
                            ("broad", 1324), ("reflect", 128), ("recheck", 48),
                            ("revised", 662), ("transfer", 492), ("replicate", 24),
                            ("colors", 108), ("ordered", 108), ("shuffle", 30)):
            paths = [self.root / "cdcl" / f"choice-{test}-ai0{i}.jsonl.gz" for i in (1, 2)]
            rows = matrix_work.read(paths, test)
            self.assertEqual(len(rows), count)
            for row in rows:
                if row["status"]:
                    key = row["group"], row["index"]
                    self.assertEqual(answers.setdefault(key, row["status"]), row["status"])

            def solved(mode):
                return {(r["group"], r["index"]) for r in rows
                        if r["mode"] == mode and r["status"]}

            if test == "matrix":
                gains = solved("choices") - solved("default")
            if test == "broad":
                gains = solved("auto") ^ solved("default")
                forced = [r for r in rows if r["mode"] == "choices"]
            if test == "transfer":
                self.assertEqual(solved("auto"), solved("choices"))
                gains = solved("auto") - solved("default")
            if test in ("repeat", "recheck", "replicate"):
                for host in (1, 2):
                    self.assertEqual(gains, {(g, i) for g, i, _ in matrix_work.panel(host, test)[0]})
            batch = [r for r in rows if r["host"] == 1]
            for bad in (batch[:-1], batch + batch[:1], [dict(batch[0], position=99)] + batch[1:]):
                with self.assertRaises(ValueError):
                    matrix_work.validate(bad, 1, test)
            if test == "recheck":
                for host in (1, 2):
                    skipped = [r for r in rows if r["host"] == host and r["group"] == "final"
                               and r["mode"] in ("default", "auto")]
                    self.assertEqual(len(skipped), 2)
                    self.assertEqual(len({(r["proof"], r["Conflicts"]) for r in skipped}), 1)
                    self.assertEqual(next(r["Choices selected"] for r in skipped if r["mode"] == "auto"), 0)
            if test in ("broad", "revised", "transfer"):
                controls = []
                if test == "revised":
                    # Reuse forced runs from the four-way comparison.
                    def assignments(batch):
                        return {(r["host"], r["seed"], r["group"], r["index"]) for r in batch}
                    self.assertEqual(assignments(rows), assignments(forced))
                    controls = forced
                audit = matrix_work.audit_choices(rows + controls)
                self.assertEqual(set(audit), {"default", "choices"})
                for selected, joint, identical in audit.values():
                    self.assertEqual(selected, joint)
                    self.assertEqual(joint, identical)
                hit = next(r for r in batch if r.get("Choices selected") and r["Signed swaps"])
                hit["Choices selected"] = 0
            elif test == "reflect":
                hit = next(r for r in batch if r.get("Mirror mismatches"))
                hit["Mirror mismatches"] = hit["Mirror limit"] + 1
            elif test in ("mirror", "confirm"):
                hit = next(r for r in batch if r.get("Mirror model"))
                hit["Mirror pairs"] = 0
            else:
                hit = next(r for r in batch if r.get("Signed swaps"))
                hit["Signed exclusions"] = hit["Signed swaps"] + 1
            with self.assertRaises(ValueError):
                matrix_work.validate(batch, 1, test)

    def test_color_permutations(self):
        # A bijective renaming with consistent signs must preserve complements.
        data = b"p cnf 3 2\n1 -2 3 0\n-1 2 -3 0\n"
        for seed in (2001, 2002):
            result = matrix_work.shuffle_colors(data, seed)
            self.assertEqual(result, matrix_work.shuffle_colors(data, seed))
            header, a, b = result.splitlines()
            self.assertEqual(header, b"p cnf 3 2")
            literals = list(map(int, a.split()))
            self.assertEqual(sorted(map(abs, literals)), [0, 1, 2, 3])
            self.assertEqual(list(map(int, b.split())), [-x for x in literals])
            with self.assertRaises(ValueError):
                matrix_work.shuffle_colors(data[:-3], seed)

        builds = {}
        for name in ("colors", "ordered", "unordered", "shuffle"):
            paths = [self.root / "cdcl" / f"choice-{name}-ai0{i}.jsonl.gz" for i in (1, 2)]
            rows = matrix_work.read(paths, "shuffle" if name == "unordered" else name)
            builds[name] = {(r["host"], r["solver"]) for r in rows if r["mode"] == "color"}
            if name == "shuffle":
                hits = [r for r in rows if r["mode"] == "color"]
                self.assertEqual(len(hits), 10)
                for row in hits:
                    self.assertEqual((row["status"], row["Conflicts"]), (20, 0))
                    self.assertGreater(row["Signed swaps"], 0)
        self.assertEqual(builds["colors"], builds["unordered"])
        self.assertEqual(builds["ordered"], builds["shuffle"])

    def test_transfer_activation(self):
        rows = matrix_work.read_activation(self.root / "cdcl" / "choice-selection.jsonl.gz",
                                           "transfer")
        self.assertEqual(sum(r["Choices selected"] for r in rows), 23)
        self.assertEqual(sum(bool(r["Signed swaps"]) for r in rows), 17)
        self.assertTrue(all(r["status"] or r["Choices selected"] or r["Startup work"]
                            or r["Conflicts"] for r in rows))

    def test_choice_activation(self):
        rows = matrix_work.read_activation(self.root / "cdcl" / "choice-activation.jsonl.gz")
        early = matrix_work.read_activation(self.root / "cdcl" / "choice-regular.jsonl.gz")

        def key(row):
            return row["group"], row["index"]

        self.assertEqual(len(rows), 331)
        self.assertEqual(list(map(key, rows)), list(map(key, early)))
        self.assertLess({key(r) for r in rows if r["Choices selected"]},
                        {key(r) for r in early if r["Choices selected"]})
        self.assertEqual({r["Choices selected"] for r in rows}, {0, 1})
        hit = next(r for r in rows if r["Signed swaps"])
        hit["Choices selected"] = 0
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.jsonl.gz"
            with gzip.open(path, "wt") as f:
                for r in rows:
                    f.write(json.dumps(r) + "\n")
            with self.assertRaises(ValueError):
                matrix_work.read_activation(path)

    def test_schur_controls(self):
        paths = [self.root / "cdcl" / f"schur-ai0{i}.jsonl.gz" for i in (1, 2)]
        rows = schur_work.read(paths)
        self.assertEqual(len(rows), 64)
        batch = [r for r in rows if r["host"] == 1]
        for bad in (batch[:-1], batch + batch[:1], [dict(batch[0], core=99)] + batch[1:]):
            with self.assertRaises(ValueError):
                schur_work.validate(bad, 1)
        inactive = next(r for r in batch if r["mode"] == "rephase")
        inactive["rephased"] = 1
        with self.assertRaises(ValueError):
            schur_work.validate(batch, 1)

        trace = self.load("cdcl/schur-reset.json")
        self.assertEqual([r["mode"] for r in trace], list(schur_trace.VARIANTS))
        self.assertEqual(len({r["solver"] for r in trace}), 1)
        winning = [r for r in rows if r["status"]]
        self.assertEqual([(r["seed"], r["mode"], r["conflicts"]) for r in winning],
                         [(1829, "default", 525901)] * 2)
        self.assertEqual({r["model"] for r in winning}, {trace[0]["model"]})
        self.assertEqual(trace[0]["matches"], 70)
        self.assertEqual(trace[0]["conflicts"], winning[0]["conflicts"])
        for row, reset in zip(trace, "OIBW"):
            self.assertEqual(row["resets"][:17], trace[0]["resets"][:17])
            self.assertEqual(row["resets"][17], [reset, 484579])
            self.assertEqual(row["status"], 10 if reset == "O" else 0)
            if not row["status"]:
                self.assertGreaterEqual(row["conflicts"], schur_work.CAP)
                self.assertIsNone(row["matches"])

    def test_structure_panels(self):
        answers = {}
        for test, count in (("broad", 561), ("school", 80), ("trials", 80), ("repeat", 48)):
            paths = [self.root / "cdcl" / f"structure-{test}-ai0{host}.jsonl.gz"
                     for host in (1, 2)]
            rows = structure_work.read(paths, test)
            self.assertEqual(len(rows), count)
            for row in rows:
                if row["status"]:
                    key = row["group"], row["index"]
                    self.assertEqual(answers.setdefault(key, row["status"]), row["status"])
            batch = [r for r in rows if r["host"] == 1]
            for bad in (batch[:-1], batch + batch[:1],
                        [dict(batch[0], position=99)] + batch[1:]):
                with self.assertRaises(ValueError):
                    structure_work.validate(bad, 1, test)
            default = next((r for r in batch if r["mode"] == "default" and r["status"]), None)
            if default:
                name, _ = structure_work.counters_for(test)[0]
                default[name] = 1
                with self.assertRaises(ValueError):
                    structure_work.validate(batch, 1, test)

    def test_search_gaps(self):
        def read(name):
            with gzip.open(self.root / 'cdcl' / (name + '.jsonl.gz'), 'rt') as f:
                return list(map(json.loads, f))

        work = read('gap-work')
        search_gaps.validate(work, None)
        deep = read('gap-diag')
        search_gaps.validate(deep, None, diagnostic=True)
        answers = {}
        for host in (1, 2):
            for recheck, prefix in [(False, 'gap'), (True, 'gap-recheck')]:
                rows = read(f'{prefix}-ai0{host}')
                search_gaps.validate(rows, host, recheck)
                for r in rows:
                    if r['status']:
                        key = r['group'], r['index']
                        self.assertEqual(answers.setdefault(key, r['status']), r['status'])
        with self.assertRaises(ValueError):
            search_gaps.validate(work[:-1], None)
        deep[0]['stable_decisions'] = deep[0]['Decisions'] + 1
        with self.assertRaises(ValueError):
            search_gaps.validate(deep, None, diagnostic=True)
        inactive = next(r for r in work if r['mode'] == 'guard' and not r['Guarded decisions'])
        inactive['Decisions'] += 1
        with self.assertRaises(ValueError):
            search_gaps.validate(work, None)

    def test_search_gap_extension(self):
        rows = self.load('cdcl/gap-long.json')
        keys = {(g, i, seed, mode) for g, i, seed in [('fresh', 9, 1823), ('wide', 38, 1829)]
                for mode in ('default', 'compact', 'kissat')}
        for r in rows:
            keys.remove((r['group'], r['index'], r['seed'], r['mode']))
            search_gaps.validate_result(r, True, 90, False, (), False)
        self.assertFalse(keys)

    def test_long_comparison(self):
        ai = self.root.parent / 'ai'
        with patch.object(sys, 'path', [str(ai), *sys.path]):
            from long_report import read, validate
        records = list(read(ai / 'results' / 'long.jsonl'))
        machines, groups = validate(records)
        self.assertEqual(set(machines), {'ai01', 'ai02'})
        self.assertEqual(len(groups), 72)
        self.assertEqual(len(records), 2 + 36 * 2 * 3)
        for invalid in (records[:-1], records[1:], records + [records[-1]], records[:-6]):
            with self.assertRaises(ValueError):
                validate(invalid)
        row = records[-1]
        for change in (dict(core=0), dict(host='other'), dict(mode='unplanned'),
                       dict(seed=0), dict(expected=0), dict(status=30-row['expected'], par2=1),
                       dict(status=0, par2=30), dict(status=row['expected'], par2=31),
                       dict(cpu=float('nan')), dict(rss_kib=0)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate(records[:-1] + [dict(row, **change)])
        for change in (dict(manifest='bad'), dict(seconds=4), dict(siblings={})):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate([dict(records[0], **change), *records[1:]])

    def test_stall_comparison(self):
        ai = self.root.parent / 'ai'
        with patch.object(sys, 'path', [str(ai), *sys.path]):
            from long_report import read, STALL, validate
        rows = list(read(ai / 'results' / 'stall-long.jsonl'))
        _, groups = validate(rows, STALL)
        self.assertEqual(len(groups), 36)
        self.assertEqual(len(rows), 2 + 18 * 2 * 4)
        with self.assertRaises(ValueError):
            validate(rows)
        with self.assertRaises(ValueError):
            validate([row for row in rows if row.get('mode') != 'stall'], STALL)
        j = next(i for i, row in enumerate(rows) if row.get('mode') == 'stall' and row['status'])
        for events in ([[1024, 1, 1]], [[9216, 3, 0]], [[9216, 2, 1], [17408, 2, 1]],
                       [[9216, 4, 1]], [[9216, 1, 2]]):
            with self.subTest(events=events), self.assertRaises(ValueError):
                validate([*rows[:j], dict(rows[j], windows=events), *rows[j+1:]], STALL)

    def test_samples(self):
        traces = self.load('satcomp-search-samples.json')
        baseline = self.load('satcomp-support-paired.json')
        self.assertEqual(set(traces['by_gbd']), set(baseline['paired']['300']['kissat_only']))
        self.assertEqual(traces['manifest_sha256'], self.sha('satcomp-a89ca16.json'))
        for trace in traces['by_gbd'].values():
            previous = 0
            for sample in trace['samples']:
                self.assertEqual(len(sample), len(traces['columns']))
                row = dict(zip(traces['columns'], sample))
                self.assertGreaterEqual(row['cpu'], previous)
                previous = row['cpu']
                for stable, total in [('decisions', 'decisions'), ('restarts', 'restarts'),
                                      ('learned', 'learned_clauses'), ('glue', 'glue_clauses')]:
                    self.assertLessEqual(row['stable_' + stable], row[total])
            self.assertEqual(row['final'], 1)

    def test_paired_summary(self):
        scores = self.load('satcomp-holdout-paired.json')['scores']
        rows = [line.split() for line in compare_pinned.summary(scores).splitlines()[1:]]
        self.assertEqual([row[:5] for row in rows], [
            ['60s', 'bsat', '7', '10', '17'], ['60s', 'kissat', '6', '4', '10'],
            ['300s', 'bsat', '9', '10', '19'], ['300s', 'kissat', '11', '5', '16']])

    def test_model_recovery(self):
        report = self.load('satcomp-model-recovery.json')
        original = self.load('satcomp-holdout-paired.json')
        self.assertEqual(report['manifest_sha256'], self.sha(original['manifest']))
        repeat = self.load('satcomp-competition-repeat.json')
        self.assertEqual(report['sha256']['before'], repeat['binary_sha256'])
        sat = {Path(r['path']).name[:32] for r in self.load(original['manifest'])['cases']
               if r['expected'] == 'SAT'}
        selected = report['by_gbd']
        self.assertEqual(len(selected), 3)
        self.assertTrue(selected.keys() <= sat - original['solved_seconds']['bsat'].keys())
        self.assertEqual(len(selected.keys() & original['solved_seconds']['kissat'].keys()), 2)
        for pair in selected.values():
            self.assertEqual(pair['before']['status'], 'UNKNOWN')
            self.assertGreaterEqual(pair['before']['seconds'], report['timeout'])
            self.assertEqual(pair['candidate']['status'], 'SAT')
            self.assertTrue(pair['candidate']['verified'])
            self.assertLessEqual(pair['candidate']['seconds'], report['timeout'])

    def test_choice_controls(self):
        controls = self.load('satcomp-choice-controls.json')
        recovery = self.load('satcomp-model-recovery.json')
        tuning = controls['tuning']
        self.assertEqual(tuning['manifest_sha256'], recovery['manifest_sha256'])
        self.assertEqual(controls['sha256']['candidate'], recovery['sha256']['candidate'])
        self.assertEqual(tuning['by_gbd'].keys(), recovery['by_gbd'].keys())
        for pair in tuning['by_gbd'].values():
            for times in pair.values():
                self.assertEqual(len(times), len(tuning['seeds']))
                self.assertTrue(all(t is None or 0 <= t <= tuning['timeout'] for t in times))
            self.assertEqual([t is None for t in pair['candidate']],
                             [t is None for t in pair['optimized']])
        control = controls['validation']
        self.assertEqual(control['manifest_sha256'], self.sha('satcomp-validation.json'))
        report = self.load('satcomp-validation-paired.json')
        self.assertEqual(controls['sha256']['candidate'], report['sha256']['bsat'])
        self.assertEqual(controls['revision']['candidate'], report['revision'])
        self.assertIn(control['gbd'], report['solved_seconds']['bsat'])
        runs = control['runs']
        self.assertEqual(runs['disabled']['options'], ['--no-choice-walk'])
        for name, run in runs.items():
            binary = 'optimized' if name == 'optimized' else 'candidate'
            self.assertEqual(run['sha256'], controls['sha256'][binary])
            self.assertEqual(run['status'], 'SAT')
            self.assertTrue(run['verified'])
            self.assertLessEqual(run['seconds'], control['timeout'])

    def test_paired_scores(self):
        for name in ('holdout', 'validation'):
            with self.subTest(sample=name):
                self.check_scores(self.load(f'satcomp-{name}-paired.json'))

    def check_scores(self, report):
        self.assertEqual(report['manifest_sha256'], self.sha(report['manifest']))
        expected = {Path(r['path']).name[:32]: r['expected']
                    for r in self.load(report['manifest'])['cases']}
        self.assertEqual(report['instances'], len(expected))
        self.assertEqual(set(report['scores']), {'60', '300'})
        for cutoff, scores in report['scores'].items():
            solved = {}
            for name, score in scores.items():
                times = report['solved_seconds'][name]
                self.assertTrue(set(times) <= expected.keys())
                rows = [dict(verified=k in times, status=label if k in times else 'UNKNOWN',
                             seconds=times.get(k, report['timeout'])) for k, label in expected.items()]
                self.assertEqual(suite_runner.score_cutoff(rows, int(cutoff)), score)
                solved[name] = {k for k, seconds in times.items() if seconds <= int(cutoff)}
            a, b = solved['bsat'], solved['kissat']
            self.assertEqual(report['paired'][cutoff], dict(
                common=len(a & b), bsat_only=sorted(a-b), kissat_only=sorted(b-a)))

    def test_independent_coverage(self):
        for name in ('competition', 'holdout', 'validation'):
            checks = self.load(f'satcomp-{name}-checks.json')
            report = self.load(checks['report'])
            self.assertEqual(checks['report_sha256'], self.sha(checks['report']))
            self.assertEqual(report['manifest_sha256'], self.sha(checks['manifest']))
            self.assertEqual(checks['manifest_sha256'], report['manifest_sha256'])
            expected = {Path(r['path']).name[:32]: r['expected']
                        for r in self.load(checks['manifest'])['cases']}
            times = report['solved_seconds']
            if 'bsat' in times:
                self.assertEqual(checks['binary_sha256'], report['sha256']['bsat'])
                self.assertEqual(checks['revision'], report['revision'])
                times = times['bsat']
            if 'repeat_report' in checks:
                self.assertEqual(checks['repeat_sha256'], self.sha(checks['repeat_report']))
                repeat = self.load(checks['repeat_report'])
                self.assertEqual(repeat['manifest_sha256'], report['manifest_sha256'])
                self.assertEqual(repeat['binary_sha256'], checks['proof-fix']['binary_sha256'])
                more = repeat['solved_seconds']
                self.assertEqual(repeat['gained'], sorted(more.keys() - times.keys()))
                self.assertEqual(repeat['lost'], sorted(times.keys() - more.keys()))
                for run in (report, repeat):
                    measured = run['solved_seconds']
                    self.assertTrue(set(measured) <= expected.keys())
                    rows = [dict(verified=k in measured, status=v if k in measured else 'UNKNOWN',
                                 seconds=measured.get(k, run['timeout'])) for k, v in expected.items()]
                    for cutoff, score in run['scores'].items():
                        self.assertEqual(suite_runner.score_cutoff(rows, int(cutoff)), score)
                times = {**times, **more}
            required = {k for k in times if expected[k] == 'UNSAT'}
            self.assertEqual(required, set(checks['by_gbd']))
            self.assertEqual(checks['checked'], len(required))
            drat = 0
            for entry in checks['by_gbd'].values():
                if entry['method'] == 'binary DRAT':
                    drat += 1
                    self.assertRegex(entry['proof_sha256'], r'^[a-f0-9]{64}$')
                    self.assertGreater(entry['proof_bytes'], 0)
                else:
                    self.assertEqual(entry['method'], 'exhaustive unit propagation')
                    self.assertIn(entry['split_variables'], range(33))
                    self.assertRegex(entry['kernel_input_sha256'], r'^[a-f0-9]{64}$')
            self.assertEqual(drat, checks['binary_drat'])
            self.assertEqual(len(required) - drat, checks['exhaustive'])


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.input = self.root/'case.cnf'; self.input.write_text('p cnf 1 2\n1 0\n-1 0\n')
        self.solver = self.root/'solver.py'
        self.solver.write_text("import sys\nfrom pathlib import Path\nPath(sys.argv[1]).write_bytes(b'a\\x02\\x00\\x00')\nprint('s UNSATISFIABLE')\nsys.exit(20)\n")
        self.saved = self.root/'saved'
        self.config = dict(input=str(self.input), command=[sys.executable,str(self.solver),'{proof}'],
                           timeout=5, checker=None, check_timeout=0.5, retain_unverified=str(self.saved))

    def metadata(self, result):
        saved = Path(result['artifacts']['directory'])
        self.assertEqual(digest(saved/'run.json'),result['artifacts']['metadata_sha256'])
        metadata = json.loads((saved/'run.json').read_text())
        for name, info in metadata['files'].items():
            self.assertEqual(digest(saved/name),info['sha256'])
            self.assertEqual((saved/name).stat().st_size,info['bytes'])
        self.assertEqual((saved/'input.cnf').read_bytes(),self.input.read_bytes())
        return saved, metadata

    def test_score_cutoff(self):
        rows = [dict(status=status, verified=verified, seconds=t)
                for status, verified, t in [('SAT', True, 60), ('UNSAT', True, 61),
                                            ('UNKNOWN', False, 300), ('PROOF_FAIL', False, 5)]]
        self.assertEqual(suite_runner.score_cutoff(rows, 60),
                         dict(SAT=1, UNSAT=0, UNKNOWN=2, failed=1, mean_par2=105))
        self.assertEqual(suite_runner.score_cutoff(rows, 300),
                         dict(SAT=1, UNSAT=1, UNKNOWN=1, failed=1, mean_par2=330.25))

    def test_walk_and_preprocessing_stats(self):
        stats = suite_runner.parse_solver_stats(
            'c Support nodes      : 74\nc Cover walk flips  : 512\nc Weighted walk flips: 321\nc Local search flips: 0\nc Initial n-ary merges: 3\n'
            'c Symmetry clauses: 2\nc Congruence clauses: 4\nc Restarts : 7\n')
        self.assertEqual(stats, dict(support_nodes=74, cover_walk_flips=512, weighted_walk_flips=321, local_search_flips=0,
                                     initial_n_ary_merges=3, symmetry_clauses=2,
                                     congruence_clauses=4, restarts=7))

    def test_paired_counts(self):
        def row(path, solved):
            return dict(path=path, family="f", expected="SAT", verified=solved,
                        status="SAT" if solved else "UNKNOWN")

        left = [row("a", True), row("b", False), row("c", True), row("d", False)]
        right = [row("d", False), row("c", True), row("b", True), row("a", False)]
        self.assertEqual(suite_runner.paired_counts(left, right),
                         {"f": dict(both=1, gained=1, lost=1, neither=1)})
        for bad in (right[:-1], right + right[:1], [dict(r, family="g") for r in right]):
            with self.assertRaises(ValueError):
                suite_runner.paired_counts(left, bad)

    def test_disagreement_fails_run_and_preserves_report(self):
        self.input.write_text("p cnf 1 1\n1 0\n")
        second = self.root / "other"
        second.mkdir()
        duplicate = second / self.input.name
        duplicate.write_text(self.input.read_text())
        items = suite_runner.load_instances([], [self.input, duplicate], [])
        self.assertEqual(len({item["rel_path"] for item in items}), 2)

        report = self.root / "report.json"
        sat = "print('s SATISFIABLE');print('v 1 0');exit(10)"
        unsat = "print('s UNSATISFIABLE');exit(20)"
        cmd = [sys.executable, suite_runner.__file__, "--dir", str(self.input),
               "--solver", "sat=" + shlex.join([sys.executable, "-c", sat]),
               "--solver", "unsat=" + shlex.join([sys.executable, "-c", unsat]),
               "--output", str(report)]
        run = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertIn("CROSS-SOLVER DISAGREEMENT", run.stdout)
        self.assertEqual(json.loads(report.read_text())["baseline"], "sat")

    def test_frozen_manifests_are_disjoint(self):
        seen, hashes = set(), set()
        for name, (count, _) in fetch_corpora.FROZEN_PACKS.items():
            report = fetch_corpora.SCRIPT_DIR.parent / 'benchmark_results' / (name + '.json')
            cases = json.loads(report.read_text())['cases']
            self.assertEqual(len(cases), int(count))
            for case in cases:
                key = Path(case['path']).name.split('-')[0]
                self.assertNotIn(key, seen)
                seen.add(key)
                self.assertRegex(case['sha256'], r'^[a-f0-9]{64}$')
                self.assertNotIn(case['sha256'], hashes)
                hashes.add(case['sha256'])
                if name == 'satcomp-scpc':
                    self.assertIn('-SCPC-', case['path'])
                    self.assertEqual(case['expected'], 'SAT')
            if name in ('satcomp-large', 'satcomp-long'):
                for year in fetch_corpora.SATCOMP_TRACKS:
                    for verdict in ('SAT', 'UNSAT'):
                        group = [c for c in cases if c['path'].startswith(year + '/')
                                 and c['expected'] == verdict]
                        self.assertEqual(len(group), 5 if name == 'satcomp-large' else 6)
                        if name == 'satcomp-large':
                            self.assertTrue(all(2 << 20 <= c['compressed_bytes'] <= 6 << 20 for c in group))
                        else:
                            self.assertTrue(all(0 < c['compressed_bytes'] <= 8 << 20 for c in group))

    def test_frozen_competition_pack(self):
        sample = self.root / 'satcomp-2025'
        report_dir = self.root / 'benchmark_results'
        report_dir.mkdir()
        key = 'a' * 32
        path = f'satcomp-2025-sat/{key}-case.cnf.xz'
        body = b'pinned bytes'
        case = dict(path='satcomp-2025/' + path, expected='SAT',
                    sha256=hashlib.sha256(body).hexdigest())
        (report_dir / 'satcomp-a89ca16.json').write_text(json.dumps(dict(cases=[case])))
        with patch.object(fetch_corpora, 'SCRIPT_DIR', self.root / 'scripts'), \
             patch.object(fetch_corpora, 'CORPORA_ROOT', self.root), \
             patch.object(suite_runner, 'CORPORA_ROOT', self.root), \
             patch.object(fetch_corpora, 'http_get', return_value=body) as get:
            pack = fetch_corpora.fetch_frozen_competition()
            url = f'https://benchmark-database.de/file/{key}'
            get.assert_called_once_with(url, timeout=120)
            (sample / path).parent.mkdir(parents=True)
            (sample / path).write_bytes(body)
            (sample / 'manifest.json').write_text(json.dumps(dict(instances=[dict(path=path, source=url)])))
            cases = suite_runner.load_instances(['satcomp-2025', 'satcomp-a89ca16'], [], [])
            self.assertEqual(len(cases), 1)
            (report_dir / 'satcomp-large.json').write_text(json.dumps(dict(cases=[case])))
            large = fetch_corpora.fetch_frozen_competition(name='satcomp-large')
            self.assertEqual((large / case['path']).read_bytes(), body)
            self.assertNotEqual(large, pack)
            (pack / case['path']).write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
                fetch_corpora.fetch_frozen_competition()

    def test_streamed_verification_requires_complete_dimacs(self):
        output = "s SATISFIABLE\nv 1 -2 0\n"
        for text in ("", "-1 0\n", "-1 0\np cnf 2 0\n",
                     "p cnf 2 1\np cnf 2 1\n1 0\n", "p cnf 2 1\n1\n",
                     "p cnf 2 2\n1 0\n%\n", "p cnf 2 0\n1 0\n",
                     "p cnf 1 1\n1 0\n", "p cnf 2 1\n1 -3 0\n",
                     "p cnf x 1\n1 0\n", "p wcnf 2 1\n1 0\n",
                     "p cnf 2 1\n1 bad 0\n", "p cnf 2 1\n1_0 0\n"):
            with self.subTest(text=text):
                self.input.write_text(text)
                valid, diagnostic = suite_runner.verify_model_streaming(self.input, output)
                self.assertFalse(valid)
                self.assertTrue(diagnostic)
        self.input.write_text("c input\np cnf 2 2\n1\nc continue\n2 0 -2 0\n%\n0\n")
        self.assertEqual(suite_runner.verify_model_streaming(self.input, output), (True, ""))
        self.input.write_text("p cnf 0 0\n")
        self.assertEqual(suite_runner.verify_model_streaming(self.input, "v 0\n"), (True, ""))

    def test_wide_runner_input_is_stable_through_verification(self):
        original = "p cnf 1 1\n1 0\n"
        case = dict(abs_path=str(self.input), rel_path=self.input.name, family="snapshot")
        for literal in ("1", "-1"):
            self.input.write_text(original)
            program = ("import sys\nfrom pathlib import Path\n"
                       "assert Path(sys.argv[1]).read_text() == " + repr(original) + "\n"
                       "Path(sys.argv[2]).write_text('p cnf 1 1\\n-1 0\\n')\n"
                       "print('s SATISFIABLE\\nv ' + sys.argv[3] + ' 0')\nraise SystemExit(10)")
            row = run_one("test", [sys.executable, "-c", program, "{input}", str(self.input), literal],
                          case, 5, save_failures=self.root)
            self.assertEqual(row["status"], "SAT" if literal == "1" else "INVALID_MODEL")
            if literal == "-1":
                saved = self.root / f"test_{self.input.stem}_INVALID_MODEL" / self.input.name
                self.assertEqual(saved.read_text(), original)

    def test_wide_runner_does_not_score_truncated_sat_input(self):
        self.input.write_text("p cnf 1 2\n1 0\n")
        case = dict(abs_path=str(self.input), rel_path=self.input.name, family="trivial")
        command = [sys.executable, "-c", "print('s SATISFIABLE\\nv 1 0');raise SystemExit(10)"]
        row = run_one("test", command, case, 5)
        self.assertEqual(row["status"], "INVALID_MODEL")
        self.assertFalse(row["verified"])
        self.assertEqual(row["par2"], 10)

    def test_wide_runner_rejects_conflicting_answers_and_trailing_model_data(self):
        self.input.write_text("p cnf 1 1\n1 0\n")
        case = dict(abs_path=str(self.input), rel_path=self.input.name, family="trivial")
        for output, status in (
            ("s SATISFIABLE\ns UNSATISFIABLE\nv 1 0", "ERROR"),
            ("s SATISFIABLE\nv 1 0 -1", "INVALID_MODEL"),
            ("s SATISFIABLE\nv 1 0\nv 1 0", "INVALID_MODEL"),
            ("s SATISFIABLE\nv 1\nv 0", "SAT"),
        ):
            command = [sys.executable, "-c", f"print({output!r}); raise SystemExit(10)"]
            row = run_one("test", command, case, 5)
            self.assertEqual(row["status"], status)
            self.assertEqual(row["verified"], status == "SAT")

    def test_wide_runner_requires_requested_proof_check(self):
        checker = self.root / 'checker'
        checker.write_text(f'#!{sys.executable}\nimport time\ntime.sleep(5)\n')
        checker.chmod(0o755)
        case = dict(abs_path=str(self.input), rel_path=self.input.name,
                    family='trivial', expected='UNSAT')
        for command, diagnostic in (
            ([sys.executable, str(self.solver), '{proof}'], 'proof checker timed out'),
            ([sys.executable, '-c', 'print("s UNSATISFIABLE"); raise SystemExit(20)'],
             'solver produced no proof file'),
        ):
            with self.subTest(reason=diagnostic):
                row = run_one('test', command, case, 5, checker=str(checker), check_timeout=0.1)
                self.assertEqual(row['status'], 'PROOF_FAIL')
                self.assertEqual(row['diagnostic'], diagnostic)
                self.assertFalse(row['proof_checked'])
                self.assertFalse(row['verified'])
                self.assertEqual(row['par2'], 10)
        row = run_one('test', [sys.executable, '-c', 'print("s UNSATISFIABLE"); raise SystemExit(20)'],
                      case, 5, use_proof=True)
        self.assertEqual(row['status'], 'PROOF_FAIL')

    def test_wide_runner_competition_output_directory(self):
        checker = self.root / "checker"
        checker.write_text(f"#!{sys.executable}\nfrom pathlib import Path\nimport sys\n"
                           "p = Path(sys.argv[2])\n"
                           "if p.name == 'proof.out' and p.read_bytes() == b'0\\n': print('s VERIFIED')\n")
        checker.chmod(0o755)
        case = dict(abs_path=str(self.input), rel_path=self.input.name,
                    family="trivial", expected="UNSAT")
        solver = ("from pathlib import Path\nimport sys\n"
                  "if len(sys.argv) != 3: raise SystemExit(2)\n"
                  "(Path(sys.argv[2]) / 'proof.out').write_bytes(b'0\\n')\n"
                  "print('s UNSATISFIABLE')\nraise SystemExit(20)")
        row = run_one("entry", [sys.executable, "-c", solver, "{input}", "{proof_dir}"],
                      case, 5, checker=str(checker), use_proof=True, binary_proof=True)
        self.assertEqual(row["status"], "UNSAT")
        self.assertTrue(row["proof_checked"] and row["verified"])
        self.assertEqual(row["proof_bytes"], 2)
        self.assertFalse(row["timed_out"])

    def test_timeout_keeps_exact_evidence_and_penalty(self):
        checker = self.root/'checker'
        checker.write_text(f'#!{sys.executable}\nimport time\nprint("partial checker output",flush=True)\ntime.sleep(10)\n')
        checker.chmod(0o755); self.config['checker']=str(checker)
        result = worker(self.config)
        self.assertEqual(result['status'],'UNSAT'); self.assertFalse(result['verified'])
        self.assertEqual(result['par2'],10); self.assertEqual(result['diagnostic'],'proof check timed out')
        saved, metadata = self.metadata(result)
        self.assertEqual((saved/'proof.drat').read_bytes(),b'a\x02\x00\x00')
        self.assertIn('partial checker output',(saved/'checker-out').read_text())
        self.assertIn('UNSATISFIABLE',(saved/'out').read_text())
        self.assertFalse(metadata['result']['verified'])
        self.assertFalse(Path(metadata['executed_command'][2]).exists())

    def test_repeats_do_not_overwrite(self):
        first = worker(self.config); second = worker(self.config)
        a, _ = self.metadata(first); b, _ = self.metadata(second)
        self.assertNotEqual(a,b)
        self.assertEqual((a/'proof.drat').read_bytes(),(b/'proof.drat').read_bytes())

    def test_checker_success_requires_recognized_exit_and_exact_marker(self):
        for code, output, expected in [(0,'s VERIFIED\n',True),(1,'s VERIFIED\n',False),
                                       (-11,'s VERIFIED\n',False),(0,'c expected s VERIFIED\n',False),
                                       (0,'s NOT VERIFIED\n',False),(0,'',False),
                                       (0,'VERIFIED\n',False),(0,'s VERIFIED extra\n',False),
                                       (1,'c trivial UNSAT\ns VERIFIED\n',True),
                                       (2,'c trivial UNSAT\ns VERIFIED\n',False),
                                       (-11,'c trivial UNSAT\ns VERIFIED\n',False),
                                       (0,'s VERIFIED\ns NOT VERIFIED\n',False)]:
            result=subprocess.CompletedProcess([],code,stdout=output,stderr='')
            self.assertEqual(checker_verified(result),expected)
            self.assertEqual(wide_verified(output, '', code), expected)
            self.assertEqual(gate_verified(code, output, ''), expected)
        self.assertFalse(wide_verified('', 's VERIFIED', 0))
        self.assertFalse(gate_verified(0, 's VERIFIED', 's NOT VERIFIED'))
        checker=self.root/'checker'
        checker.write_text(f'#!{sys.executable}\nimport sys\nprint("s VERIFIED")\nsys.exit(1)\n')
        checker.chmod(0o755); self.config['checker']=str(checker)
        result=worker(self.config)
        self.assertEqual(result['status'],'ERROR'); self.assertFalse(result['verified'])
        self.assertEqual(result['par2'],10)
        saved, _=self.metadata(result)
        self.assertEqual((saved/'checker-out').read_text(),'s VERIFIED\n')

    def test_real_checker_trivial_unsat(self):
        checker=os.environ.get('DRAT_TRIM') or shutil.which('drat-trim')
        if not checker:self.skipTest('set DRAT_TRIM to run external checker compatibility cases')
        inputs=['p cnf 1 1\n0\n','p cnf 1 2\n1 0\n-1 0\n',
                'p cnf 2 3\n1 0\n-1 2 0\n-2 0\n']
        proof=self.root/'proof'
        for text in inputs:
            self.input.write_text(text)
            for data in [b'0\n',b'a\x00']:
                proof.write_bytes(data)
                checked=subprocess.run([checker,str(self.input),str(proof)],capture_output=True,text=True,timeout=10)
                self.assertTrue(checker_verified(checked),(checked.returncode,checked.stdout,checked.stderr))

    def test_verified_and_unknown_do_not_retain(self):
        self.input.write_text('p cnf 1 1\n1 0\n')
        for code, output in [(10,'s SATISFIABLE\nv 1 0'),(0,'s UNKNOWN')]:
            self.solver.write_text(f'import sys\nprint({output!r})\nsys.exit({code})\n')
            result=worker(self.config)
            self.assertNotIn('artifacts',result)
            self.assertFalse(self.saved.exists())
            self.assertEqual(result['verified'],code==10)

    def test_invalid_model_retains_error(self):
        self.input.write_text('p cnf 1 1\n1 0\n')
        self.solver.write_text("import sys\nprint('s SATISFIABLE\\nv -1 0')\nsys.exit(10)\n")
        result=worker(self.config)
        self.assertEqual(result['status'],'ERROR'); self.assertFalse(result['verified'])
        self.assertEqual(result['par2'],10)
        saved, _ = self.metadata(result)
        self.assertIn('v -1 0',(saved/'out').read_text())

    def test_disabled_and_cli(self):
        result=worker({**self.config,'retain_unverified':None})
        self.assertNotIn('artifacts',result); self.assertFalse(self.saved.exists())
        output=self.root/'report.json'
        command=[sys.executable,str(Path(__file__).with_name('benchmark.py')),
                 '--solver','fake='+shlex.join(self.config['command']),
                 '--retain-unverified',str(self.saved),'--repeats','1',
                 '--output',str(output),str(self.input)]
        run=subprocess.run(command,capture_output=True,text=True,timeout=10)
        self.assertEqual(run.returncode,0,run.stderr)
        report=json.loads(output.read_text())
        self.assertEqual(report['summary']['fake']['verified_runs'],0)
        self.metadata(report['runs'][0])


if __name__ == '__main__':
    unittest.main()
