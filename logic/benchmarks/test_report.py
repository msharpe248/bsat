"""Exercise the report checks offline, including corrupted answers and costs."""
import hashlib
import json
import unittest
from pathlib import Path

from test_timed import TimedTests
from test_cliques import MaskBoundTests
from test_words import WordTests
from test_overflow import OverflowTests
from test_gates import GateTests
from test_loops import LoopTests
from test_residual import ResidualTests
from test_load import LoadTests
from test_border import BorderTests
from test_pcregs import RegisterTests
from test_third_release import ThirdReleaseTests
from test_fourth_release import FourthReleaseTests
from test_fifth_release import FifthReleaseTests
from test_calysto import EquationTests
from test_eventlog import EventlogTests
from test_watch_study import WatchStudyTests
from test_growth_study import GrowthTests
from test_arena_study import ArenaTests
from test_variable_study import VariableTests
from test_submission_study import SubmissionTests
from test_replay_study import ReplayTests
from test_unit_study import UnitScanTests
from test_priority_study import PriorityTests
from test_gray_study import GrayTests
from test_division_study import DivisionTests
from test_shift_study import ShiftTests
from test_inline_study import InlineTests
from test_command_study import CommandTests
from test_model_label_study import ModelLabelTests
from test_assignment_study import AssignmentTests
from test_assertion_study import AssertionTests
from test_info_study import InfoTests
from test_namespace_study import NamespaceTests
from test_channel_study import ChannelTests
from test_order_study import OrderTests
from test_translation_study import TranslationTests
from check import check
from compare import regressions, verify
from mixed import generate
from fetch import HERE, digest
from external_run import check as check_external
from external_models import fix
from sessions import session
from lifetimes import workload
from run import LIMIT, classify, summary


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((HERE.parent / "benchmark_results/qfbv-dev-1.json").read_text())
        self.rows = self.data["rows"]

    def test_baseline(self):
        self.assertEqual(len(check(self.data)), 8)

    def test_paired_results(self):
        for host in ("ai01", "ai02"):
            folder = HERE.parent / "benchmark_results"
            reference = json.loads((folder / f"dev1-{host}.json").read_text())
            check(reference)
            pair = json.loads((folder / f"mixed-1-{host}.json").read_text())
            self.assertEqual(reference["executables"]["bsat"], pair["binaries"]["baseline"])
            self.assertFalse(regressions(pair))
            study = json.loads((folder / f"dot-4-{host}.json").read_text())
            self.assertEqual(study["sources"], pair["sources"])
            self.assertEqual(study["input"], "dot_product.4_bit.smt2")
            self.assertEqual(set(study["rows"]), {"original", "all", "without-reordering",
                                                  "without-sharing", "without-folding"})
            for variant in study["rows"].values():
                self.assertEqual(len(variant["runs"]), 5)
                for trial in variant["runs"]:
                    self.assertEqual((trial["reply"], trial["exit"]), ("unsat", 0))
                    self.assertTrue(0 <= trial["wall_s"] <= study["limit_s"])
            result = pair["rows"]["saturate-5-sat.smt2"]["runs"]["simplify"]
            result[0] = "sat\n((x #b0) (y #b1))"
            with self.assertRaisesRegex(ValueError, "saturate-5"):
                verify(pair)
            result[:] = ["timeout", LIMIT, LIMIT, 1024]
            self.assertTrue(regressions(pair))

    def test_external(self):
        base = HERE.parent / "benchmark_results"
        proofs = json.loads((base / "external-1-proofs.json").read_text())
        for host in ("ai01", "ai02"):
            def path(study):
                return base / f"external-1-{study}-{host}.json"

            before = json.loads(path("baseline").read_text())
            candidate = json.loads(path("candidate").read_text())
            counts = check_external(before)
            counts.update(check_external(candidate))
            self.assertEqual(before["backend"], candidate["backend"])
            self.assertEqual(before["cpu"], candidate["cpu"])
            self.assertEqual(before["core"], candidate["core"])
            for totals in counts.values():
                self.assertFalse(totals["disagreement"] or totals["crash"])
            self.assertEqual(counts["simplify"]["sat"], 188)
            self.assertEqual(counts["simplify"]["unsat"], 317)
            models = json.loads(path("models").read_text())
            self.assertEqual(models["candidate"], digest(path("candidate")))
            self.assertEqual(models["manifest"], candidate["manifest"])
            self.assertEqual(proofs["manifest"], candidate["manifest"])
            self.assertEqual(proofs["sources"], candidate["sources"])
            if host == "ai01":
                self.assertEqual(proofs["candidate"], digest(path("candidate")))
            for key, row in candidate["rows"].items():
                self.assertEqual(key in models["rows"], row["simplify"][:2] == ["match", "sat"])
                self.assertEqual(key in proofs["rows"], row["simplify"][:2] == ["match", "unsat"])
            self.assertEqual(len(models["rows"]), 188)
            self.assertEqual(len(proofs["rows"]), 317)
            for verifier, values, checksum in models["rows"].values():
                self.assertIn(verifier, models["tools"])
                self.assertEqual(models["tools"][verifier], before["tools"][verifier])
                self.assertGreaterEqual(values, 0)
                self.assertRegex(checksum, "^[0-9a-f]{64}$")
            sessions = json.loads(path("sessions").read_text())
            self.assertEqual(sessions["sources"], candidate["sources"])
            self.assertEqual(sessions["candidate"], candidate["tools"]["original"])
            self.assertEqual(sessions["baseline"], before["tools"]["baseline"])
            for name in ("changing", "repeated"):
                workload = sessions["workloads"][name]
                text, expected = session(name == "changing", sessions["rounds"])
                self.assertEqual(workload["input"], hashlib.sha256(text.encode()).hexdigest())
                self.assertEqual(workload["queries"], len(expected))
                for mode in ("fresh", "previous", "current"):
                    runs = workload["runs"][mode]
                    self.assertEqual(len(runs), 6)
                    for trial in runs:
                        self.assertEqual(trial["exit"], 0)
                        self.assertTrue(0 <= trial["wall_s"] <= sessions["wall_s"])
            first = next(iter(candidate["rows"].values()))
            first["simplify"][1] = "unsat"
            with self.assertRaises(ValueError):
                check_external(candidate)
        with self.assertRaises(ValueError):
            fix("(declare-const x Bool)(check-sat)", "sat\n()")

    def test_word_followup(self):
        base = HERE.parent / "benchmark_results"
        proofs = json.loads((base / "external-1-words-proofs.json").read_text())
        for host in ("ai01", "ai02"):
            def path(study):
                return base / f"external-1-{study}-{host}.json"

            old = json.loads(path("candidate").read_text())
            new = json.loads(path("words").read_text())
            models = json.loads(path("words-models").read_text())
            baseline = json.loads(path("baseline").read_text())
            totals = check_external(new)
            for mode in totals.values():
                self.assertFalse(mode["crash"] or mode["disagreement"])
            for field in ("manifest", "core", "cpu", "backend", "runner", "measure"):
                self.assertEqual(old[field], new[field])
            self.assertEqual(models["candidate"], digest(path("words")))
            self.assertEqual(models["manifest"], new["manifest"])
            self.assertEqual(proofs["manifest"], new["manifest"])
            self.assertEqual(proofs["sources"], new["sources"])
            if host == "ai01":
                self.assertEqual(proofs["candidate"], digest(path("words")))
            self.assertEqual(len(models["rows"]), 188)
            self.assertEqual(len(proofs["rows"]), 322)
            for tool, values, checksum in models["rows"].values():
                self.assertIn(tool, models["tools"])
                self.assertEqual(models["tools"][tool], baseline["tools"][tool])
                self.assertGreaterEqual(values, 0)
                self.assertRegex(checksum, "^[0-9a-f]{64}$")
            for cnf, drat in proofs["rows"].values():
                self.assertRegex(cnf, "^[0-9a-f]{64}$")
                self.assertRegex(drat, "^[0-9a-f]{64}$")
            gained = 0
            for key, row in new["rows"].items():
                previous = old["rows"][key]["simplify"][:2]
                reply = row["simplify"][:2]
                if previous[0] == "timeout":
                    self.assertEqual(reply, ["match", "unsat"])
                    gained += 1
                else:
                    self.assertEqual(reply, previous)
                self.assertEqual(key in models["rows"], reply == ["match", "sat"])
                self.assertEqual(key in proofs["rows"], reply == ["match", "unsat"])
            self.assertEqual(gained, 5)

    def test_lifetimes(self):
        folder = HERE.parent / "benchmark_results"
        reports = [json.loads((folder / f"lifetimes-{host}.json").read_text())
                   for host in ("macos", "ai01", "ai02")]
        self.assertEqual(len({r["sources"] for r in reports}), 1)
        self.assertEqual(len({r["runner"] for r in reports}), 1)
        for r in reports:
            self.assertEqual((r["rounds"], r["trials"]), (8192, 4))
            self.assertNotEqual(r["tools"]["before"], r["tools"]["after"])
            for family in ("scopes", "assumptions", "values"):
                text, _ = workload(family, r["rounds"])
                data = r["workloads"][family]
                self.assertEqual(data["input"], hashlib.sha256(text.encode()).hexdigest())
                for mode in ("before", "after"):
                    rows = data["runs"][mode]
                    self.assertEqual(len(rows), r["trials"])
                    for row in rows:
                        self.assertTrue(0 < row["wall_s"] < float("inf"))
                        self.assertGreater(row["peak_rss_kib"], 0)

    def test_oracle(self):
        cases = list(generate())
        self.assertEqual(len({p.text for p in cases}), 256)
        for p in cases:
            if p.expected == "sat":
                x, y = p.models[0]
                self.assertTrue(p.accepts(f"sat\n((x #b{x:0{p.width}b}) (y #b{y:0{p.width}b}))"))
                bad = next(x ^ (1 << i) for i in range(p.width) if (x ^ (1 << i), y) not in p.models)
                self.assertFalse(p.accepts(f"sat\n((x #b{bad:0{p.width}b}) (y #b{y:0{p.width}b}))"))
            else:
                self.assertFalse(p.models)
                self.assertFalse(p.accepts("sat"))

    def test_missing_case(self):
        self.rows.pop()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            check(self.data)

    def test_wrong_answer(self):
        result = self.rows[0]["runs"]["bsat"]
        result.update(stdout="sat", outcome="disagreement")
        self.assertIsNone(summary(self.rows, "bsat")["mean_par2_s"])
        with self.assertRaisesRegex(ValueError, "disagreement"):
            check(self.data)

    def test_deadline(self):
        result = self.rows[0]["runs"]["bsat"]
        result["wall_s"] = LIMIT + 0.001
        with self.assertRaisesRegex(ValueError, "bsat on"):
            check(self.data)

    def test_costs(self):
        for code, output, err, late, expected in [
            (0, b"unsat", b"", True, "timeout"),
            (0, b"unknown", b"", False, "unknown"),
            (1, b"", b"unsupported: unknown command", False, "unsupported"),
            (1, b"", b"syntax: expected symbol", False, "input_error"),
            (1, b"", b"resource: token too large", False, "resource"),
            (-11, b"", b"", False, "crash"),
            (0, b"sat\nunsat", b"", False, "invalid_output"),
            (1, b"unsat", b"", False, "error"),
        ]:
            self.assertEqual(classify(code, output, err, late, "unsat"), expected)
            self.rows[0]["runs"]["bsat"]["outcome"] = expected
            self.assertEqual(summary(self.rows[:1], "bsat")["mean_par2_s"], 2 * LIMIT)


class HoldoutTests(unittest.TestCase):
    def test_overlap(self):
        from holdout import identity
        a = b'(set-logic QF_BV) (set-info :source |) ; (|) (declare-fun x () Bool) (assert x)'
        b = b'; hello\n(declare-fun |z| () Bool) (assert |z|) (check-sat) (exit)'
        self.assertEqual(identity(a), identity(b))
        self.assertNotEqual(identity(a), identity(a.replace(b'assert x', b'assert (not x)')))
        self.assertNotEqual(identity(b'(assert (bvult x y))'), identity(b'(assert (bvule x y))'))
        self.assertNotEqual(identity(b'(assert (= x y))'), identity(b'(assert (= x x))'))
        self.assertEqual(identity(b'(check-sat)'), identity(b'(set-info :status sat)(check-sat)'))
        with self.assertRaises(ValueError):
            identity(b'(assert true')

    def test_sampling(self):
        from holdout import choose, PER_STATUS
        pool = [dict(family=f, expected=s, sha256=f"{f}{s}{i}")
                for f, n in (("tiny", 1), ("a", PER_STATUS), ("b", PER_STATUS))
                for s in ("sat", "unsat") for i in range(n)]
        selected = choose(pool)
        self.assertEqual(selected, choose(pool[::-1]))
        for status in ("sat", "unsat"):
            names = [r["family"] for r in selected if r["expected"] == status]
            self.assertEqual(len(names), PER_STATUS)
            self.assertEqual(names.count("tiny"), 1)
            self.assertLessEqual(abs(names.count("a") - names.count("b")), 1)
        with self.assertRaisesRegex(ValueError, "too few"):
            choose(pool[:2])

    def test_performance_gate(self):
        from holdout_run import TOOLS, meets_bar, summarize
        counts = {"cvc5": dict(solved=100, cost_ns=1000), "simplify": dict(solved=95, cost_ns=1100)}
        self.assertTrue(meets_bar(counts, "simplify"))
        counts["simplify"]["solved"] = 94
        self.assertFalse(meets_bar(counts, "simplify"))
        counts["simplify"].update(solved=100, cost_ns=1101)
        self.assertFalse(meets_bar(counts, "simplify"))
        miss = ["unsupported", "", 1, 0.01, 0.01, 12, "unsupported"]
        hit = ["match", "sat", 0, 0.02, 0.01, 12, ""]
        rows = [{n: hit if n == winner else miss for n in TOOLS}
                for winner in ("default", "simplify")]
        stats = summarize(rows)["simplify"]
        self.assertEqual((stats["unique"], stats["gained"], stats["lost"]), (1, 1, 1))
        self.assertEqual(stats["par2"], 1.01)

    def test_evidence(self):
        from holdout_run import check as validate_scores, summarize
        from holdout_verify import check_evidence
        from holdout_retry import combined
        from holdout_certify import check_independent
        folder = HERE.parent / "benchmark_results"
        reports = []
        retries = []
        for host in ("ai01", "ai02"):
            scores = folder / f"holdout-1-{host}.json"
            report = json.loads(scores.read_text())
            reports.append(report)
            files = validate_scores(report)
            self.assertEqual((len(files), len(report["repeats"])), (1024, 64))
            totals = summarize(report["rows"].values())
            initial = folder / f"holdout-1-evidence-{host}.json"
            retry = folder / f"holdout-1-retry-{host}.json"
            retries.append(retry)
            data = json.loads(initial.read_text())
            evidence = combined(scores, initial, retry)
            for mode in evidence:
                self.assertEqual(evidence[mode]["export_timeout"], 3 if mode == "simplify" else 0)
                self.assertEqual(evidence[mode]["drat-trim"] + evidence[mode]["export_timeout"],
                                 totals[mode]["unsat"])
                self.assertEqual(sum(evidence[mode][n] for n in ("z3", "cvc5", "bitwuzla")),
                                 totals[mode]["sat"])
            key = next(k for k, row in data["rows"].items() if row)
            data["rows"][key].popitem()
            with self.assertRaisesRegex(ValueError, "coverage"):
                check_evidence(scores, data)
            # The timeout classification must never hide a wrong reply.
            conflict = "sat" if files[0]["expected"] == "unsat" else "unsat"
            report["rows"][files[0]["sha256"]]["simplify"][:4] = ["timeout", conflict, 0, LIMIT + .1]
            with self.assertRaisesRegex(ValueError, "disagreement"):
                validate_scores(report)
        for field in ("protocol", "manifest", "harness"):
            self.assertEqual(reports[0][field], reports[1][field])
        independent = json.loads((folder / "holdout-1-independent.json").read_text())
        self.assertEqual(check_independent(retries, independent), 3)
        independent["rows"].popitem()
        with self.assertRaisesRegex(ValueError, "independent coverage"):
            check_independent(retries, independent)

    def test_regressions_on_both_hosts(self):
        from holdout_losses import MODES, TIME, TRIALS, losses
        folder = HERE.parent / "benchmark_results"
        hosts = ("ai01", "ai02")
        paths = [folder / f"holdout-1-{h}.json" for h in hosts]
        keys = losses(paths)
        self.assertEqual(len(keys), 3)
        for host, path in zip(hosts, paths):
            study = json.loads((folder / f"holdout-1-losses-{host}.json").read_text())
            scores = json.loads(path.read_text())
            self.assertEqual(study["decisions"], [digest(p) for p in paths])
            self.assertEqual(study["binary"], scores["tools"]["default"])
            self.assertEqual(study["backend"], scores["backend"])
            self.assertEqual(study["sources"], scores["protocol"]["sources"])
            self.assertEqual(list(study["rows"]), keys)
            self.assertEqual((study["trials"], study["wall_s"]), (TRIALS, TIME))
            for key, row in study["rows"].items():
                self.assertEqual(list(row), MODES)
                for sample in row.values():
                    self.assertGreater(sample["variables"], 0)
                    self.assertGreater(sample["clauses"], 0)
                    self.assertEqual(len(sample["runs"]), TRIALS)
                    for r in sample["runs"]:
                        self.assertEqual((r["exit"], r["outcome"], r["reply"]),
                                         (0, "match", scores["rows"][key]["default"][1]))
                        self.assertTrue(0 < r["wall_s"] <= TIME)
                        self.assertRegex(r["profile"], r"search [0-9.]+ conflicts [0-9]+ decisions ")


class RetiredStudyTests(unittest.TestCase):
    @staticmethod
    def path(study, host, prefix="retired-1"):
        return HERE.parent / f"benchmark_results/{prefix}-{study}-{host}.json"

    def validate_run(self, run, expected, limit):
        for k in ("wall_s", "cpu_s", "rss_kib"):
            self.assertTrue(0 <= run[k] < float("inf"))
        self.assertIn(run["reply"], ("", expected))
        err = run.get("diagnostic", run.get("error", ""))
        status = classify(run["exit"], run["reply"].encode(), err.encode(), run["wall_s"] > limit, expected)
        self.assertEqual(run["outcome"], status)
        if status == "match" and "diagnostic" not in run:
            for k in ("conflicts", "decisions", "propagations", "search_s"):
                self.assertGreaterEqual(run[k], 0)
        return status == "match"

    def test_study(self):
        from gate_study import SCORES, selection
        from holdout import MANIFEST
        from holdout_run import PROTOCOL
        from retired_study import groups
        from run import MEMORY
        cases = {r["sha256"]: r["expected"] for r in json.loads(MANIFEST.read_text())["files"]}
        selected, gate_cases = groups(), dict(selection())
        self.assertEqual((len(selected), len(gate_cases)), (98, 33))
        sources = set()
        for host in ("ai01", "ai02"):
            gates, before, after = [json.loads(self.path(n, host).read_text())
                                    for n in ("gates", "before", "after")]
            sources.add(after["sources"])
            self.assertEqual(gates["sources"], PROTOCOL["sources"])
            self.assertEqual(before["sources"], gates["sources"])
            self.assertNotEqual(after["sources"], before["sources"])
            self.assertEqual(before["binary"], gates["binaries"]["default"])
            self.assertEqual(before["binary"], gates["binaries"]["simplify"])
            self.assertEqual(list(gates["rows"]), list(gate_cases))
            for study in (gates, before, after):
                self.assertEqual(study["scores"], [digest(p) for p in SCORES])
                self.assertEqual(study["backend"], before["backend"])
                self.assertEqual(study["address_space"], MEMORY)
            for key, variants in gates["rows"].items():
                self.assertEqual(list(variants), list(gates["binaries"]))
                self.assertEqual(len(variants), 8)
                loss = gate_cases[key] == "loss"
                for sample in variants.values():
                    if loss:
                        self.assertGreater(sample["clauses"], 0)
                        self.assertGreater(sample["variables"], 0)
                    self.assertEqual(len(sample["runs"]), 3 if loss else 1)
                    for run in sample["runs"]:
                        self.validate_run(run, cases[key], 5 if loss else 1)
            solved = self.check_pair(before, after, selected, cases)
            self.assertTrue(solved[0] < solved[1])
            self.assertEqual((len(solved[0]), len(solved[1])), (33, 46))
        self.assertEqual(len(sources), 1)

    def check_pair(self, before, after, selected, cases):
        from gate_study import SCORES
        solved = []
        for study in (before, after):
            self.assertEqual(list(study["rows"]), list(selected))
            self.assertEqual((study["limit_s"], study["diagnostic_s"]), (1, 5))
            self.assertEqual(study["bitwuzla"], json.loads(SCORES[0].read_text())["tools"]["bitwuzla"])
            hits = set()
            for k, r in study["rows"].items():
                self.assertEqual(r["group"], selected[k])
                for mode in ("default", "simplify", "bitwuzla"):
                    if self.validate_run(r[mode], cases[k], 1) and mode == "simplify":
                        hits.add(k)
                if selected[k] in ("gain", "loss", "memory"):
                    for mode in ("default", "simplify"):
                        self.validate_run(r["profile"][mode], cases[k], 5)
            solved.append(hits)
        return solved

    def test_slices(self):
        from holdout import MANIFEST
        from retired_study import groups
        files = json.loads(MANIFEST.read_text())["files"]
        cases = {r["sha256"]: r["expected"] for r in files}
        selected = groups()
        shifts = {"bvshl", "bvashr", "bvlshr", "bvult", "bvslt"}
        gains = {r["sha256"] for r in files if r["family"] == "log-slicing" and
                 Path(r["path"]).name.split("_")[0] in shifts}
        self.assertEqual(len(gains), 23)
        sources = set()
        for host in ("ai01", "ai02"):
            old = json.loads(self.path("after", host).read_text())
            before, after = [json.loads(self.path(n, host, "slices-1").read_text())
                             for n in ("before", "after")]
            sources.add(after["sources"])
            self.assertEqual(before["sources"], old["sources"])
            for key in ("scores", "backend", "bitwuzla", "address_space"):
                self.assertEqual(before[key], old[key])
            self.assertEqual({k for k in before if before[k] != after[k]},
                             {"sources", "binary", "rows"})
            control, candidate = self.check_pair(before, after, selected, cases)
            self.assertEqual(control, {k for k, r in old["rows"].items()
                                       if r["simplify"]["outcome"] == "match"})
            self.assertEqual(candidate, control | gains)
            self.assertEqual((len(control), len(candidate)), (46, 69))
        self.assertEqual(len(sources), 1)

    def test_memory(self):
        from holdout import MANIFEST
        from memory_study import MEMORY, SCORES, TIME, VARIANTS, selection
        cases = {r["sha256"]: r["expected"] for r in json.loads(MANIFEST.read_text())["files"]}
        for host in ("ai01", "ai02"):
            current = json.loads(self.path("after", host, "slices-1").read_text())
            report = json.loads(self.path("memory", host, "slices-1").read_text())
            for field in ("sources", "backend", "address_space"):
                self.assertEqual(report[field], current[field])
            self.assertEqual(report["scores"], [digest(p) for p in SCORES])
            self.assertEqual(report["limit_s"], TIME)
            self.assertEqual(list(report["binaries"]), list(VARIANTS))
            self.assertEqual(list(report["rows"]), selection())
            for key, row in report["rows"].items():
                modes = list(VARIANTS)
                if cases[key] == "unsat":
                    modes += ["control-proof", "both-proof", "blocks-proof"]
                self.assertEqual(list(row), modes)
                self.assertTrue(all(s["outcome"] in ("resource", "timeout") for s in row.values()))
                count = row["control"]["stages"]["lower"][3]
                for name, sample in row.items():
                    self.validate_run(sample, cases[key], TIME)
                    points = sample["stages"]
                    self.assertEqual(list(points)[:2], ["lower", "submit"])
                    for stage, (vm, rss, capacity, total, sent) in points.items():
                        self.assertTrue(0 < rss <= vm <= MEMORY // 1024)
                        self.assertEqual(total, count)
                        self.assertTrue(0 <= sent <= count)
                        if stage in ("lower", "submit"):
                            self.assertEqual(sent, 0)
                            self.assertGreaterEqual(capacity, count * 12)
                        elif stage == "failed":
                            self.assertLess(sent, count)
                        else:
                            self.assertIn(stage, ("search", "end"))
                            self.assertEqual(sent, count)
                            if name.split("-")[0] in ("release", "both", "blocks"):
                                self.assertEqual(capacity, 0)
                    if sample["outcome"] == "resource":
                        self.assertIn("out of memory", sample["diagnostic"])
                        self.assertIn(list(points)[-1], ("failed", "end"))
                    if name in ("compact", "both", "blocks"):
                        self.assertEqual(points["submit"][2], count * 12)
            for variant, failures in (("control", 3), ("blocks", 2)):
                self.assertEqual(sum("failed" in row[variant]["stages"]
                                     for row in report["rows"].values()), failures)

    def test_encodings(self):
        from encoding_study import CORES, EDITS, FAMILIES, TIME
        from encoding_retry import pending, EXTENDED
        from holdout import MANIFEST
        from retired_study import groups
        files = json.loads(MANIFEST.read_text())["files"]
        cases = {c["sha256"]: c["expected"] for c in files}
        adjacent = [c["sha256"] for c in files if c["family"] in FAMILIES]
        selected = groups()
        losses = {k for k in selected if selected[k] == "loss"}
        self.assertEqual((len(adjacent), len(losses)), (148, 3))
        sources = set()
        for host in ("ai01", "ai02"):
            old = json.loads(self.path("after", host, "slices-1").read_text())
            before, after = [json.loads(self.path(n, host, "encoding-1").read_text())
                             for n in ("before", "after")]
            self.assertEqual(old["sources"], before["sources"])
            self.assertNotEqual(after["sources"], before["sources"])
            sources.add(after["sources"])
            for field in ("scores", "backend", "address_space", "bitwuzla"):
                self.assertEqual(old[field], before[field])
                self.assertEqual(old[field], after[field])
            previous = {k for k, r in old["rows"].items() if r["simplify"]["outcome"] == "match"}
            control, candidate = self.check_pair(before, after, selected, cases)
            self.assertTrue(control <= previous)
            self.assertEqual(candidate, previous | losses)
            self.assertEqual(len(candidate), 72)

            for study, prefix in (("encoding-1", "pilot-"), ("encoding-1", ""),
                                  ("space-1", ""), ("ripple-1", ""), ("packed-1", ""),
                                  ("topbit-1", ""), ("extrema-1", "")):
                def path(name):
                    return self.path(name, host, study)
                before, after = [json.loads(path(n).read_text()) for n in ("before", "after")]
                report = json.loads(path(prefix + "neighbors").read_text())
                self.assertEqual(report["before"], digest(path("before")))
                for field in ("backend", "address_space", "limit_s", "diagnostic_s"):
                    self.assertEqual(report[field], after[field])
                self.assertEqual(report["cores"], CORES)
                self.assertEqual(list(report["binaries"]), ["before", "after", *EDITS])
                self.assertEqual(report["binaries"]["before"], before["binary"])
                if not prefix:
                    self.assertEqual(report["sources"], after["sources"])
                    self.assertEqual(report["binaries"]["after"], after["binary"])
                else:
                    self.assertNotEqual(report["sources"], after["sources"])
                if study in ("encoding-1", "space-1"):
                    counts = json.loads(path(prefix + "operators").read_text())
                    self.check_counts(counts, report)
                self.assertEqual(list(report["rows"]), adjacent)
                self.assertEqual(set(report["profiles"]), losses)
                for k, profiles in report["profiles"].items():
                    self.assertEqual(list(profiles), list(report["binaries"]))
                    for name, p in profiles.items():
                        self.assertTrue(p["clauses"] > 0 and p["variables"] > 0)
                        self.assertEqual(len(p["runs"]), 3)
                        for run in p["runs"]:
                            self.validate_run(run, cases[k], TIME)
                            if name == "after":
                                self.assertEqual(run["outcome"], "match")
                checked = set()
                for k, pair in report["rows"].items():
                    repeat = k in losses or pair["before"][0]["outcome"] != pair["after"][0]["outcome"]
                    for name in ("before", "after"):
                        self.assertEqual(len(pair[name]), 3 if repeat else 1)
                        for run in pair[name]:
                            if self.validate_run(run, cases[k], 1) and name == "after":
                                checked.add(k)
                self.assertEqual(set(report["checked"]), checked)
                if not prefix:
                    def wins(mode):
                        return {k for k, pair in report["rows"].items()
                                if sum(r["outcome"] == "match" for r in pair[mode]) > len(pair[mode]) // 2}
                    if study == "extrema-1":
                        self.assertTrue(wins("after") <= wins("before"))
                        self.assertEqual((len(wins("before")), len(wins("after"))),
                                         (55, 55) if host == "ai01" else (62, 61))
                    elif study == "topbit-1":
                        self.assertEqual(wins("before"), wins("after"))
                        self.assertEqual(len(wins("after")), 55 if host == "ai01" else 61)
                    elif study == "packed-1":
                        self.assertEqual(len(wins("before")), 55 if host == "ai01" else 61)
                        self.assertEqual(len(wins("after")), len(wins("before")))
                        self.assertEqual(len(wins("before") - wins("after")), 0 if host == "ai01" else 1)
                    elif study == "ripple-1":
                        self.assertEqual((len(wins("before")), len(wins("after"))),
                                         (31, 30) if host == "ai01" else (45, 45))
                        self.assertFalse(wins("after") - wins("before"))
                        self.assertTrue(wins("before") - wins("after") <= losses)
                    elif study == "space-1":
                        self.assertEqual(wins("before"), wins("after"))
                        self.assertEqual(len(wins("after")), 48 if host == "ai01" else 53)
                    elif study == "encoding-1":
                        self.assertTrue(wins("before") <= wins("after"))
                        self.assertTrue(losses <= wins("after") - wins("before"))
                        self.assertEqual((len(wins("before")), len(wins("after"))),
                                         (47, 55) if host == "ai01" else (51, 58))
                evidence = json.loads(path("evidence").read_text())
                self.assertEqual(report["tools"], evidence["tools"])
                self.assertEqual(report["checker"], evidence["checker"])
                expired = list(pending(report, cases))
                verified = report["checked"].copy()
                if prefix or study in ("space-1", "ripple-1"):
                    self.assertFalse(expired)
                else:
                    retry = json.loads(path("retry").read_text())
                    self.assertEqual(retry["initial"], digest(path("neighbors")))
                    self.assertEqual(retry["timeout_s"], EXTENDED)
                    self.assertEqual(list(retry["rows"]), expired)
                    verified.update(retry["rows"])
                for k, (verifier, produce, cost, first, second) in verified.items():
                    limit = EXTENDED if k in expired else TIME
                    self.assertTrue(0 <= produce <= limit and 0 <= cost <= limit)
                    self.assertRegex(second, "^[0-9a-f]{64}$")
                    if cases[k] == "sat":
                        self.assertIn(verifier, report["tools"])
                        self.assertGreaterEqual(first, 0)
                    else:
                        self.assertEqual(verifier, "drat-trim")
                        self.assertRegex(first, "^[0-9a-f]{64}$")
        self.assertEqual(len(sources), 1)

    def check_counts(self, counts, report):
        from operator_study import SCORES, operators, selection
        self.assertEqual(counts["scores"], [digest(p) for p in SCORES])
        self.assertEqual(counts["binary"], report["binaries"]["after"])
        for field in ("sources", "backend", "address_space"):
            self.assertEqual(counts[field], report[field])
        self.assertEqual(list(counts["rows"]), selection())
        self.assertEqual(counts["fields"], ["terms", "variables", "clauses"])
        for row in counts["rows"].values():
            ops = row["operators"]
            self.assertTrue(set(ops) <= set(operators()))
            for terms, variables, clauses in ops.values():
                self.assertTrue(terms > 0 and variables >= 0 and clauses >= 0)
            variables, clauses = row["overhead"]
            self.assertTrue(variables >= 1 and clauses >= 2)
            self.assertEqual(row["variables"], variables + sum(x[1] for x in ops.values()))
            self.assertEqual(row["clauses"], clauses + sum(x[2] for x in ops.values()))

    def test_space(self):
        from capacity_study import FIELDS, LIMIT, PROBE
        from holdout import MANIFEST
        from memory_study import selection
        from retired_study import groups
        from run import MEMORY
        from space_search import SEARCH_MS, LIMIT as deadline
        cases = {r["sha256"]: r["expected"] for r in json.loads(MANIFEST.read_text())["files"]}
        selected = selection()
        gain = {k for k in selected if cases[k] == "sat"}
        self.assertEqual(len(gain), 1)
        sources = set()
        for host in ("ai01", "ai02"):
            def report(name, prefix="space-1"):
                return json.loads(self.path(name, host, prefix).read_text())
            before, after = report("before"), report("after")
            previous = report("after", "encoding-1")
            self.assertEqual(previous["sources"], before["sources"])
            self.assertNotEqual(before["sources"], after["sources"])
            sources.add(after["sources"])
            for field in ("scores", "backend", "address_space", "bitwuzla"):
                self.assertEqual(previous[field], before[field])
                self.assertEqual(previous[field], after[field])
            old, new = self.check_pair(before, after, groups(), cases)
            self.assertEqual(old, {k for k, r in previous["rows"].items()
                                   if r["simplify"]["outcome"] == "match"})
            self.assertEqual(new, old | gain)
            self.assertEqual((len(old), len(new)), (72, 73))
            counts = report("operators")
            self.check_counts(counts, dict(after, binaries={"after": after["binary"]}))
            prior = report("operators", "encoding-1")
            initial, capacity, extended = map(report, ("initial", "capacity", "extended"))
            for study in (initial, capacity, extended):
                control = before if study is initial else after
                for field in ("sources", "binary", "backend", "address_space"):
                    self.assertEqual(study[field], control[field])
                self.assertEqual(list(study["rows"]), selected)
            self.assertEqual(initial["runner"], capacity["runner"])
            for study in (initial, capacity):
                self.assertEqual(study["probe"], digest(PROBE))
                self.assertEqual((study["fields"], study["limit_s"]), (FIELDS, LIMIT))
                for k, row in study["rows"].items():
                    self.assertEqual(list(row), ["decision"] if k in gain else ["decision", "proof"])
                    for name, run in row.items():
                        self.validate_run(run, cases[k], LIMIT)
                        stages = run["stages"]
                        for stage, *values in stages:
                            self.assertEqual(len(values), len(FIELDS))
                            self.assertIn(stage, ("import", "search", "failure", "end"))
                            self.assertTrue(all(v >= 0 for v in values))
                            if values[2]:
                                self.assertEqual(sum(values[3:-1]), values[-1])
                        if study is initial:
                            if name == "decision":
                                self.assertTrue(run["failures"])
                            self.assertIn(run["outcome"], ("resource", "timeout"))
                            continue
                        self.assertFalse(run["failures"])
                        clauses = counts["rows"][k]["clauses"]
                        original = prior["rows"][k]["clauses"]
                        if k in gain:
                            self.assertEqual(clauses, original)
                            self.assertEqual((run["outcome"], stages), ("match", []))
                        else:
                            self.assertLess(clauses, original)
                            self.assertEqual(run["outcome"], "timeout")
                            self.assertEqual(stages[-1][:4], ["search", clauses, 0, 1])
            self.assertEqual((extended["limit_s"], extended["search_ms"]), (deadline, SEARCH_MS))
            self.assertNotEqual(extended["ordinary"], extended["binary"])
            self.assertEqual(sum(r["ordinary"]["outcome"] == "resource"
                                 for r in extended["rows"].values()), 3)
            for k, pair in extended["rows"].items():
                self.assertEqual(set(pair), {"ordinary", "candidate"})
                self.assertLessEqual(pair["candidate"]["rss_kib"], pair["ordinary"]["rss_kib"] + 1024)
                for mode, run in pair.items():
                    self.assertLess(run["rss_kib"] * 1024, MEMORY)
                    if run["outcome"] == "unknown":
                        self.assertNotIn(k, gain)
                        self.assertEqual((run["reply"], run["exit"]), ("unknown", 0))
                        self.assertLess(run["wall_s"], deadline)
                        self.assertGreaterEqual(run["search_s"], SEARCH_MS / 1000 - 0.1)
                        self.assertGreater(run["propagations"], 0)
                    else:
                        self.validate_run(run, cases[k], deadline)
                        if k in gain:
                            self.assertEqual((run["outcome"], run["search_s"]), ("match", 0))
                        else:
                            self.assertEqual((mode, run["outcome"]), ("ordinary", "resource"))
        self.assertEqual(len(sources), 1)

    def test_ripple(self):
        from holdout import MANIFEST
        from retired_study import groups
        from ripple_study import CERTIFICATE, CORES, DEADLINE, EDITS, SEARCH_MS, group
        from ripple_compare import BASE, DRIVER, selection
        from memory_study import selection as memory_cases
        from run import MEMORY
        files = json.loads(MANIFEST.read_text())["files"]
        cases = {r["sha256"]: r["expected"] for r in files}
        sample = {r["sha256"]: group(r) for r in files if group(r)}
        added = {k for k, g in sample.items() if g == "arithmetic"}
        self.assertEqual((len(added), len(sample)), (10, 39))
        sources = set()
        for host in ("ai01", "ai02"):
            def path(name):
                return self.path(name, host, "ripple-1")
            old = json.loads(self.path("after", host, "space-1").read_text())
            before, after, evidence, study = [json.loads(path(n).read_text())
                                              for n in ("before", "after", "evidence", "study")]
            self.assertEqual(before["sources"], old["sources"])
            self.assertNotEqual(after["sources"], before["sources"])
            sources.add(after["sources"])
            for field in ("scores", "backend", "address_space", "bitwuzla"):
                self.assertEqual(before[field], old[field])
                self.assertEqual(after[field], old[field])
            control, candidate = self.check_pair(before, after, groups(), cases)
            self.assertEqual(control, {k for k, r in old["rows"].items()
                                       if r["simplify"]["outcome"] == "match"})
            self.assertEqual(candidate - control, added)
            self.assertEqual(len(candidate), 80 if host == "ai01" else 82)
            self.assertEqual(study["before"], digest(path("before")))
            self.assertEqual(study["binaries"]["before"], before["binary"])
            self.assertEqual(study["binaries"]["after"], after["binary"])
            self.assertEqual(study["sources"], after["sources"])
            self.assertEqual(study["backend"], after["backend"])
            self.assertEqual(study["tools"], evidence["tools"])
            self.assertEqual(study["checker"], evidence["checker"])
            self.assertEqual((study["address_space"], study["cores"]), (MEMORY, CORES))
            self.assertEqual((study["search_ms"], study["deadline_s"], study["proof_s"]),
                             (SEARCH_MS, DEADLINE, CERTIFICATE))
            self.assertEqual(list(study["rows"]), list(sample))
            for k, row in study["rows"].items():
                self.assertEqual(cases[k], "unsat")
                self.assertEqual(set(row), {"before", "after"} if k in added else {"after", *EDITS})
                for name, r in row.items():
                    self.assertTrue(0 < r["rss_kib"] * 1024 < MEMORY)
                    if r["outcome"] == "unknown":
                        self.assertEqual((r["exit"], r["reply"]), (0, "unknown"))
                        self.assertTrue(SEARCH_MS / 1000 - 0.1 <= r["search_s"] <= r["wall_s"] < DEADLINE)
                        self.assertNotIn("proof", r)
                    else:
                        self.assertTrue(self.validate_run(r, "unsat", DEADLINE))
                        self.check_ripple_evidence(r["proof"], "unsat", study)
                if k in added:
                    self.assertEqual(row["before"]["outcome"], "unknown")
                    r = row["after"]
                    self.assertEqual((r["outcome"], r["decisions"], r["conflicts"]), ("match", 0, 0))

            search = {k for k in sample if sample[k] == "search"}
            targets = search.intersection(memory_cases())
            self.assertEqual(len(targets), 5)
            matches = []
            for name in ("after", *EDITS):
                solved = {k for k in search if study["rows"][k][name]["outcome"] == "match"}
                self.assertFalse(solved & targets)
                matches.append(len(solved))
            self.assertEqual(matches, [3, 3, 3, 3] if host == "ai01" else [4, 3, 5, 4])
            ranked = sorted((before["rows"][k]["simplify"]["wall_s"], k) for k in control)
            self.assertEqual(list(study["repeats"]), [k for _, k in ranked[-3:]])
            self.assertTrue(control - candidate <= set(study["repeats"]))
            for k, row in study["repeats"].items():
                self.check_ripple_evidence(row["checked"], cases[k], study)
                counters = set()
                for mode in ("before", "after"):
                    self.assertEqual(len(row[mode]), 3)
                    for trial in row[mode]:
                        self.assertTrue(self.validate_run(dict(trial, diagnostic=""), cases[k], 1))
                        p = trial["profile"]
                        self.assertTrue(self.validate_run(p, cases[k], DEADLINE))
                        counters.add((p["decisions"], p["conflicts"], p["propagations"]))
                self.assertEqual(len(counters), 1)
        cnfs = json.loads((HERE.parent / "benchmark_results/ripple-1-dimacs.json").read_text())
        self.assertEqual(cnfs["revision"], BASE)
        self.assertEqual(cnfs["driver"], digest(DRIVER))
        self.assertNotEqual(cnfs["old_lower"], cnfs["new_lower"])
        self.assertEqual(list(cnfs["rows"]), selection(files))
        self.assertEqual(len(cnfs["rows"]), 149)
        self.assertEqual(sources, {cnfs["sources"]})
        for a, b in cnfs["rows"].values():
            self.assertRegex(a, "^[0-9a-f]{64}$")
            self.assertEqual(a, b)

    def check_ripple_evidence(self, evidence, expected, study):
        tool, produce, check_time, first, second = evidence
        self.assertTrue(0 <= produce <= study["proof_s"] and 0 <= check_time <= study["proof_s"])
        self.assertRegex(second, "^[0-9a-f]{64}$")
        if expected == "unsat":
            self.assertEqual(tool, "drat-trim")
            self.assertRegex(first, "^[0-9a-f]{64}$")
        else:
            self.assertIn(tool, study["tools"])
            self.assertGreaterEqual(first, 0)

    def test_packed(self):
        from holdout import MANIFEST
        from packed_study import CERTIFICATE, CORES, DEADLINE, SEARCH_MS, group
        from retired_study import groups
        from run import MEMORY
        files = json.loads(MANIFEST.read_text())["files"]
        cases = {r["sha256"]: r["expected"] for r in files}
        sample = {r["sha256"]: group(r) for r in files if group(r)}
        added = {k for k, g in sample.items() if g == "packed"}
        search = {k for k, g in sample.items() if g == "search"}
        self.assertEqual((len(added), len(search)), (6, 29))
        sources = set()
        for host in ("ai01", "ai02"):
            def path(name):
                return self.path(name, host, "packed-1")
            old = json.loads(self.path("after", host, "ripple-1").read_text())
            before, after, evidence, study = [json.loads(path(n).read_text())
                                              for n in ("before", "after", "evidence", "study")]
            self.assertEqual(before["sources"], old["sources"])
            self.assertNotEqual(after["sources"], before["sources"])
            sources.add(after["sources"])
            for field in ("scores", "backend", "address_space", "bitwuzla"):
                self.assertEqual(before[field], old[field])
                self.assertEqual(after[field], old[field])
            control, candidate = self.check_pair(before, after, groups(), cases)
            self.assertTrue({k for k, r in old["rows"].items()
                             if r["simplify"]["outcome"] == "match"} <= control)
            self.assertEqual(candidate, control | added)
            self.assertEqual((len(control), len(candidate)), (83, 89))
            self.assertEqual(sum(r["group"] == "log-slicing" and k in candidate
                                 for k, r in after["rows"].items()), 39)
            self.assertEqual(study["before"], digest(path("before")))
            self.assertEqual(study["binaries"]["before"], before["binary"])
            self.assertEqual(study["binaries"]["after"], after["binary"])
            self.assertEqual(study["sources"], after["sources"])
            self.assertEqual(study["backend"], after["backend"])
            self.assertEqual(study["checker"], evidence["checker"])
            self.assertEqual((study["address_space"], study["cores"]), (MEMORY, CORES))
            self.assertEqual((study["search_ms"], study["deadline_s"], study["proof_s"]),
                             (SEARCH_MS, DEADLINE, CERTIFICATE))
            self.assertEqual(list(study["rows"]), list(sample))
            self.assertEqual(set(study["traces"]), search)
            for k, row in study["rows"].items():
                self.assertEqual(cases[k], "unsat")
                self.assertEqual(set(row), {"before", "after"} if k in added else {"after", "expanded"})
                for name, r in row.items():
                    self.assertTrue(0 < r["rss_kib"] * 1024 < MEMORY)
                    self.assertTrue(r["variables"] > 0 and r["clauses"] > 0)
                    if r["outcome"] == "unknown":
                        self.assertEqual((r["exit"], r["reply"]), (0, "unknown"))
                        self.assertTrue(SEARCH_MS / 1000 - 0.1 <= r["search_s"] <= r["wall_s"] < DEADLINE)
                        self.assertNotIn("proof", r)
                    else:
                        self.assertTrue(self.validate_run(r, "unsat", DEADLINE))
                        self.check_ripple_evidence(r["proof"], "unsat", study)
                if k in added:
                    self.assertEqual((row["before"]["outcome"], row["after"]["outcome"]),
                                     ("unknown", "match"))
                else:
                    seen, shared = study["traces"][k]
                    self.assertEqual(shared, seen)
            self.assertEqual(sum(t[0] for t in study["traces"].values()), 2632)
            self.assertEqual(sum(study["rows"][k]["after"]["decisions"] == 0 for k in added), 5)
        reference = json.loads((HERE.parent / "benchmark_results/ripple-1-dimacs.json").read_text())
        current = json.loads((HERE.parent / "benchmark_results/packed-1-dimacs.json").read_text())
        self.assertEqual(sources, {current["sources"]})
        for field in ("revision", "driver", "old_lower", "rows"):
            self.assertEqual(reference[field], current[field])

    def test_top_bit(self):
        from holdout import MANIFEST
        from retired_study import groups
        from topbit_study import CERTIFICATE, CORES, DEADLINE, SEARCH_MS
        from run import MEMORY
        cases = {r["sha256"]: r["expected"] for r in json.loads(MANIFEST.read_text())["files"]}
        sources = set()
        for host in ("ai01", "ai02"):
            def path(name):
                return self.path(name, host, "topbit-1")
            before, after, evidence, study = [json.loads(path(n).read_text())
                                              for n in ("before", "after", "evidence", "study")]
            self.assertEqual(digest(path("before")), digest(self.path("after", host, "packed-1")))
            self.assertNotEqual(after["sources"], before["sources"])
            sources.add(after["sources"])
            control, candidate = self.check_pair(before, after, groups(), cases)
            self.assertEqual(control, candidate)
            self.assertEqual(len(candidate), 89)
            pilot = self.path("study", host, "packed-1")
            self.assertEqual(study["pilot"], digest(pilot))
            pilot = json.loads(pilot.read_text())
            self.assertEqual(study["binaries"], {"before": before["binary"], "after": after["binary"]})
            self.assertEqual(study["sources"], after["sources"])
            self.assertEqual(study["backend"], after["backend"])
            self.assertEqual(study["checker"], evidence["checker"])
            self.assertEqual((study["address_space"], study["cores"]), (MEMORY, CORES))
            self.assertEqual((study["search_ms"], study["deadline_s"], study["proof_s"]),
                             (SEARCH_MS, DEADLINE, CERTIFICATE))
            self.assertEqual(list(study["rows"]), list(pilot["traces"]))
            checked, changed = set(), set()
            wins = {"before": set(), "after": set()}
            for k, row in study["rows"].items():
                sizes = ("variables", "clauses")
                for field in sizes:
                    self.assertEqual(row[field], pilot["rows"][k]["expanded"][field])
                if all(row[field] == pilot["rows"][k]["after"][field] for field in sizes):
                    self.assertEqual(set(row), set(sizes))
                    continue
                changed.add(k)
                self.assertLess(row["clauses"], pilot["rows"][k]["after"]["clauses"])
                for mode in wins:
                    self.assertEqual(len(row[mode]), 3)
                    count = 0
                    for r in row[mode]:
                        self.assertTrue(0 < r["rss_kib"] * 1024 < MEMORY)
                        if r["outcome"] == "unknown":
                            self.assertEqual((r["exit"], r["reply"]), (0, "unknown"))
                            self.assertTrue(SEARCH_MS / 1000 - 0.1 <= r["search_s"] <= r["wall_s"] < DEADLINE)
                        else:
                            self.assertTrue(self.validate_run(r, "unsat", DEADLINE))
                            count += 1
                    self.assertIn(count, (0, 3))
                    if count:
                        checked.add(k + "-" + mode)
                        wins[mode].add(k)
            self.assertEqual(len(changed), 7)
            self.assertEqual(set(study["checked"]), checked)
            for result in study["checked"].values():
                self.check_ripple_evidence(result, "unsat", study)
            self.assertEqual((len(wins["before"]), len(wins["after"])), (4, 6))
            self.assertTrue(wins["before"] < wins["after"])
        reference = json.loads((HERE.parent / "benchmark_results/packed-1-dimacs.json").read_text())
        current = json.loads((HERE.parent / "benchmark_results/topbit-1-dimacs.json").read_text())
        self.assertEqual(sources, {current["sources"]})
        self.assertEqual(reference["rows"], current["rows"])

    def test_extrema(self):
        from extrema_study import CERTIFICATE, CORES, DEADLINE, SEARCH_MS, selection
        from holdout import MANIFEST
        from memory_study import selection as memory_cases
        from recheck_neighbors import changes
        from retired_study import groups
        from run import MEMORY
        files = json.loads(MANIFEST.read_text())["files"]
        cases = {c["sha256"]: c["expected"] for c in files}
        names = {c["sha256"]: Path(c["path"]).stem for c in files}
        sample = {c["sha256"]: selection(c) for c in files if selection(c)}
        self.assertEqual([list(sample.values()).count(g) for g in ("words", "search", "control")], [7, 29, 1])
        folder = HERE.parent / "benchmark_results"
        reference = json.loads((folder / "topbit-1-dimacs.json").read_text())
        current = json.loads((folder / "extrema-1-dimacs.json").read_text())
        self.assertEqual(list(reference["rows"]), list(current["rows"]))
        changed = set()
        for k, (old, new) in current["rows"].items():
            self.assertEqual(old, reference["rows"][k][0])
            self.assertRegex(new, "^[0-9a-f]{64}$")
            if old != new:
                changed.add(names[k])
        self.assertEqual(changed, {"nextpoweroftwo128"} | {f"Example_{i}.txt" for i in range(1, 21)})
        reports = [self.path("neighbors", h, "extrema-1") for h in ("ai01", "ai02")]
        repeated = set.union(*(changes(json.loads(p.read_text())["rows"]) for p in reports))
        self.assertEqual({names[k] for k in repeated}, {"rand_100_400_1159666138_1.lp"})
        self.assertTrue(changed.isdisjoint(names[k] for k in repeated))

        for host in ("ai01", "ai02"):
            def path(name):
                return self.path(name, host, "extrema-1")
            before, after, evidence, study, recheck = [json.loads(path(n).read_text()) for n in
                                                      ("before", "after", "evidence", "study", "recheck")]
            old = json.loads(self.path("after", host, "topbit-1").read_text())
            self.assertEqual(before["sources"], old["sources"])
            self.assertNotEqual(before["sources"], after["sources"])
            self.assertEqual(current["sources"], after["sources"])
            control, candidate = self.check_pair(before, after, groups(), cases)
            self.assertTrue(control < candidate)
            self.assertEqual((len(control), len(candidate)), (89, 92))
            for k in memory_cases():
                profile = after["rows"][k]["profile"]["simplify"]
                self.assertIn(profile["outcome"], ("match", "timeout"))
                self.assertTrue(0 < profile["rss_kib"] * 1024 < MEMORY)
            self.assertEqual({names[k] for k in candidate - control}, {"minor256", "maxand256", "nextpoweroftwo512"})
            for report in (study, recheck):
                for field in ("sources", "backend", "address_space"):
                    self.assertEqual(report[field], after[field])
                self.assertEqual(report["checker"], evidence["checker"])
                self.assertEqual((report["address_space"], report["cores"]), (MEMORY, CORES))
                self.assertEqual(report["binaries"]["before"], before["binary"])
                self.assertEqual(report["binaries"]["after"], after["binary"])
            self.assertEqual(study["before"], digest(path("before")))
            self.assertEqual((study["search_ms"], study["deadline_s"], study["proof_s"]),
                             (SEARCH_MS, DEADLINE, CERTIFICATE))
            self.assertEqual(list(study["rows"]), list(sample))
            checked = set()
            solved = {n: set() for n in ("before", "after", "guard")}
            for k, row in study["rows"].items():
                self.assertEqual(set(row), set(solved) if sample[k] == "search" else {"before", "after"})
                for mode, r in row.items():
                    self.assertTrue(0 < r["rss_kib"] * 1024 < MEMORY)
                    self.assertTrue(r["clauses"] > 0 and r["variables"] > 0)
                    if r["outcome"] == "unknown":
                        self.assertEqual((r["exit"], r["reply"]), (0, "unknown"))
                        self.assertTrue(SEARCH_MS / 1000 - 0.1 <= r["search_s"] <= r["wall_s"] < DEADLINE)
                    else:
                        self.assertTrue(self.validate_run(r, "unsat", DEADLINE))
                        checked.add(k + "-" + mode)
                        solved[mode].add(k)
                if names[k].startswith("nextpoweroftwo"):
                    self.assertLess(row["after"]["clauses"], row["before"]["clauses"] // 10)
                elif names[k].startswith("minor") or names[k] == "maxand256":
                    self.assertEqual(row["after"]["decisions"], 0)
                elif sample[k] == "search":
                    self.assertEqual(row["before"]["clauses"], row["after"]["clauses"])
            self.assertEqual(checked, set(study["checked"]))
            for result in study["checked"].values():
                self.check_ripple_evidence(result, "unsat", study)
            self.assertEqual({names[k] for k in solved["after"] - solved["before"]},
                             {"minor064", "minor128", "minor256", "maxand256", "nextpoweroftwo512"})
            self.assertTrue(solved["before"] < solved["after"])
            search = {k for k in sample if sample[k] == "search"}
            self.assertEqual(len(solved["after"] & search), 6)
            savings = [study["rows"][k]["after"]["clauses"] - study["rows"][k]["guard"]["clauses"]
                       for k in search]
            self.assertCountEqual(savings, [3] * 27 + [0] * 2)
            self.assertTrue(solved["guard"] < solved["after"] & search)
            self.assertEqual(len(solved["guard"]), 4 if host == "ai01" else 5)
            self.assertEqual(recheck["reports"], list(map(digest, reports)))
            self.assertEqual(recheck["tools"], evidence["tools"])
            self.assertEqual(set(recheck["rows"]), repeated)
            for k, row in recheck["rows"].items():
                counters = set()
                for name in ("before", "after"):
                    self.check_ripple_evidence(row[name + "_checked"], cases[k],
                                               dict(recheck, proof_s=recheck["diagnostic_s"]))
                    self.assertEqual(len(row[name]), 3)
                    for short, diag in row[name]:
                        self.assertTrue(self.validate_run(short, cases[k], 1))
                        self.assertTrue(self.validate_run(diag, cases[k], 5))
                        counters.add(tuple(diag[c] for c in ("decisions", "conflicts", "propagations")))
                self.assertEqual(len(counters), 1)

    def test_rematch(self):
        from holdout import MANIFEST
        from holdout_run import CORES
        from holdout_verify import TIME
        from interval_study import interval_case
        from changed_queries import selection
        from rematch import EXTENDED, TOOLS, summarize
        from retired_study import groups
        from retired_verify import SLOW
        from run import MEMORY
        files = json.loads(MANIFEST.read_text())["files"]
        cases = {c["sha256"]: c["expected"] for c in files}
        sample = [c["sha256"] for c in files if interval_case(c)]
        self.assertEqual(len(sample), 17)
        target = set(groups())
        archived = json.loads(SLOW.read_text())["rows"]
        sources = set()
        for host in ("ai01", "ai02"):
            def path(name):
                return self.path(name, host, "rematch-1")
            scores, checks, candidate = [json.loads(path(n).read_text()) for n in ("scores", "checks", "candidate")]
            old = json.loads(self.path("after", host, "extrema-1").read_text())
            self.assertEqual(scores["sources"], old["sources"])
            self.assertNotEqual(candidate["sources"], scores["sources"])
            sources.add(candidate["sources"])
            totals = summarize(path("scores"))
            self.assertEqual([totals[n]["match"] for n in TOOLS],
                             [523, 502, 374, 425] if host == "ai01" else [535, 521, 377, 433])
            self.assertLess(totals["simplify"]["par2"], totals["bitwuzla"]["par2"])
            self.assertEqual(candidate["before"], scores["tools"]["simplify"])
            self.assertEqual(candidate["checker"], checks["checker"])
            self.assertEqual(candidate["backend"], scores["backend"])
            self.assertEqual((candidate["address_space"], candidate["limit_s"], candidate["cores"]),
                             (MEMORY, 1, CORES))
            self.assertEqual(list(candidate["profiles"]), sample)
            self.assertEqual(list(candidate["rows"]), list(cases))
            for k, row in candidate["profiles"].items():
                self.assertEqual(set(row), {"before", "after"})
                for trial in row.values():
                    self.validate_run(trial, cases[k], 1)
            outside = []
            for name in TOOLS:
                wins = {k for k, r in scores["rows"].items() if r[name][0] == "match"}
                outside.append(len(wins - target))
                self.assertEqual(totals[name]["match"] + totals[name]["timeout"], len(cases))
            self.assertEqual(outside, [431, 469, 355, 401] if host == "ai01" else [443, 484, 358, 408])
            current = set()
            for k, (status, out, code, wall, cpu, rss, err) in candidate["rows"].items():
                self.assertTrue(all(0 <= t < float("inf") for t in (wall, cpu, rss)))
                self.assertIn(status, ("match", "timeout"))
                self.assertIn(out, ("", cases[k]))
                self.assertEqual(classify(code, out.encode(), err.encode(), wall > 1, cases[k]), status)
                if status == "match":
                    current.add(k)
            self.assertEqual(len(current & target), 93)
            self.assertEqual(len(current), 528 if host == "ai01" else 541)
            for mode, count in (("before", 7), ("after", 12)):
                self.assertEqual(sum(r[mode]["outcome"] == "match" for r in candidate["profiles"].values()), count)
            for report, results in ((checks, checks["rows"]), (candidate, candidate["checked"])):
                self.assertEqual(report["scores"], digest(path("scores")))
                self.assertEqual(report["independent"], digest(SLOW))
                self.assertEqual((report["proof_s"], report["model_s"]), (EXTENDED, TIME))
                if report is checks:
                    expected = {k for k, row in scores["rows"].items() if row["simplify"][0] == "match"}
                else:
                    expected = current | {k for k, row in candidate["profiles"].items()
                                          if row["after"]["outcome"] == "match"}
                self.assertEqual(set(results), expected)
                for k, evidence in results.items():
                    if evidence[0] == "archived":
                        self.assertEqual(cases[k], "unsat")
                        self.assertEqual(evidence[1], archived[k]["simplify"]["cnf"])
                    else:
                        limit = TIME if cases[k] == "sat" else EXTENDED
                        self.check_ripple_evidence(evidence, cases[k],
                                                   dict(proof_s=limit, tools=TOOLS[1:]))
            dev = path("dev")
            data = json.loads(dev.read_text())
            self.assertEqual(data["sources"], candidate["sources"])
            self.assertEqual(data["tools"]["simplify"], candidate["after"])
            counts = check_external(data)["simplify"]
            self.assertEqual([counts[n] for n in ("sat", "unsat", "input_error")], [188, 322, 2])
            for part, answer in (("models", "sat"), ("proofs", "unsat")):
                verified = json.loads(path("dev-" + part).read_text())
                self.assertEqual(verified["candidate"], digest(dev))
                self.assertEqual(set(verified["rows"]), {k for k, r in data["rows"].items()
                                                         if r["simplify"][:2] == ["match", answer]})
        self.assertEqual(len(sources), 1)

        folder = HERE.parent / "benchmark_results"
        before = json.loads((folder / "extrema-1-dimacs.json").read_text())
        after = json.loads((folder / "rematch-1-dimacs.json").read_text())
        self.assertEqual(sources, {after["sources"]})
        self.assertEqual(before["rows"], after["rows"])
        changes = json.loads((folder / "rematch-1-changed.json").read_text())
        pairs = [(self.path("scores", h, "rematch-1"), self.path("candidate", h, "rematch-1"))
                 for h in ("ai01", "ai02")]
        self.assertEqual(changes["reports"], [[digest(p) for p in pair] for pair in pairs])
        self.assertEqual(list(changes["rows"]), selection(pairs))
        self.assertEqual(len(changes["rows"]), 16)
        self.assertEqual(changes["old_lower"], before["new_lower"])
        self.assertEqual(changes["new_lower"], after["new_lower"])
        changed = {k for k, (a, b) in changes["rows"].items() if a != b}
        self.assertEqual({Path(c["path"]).stem for c in files if c["sha256"] in changed},
                         {"maxandminor128", "maxxor064", "maxor064", "maxxormaxorand128", "maxxormaxorand256"})
        for scores, candidate in pairs:
            old = json.loads(scores.read_text())["rows"]
            new = json.loads(candidate.read_text())
            for k in changed:
                self.assertEqual((old[k]["simplify"][0], new["rows"][k][0]), ("timeout", "match"))
                self.assertEqual(new["profiles"][k]["after"]["decisions"], 0)

    def test_guarded_scans(self):
        self.check_scan("rematch-1", "scan-1")

    def test_shift_sweeps(self):
        self.check_scan("scan-1", "split-1")

    def test_weighted_columns(self):
        self.check_scan("split-1", "columns-1")

    def test_shift_controls(self):
        from collections import Counter
        from holdout import MANIFEST
        from holdout_run import CORES
        from holdout_verify import TIME
        from run import MEMORY
        from shift_controls import LIMIT
        import shift_retry

        inputs = {Path(c["path"]).stem: c["sha256"] for c in json.loads(MANIFEST.read_text())["files"]
                  if c["expected"] == "unsat" and Path(c["path"]).stem.startswith(("SRL-SAFE-", "SRLI-SAFE-"))}
        for host in ("ai01", "ai02"):
            path = self.path("controls", host, "split-1")
            controls = json.loads(path.read_text())
            candidate = json.loads(self.path("candidate", host, "split-1").read_text())
            retry = json.loads(self.path("reference", host, "split-1").read_text())
            rows = controls["rows"]
            self.assertEqual(controls["sources"], candidate["sources"])
            self.assertEqual(controls["solver"], candidate["after"])
            self.assertEqual((controls["address_space"], controls["limit_s"], controls["cores"]),
                             (MEMORY, LIMIT, CORES))
            self.assertEqual({name: r["sha256"] for name, r in rows.items()}, inputs)
            self.assertEqual(Counter(r["reference"]["reply"] for r in rows.values()),
                             {"unsat": 20, "timeout": 5, "resource": 2})
            for op in ("SRL", "SRLI"):
                for width in (256, 512):
                    row = rows[f"{op}-SAFE-{width}-{width}"]
                    for tag in ("mask", "step", "reload"):
                        self.assertRegex(row[tag]["sha256"], "^[0-9a-f]{64}$")
                        self.check_ripple_evidence(row[tag]["checked"], "sat",
                                                   dict(tools=controls["tools"], proof_s=TIME))
                    self.assertEqual(row["input"]["reference"]["reply"], "unsat")
                    self.assertEqual(row["input"]["reply"], "unknown" if op == "SRL" else "unsat")
                    self.assertEqual(row["result"]["reply"], "unsat")
                    self.assertLess(row["input"]["clauses"], row["result"]["clauses"])
            self.assertEqual(retry["controls"], digest(path))
            self.assertEqual(retry["solver"], controls["tools"]["bitwuzla"])
            self.assertEqual((retry["address_space"], retry["limit_s"], retry["cores"]),
                             (shift_retry.MEMORY, shift_retry.TIME, CORES))
            needed = shift_retry.selection(rows)
            self.assertEqual({k: r["sha256"] for k, r in retry["rows"].items()},
                             {f"{n}-{t}": v for (n, t), v in needed.items()})
            self.assertEqual(Counter(r["outcome"] for r in retry["rows"].values()),
                             {"match": 4, "timeout": 5})
            for name, r in retry["rows"].items():
                self.assertEqual(r["reply"], "unsat" if r["outcome"] == "match" else "")
                self.assertEqual(r["outcome"] == "match", r["wall_s"] <= shift_retry.TIME)

    def check_booth_study(self, study, key):
        from booth_study import SEARCH_MS, DEADLINE, TIME
        self.assertEqual((study["search_ms"], study["deadline_s"], study["proof_s"]),
                         (SEARCH_MS, DEADLINE, TIME))
        rows = study["rows"]
        for mode in ("before", "after"):
            self.assertEqual(rows[mode]["sha256"], key)
            self.assertTrue(0 <= rows[mode]["search_s"] <= rows[mode]["wall_s"] <= DEADLINE)
        self.assertEqual(rows["before"]["reply"], "unknown")
        self.assertGreaterEqual(rows["before"]["search_s"], SEARCH_MS / 1000 - 0.01)
        self.assertEqual((rows["after"]["reply"], rows["after"]["decisions"]), ("unsat", 0))
        for tag in ("carry", "correction", "overlap"):
            self.assertRegex(rows[tag]["sha256"], "^[0-9a-f]{64}$")
            self.check_ripple_evidence(rows[tag]["checked"], "sat", study)

    def check_scan(self, prior, stage):
        split = stage == "split-1"
        columns = stage == "columns-1"
        from interval_retry import pending, TIMEOUT
        from changed_queries import selection as changes
        from holdout import MANIFEST
        from holdout_run import CORES
        from holdout_verify import TIME
        from interval_study import missed_cases
        from retired_study import groups
        from retired_verify import SLOW
        from rematch import EXTENDED
        from run import MEMORY
        from scan_study import selection, DEADLINE, SEARCH_MS, PROOF_S
        files = json.loads(MANIFEST.read_text())["files"]
        cases = {c["sha256"]: c for c in files}
        shifts = {k for k, c in cases.items() if c["expected"] == "unsat" and
                  Path(c["path"]).stem.startswith(("SRL-SAFE-", "SRLI-SAFE-"))}
        self.assertEqual(len(shifts), 27)
        booth, = [k for k, c in cases.items() if Path(c["path"]).name == "mult_ub_8x8_1.sf.smt2"]
        sample = selection(files)
        misses = missed_cases(files)
        target = set(groups())
        archived = json.loads(SLOW.read_text())["rows"]
        folder = HERE.parent / "benchmark_results"
        dimacs = json.loads((folder / f"{stage}-dimacs.json").read_text())
        old = json.loads((folder / f"{prior}-dimacs.json").read_text())
        self.assertEqual(old["rows"], dimacs["rows"])
        self.assertEqual(len(sample), 48)
        self.assertEqual(len(misses), 18)
        projections = {f"{op}-SAFE-{w}-{w}-{tag}": "sat" if tag == "relaxed" else "unsat"
                       for op in ("SRL", "SRLI") for w in (256, 512)
                       for tag in ("data", "count", "bound", "relaxed")}
        pairs, gained, lost = [], [], []
        for host in ("ai01", "ai02"):
            def path(name):
                return self.path(name, host, stage)
            before = self.path("candidate", host, prior)
            pairs.append((before, path("candidate")))
            baseline = json.loads(before.read_text())
            data = json.loads(path("candidate").read_text())
            study = json.loads(path("study").read_text())
            self.assertEqual(data["scores"], digest(before))
            self.assertEqual(study["scores"], digest(path("candidate")))
            self.assertEqual(data["control_source"], baseline["sources"])
            self.assertEqual(data["sources"], dimacs["sources"])
            self.assertEqual(data["independent"], digest(SLOW))
            self.assertEqual(data["backend"], baseline["backend"])
            self.assertEqual((data["cores"], data["address_space"], data["limit_s"]), (CORES, MEMORY, 1))
            self.assertEqual((data["proof_s"], data["model_s"]), (EXTENDED, TIME))
            for key in ("sources", "checker", "address_space"):
                self.assertEqual(data[key], study[key])
            if columns:
                self.check_booth_study(study, booth)
                retry = json.loads(path("retry").read_text())
                self.assertEqual(retry["candidate"], digest(path("candidate")))
                self.assertEqual(retry["timeout_s"], TIMEOUT)
                self.assertEqual(list(retry["rows"]), list(pending(data)))
            else:
                self.assertEqual(study["cores"], CORES)
                self.assertEqual((study["search_ms"], study["deadline_s"], study["proof_s"]),
                                 (SEARCH_MS, DEADLINE, PROOF_S))
            self.assertEqual(list(data["rows"]), list(cases))
            self.assertEqual(list(data["profiles"]), misses)
            solved = set()
            for k, (status, out, code, wall, cpu, rss, err) in data["rows"].items():
                expected = cases[k]["expected"]
                self.assertTrue(all(0 <= t < float("inf") for t in (wall, cpu, rss)))
                self.assertIn(status, ("match", "timeout"))
                self.assertIn(out, ("", expected))
                self.assertEqual(classify(code, out.encode(), err.encode(), wall > 1, expected), status)
                if status == "match":
                    solved.add(k)
            previous = {k for k, r in baseline["rows"].items() if r[0] == "match"}
            gained.append(solved - previous)
            lost.append(previous - solved)
            if columns:
                self.assertTrue(target <= solved)
                self.assertEqual(len(lost[-1]), 1 if host == "ai01" else 2)
            if split or columns:
                self.assertEqual(len(solved), 565 if host == "ai01" else 576)
                self.assertEqual(len(target & solved), 98 if columns else 97)
                if split:
                    self.assertFalse(lost[-1])
                self.assertTrue(shifts <= solved)
            else:
                self.assertEqual(len(solved), 540 if host == "ai01" else 552)
                self.assertEqual(solved & target, previous & target)
                self.assertEqual(len(lost[-1]), 1)
            for k, row in data["profiles"].items():
                prior_hit = self.validate_run(row["before"], cases[k]["expected"], 1)
                self.assertEqual(prior_hit, (split or columns) and cases[k]["family"] == "MCM")
                hit = self.validate_run(row["after"], cases[k]["expected"], 1)
                self.assertEqual(hit, cases[k]["family"] == "MCM")
                if hit:
                    self.assertIn(k, solved)
                    self.assertEqual(row["after"]["decisions"], 0)
            self.assertEqual(set(data["checked"]), solved)
            for k, evidence in data["checked"].items():
                expected = cases[k]["expected"]
                if columns and evidence[0] == "production_failed":
                    result = retry["rows"][k]
                    self.assertEqual(result[3:], baseline["checked"][k][3:])
                    self.check_ripple_evidence(result, expected, dict(proof_s=TIMEOUT))
                elif evidence[0] == "archived":
                    self.assertEqual(expected, "unsat")
                    self.assertEqual(evidence[1], archived[k]["simplify"]["cnf"])
                else:
                    limit = TIME if expected == "sat" else EXTENDED
                    self.check_ripple_evidence(evidence, expected, dict(proof_s=limit, tools=study["tools"]))

            if not columns:
                self.check_shift_study(study, sample, projections, cases, shifts, split)

            dev = json.loads(path("dev").read_text())
            self.assertEqual(dev["sources"], data["sources"])
            self.assertEqual(dev["tools"]["simplify"], data["after"])
            counts = check_external(dev)["simplify"]
            self.assertEqual([counts[n] for n in ("sat", "unsat", "input_error")], [188, 322, 2])
            for part, answer in (("models", "sat"), ("proofs", "unsat")):
                verified = json.loads(path("dev-" + part).read_text())
                self.assertEqual(verified["candidate"], digest(path("dev")))
                self.assertEqual(set(verified["rows"]), {k for k, r in dev["rows"].items()
                                                         if r["simplify"][:2] == ["match", answer]})
        self.assertFalse(lost[0] & lost[1])
        common = gained[0] & gained[1]
        if columns:
            self.assertEqual(common, {booth})
        elif split:
            self.assertEqual(len(common), 24)
            self.assertTrue(common <= shifts)
        else:
            self.assertEqual(len(common), 11)
            self.assertEqual({cases[k]["family"] for k in common}, {"MCM"})
        fingerprints = json.loads((folder / f"{stage}-changed.json").read_text())
        self.assertEqual(fingerprints["reports"], [[digest(p) for p in pair] for pair in pairs])
        self.assertEqual(fingerprints["old_lower"], old["new_lower"])
        self.assertEqual(fingerprints["new_lower"], dimacs["new_lower"])
        self.assertEqual(list(fingerprints["rows"]), changes(pairs))
        changed = {k for k, (a, b) in fingerprints["rows"].items() if a != b}
        self.assertEqual(changed, common if split or columns else set())

    def check_shift_study(self, study, sample, projections, cases, shifts, split):
        from run import MEMORY
        from scan_study import SEARCH_MS, DEADLINE
        self.assertEqual(set(study["rows"]), set(sample) | set(projections))
        checked = set()
        for k, row in study["rows"].items():
            if k in projections:
                expected = projections[k]
                self.assertEqual(row["reference"]["reply"], expected)
                self.assertRegex(row["reference"]["sha256"], "^[0-9a-f]{64}$")
                self.assertEqual(row["after"]["outcome"], "match")
            else:
                expected = cases[k]["expected"]
                if split and k in shifts:
                    self.assertEqual(row["after"]["outcome"], "match")
                    self.assertEqual(row["after"]["decisions"], 0)
                    self.assertEqual(row["after"]["clauses"], row["before"]["clauses"])
                elif sample[k] == "search":
                    self.assertEqual(row["before"]["outcome"], row["after"]["outcome"])
                    self.assertLessEqual(row["after"]["clauses"], row["before"]["clauses"])
            for mode in (["after"] if k in projections else ["before", "after"]):
                run = row[mode]
                self.assertTrue(0 < run["rss_kib"] * 1024 < MEMORY)
                self.assertTrue(run["clauses"] > 0 and run["variables"] > 0)
                if run["outcome"] == "unknown":
                    self.assertEqual((run["exit"], run["reply"]), (0, "unknown"))
                    self.assertTrue(SEARCH_MS / 1000 - 0.1 <= run["search_s"] <= run["wall_s"] < DEADLINE)
                else:
                    self.assertTrue(self.validate_run(run, expected, DEADLINE))
                    entry = k + "-" + mode
                    checked.add(entry)
                    self.check_ripple_evidence(study["checked"][entry], expected, study)
        self.assertEqual(set(study["checked"]), checked)
    def test_quoted_model_name(self):
        text = ('(set-info :source |(declare-const hidden Bool)|)\n'
                '(set-info :notes "(declare-const ignored Bool)")\n'
                '; (declare-const comment Bool)\n'
                '(declare-fun |guard;1| () Bool) ; trailing comment\n'
                '(declare-const x Bool)(check-sat)')
        model = "sat ((define-fun |guard;1| () Bool false)(define-fun x () Bool true))"
        result, n = fix(text, model)
        self.assertEqual(n, 2)
        self.assertIn("(assert (= |guard;1| false))", result)
        with self.assertRaises(ValueError):
            fix(text, model.replace("(define-fun x () Bool true)", ""))

    def test_float_profiles(self):
        from float_study import selection, DEADLINE, SEARCH_MS, REPEATS, MEMORY, CORES
        from float_verify import solved, TIME, PROOF_S
        cases = selection()
        selected = {k for k, (group, _) in cases.items() if group != "repeat"}
        timings = {k for k, (group, _) in cases.items() if group in ("repeat", "both")}
        profiles = {k for k, (group, _) in cases.items() if group == "profile"}
        roots = {k for k, (group, _) in cases.items() if group == "roots"}
        self.assertEqual((len(selected), len(timings), len(profiles), len(roots)), (126, 4, 9, 8))
        signature = hashlib.sha256((json.dumps(cases, indent=2) + "\n").encode()).hexdigest()
        folder = HERE.parent / "benchmark_results"
        costs = json.loads((folder / "float-1-costs.json").read_text())
        self.assertEqual(set(costs["rows"]), profiles)
        self.assertEqual(costs["sources"]["columns"],
                         json.loads((folder / "columns-1-dimacs.json").read_text())["sources"])

        def check_pair(sample, key, names):
            self.assertEqual(list(sample), names)
            expected = cases[key][1]
            for status, out, code, wall, cpu, rss, err in sample.values():
                self.assertIn(status, ("match", "timeout"))
                self.assertIn(out, ("", expected))
                self.assertTrue(0 <= cpu < float("inf") and 0 < wall < float("inf") and rss >= 0)
                self.assertEqual(classify(code, out.encode(), err.encode(), wall > LIMIT, expected), status)

        for host in ("ai01", "ai02"):
            def path(name):
                return self.path(name, host, "float-1")
            for stage, checks in (("candidate", "verified"), ("final", "checks")):
                data = json.loads(path(stage).read_text())
                self.assertEqual(data["selection"], signature)
                self.assertEqual((data["cores"], data["limit_s"], data["address_space"]), (CORES, LIMIT, MEMORY))
                self.assertEqual((data["repeats"], data["search_ms"], data["deadline_s"]),
                                 (REPEATS, SEARCH_MS, DEADLINE))
                if stage == "final":
                    self.assertEqual(data["sources"], costs["sources"]["candidate"])
                self.assertEqual(set(data["rows"]), selected)
                self.assertEqual(set(data["repeats_by_case"]), timings)
                self.assertEqual(set(data["profiles"]), profiles)
                for i, (k, samples) in enumerate(data["repeats_by_case"].items()):
                    self.assertEqual(len(samples), REPEATS)
                    for j, sample in enumerate(samples):
                        check_pair(sample, k, ["split", "columns"][::(-1 if (i+j) % 2 else 1)])
                hits = {"columns": set(), "candidate": set()}
                for i, (k, samples) in enumerate(data["rows"].items()):
                    self.assertEqual(len(samples), 1)
                    check_pair(samples[0], k, list(hits)[::(-1 if i % 2 else 1)])
                    for n, run in samples[0].items():
                        if run[0] == "match":
                            hits[n].add(k)
                before, after = hits.values()
                self.assertEqual(before & roots, after & roots)
                self.assertEqual(len(after & roots), 6)
                self.assertEqual((len(profiles & before), len(profiles & after)), (0, 7))
                self.assertEqual(len(before - roots), 27 if host == "ai01" else 33)
                self.assertEqual(len(after - roots), (38 if host == "ai01" else 41) + (stage == "final"))
                self.assertEqual(len(before - after), (1 if host == "ai01" else 3) - (stage == "final"))
                for key, pair in data["profiles"].items():
                    self.assertEqual(set(pair), set(hits))
                    for name, run in pair.items():
                        metrics = costs["rows"][key][name]
                        self.assertEqual(sum(metrics["costs"].values()), metrics["clauses"])
                        for field in ("variables", "clauses"):
                            self.assertEqual(metrics[field], run[field])
                        self.assertTrue(0 <= run["construction_cpu_s"] <= DEADLINE)
                        if run["outcome"] == "unknown":
                            self.assertEqual((name, run["reply"], run["exit"]), ("columns", "unknown", 0))
                            self.assertTrue(SEARCH_MS / 1000 - 0.1 <= run["search_s"] <= run["wall_s"] < DEADLINE)
                        else:
                            self.assertTrue(self.validate_run(run, cases[key][1], DEADLINE))
                evidence = json.loads(path(checks).read_text())
                self.assertEqual(evidence["scores"], digest(path(stage)))
                self.assertEqual((evidence["model_s"], evidence["proof_s"]), (TIME, PROOF_S))
                self.assertEqual(set(evidence["rows"]), solved(data))
                for k, result in evidence["rows"].items():
                    expected = cases[k][1]
                    limit = TIME if expected == "sat" else PROOF_S
                    self.check_ripple_evidence(result, expected, dict(proof_s=limit, tools=["z3"]))

    def test_newton_controls(self):
        from holdout import MANIFEST
        from holdout_run import CORES
        from newton_study import DEADLINE, MEMORY, SEARCH_MS, selection
        versions = ["original", "source_order", "product_mux", "divider_mux", "full_width", "inprocess"]
        files = selection()
        self.assertEqual(len(files), 9)
        for host in ("ai01", "ai02"):
            study = json.loads(self.path("study", host, "newton-1").read_text())
            previous = json.loads(self.path("final", host, "float-1").read_text())
            self.assertEqual(study["manifest"], digest(MANIFEST))
            self.assertEqual(study["sources"], previous["sources"])
            self.assertEqual(study["backend"], previous["backend"])
            self.assertEqual((study["search_ms"], study["deadline_s"], study["address_space"], study["cores"]),
                             (SEARCH_MS, DEADLINE, MEMORY, CORES))
            self.assertEqual(list(study["binaries"]), versions)
            self.assertEqual(list(study["rows"]), [c["sha256"] for c in files])
            for i, case in enumerate(files):
                row = study["rows"][case["sha256"]]
                start = i % len(versions)
                self.assertEqual(list(row), versions[start:] + versions[:start])
                for name, run in row.items():
                    for field in ("variables", "clauses"):
                        self.assertGreater(run[field], 0)
                        if name == "inprocess":
                            self.assertEqual(run[field], row["original"][field])
                    if run["outcome"] == "unknown":
                        self.assertEqual((run["exit"], run["reply"]), (0, "unknown"))
                        self.assertTrue(SEARCH_MS / 1000 - 0.1 <= run["search_s"] <= run["wall_s"] < DEADLINE)
                    else:
                        self.assertTrue(self.validate_run(run, case["expected"], DEADLINE))
                if i in (0, 1):
                    winner = ("inprocess", "source_order")[i]
                    self.assertEqual(row[winner]["outcome"], "match")
                    self.assertLess(row[winner]["wall_s"], 1)
                    self.assertGreater(row["original"]["wall_s"], 1)
                if i == 5:
                    self.assertEqual([n for n, r in row.items() if r["outcome"] == "match"], ["original"])

    def test_newton_repeats(self):
        from holdout import MANIFEST
        from holdout_run import CORES
        from newton_losses import selection, REPEATS
        from run import MEMORY
        cases = {c["sha256"]: c["expected"] for c in json.loads(MANIFEST.read_text())["files"]}
        keys = selection()
        self.assertEqual(len(keys), 3)
        for host in ("ai01", "ai02"):
            def load(tag):
                return json.loads(self.path(tag, host, "newton-1").read_text())
            losses, scores, study = map(load, ("losses", "scores", "study"))
            self.assertEqual(losses["sources"], scores["sources"])
            self.assertEqual(losses["backend"], scores["backend"])
            self.assertEqual(losses["sample"], hashlib.sha256((json.dumps(keys) + "\n").encode()).hexdigest())
            self.assertEqual(losses["binaries"], {"previous": study["binaries"]["original"],
                                                   "candidate": scores["tools"]["simplify"]})
            self.assertEqual((losses["cores"], losses["address_space"], losses["limit_s"], losses["repeats"]),
                             (CORES, MEMORY, LIMIT, REPEATS))
            self.assertEqual(list(losses["rows"]), keys)
            for i, (k, runs) in enumerate(losses["rows"].items()):
                self.assertEqual(len(runs), REPEATS)
                self.assertTrue(all(run[0] == "match" for pair in runs for run in pair.values()))
                for j, pair in enumerate(runs):
                    self.assertEqual(list(pair), ["previous", "candidate"][::(-1 if (i+j) % 2 else 1)])
                    for status, out, code, wall, cpu, rss, err in pair.values():
                        self.assertIn(status, ("timeout", "match"))
                        self.assertIn(out, ("", cases[k]))
                        self.assertEqual(classify(code, out.encode(), err.encode(), wall > LIMIT, cases[k]), status)

    def test_shift_cross(self):
        import shift_cross
        jobs = shift_cross.selection()
        for host, solver in (("ai01", "z3"), ("ai02", "cvc5")):
            scores = json.loads(self.path("scores", host, "newton-1").read_text())
            data = json.loads(self.path("cross", host, "newton-1").read_text())
            self.assertEqual((data["tool"], data["solver"]), (solver, scores["tools"][solver]))
            self.assertEqual((data["address_space"], data["limit_s"], data["cores"]),
                             (shift_cross.MEMORY, shift_cross.TIME, shift_cross.CORES))
            self.assertEqual({k: r["sha256"] for k, r in data["rows"].items()}, jobs)
            for run in data["rows"].values():
                self.assertEqual(run["reply"], "")
                self.assertEqual(run["outcome"], classify(run["exit"], run["reply"].encode(),
                                 run["diagnostic"].encode(), run["wall_s"] > shift_cross.TIME, "unsat"))

    def test_guarded_models(self):
        from holdout import MANIFEST
        from holdout_verify import TIME
        from newton_models import DEADLINE, MEMORY, selection
        from rematch import EXTENDED, TOOLS, summarize
        from retired_study import groups
        from retired_verify import SLOW
        archived = json.loads(SLOW.read_text())["rows"]
        cases = {c["sha256"]: c for c in json.loads(MANIFEST.read_text())["files"]}
        target = set(groups())
        sources = set()
        for host in ("ai01", "ai02"):
            def path(tag):
                return self.path(tag, host, "newton-1")
            scores = json.loads(path("scores").read_text())
            evidence = json.loads(path("checks").read_text())
            models = json.loads(path("models").read_text())
            totals = summarize(path("scores"))
            sources.add(scores["sources"])
            self.assertEqual(models["sources"], scores["sources"])
            self.assertEqual(models["manifest"], digest(MANIFEST))
            self.assertEqual(models["solver"], scores["tools"]["simplify"])
            self.assertEqual(models["backend"], scores["backend"])
            self.assertEqual(models["z3"], scores["tools"]["z3"])
            self.assertEqual((models["deadline_s"], models["address_space"]), (DEADLINE, MEMORY))
            self.assertEqual(list(models["rows"]), [c["sha256"] for c in selection()])
            self.assertEqual(len(models["rows"]), 11)
            self.assertEqual(evidence["scores"], digest(path("scores")))
            self.assertEqual(evidence["independent"], digest(SLOW))
            self.assertEqual((evidence["proof_s"], evidence["model_s"]), (EXTENDED, TIME))
            solved = {k for k, r in scores["rows"].items() if r["simplify"][0] == "match"}
            self.assertEqual(set(evidence["rows"]), solved)
            self.assertEqual(len(solved), totals["simplify"]["match"])
            self.assertTrue(target <= solved)
            counts = [totals[n]["match"] for n in TOOLS]
            self.assertEqual(counts, [585, 507, 374, 427] if host == "ai01" else [598, 523, 379, 433])
            for n in TOOLS:
                self.assertEqual(totals[n]["match"] + totals[n]["timeout"], len(cases))
            reference = {k for k, r in scores["rows"].items() if r["bitwuzla"][0] == "match"}
            self.assertEqual(len(solved - target) - len(reference - target), 15 if host == "ai01" else 14)
            for k, result in evidence["rows"].items():
                answer = cases[k]["expected"]
                if result[0] == "archived":
                    self.assertEqual(answer, "unsat")
                    self.assertEqual(result[1], archived[k]["simplify"]["cnf"])
                else:
                    limit = TIME if answer == "sat" else EXTENDED
                    self.check_ripple_evidence(result, answer, dict(proof_s=limit, tools=TOOLS[1:]))
            for k, row in models["rows"].items():
                self.assertIn(k, solved)
                proof = evidence["rows"][k]
                self.assertGreater(row["values"], 0)
                self.assertEqual(row["values"], proof[3])
                self.assertEqual((row["checked"]["reply"], row["checked"]["exit"]), ("sat", 0))
                for mode in ("fresh", "incremental"):
                    run = row[mode]
                    self.assertEqual(run["model"], proof[4])
                    self.assertEqual([run[f] for f in ("exit", "search_s", "conflicts", "decisions",
                                                       "propagations")], [0] * 5)
                    self.assertTrue(0 < run["wall_s"] <= DEADLINE)
            dev = json.loads(path("dev").read_text())
            self.assertEqual(dev["sources"], scores["sources"])
            self.assertEqual(dev["tools"]["simplify"], models["solver"])
            counts = check_external(dev)["simplify"]
            self.assertEqual([counts[n] for n in ("sat", "unsat", "input_error")], [188, 322, 2])
            for part, answer in (("models", "sat"), ("proofs", "unsat")):
                verified = json.loads(path("dev-" + part).read_text())
                self.assertEqual(verified["candidate"], digest(path("dev")))
                self.assertEqual(set(verified["rows"]), {k for k, r in dev["rows"].items()
                                                         if r["simplify"][:2] == ["match", answer]})
                for entry in verified["rows"].values():
                    if answer == "sat":
                        tool, count, model = entry
                        self.assertIn(tool, TOOLS[1:])
                        self.assertGreaterEqual(count, 0)
                        self.assertRegex(model, "^[0-9a-f]{64}$")
                    else:
                        cnf, proof = entry
                        self.assertRegex(cnf, "^[0-9a-f]{64}$")
                        self.assertRegex(proof, "^[0-9a-f]{64}$")
        self.assertEqual(len(sources), 1)

    def test_loop_profiles(self):
        from loop_study import DEADLINE, PROOF_S, SEARCH_MS, WIDTHS, query
        from holdout import MANIFEST
        from run import MEMORY
        booth, = [c for c in json.loads(MANIFEST.read_text())["files"]
                  if Path(c["path"]).name == "mult_ub_8x8_1.sf.smt2"]
        hashes = {f"{w}-{name}": hashlib.sha256(query(w, skip).encode()).hexdigest()
                  for w in WIDTHS for name, skip in (("full", 0), ("prefix", w - 31))}
        hashes["booth"] = booth["sha256"]
        for host in ("ai01", "ai02"):
            report = json.loads(self.path("loops", host, "rematch-1").read_text())
            candidate = json.loads(self.path("candidate", host, "rematch-1").read_text())
            self.assertEqual(report["solver"], candidate["after"])
            for field in ("sources", "backend", "checker", "cores", "address_space"):
                self.assertEqual(report[field], candidate[field])
            self.assertEqual((report["search_ms"], report["deadline_s"], report["proof_s"]),
                             (SEARCH_MS, DEADLINE, PROOF_S))
            self.assertEqual(list(report["rows"]), list(hashes))
            checked = set()
            for name, row in report["rows"].items():
                self.assertEqual(row["sha256"], hashes[name])
                self.assertTrue(row["clauses"] > 0 and row["variables"] > 0)
                self.assertTrue(0 < row["rss_kib"] * 1024 < MEMORY)
                if row["outcome"] == "unknown":
                    self.assertEqual((row["exit"], row["reply"]), (0, "unknown"))
                    self.assertTrue(SEARCH_MS / 1000 - 0.1 <= row["search_s"] <= row["wall_s"] < DEADLINE)
                else:
                    self.assertTrue(self.validate_run(row, "unsat", DEADLINE))
                    checked.add(name)
            self.assertEqual(set(report["checked"]), checked)
            self.assertEqual(set(hashes) - checked, {"booth", "512-full"})
            for result in report["checked"].values():
                self.check_ripple_evidence(result, "unsat", report)
            for w in WIDTHS:
                self.assertLess(report["rows"][f"{w}-prefix"]["clauses"], report["rows"][f"{w}-full"]["clauses"])

    def test_certificates(self):
        for prefix in ("retired-1", "slices-1", "encoding-1", "space-1", "ripple-1", "packed-1", "topbit-1", "extrema-1"):
            with self.subTest(prefix=prefix):
                self.check_certificates(prefix)

    def check_certificates(self, prefix):
        from retired_verify import SLOW, TIME
        from fetch import REFERENCES
        tools = {n: v["binary_sha256"] for n, v in json.loads(REFERENCES.read_text()).items()}
        slow = json.loads(SLOW.read_text())["rows"]
        for host in ("ai01", "ai02"):
            scores = self.path("after", host, prefix)
            result = json.loads(scores.read_text())
            evidence = json.loads(self.path("evidence", host, prefix).read_text())
            self.assertEqual(evidence["scores"], digest(scores))
            self.assertEqual(evidence["tools"], tools)
            self.assertEqual(evidence["independent"], digest(SLOW))
            self.assertEqual(evidence["timeout_s"], TIME)
            self.assertEqual(set(evidence["slow"]), set(slow))
            for k, row in evidence["slow"].items():
                self.assertEqual(row["cnf"], slow[k]["simplify"]["cnf"])
                self.assertEqual(row["native"][0], "production_failed")
                self.assertGreater(row["native"][1], TIME)
            solves = {k: r["simplify"]["reply"] for k, r in result["rows"].items()
                      if r["simplify"]["outcome"] == "match"}
            self.assertEqual(set(evidence["rows"]), set(solves))
            for k, (verifier, produce, cost, first, second) in evidence["rows"].items():
                self.assertTrue(0 <= produce <= TIME and 0 <= cost <= TIME)
                self.assertRegex(second, "^[0-9a-f]{64}$")
                if solves[k] == "sat":
                    self.assertEqual(verifier, "z3")
                    self.assertGreaterEqual(first, 0)
                else:
                    self.assertEqual(verifier, "drat-trim")
                    self.assertRegex(first, "^[0-9a-f]{64}$")
            dev = self.path("dev", host, prefix)
            report = json.loads(dev.read_text())
            self.assertEqual(report["sources"], result["sources"])
            self.assertEqual(report["tools"]["simplify"], result["binary"])
            totals = check_external(report)["simplify"]
            self.assertEqual((totals["sat"], totals["unsat"], totals["input_error"]), (188, 322, 2))
            for suffix, expected in (("models", "sat"), ("proofs", "unsat")):
                verified = json.loads(self.path("dev-" + suffix, host, prefix).read_text())
                self.assertEqual(verified["candidate"], digest(dev))
                self.assertEqual(set(verified["rows"]), {k for k, row in report["rows"].items()
                                 if row["simplify"][:2] == ["match", expected]})
                if suffix == "models":
                    self.assertEqual(verified["tools"], tools)
                    for verifier, _, checksum in verified["rows"].values():
                        self.assertIn(verifier, tools)
                        self.assertRegex(checksum, "^[0-9a-f]{64}$")
                else:
                    self.assertEqual(verified["solver"], result["binary"])
                    self.assertEqual(verified["checker"], evidence["checker"])


if __name__ == "__main__":
    unittest.main()
