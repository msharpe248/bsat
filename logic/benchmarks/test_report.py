"""Exercise the report checks offline, including corrupted answers and costs."""
import hashlib
import json
import unittest
from pathlib import Path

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

            for study, prefix in (("encoding-1", "pilot-"), ("encoding-1", ""), ("space-1", "")):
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
                    if study == "space-1":
                        self.assertEqual(wins("before"), wins("after"))
                        self.assertEqual(len(wins("after")), 48 if host == "ai01" else 53)
                    else:
                        self.assertTrue(wins("before") <= wins("after"))
                        self.assertTrue(losses <= wins("after") - wins("before"))
                        self.assertEqual((len(wins("before")), len(wins("after"))),
                                         (47, 55) if host == "ai01" else (51, 58))
                evidence = json.loads(path("evidence").read_text())
                self.assertEqual(report["tools"], evidence["tools"])
                self.assertEqual(report["checker"], evidence["checker"])
                expired = list(pending(report, cases))
                verified = report["checked"].copy()
                if prefix or study == "space-1":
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

    def test_certificates(self):
        for prefix in ("retired-1", "slices-1", "encoding-1", "space-1"):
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
