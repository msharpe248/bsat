"""Run with python3 -B ai/test_ai.py from competition/c."""
from hashlib import sha256
from itertools import combinations, product
import json
import os
import random
import re
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from validate import run_case, verify_proof, proof_steps, checker_verified, model_valid
from evaluate import record_choice
from online import ACTIONS
from cooling import Cooling
from labels import generate as label_formula, graphs
from measure import instance, FAMILIES
from generalize import formula, FAMILIES as TRANSFER_FAMILIES
from scale import generate as scale_formula, validate_split
from paired import by_family, pair, par2_reduction, summary
from corpus import check_model, generate, dimacs


SOLVER = os.getenv("BSAT_AI_SOLVER", "bin/bsat")


def cli(*args, code=0):
    p = subprocess.run([SOLVER, *args], text=True, capture_output=True)
    if p.returncode != code:
        raise AssertionError((p.returncode, p.stdout, p.stderr))
    return p.stdout


class Tests(unittest.TestCase):
    def test_shipped_weights(self):
        ai = Path(__file__).resolve().parent
        sources = json.loads((ai/"checkpoints/sources.json").read_text())
        self.assertEqual({p.stem for p in (ai/"checkpoints").glob("*.pt")}, set(sources))
        self.assertEqual({p.stem for p in (ai/"models").glob("*.h")}, set(sources)-{"teacher"})
        for name, record in sources.items():
            checkpoint = ai/"checkpoints"/(name+".pt")
            self.assertEqual(sha256(checkpoint.read_bytes()).hexdigest(), record["checkpoint"], name)
            if name != "teacher":
                header = ai/"models"/(name+".h")
                self.assertEqual(sha256(header.read_bytes()).hexdigest(), record["header"], name)

    def test_router(self):
        from route_data import board, school
        from walk_data import formula
        samples = [("packing", board(10, 10, 2)), ("timetable", school(6, 8, 2, 3)),
                   ("witness", (96, formula(5380, 96, 4.5)[1]))]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"anonymous.cnf"
            for name, (n, clauses) in samples:
                path.write_text(dimacs(n, clauses))
                for profile in ("router", "router-rules"):
                    out = cli("--profile", profile, "--stats", path, code=10)
                    self.assertIn("c route "+name, out)
                    check_model(n, clauses, out)
            # First held-out feature vector recorded in results/router.json.
            path.write_text(dimacs(12, [[1, 2, 3]] + [[-i, -i-1] for i in range(1, 10)]))
            out = cli("--profile", "router", "--training-trace", "--stats", path, code=10)
            self.assertIn("c route default", out)
            raw = next(line for line in out.splitlines() if line.startswith("c route-logits"))
            ref = json.loads((Path(__file__).parent/"results/router.json").read_text())
            for actual, expected in zip(map(float, raw.split()[2:]), ref["logits"]):
                self.assertAlmostEqual(actual, expected, places=5)

    def test_restart_advice(self):
        from walk_data import formula
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"restart.cnf"
            path.write_text(dimacs(3600, formula(4223, 3600, 4.5)[1]))
            def events(profile, *extra):
                out = cli("--profile", profile, "--stats", "-c", "1200", *extra, path, code=0)
                return [tuple(map(int, line.split()[2:])) for line in out.splitlines()
                        if line.startswith("c restart-advice ")]
            learned = events("restart-neural")
            random = events("restart-random")
            self.assertTrue(learned and random)
            self.assertEqual(learned[0][:2], random[0][:2])
            self.assertGreater(learned[0][2], 0)
            self.assertTrue(all(epoch in (1, 4, 16, 64) for epoch, _, _ in learned))
            self.assertEqual(events("restart-neural", "--no-ai-phase"), [])

    def test_decision_point(self):
        from decision_data import FORCED
        from diverse import instance
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"input.cnf"
            path.write_bytes(instance("uniform", 0)[0])
            def run(mode, *flags):
                return cli("--stats", "--seed", "503", "-c", "96", "--profile", mode,
                           *flags, path)
            def work(out):
                return [l for l in out.splitlines()
                        if l.startswith(("c Decisions ", "c Propagations ", "c Restarts "))]
            ref = run("default")
            self.assertNotIn("decision-point", ref)
            self.assertEqual(work(ref), work(run(FORCED[0])))
            points = []
            for action, mode in enumerate(FORCED):
                out = run(mode)
                p, = [l.split()[2:] for l in out.splitlines() if l.startswith("c decision-point")]
                self.assertEqual(len(p), 21)
                self.assertEqual(int(p[4]), action)
                self.assertNotEqual(p[2], p[3])
                points.append(p[:4]+p[5:])
            self.assertTrue(all(p == points[0] for p in points))
            for flag in ("--no-restarts", "--no-phase-saving", "--no-alternating"):
                self.assertNotIn("decision-point", run(FORCED[2], flag))

    def test_phase_variants(self):
        from diverse import instance
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"case.cnf"
            path.write_bytes(instance("timetable", 0)[0])
            for mode in ("decision-hold", "decision-phase", "phase-transient", "phase-sparse"):
                raw = cli("--stats", "--training-trace", "--seed", "503", "-c", "96",
                          "--profile", mode, path)
                lines = raw.splitlines()
                i = next(i for i, line in enumerate(lines) if line.startswith("c decision-point "))
                state = lines[i].split()[2:]
                self.assertEqual(state[4], "0" if mode == "decision-hold" else "2")
                saved = float(state[5+14]) > 0
                self.assertEqual(lines[i+1].split()[:5], ["c", "decide", state[0], state[2],
                                 str(int(saved == (mode == "decision-hold")))])
            path.write_bytes(instance("uniform", 0)[0])
            args = ["--stats", "--profile", "phase-sparse", "--seed", "503"]
            out = cli(*args, "-c", "500", path)
            flips = [int(l.split()[2]) for l in out.splitlines() if l.startswith("c decision-point ")]
            self.assertEqual(len(flips), 2)
            self.assertGreaterEqual(flips[1], 8*flips[0])
            for flag in ("--no-phase-saving", "--no-restarts", "--no-alternating"):
                self.assertNotIn("decision-point", cli(*args, flag, "-c", "96", path))

    def test_chrono_mode(self):
        cli("--chrono-mode=invalid", "--help", code=1)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"mixed.cnf"
            clauses = [[-1, 2], [1, -3, 4], [2, 3, -4, 5], [1, 3, 4, 5]]
            path.write_text(dimacs(4096, clauses))
            for mode in ("focused", "stable", "both"):
                flag = "--chrono-mode=" + mode
                for profile in ("competition-search", "competition-selective"):
                    options = ["--profile", profile, "--stats", "--show-profile"]
                    for args in ([flag, *options], [*options, flag]):
                        text = cli(*args, path, code=10)
                        self.assertIn("chrono=1", text)
                        if mode != "both":
                            self.assertIn("Chronological mode: " + mode, text)
                        self.assertTrue(model_valid(clauses, text))
                text = cli("--stats", "--no-chrono", flag, path, code=10)
                self.assertNotIn("Chronological backtracks", text)

    def test_competition_reflect(self):
        profile = ["--profile", "competition-reflect"]
        self.assertIn("competition-reflect", cli("--list-profiles").splitlines())
        with tempfile.TemporaryDirectory() as d:
            path, proof = Path(d)/"input.cnf", Path(d)/"output.drat"

            def settings(*opts):
                text = cli("--show-profile", "--stats", "--features", *opts, path)
                return next(line for line in text.splitlines() if line.startswith("c search "))

            for colors in (2, 5):
                rows = [list(range(i*colors+1, i*colors+colors+1)) for i in range(16)]
                edges = [[-row[a], -row[b], -row[a+b+1]] for row in zip(*rows)
                         for a, b in combinations(range(16), 2) if a+b+1 < 16]
                path.write_text(dimacs(16*colors, rows + edges))
                self.assertIn("mirror-choices=1", settings(*profile))
                for flag in ("--no-mirror-choices", "--conflicts=100", "--preprocess-budget=0"):
                    self.assertIn("mirror-choices=0", settings(flag, *profile))
                    self.assertEqual(settings(flag, *profile), settings(*profile, flag))
                text = cli(*profile, "--stats", "--binary-proof", "--proof", proof,
                           path, code=10 if colors == 5 else 20)
                self.assertRegex(text, r"Mirror pairs +: [1-9]")
                if colors == 5:
                    self.assertRegex(text, r"Mirror model +: 1")
                    self.assertTrue(model_valid(rows + edges, text))
                else:
                    verify_proof(rows + edges, proof.read_bytes(), True, allow_rat=True)

            original = "c search mirror-choices=0 chrono=1 factor-max-variables=1024"
            path.write_text(dimacs(4096, [[1, -2, 3], [-1, 2, -3, 4]]))
            self.assertEqual(settings(*profile), original)
            path.write_text("p cnf 2 250001\n" + "1 -2 0\n"*250001)
            self.assertEqual(settings(*profile), original)
            self.assertIn("factor-max-variables=700", settings("--factor-max-variables=700", *profile))

    def test_competition_selective(self):
        profile = ["--profile", "competition-selective"]
        self.assertIn("competition-selective", cli("--list-profiles").splitlines())
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"input.cnf"

            def settings(*opts):
                text = cli("--show-profile", "--stats", "--features", *opts, path)
                return next(line for line in text.splitlines() if line.startswith("c search "))

            mixed = [[1, -3, 4], [2, 3, -4, 5], [1, 3, 4, 5]] * 2
            for second, enabled in (([2, 3], 1), ([-2, 3], 0)):
                path.write_text(dimacs(4096, [[-1, 2], second] + mixed))
                self.assertIn(f"chrono={enabled}", settings(*profile))
                self.assertIn("chrono=1", settings("--chrono", *profile))
                self.assertIn("chrono=1", settings(*profile, "--chrono-levels=250"))
                self.assertIn("chrono=1", settings(*profile, "--preprocess-budget=0"))

            for n, cap in ((262143, 2048), (262144, 1024)):
                path.write_text(f"p cnf 4096 {n}\n" + "1 -2 0\n"*n)
                self.assertIn(f"factor-max-variables={cap}", settings(*profile))
                self.assertIn("factor-max-variables=712", settings(*profile, "--factor-max-variables=712"))
                self.assertIn("factor-max-variables=1024", settings("--no-auto-factor", *profile))

    def test_competition_search(self):
        profile = ["--profile", "competition-search"]
        inspect = ["--stats", "--features", "--show-profile"]
        self.assertIn("competition-search", cli("--list-profiles").splitlines())
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"anonymous.cnf"

            def settings(*args):
                text = cli(*inspect, *args, path)
                return next(line for line in text.splitlines() if line.startswith("c search "))

            choices = [[3*i+j for j in (1, 2, 3)] for i in range(16)]
            triples = [[-a, -b, -choices[i+j+1][k]]
                       for i, row in enumerate(choices)
                       for j in range(i+1, 15-i)
                       for k, (a, b) in enumerate(zip(row, choices[j]))]
            path.write_text(dimacs(48, choices + triples))
            self.assertIn("mirror-choices=1", settings(*profile))
            self.assertIn("mirror-choices=1", settings("--profile", "competition-selective"))
            for flag in ("--no-mirror-choices", "--conflicts=100", "--preprocess-budget=0"):
                self.assertIn("mirror-choices=0", settings(*profile, flag))
                self.assertEqual(settings(*profile, flag), settings(flag, *profile))
            text = cli(*profile, "--stats", path, code=10)
            self.assertTrue(model_valid(choices + triples, text))

            mixed = [[1, 2], [1, -3, 4], [2, 3, -4, 5], [1, 3, 4, 5]]
            path.write_text(dimacs(4096, mixed))
            self.assertIn("chrono=0", settings(*profile))
            for flag in ("--chrono", "--chrono-levels=200", "--decisions=100"):
                self.assertIn("chrono=1", settings(*profile, flag))
                self.assertEqual(settings(*profile, flag), settings(flag, *profile))
            path.write_text(dimacs(4096, mixed + [[-1, 2]]))
            self.assertIn("chrono=1", settings(*profile))

            path.write_text("p cnf 2 250001\n" + "1 -2 0\n"*250001)
            self.assertIn("factor-max-variables=2048", settings(*profile))
            self.assertIn("factor-max-variables=1024", settings(*profile, "--no-auto-factor"))
            option = "--factor-max-variables=12"
            self.assertIn("factor-max-variables=12", settings(*profile, option))
            self.assertEqual(settings(*profile, option), settings(option, *profile))

    def test_competition_auto(self):
        flags = ["--profile", "competition-auto"]
        inspect = [*flags, "--stats", "--features", "--show-profile"]
        self.assertIn("competition-auto", cli("--list-profiles").splitlines())
        self.assertIn("fast-input=1", cli(*flags, "--show-profile"))
        self.assertEqual(cli("--show-profile"), cli("--profile", "competition", "--show-profile"))
        cells = [[1, 2, 3, 4], [5, 6, 7, 8]]
        exclusions = [[-a, -b] for row in cells for a, b in combinations(row, 2)]
        pair = [[1, 2], [3, 4], [-5], [-6]]
        pair += [[-a, -b, c, c+1] for a in (1, 2) for b in (3, 4) for c in (5, 7)]
        schedule = [[1, 2, 3, 4], [1], [-1, -2], [-1, 2, 3], [-1, -2, 3]]
        schedule += [[-a, -b, -c] for a, b, c in combinations(range(1, 5), 3)]
        dense = [[1, 2, 3], [4, 5, 6], [7, 8, 9]] + [[-1, -4, -7]] * 96
        samples = [
            ("default", 4, [[1, 2, 3], [-1, 4], [-2, 4]]),
            ("relations", 8, cells + exclusions),
            ("relations", 8, [[-1, 2, -3, 4], [5, 6, -7, 8], [1, -6]]),
            ("relations", 9, dense),
            ("pair-resolution", 8, pair),
            ("direct-walk", 7, [[1], [2, 3, 4], [5, 6, 7], [-2, -5]]),
            ("packing-sweep", 8, cells + exclusions + [[-1, 5], [-5, 1]]),
            ("group-cover", 7, [[1, 2, 3, 4], [1, 5, 6, 7], [-2, -5]]),
            ("factored", 4, schedule),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for expected, n, rows in samples:
                path = Path(tmp)/"anonymous.cnf"
                path.write_text(dimacs(n, rows))
                out = cli(*inspect, path)
                self.assertIn("c route "+expected+"\n", out)
                self.assertIn("fast-input=1", out)
                self.assertEqual("adaptive-choice-walk=1" in out, expected in ("relations", "direct-walk"))
                if expected == "packing-sweep":
                    self.assertIn("alternating=1", out)
                    self.assertIn("packing-grid=1", out)
                    self.assertIn("phase-saving=1 var-decay=0.95 packing=1 inprocess=1", out)
                    custom = cli(*inspect, "--no-inprocess", "--var-decay=.93", path)
                    self.assertIn("var-decay=0.93 packing=1 inprocess=0", custom)
                    standalone = cli("--profile", expected, "--show-profile", "--features", path)
                    self.assertNotIn("packing-grid", standalone)
                    self.assertIn("phase-saving=0 var-decay=0.7 packing=1 inprocess=0", standalone)
                # A misleading filename and reversed clause order cannot change the dispatch.
                other = Path(tmp)/"packing-sweep.cnf"
                other.write_text(dimacs(n, list(reversed(rows))))
                self.assertIn("c route "+expected+"\n", cli(*inspect, other))
                for limit in ("--conflicts=100", "--preprocess-budget=0", "--lrat="+str(Path(tmp)/"proof.lrat")):
                    self.assertIn("c route default\n", cli(*inspect, limit, path))
                overrides = [
                    "--no-fast-input", "--no-auto-symmetry", "--no-order-reduction",
                    "--no-assignment-walk", "--phase-saving", "--alternating", "--no-factor"]
                before = cli(*overrides, *inspect, path)
                self.assertEqual(before.split("c route ")[1],
                                 cli(*inspect, *overrides, path).split("c route ")[1])
                for key in ("fast-input", "auto-symmetry", "order-reduction", "assignment-walk", "factor"):
                    self.assertNotIn(key+"=1", before)
                self.assertIsNone(run_case(SOLVER, n, rows, [*flags, "--binary-proof"], Path(tmp)))

    def test_specialists(self):
        cells = [[1, 2, 3, 4], [5, 6, 7, 8]]
        exclusions = [[-a, -b] for row in cells for a, b in combinations(row, 2)]
        paired = [[1, 2, 3, 4], [1], [-1, -2], [-1, 2, 3], [-1, -2, 3]]
        paired += [[-a, -b, -c] for a, b, c in combinations(range(1, 5), 3)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"anonymous.cnf"
            for name, n, rows in (("packing-sweep", 8, cells+exclusions+[[-1, 5], [-5, 1]]),
                                  ("group-cover", 8, cells+exclusions),
                                  ("factored", 4, paired),
                                  ("default", 4, paired+[[1, 2, -3]]),
                                  ("default", 8, cells+exclusions+[[-1, 5], [-1, -2, 3, 4]])):
                path.write_text(dimacs(n, rows))
                args = ["--profile", "specialists", "--stats", "--features", "--show-profile"]
                self.assertIn("c route "+name+"\n", cli(*args, path))
                self.assertIn("c route default\n", cli(*args, "--preprocess-budget=0", path))
                flags = ["--phase-saving", "--alternating", "--var-decay=.91", "--no-factor"]
                out = cli(*flags, *args, path)
                self.assertEqual(cli(*args, *flags, path).split("c route ")[1],
                                 out.split("c route ")[1])
                self.assertIn("factor=0", out)
                if name == "packing-sweep":
                    self.assertIn("phase-saving=1 var-decay=0.91", out)
                self.assertIsNone(run_case(SOLVER, n, rows, ["--profile", "specialists"], Path(tmp)))

    def test_mixed_selector(self):
        flags = ["--profile", "mixed", "--stats"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"anonymous.cnf"
            rows = [[1, 2, 3], [-1, 4], [-2, 4]]
            path.write_text(dimacs(4, rows))
            inspect = [*flags, "--features", "--show-profile"]
            out = cli(*inspect, path)
            self.assertIn("c route paired-modes", out)
            self.assertIn("binary-cover=1", out)
            self.assertIn("paired-modes=1", out)
            for flag, key in (("--no-binary-cover", "binary-cover=1"),
                              ("--no-restarts", "paired-modes=1"),
                              ("--no-alternating", "paired-modes=1")):
                self.assertNotIn(key, cli(*inspect, flag, path))
                self.assertNotIn(key, cli(flag, *inspect, path))
            self.assertIn("c route default", cli(*inspect, "--preprocess-budget=0", path))
            self.assertIsNone(run_case(SOLVER, 4, rows, flags, Path(tmp)))
            rows = [[1, 2, 3, 4], [5, 6, 7, 8]]
            rows += [[-a, -b] for r in rows for a, b in combinations(r, 2)]
            for name, extra in (("group-cover", []), ("packing-sweep", [[-1, 5]])):
                path.write_text(dimacs(8, rows+extra))
                out = cli(*inspect, path)
                self.assertIn("c route "+name, out)
                self.assertNotIn("binary-cover=1", out)
                self.assertNotIn("paired-modes=1", out)
                self.assertIsNone(run_case(SOLVER, 8, rows+extra, flags, Path(tmp)))

    def test_relations(self):
        args = ["--profile", "relations", "--stats"]
        for key in ("auto-symmetry", "adaptive-choice-walk", "isolate-colors", "order-reduction", "support-model", "wide-matching"):
            self.assertIn(key+"=1", cli(*args, "--show-profile"))
            for flags in ([*args, "--no-"+key], ["--no-"+key, *args]):
                self.assertNotIn(key+"=1", cli(*flags, "--show-profile"))

        # A strict order on a finite nonempty set needs a minimum.
        # Dropping all transitivity clauses permits a directed cycle.
        rng = random.Random(2053)
        with tempfile.TemporaryDirectory() as tmp:
            path, proof = Path(tmp)/"order.cnf", Path(tmp)/"order.drat"
            for n, padding in ((5, 0), (7, 0), (12, 0), (7, 7), (12, 12)):
                v = range(n)
                total = n*(n-1) + padding
                names = [i*rng.choice((-1, 1)) for i in range(1, total+1)]
                rng.shuffle(names)
                edge = {(a, b): names.pop() for a in v for b in v if b != a}
                rows = [[edge[a, b] for b in v if b != a] for a in v]
                rows += [[-edge[a, b], -edge[b, a]] for a, b in combinations(v, 2)]
                trans = {(a, b, c): [-edge[a, b], -edge[b, c], edge[a, c]]
                         for a in v for b in v for c in v if len({a, b, c}) == 3}
                # One missing implication still forbids a cycle. Omitting
                # all three along a triangle permits a model even after
                # some other vertices have been successfully removed.
                triangle = [(2, 3, 4), (3, 4, 2), (4, 2, 3)]
                for omitted, sat in (([], False), (triangle[:1], False),
                                     (triangle, True), (trans, True)):
                    clauses = rows + [row for t, row in trans.items() if t not in omitted]
                    rng.shuffle(clauses)
                    path.write_text(dimacs(total, clauses))
                    for binary in (False, True):
                        flags = ["--binary-proof"] if binary else []
                        text = cli(*args, *flags, "--proof", proof, path, code=10 if sat else 20)
                        if len(omitted) < len(trans):
                            self.assertRegex(text, r"Order reductions +: [1-9]")
                        if sat:
                            self.assertTrue(model_valid(clauses, text))
                        else:
                            self.assertRegex(text, r"Conflicts +: 0\b")
                            verify_proof(clauses, proof.read_bytes(), binary)
                text = cli(*args, "--preprocess-budget=0", path, code=10)
                self.assertRegex(text, r"Order reductions +: 0\b")

    def test_stalled_choice_proof(self):
        rows = [list(range(i, i+3)) for i in (1, 4, 7)]
        clauses = rows + [[-a, -b, -c] for a, b, c in product(*rows)] * 40
        flags = ["--profile", "relations", "--stats", "--support-budget=0",
                 "--no-inprocess", "--no-probing", "--no-sym"]
        with tempfile.TemporaryDirectory() as tmp:
            path, proof = Path(tmp)/"dense.cnf", Path(tmp)/"dense.drat"
            path.write_text(dimacs(9, clauses))
            for binary in (False, True):
                args = ["--binary-proof"] if binary else []
                text = cli(*flags, *args, "--proof", proof, path, code=20)
                self.assertRegex(text, r"Choice stalled +: 1\b")
                self.assertRegex(text, r"Conflicts +: [1-9]")
                verify_proof(clauses, proof.read_bytes(), binary)
            text = cli("--no-choice-walk", *flags, path, code=20)
            self.assertRegex(text, r"Choice stalled +: 0\b")
            self.assertNotIn("Choice moves", text)

    def test_isolate_colors(self):
        # Groups of five mutually exclusive variables and two shuffled
        # partitions into at-least-one clauses. The palette check fails.
        rng = random.Random(3)
        rows = [[-a, -b] for i in range(1, 91, 5)
                for a, b in combinations(range(i, i+5), 2)]
        for _ in range(2):
            order = list(range(1, 91))
            rng.shuffle(order)
            rows.extend(order[i:i+5] for i in range(0, 90, 5))
        with tempfile.TemporaryDirectory() as tmp:
            path, proof = Path(tmp)/"groups.cnf", Path(tmp)/"proof.drat"
            path.write_text(dimacs(90, rows))

            def solve(*flags):
                out = cli(*flags, "--stats", "--proof", proof, path, code=10)
                self.assertTrue(model_valid(rows, out))
                counts = dict(re.findall(r"^c (.+?) +: (\d+)$", out, re.M))
                return int(counts["Startup work"]), counts["Conflicts"], proof.read_bytes()

            baseline = solve()
            checked = solve("--profile", "relations")
            self.assertGreater(checked[0], baseline[0])
            self.assertEqual(checked[1:], baseline[1:])

    def test_pair_selection(self):
        # Two sources feed two pairs. Omit one link to allow a model.
        links = [[-a, -b, c, c+1] for a in (1, 2) for b in (3, 4) for c in (5, 7)]
        base = [[1, 2], [3, 4], [-5], [-6]] + links
        flags = ["--profile", "specialists", "--stats"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"anonymous.cnf"
            for rows, choice in ((base, "pair-resolution"),
                                 (base[:-1], "default"),
                                 (base+[[1, 3, 7]], "default"),
                                 (base[:2]+links, "default"),
                                 (base[:4]+links[1:]+[links[-1]], "pair-resolution")):
                path.write_text(dimacs(8, rows))
                inspect = [*flags, "--features", "--show-profile"]
                self.assertIn("c route "+choice+"\n", cli(*inspect, path))
                self.assertIn("c route "+choice+"\n",
                              cli("--profile", "row-search", *inspect[2:], path))
                for limit in ("--conflicts=100", "--preprocess-budget=0"):
                    self.assertIn("c route default\n", cli(*inspect, limit, path))
                self.assertIsNone(run_case(SOLVER, 8, rows, flags, Path(tmp)))

    def test_row_mixed_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"anonymous.cnf"
            args = ["--profile", "row-mixed", "--features", "--show-profile", "--stats"]
            plain = [[1, 2, 3], [-1, 4], [-2, 4]]
            path.write_text(dimacs(4, plain))
            out = cli(*args, path)
            for key in ("route paired-modes", "paired-modes=1", "binary-cover=1", "support-model=1"):
                self.assertIn(key, out)
            self.assertNotIn("paired-modes=1", cli(*args, "--no-alternating", path))
            self.assertNotIn("binary-cover=1", cli("--no-binary-cover", *args, path))
            self.assertIn("route default", cli(*args, "--preprocess-budget=0", path))
            rows = [[1], [2, 3, 4], [5, 6, 7], [-2, -5], [-3, -6]]
            path.write_text(dimacs(7, rows))
            out = cli(*args, path)
            self.assertIn("route direct-walk", out)
            self.assertNotIn("paired-modes=1", out)
            self.assertNotIn("binary-cover=1", out)
            self.assertIsNone(run_case(SOLVER, 7, rows, args[:2], Path(tmp)))

    def test_row_search(self):
        rows = [[1], [2, 3, 4], [5, 6, 7], [8, 9, 10]]
        bans = [[-x, -y] for col in zip(*rows[1:]) for x, y in combinations(col, 2)]
        flags = ["--profile", "row-search", "--stats"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"rows.cnf"
            path.write_text(dimacs(10, rows + bans))
            text = cli(*flags, path, code=10)
            self.assertIn("c route direct-walk", text)
            self.assertRegex(text, r"Assignment walk +: \d+ moves, solved")
            self.assertTrue(model_valid(rows + bans, text))
            for option in ("--no-assignment-walk", "--preprocess-budget=0"):
                self.assertNotIn("Assignment walk", cli(option, *flags, path, code=10))
            for args in (["--no-support-model", *flags], [*flags, "--no-support-model"]):
                self.assertNotIn("Support model", cli(*args, path, code=10))
            # Without the unit, all three rows fit the signed support search.
            path.write_text(dimacs(10, rows[1:] + bans))
            text = cli(*flags, "--no-matching", path, code=10)
            self.assertRegex(text, r"Support model +: 1\b")
            self.assertTrue(model_valid(rows[1:] + bans, text))
            # A projected walk can fail. Require a proof for every UNSAT
            # fallback and a full model even when choices overlap.
            rng = random.Random(2031)
            for i in range(32):
                clauses = rows + bans + [[-x, -y] for x in rows[1] for y in rows[2]
                                         if i % 4 == 0 or rng.random() < .5]
                if i % 3 == 0:
                    clauses.append([3, 6, 8])
                rng.shuffle(clauses)
                opts = flags + (["--binary-proof"] if i % 2 else [])
                self.assertIsNone(run_case(SOLVER, 10, clauses, opts, Path(tmp),
                                           checker=os.getenv("BSAT_AI_CHECKER"), allow_rat=True), i)

    def test_specialists_differential(self):
        rng = random.Random(797)
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(96):
                names = rng.sample(range(1, 9), 8)
                rows = [names[:4], names[4:]]
                if i % 3 == 0:
                    # Include one-way links that can overconstrain the placement search.
                    rows.extend([[-a, -b] for row in rows for a, b in combinations(row, 2)])
                    for _ in range(1 + i % 8):
                        a, b = rng.sample(names, 2)
                        rows.append([-a, b])
                elif i % 3 == 1:
                    for _ in range(1 + i % 6):
                        rows.append([rng.choice(pair) for pair in zip(names[:4], names[4:])])
                else:
                    rows.append([names[0]])
                    for _ in range(8):
                        a, b, c = rng.sample(names, 3)
                        rows.extend(([-a, -b, -c], [a, -b, -c], [-a, b, c]))
                rows.extend(rng.sample(list(combinations(range(-8, 0), 2)), 1 + i % 24))
                rng.shuffle(rows)
                args = ["--profile", "specialists", "--seed=797"]
                if i % 2:
                    args.append("--binary-proof")
                self.assertIsNone(run_case(SOLVER, 8, rows, args, Path(tmp),
                                           checker=os.getenv("BSAT_AI_CHECKER"), allow_rat=True), i)

    def test_packing_sweep(self):
        args = ["--profile", "packing-sweep"]
        self.assertEqual(cli(*args, "--show-profile").replace("packing-sweep", "packing-vsids"),
                         cli("--profile", "packing-vsids", "--show-profile"))
        rows = [[1, 2], [3, 4], [-1, 3], [-3, 1], [-1, -4], [-2, -3]]
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(run_case(SOLVER, 4, rows, args, Path(tmp)))
            self.assertIsNone(run_case(SOLVER, 4, rows+[[-1, -3], [-2, -4]], args, Path(tmp)))

    def test_packing_vsids_profile(self):
        args = ["--profile", "packing-vsids", "--show-profile"]
        for key, flag in (("alternating=0", "--alternating"), ("phase-saving=0", "--phase-saving"),
                          ("inprocess=0", "--inprocess"), ("var-decay=0.7", "--var-decay=.91")):
            self.assertIn(key, cli(*args))
            self.assertNotIn(key, cli(*args, flag))
            self.assertEqual(cli(flag, *args), cli(*args, flag))

    def test_diversification_profiles(self):
        a = ["--profile", "fused-stable", "--show-profile"]
        self.assertIn("vsids-rounding=fused", cli(*a))
        self.assertIn("stable-conflicts=1", cli(*a))
        for flag in ("--no-stable-conflicts", "--vsids-rounding=split", "--vsids-rounding=native"):
            self.assertEqual(cli(flag, *a), cli(*a, flag))
        self.assertIn("vsids-rounding=split", cli(*a, "--vsids-rounding=split"))
        self.assertNotIn("vsids-rounding", cli(*a, "--vsids-rounding=native"))
        self.assertIn("stable-conflicts=0", cli(*a, "--no-stable-conflicts"))
        a = ["--profile", "diversify", "--show-profile"]
        self.assertIn("diversify=1", cli(*a))
        for flag in ("--no-restarts", "--no-alternating", "--lrb", "--no-random-bursts"):
            self.assertNotIn("diversify=1", cli(*a, flag))
            self.assertEqual(cli(flag, *a), cli(*a, flag))

    def test_binary_cover(self):
        args = ["--profile", "binary-cover"]
        off = "--no-binary-cover"
        self.assertIn("binary-cover=1", cli(*args, "--show-profile"))
        self.assertEqual(cli(*args, off, "--show-profile"), cli(off, *args, "--show-profile"))
        self.assertNotIn("binary-cover=1", cli(*args, off, "--show-profile"))
        links = [[-1, 5], [-2, 5], [-3, -6], [-4, -6]]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"case.cnf"
            for rows, count in (([[1, 2, 3, 4]]+links, 1),
                                ([[1, 2, 3, 4]]+links[:-1], 0),
                                ([[1, 2, 3]]+links[:2], 1),
                                ([[1, 2, 3]]+links[:2]+[[-3, 5]], 1),
                                ([[1, 2, 3, 4], [5, -6]]+links, 0)):
                path.write_text(dimacs(6, rows))
                out = cli(*args, "--stats", path, code=10)
                self.assertRegex(out, rf"Binary covers +: {count}\n")
                for opt in ("--conflicts=100", "--preprocess-budget=0"):
                    self.assertRegex(cli(*args, opt, "--stats", path, code=10),
                                     r"Binary covers +: 0\n")
                self.assertIsNone(run_case(SOLVER, 6, rows, args, Path(tmp)))

    def test_binary_cover_differential(self):
        rng = random.Random(887)
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(128):
                rows = [[1, 2, 3, 4], [-1, 5], [-2, 5], [-3, -6], [-4, -6]]
                if i % 2:
                    rows += [[-5, 7], [-5, -7], [6, 8], [6, -8]]
                if i % 3 == 0:
                    rows.pop(rng.randrange(1, 5))
                for _ in range(i % 13):
                    rows.append([rng.choice((-v, v)) for v in rng.sample(range(1, 9), 3)])
                perm = rng.sample(range(1, 9), 8)
                signs = [rng.choice((-1, 1)) for _ in perm]
                case = [[perm[abs(x)-1]*signs[abs(x)-1]*(1 if x > 0 else -1)
                         for x in row] for row in rows]
                rng.shuffle(case)
                args = ["--binary-cover"] + (["--binary-proof"] if i % 4 >= 2 else [])
                failure = run_case(SOLVER, 8, case, args, Path(tmp),
                                   checker=os.getenv("BSAT_AI_CHECKER"))
                self.assertIsNone(failure, (i, failure))

    def test_binary_closure(self):
        flag = "--binary-closure"
        self.assertIn("binary-closure=1", cli(flag, "--show-profile"))
        self.assertNotIn("binary-closure=1", cli(flag, "--no-binary-closure", "--show-profile"))
        rng = random.Random(991)
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(128):
                rows = [[rng.choice((-v, v)) for v in rng.sample(range(1, 9), size)]
                        for size in [2]*8 + [3]*24]
                if i % 2:
                    for row in rows:
                        row[0] = abs(row[0])
                        rng.shuffle(row)
                args = [flag, "--no-probing", "--preprocess-budget=0", "--seed", str(i+1)]
                if i & 2:
                    args += ["--binary-proof", "--no-shrink"]
                if i & 4:
                    args += ["--profile", "mixed"]
                failure = run_case(SOLVER, 8, rows, args, Path(tmp),
                                   checker=os.getenv("BSAT_AI_CHECKER"))
                self.assertIsNone(failure, (i, failure))

    def test_adaptive_flags(self):
        for name in ("adaptive-branch", "adaptive-preprocess",
                     "partial-mirror",
                     "relaxed-mirror",
                     "auto-choices", "color-choices", "auto-symmetry",
                     "mirror-choices",
                     "signed-choices",
                     "row-phases",
                     "row-order",
                     "signed-rows",
                     "reuse-rank",
                     "decision-guard",
                     "level-minimize",
                     "adaptive-passes",
                     "conflict-retention",
                     "uip-bonus",
                     "adaptive-restarts",
                     "lean-startup",
                     "stable-saved-phases", "stable-focused-restarts", "deep-restarts"):
            self.assertNotIn(name+"=1", cli("--show-profile"))
            self.assertIn(name+"=1", cli("--"+name, "--show-profile"))
            self.assertNotIn(name+"=1", cli("--"+name, "--no-"+name, "--show-profile"))
        for first, second in (("adaptive-restarts", "deep-restarts"),
                              ("deep-restarts", "adaptive-restarts")):
            text = cli("--"+first, "--"+second, "--show-profile")
            self.assertIn(second+"=1", text)
            self.assertNotIn(first+"=1", text)
        for fixed in ("--vsids", "--vmtf", "--lrb"):
            for name in ("adaptive-branch", "decision-guard"):
                flags = [fixed, "--"+name]
                for pair in (flags, flags[::-1]):
                    self.assertNotIn(name+"=1", cli(*pair, "--show-profile"))
        for other in ("adaptive-branch", "periodic-branch"):
            for a, b in ((other, "decision-guard"), ("decision-guard", other)):
                text = cli("--"+a, "--"+b, "--show-profile")
                self.assertIn(b+"=1", text)
                self.assertNotIn(a+"=1", text)
        for name in ("adaptive-passes", "lean-startup", "adaptive-preprocess"):
            flags = ["--preprocess-budget=20000", "--"+name]
            for pair in (flags, flags[::-1]):
                self.assertNotIn(name+"=1", cli(*pair, "--show-profile"))

    def test_deferred_preprocess(self):
        flag = "--deferred-preprocess"
        self.assertNotIn("deferred-preprocess=1", cli("--show-profile"))
        self.assertNotIn("deferred-preprocess=1", cli(flag, "--no-deferred-preprocess", "--show-profile"))
        for pair in ((flag, "--preprocess-budget=1"), ("--preprocess-budget=1", flag)):
            self.assertNotIn("deferred-preprocess=1", cli(*pair, "--show-profile"))
        text = cli("--adaptive-preprocess", flag, "--show-profile")
        self.assertIn("deferred-preprocess=1", text)
        self.assertNotIn("adaptive-preprocess=1", text)
        self.assertNotIn("deferred-preprocess=1", cli(flag, "--adaptive-preprocess", "--show-profile"))

    def test_work_preprocess(self):
        flag = "--work-preprocess"
        for flags in ((), (flag, "--no-work-preprocess"), (flag, "--preprocess-budget=1"),
                      ("--preprocess-budget=1", flag)):
            self.assertNotIn("work-preprocess=1", cli(*flags, "--show-profile"))
        for other in ("adaptive-preprocess", "deferred-preprocess"):
            text = cli("--" + other, flag, "--show-profile")
            self.assertIn("work-preprocess=1", text)
            self.assertNotIn(other + "=1", text)
            self.assertNotIn("work-preprocess=1", cli(flag, "--" + other, "--show-profile"))

    def test_periodic_branch(self):
        flag = "--periodic-branch"
        self.assertIn("periodic-branch=1", cli("--adaptive-branch", flag, "--show-profile"))
        self.assertNotIn("periodic-branch=1", cli(flag, "--adaptive-branch", "--show-profile"))
        self.assertNotIn("periodic-branch=1", cli("--vsids", flag, "--show-profile"))
        self.assertNotIn("periodic-branch=1", cli(flag, "--no-periodic-branch", "--show-profile"))

    def test_adaptive_search_certificates(self):
        # A disjoint implication chain triggers the zero startup budget.
        # The remaining pigeonhole problem exercises both branching samples.
        rows = [[1]] + [[-i, i+1] for i in range(1, 2048)]
        for j in range(8):
            rows.append(list(range(2049+7*j, 2056+7*j)))
            for k in range(j):
                rows.extend([[-2049-7*j-h, -2049-7*k-h] for h in range(7)])
        with tempfile.TemporaryDirectory() as tmp:
            path, proof = Path(tmp)/"adaptive.cnf", Path(tmp)/"adaptive.drat"
            for options in (["--adaptive-branch", "--adaptive-preprocess"],
                            ["--adaptive-branch", "--adaptive-preprocess", "--no-alternating"],
                            ["--adaptive-branch", "--work-preprocess"],
                            ["--periodic-branch", "--work-preprocess", "--no-alternating"],
                            ["--adaptive-branch", "--deferred-preprocess", "--stable-saved-phases",
                             "--stable-focused-restarts"]):
                flags = [*options, "--stats", "--binary-proof", "--proof", proof]
                path.write_text(dimacs(4096, rows))
                text = cli(*flags, path, code=20)
                self.assertIn("c Startup budget: 0", text)
                action = "holds" if "--periodic-branch" in options else "wins"
                self.assertRegex(text, rf"Branch (heap|queue) {action}: [1-9]")
                if "--work-preprocess" in options:
                    self.assertIn("c Startup delay: 37000000", text)
                    self.assertIn("c Startup conflicts: 0", text)
                # The pigeonhole principle gives an independent verdict.
                # For these longer traces check framing locally and use
                # DRAT-trim for full verification when configured.
                self.assertTrue(any(not delete and not clause for delete, clause in
                                    proof_steps(proof.read_bytes(), True)))
                checker = os.getenv("BSAT_AI_CHECKER")
                if checker:
                    result = subprocess.run([checker, path, proof], capture_output=True,
                                            text=True, timeout=30)
                    self.assertTrue(checker_verified(result), result.stdout[-300:])
                # Allow two pigeons to share a hole, then check the complete model.
                path.write_text(dimacs(4096, rows[:-1]))
                check_model(4096, rows[:-1], cli(*flags, path, code=10))

    def test_short_clauses(self):
        flag = "--short-clauses"
        self.assertIn("short-clauses=1", cli(flag, "--show-profile"))
        self.assertNotIn("short-clauses=1", cli(flag, "--no-short-clauses", "--show-profile"))
        rng = random.Random(1069)
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(64):
                rows = [[rng.choice((-v, v)) for v in rng.sample(range(1, 10), 3)]
                        for _ in range(40)]
                flags = [flag, "--no-probing", "--preprocess-budget=0", "--reduce-interval=1",
                         "--reduce-increment=0", "--glue-lbd=1", "--no-protect-used"]
                if i % 2:
                    flags.append("--binary-proof")
                if i & 2:
                    flags += ["--reduce-fraction=.25", "--max-lbd=3"]
                self.assertIsNone(run_case(SOLVER, 9, rows, flags, Path(tmp),
                                            checker=os.getenv("BSAT_AI_CHECKER")), i)

    def test_jobshop_optima(self):
        from itertools import product
        from jobshop import encode, verify_schedule

        def placements(job, bound):
            # Enumerate occupied machine/time slots, independently of the CNF.
            (m, a), (n, b) = job
            for start in range(bound - a - b + 1):
                for second in range(start + a, bound - b + 1):
                    slots = {(m, t) for t in range(start, start + a)}
                    slots.update((n, t) for t in range(second, second + b))
                    yield slots, second + b

        with tempfile.TemporaryDirectory() as tmp:
            path, proof = Path(tmp)/"shop.cnf", Path(tmp)/"shop.drat"
            for m, (a, b, c, d) in product((0, 1), product((1, 2), repeat=4)):
                jobs = [[(0, a), (1, b)], [(m, c), (1-m, d)]]
                left, right = [list(placements(job, a+b+c+d)) for job in jobs]
                optimum = min(max(x, y) for l, x in left for r, y in right if l.isdisjoint(r))
                for horizon, code in ((optimum-1, 20), (optimum, 10)):
                    n, rows = encode(jobs, horizon)
                    path.write_text(dimacs(n, rows))
                    proof.unlink(missing_ok=True)
                    output = cli("--profile", "project-scheduling", "--binary-proof",
                                 "--proof", proof, path, code=code)
                    if code == 10:
                        model = check_model(n, rows, output)
                        verify_schedule(jobs, horizon, dict(enumerate(model, 1)))
                    else:
                        verify_proof(rows, proof.read_bytes(), binary=True, allow_rat=True)

    def test_row_search(self):
        rows = [list(range(7*i+1, 7*i+8)) for i in range(8)]
        clauses = rows + [[-x, -y] for group in rows + list(zip(*rows))
                          for x, y in combinations(group, 2)]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"choices.cnf"
            path.write_text(dimacs(56, clauses))
            args = ["--stats", "-c", "100", path]
            ordered = cli("--row-order", "--no-probing", *args, code=20)
            self.assertRegex(ordered, r"Row priorities +: 56\b")
            skipped = cli("--row-order", "--no-sym", *args)
            self.assertRegex(skipped, r"Row priorities +: 0\b")
            phases = ["--row-phases", "--preprocess-budget=0", "--no-alternating",
                      "--rephase-interval=1", *args]
            result = cli(*phases)
            changes = next(int(line.split()[-1]) for line in result.splitlines()
                           if line.startswith("c Row phases"))
            self.assertGreater(changes, 0)
            self.assertEqual(changes % len(rows), 0)
            self.assertRegex(cli("--no-rephase", *phases), r"Row phases +: 0\b")

    def test_signed_rows(self):
        # Permute and independently negate the choices in an injection.
        # Five rows cannot fit in four columns. A fifth column admits a
        # permutation. Asymmetric binary constraints destroy row swaps.
        with tempfile.TemporaryDirectory() as d:
            path, proof = Path(d)/"rows.cnf", Path(d)/"proof.drat"
            for seed in range(4):
                rng = random.Random(1900 + seed)
                for width, asymmetric in ((4, False), (5, False), (5, True)):
                    n = 5 * width
                    xs = [v * rng.choice((-1, 1)) for v in range(1, n+1)]
                    rng.shuffle(xs)
                    rows = [xs[i:i+width] for i in range(0, n, width)]
                    clauses = rows[:] + [[-x, -y] for group in rows + list(zip(*rows))
                                         for x, y in combinations(group, 2)]
                    if asymmetric:
                        # Distinct row signatures, with a known diagonal witness.
                        clauses += [[-row[j], row[(j+1) % width]] for i, row in enumerate(rows)
                                    for j in range(i)]
                    rng.shuffle(clauses)
                    path.write_text(dimacs(n, clauses))
                    expected = 20 if width == 4 else 10
                    for binary in (None, False, True):
                        args = ["--signed-rows", "--accounting", "--no-probing", "-c", "10000"]
                        if binary is not None:
                            args += ["--proof", proof]
                            if binary:
                                args.append("--binary-proof")
                        text = cli(*args, path, code=expected)
                        if expected == 10:
                            self.assertTrue(model_valid(clauses, text))
                        if binary is None:
                            continue
                        counts = [int(line.split()[-1]) for line in text.splitlines()
                                  if line.startswith("c Symmetry clauses:")]
                        if not asymmetric:
                            self.assertGreater(counts[-1], 0)
                        if seed == 0:
                            verify_proof(clauses, proof.read_bytes(), binary,
                                         require_empty=expected == 20, allow_rat=True)
                        if expected == 20 and os.getenv("BSAT_AI_CHECKER"):
                            result = subprocess.run([os.environ["BSAT_AI_CHECKER"], path, proof],
                                                    capture_output=True, text=True, timeout=30)
                            self.assertTrue(checker_verified(result), result.stdout + result.stderr)

    def test_mirror_choices(self):
        # Forbid monochromatic triples i+j=k on the numbers 1..16.
        with tempfile.TemporaryDirectory() as d:
            path, proof = Path(d)/"sequence.cnf", Path(d)/"proof.drat"
            for colors in (2, 5):
                rows = [list(range(i*colors+1, i*colors+colors+1)) for i in range(16)]
                edges = [[-row[a], -row[b], -row[a+b+1]] for row in zip(*rows)
                         for a, b in combinations(range(16), 2) if a+b+1 < 16]
                path.write_text(dimacs(16*colors, rows + edges))
                args = ["--mirror-choices", "--stats", "--binary-proof", "--proof", proof]
                text = cli(*args, path, code=10 if colors == 5 else 20)
                self.assertRegex(text, r"Mirror pairs +: [1-9]")
                if colors == 2:
                    self.assertRegex(text, r"Mirror model +: 0")
                    verify_proof(rows + edges, proof.read_bytes(), True, allow_rat=True)
                    continue
                self.assertRegex(text, r"Mirror model +: 1")
                self.assertTrue(model_valid(rows + edges, text))
                # Make every proposed pair incompatible. The private
                # contradiction cannot imply UNSAT for the original CNF.
                extra = [[-row[i], -row[15-i]] for row in zip(*rows) for i in range(8)]
                path.write_text(dimacs(16*colors, rows + edges + extra))
                text = cli(*args, path, code=10)
                self.assertRegex(text, r"Mirror pairs +: [1-9]")
                self.assertRegex(text, r"Mirror model +: 0")
                self.assertTrue(model_valid(rows + edges + extra, text))
                # One row-pair exception must allow changing both color bits.
                banned = [[-col[0], -col[15]] for col in zip(*rows)]
                path.write_text(dimacs(16*colors, rows + edges + banned))
                text = cli(*args, path, code=10)
                self.assertRegex(text, r"Mirror model +: 0")
                for mode in ([], ["--mirror-choices"]):
                    text = cli(*mode, "--relaxed-mirror", *args[1:], path, code=10)
                    self.assertRegex(text, r"Mirror limit +: 1")
                    self.assertRegex(text, r"Mirror mismatches +: 1")
                    self.assertRegex(text, r"Mirror model +: 1")
                    self.assertTrue(model_valid(rows + edges + banned, text))
                center = [[-col[7], -col[8]] for col in zip(*rows)]
                path.write_text(dimacs(16*colors, rows + edges + center))
                text = cli("--partial-mirror", *args, path, code=10)
                self.assertRegex(text, r"Mirror limit +: 1")
                self.assertRegex(text, r"Mirror mismatches +: 1")
                self.assertRegex(text, r"Mirror model +: 1")
                self.assertTrue(model_valid(rows + edges + center, text))
                # Two required exceptions exceed the private limit. No
                # private clause or auxiliary may escape into the proof.
                banned += [[-col[1], -col[14]] for col in zip(*rows)]
                path.write_text(dimacs(16*colors, rows + edges + banned))
                text = cli("--relaxed-mirror", *args[1:], path, code=10)
                self.assertRegex(text, r"Mirror limit +: 1")
                self.assertRegex(text, r"Mirror model +: 0")
                self.assertTrue(model_valid(rows + edges + banned, text))
                verify_proof(rows + edges + banned, proof.read_bytes(), True,
                             require_empty=False, allow_rat=True)
                path.write_text(dimacs(16*colors, rows + edges + extra))
                limited = cli(*args, "-c", "10000", path, code=10)
                self.assertRegex(limited, r"Mirror pairs +: 0")
                # An inconsistent sum offset disables recognition.
                path.write_text(dimacs(16*colors, rows + edges + [[-1, -6, -16]]))
                skipped = cli(*args, path, code=10)
                self.assertRegex(skipped, r"Mirror pairs +: 0")

    def test_auto_choice_gate(self):
        # Uniform rows retain the ordinary permutation path. Even signed
        # rows must have regular occurrence counts to trigger detection.
        rows = [list(range(i, i+5)) for i in range(1, 26, 5)]
        edges = [[-x, -y] for col in zip(*rows) for x, y in combinations(col, 2)]
        edges += [[-row[0], -row[1]] for row in rows]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"irregular.cnf"
            for signed, irregular in ((False, False), (True, True), (True, False)):
                clauses = rows + (edges if irregular else edges[:-5])
                if signed:
                    clauses = [[-x if abs(x) % 5 == 1 else x for x in c] for c in clauses]
                path.write_text(dimacs(25, clauses))
                args = ["--stats", "--no-probing", "-c", "10000", path]
                text = cli("--auto-choices", *args, code=10)
                if signed and not irregular:
                    self.assertRegex(text, r"Choices selected +: 1")
                    self.assertRegex(text, r"Signed swaps +: [1-9]")
                else:
                    self.assertRegex(text, r"Choices selected +: 0")
                    self.assertRegex(text, r"Signed swaps +: 0")
                self.assertTrue(model_valid(clauses, text))

    def test_signed_support_model(self):
        # Three choices per row, with the last row forced. The negative
        # unchosen choices must be assigned true in the original CNF.
        rows = [[1, -2, 3], [-4, 5, -6], [7, -8, -9]]
        base = rows + [[-a, -b] for col in zip(*rows) for a, b in combinations(col, 2)]
        with tempfile.TemporaryDirectory() as d:
            path, proof = Path(d)/"rows.cnf", Path(d)/"rows.drat"
            for extra, flags, expected in [
                    ([], [], 1), ([], ["--support-budget", "2"], 0),
                    ([], ["--support-budget", "0"], 0), ([[10, 11]], [], 0)]:
                clauses = base + extra
                path.write_text(dimacs(11, clauses))
                text = cli("--support-model", "--no-matching", "--stats", *flags,
                           "--binary-proof", "--proof", proof, path, code=10)
                self.assertRegex(text, rf"Support model +: {expected}\b")
                self.assertTrue(model_valid(clauses, text))
                if expected:
                    self.assertRegex(text, r"Conflicts +: 0\b")
                    self.assertEqual(proof.read_bytes(), b"")

    def test_color_clique_order(self):
        # Interleave a cycle with a 6-clique. The first vertex has only
        # three neighbors, so a greedy search must try another start.
        with tempfile.TemporaryDirectory() as d:
            path, proof = Path(d)/"clique.cnf", Path(d)/"clique.drat"
            rows = [list(range(i, i+5)) for i in range(1, 61, 5)]
            clique = range(1, 12, 2)
            edges = list(combinations(clique, 2))
            edges.extend((i, (i+2) % 12) for i in range(0, 12, 2))
            edges.append((0, 1))
            clauses = rows + [[-col[i], -col[j]] for col in zip(*rows) for i, j in edges]
            path.write_text(dimacs(60, clauses))
            text = cli("--color-choices", "--stats", "--no-probing", "-c", "1",
                       "--binary-proof", "--proof", proof, path, code=20)
            self.assertRegex(text, r"Conflicts +: 0\b")
            self.assertRegex(text, r"Color core width +: 5")
            self.assertRegex(text, r"Signed swaps +: 0")
            verify_proof(clauses, proof.read_bytes(), True, allow_rat=True)

    def test_incomplete_color_clique(self):
        # All colors except the last induce a 5-clique on four choices.
        # The missing exclusion lets vertices 0 and 1 share color 4.
        rows = [list(range(i, i+4)) for i in range(1, 21, 4)]
        clauses = rows + [[-x, -y] for row in rows for x, y in combinations(row, 2)]
        clauses += [[-x, -y] for col in zip(*rows) for x, y in combinations(col, 2)
                    if (x, y) != (4, 8)]
        with tempfile.TemporaryDirectory() as d:
            path, proof = Path(d)/"near.cnf", Path(d)/"proof.drat"
            path.write_text(dimacs(20, clauses))
            text = cli("--color-choices", "--stats", "--no-probing", "-c", "10000",
                       "--proof", proof, path, code=10)
            self.assertRegex(text, r"Color core width +: 0")
            self.assertTrue(model_valid(clauses, text))
            verify_proof(clauses, proof.read_bytes(), require_empty=False, allow_rat=True)

    def test_early_color_shortage(self):
        # Direct supports are scanned before the general symmetry pass.
        # A missing binary leaves a genuine solution even though the
        # first column of the first row still conflicts with every row.
        rng = random.Random(2043)
        xs = [v*rng.choice((-1, 1)) for v in range(1, 43)]
        rng.shuffle(xs)
        rows = [xs[i:i+6] for i in range(0, 42, 6)]
        edges = [[-x, -y] for col in zip(*rows) for x, y in combinations(col, 2)]
        with tempfile.TemporaryDirectory() as d:
            path, proof = Path(d)/"columns.cnf", Path(d)/"proof.drat"
            for complete in (True, False):
                clauses = rows + (edges if complete else edges[:-1])
                path.write_text(dimacs(42, clauses))
                args = ["--auto-symmetry", "--stats", "--no-matching", "--no-probing"]
                code = 20 if complete else 10
                for flags in ([], ["--binary-proof", "--proof", proof]):
                    text = cli(*args, *flags, path, code=code)
                    if complete:
                        self.assertRegex(text, r"Color core width +: 6")
                        self.assertRegex(text, r"Support nodes +: 0\b")
                        if flags:
                            verify_proof(clauses, proof.read_bytes(), True, allow_rat=True)
                    else:
                        self.assertRegex(text, r"Color core width +: 0\b")
                        self.assertTrue(model_valid(clauses, text))
                if complete:
                    skipped = cli(*args, "--no-sym", path, code=20)
                    self.assertRegex(skipped, r"Color core width +: 0\b")
                    self.assertRegex(skipped, r"Support nodes +: [1-9]")

    def test_restricted_color_lists(self):
        # Nine vertices have seven choices each from a palette of eight.
        # Every list omits a color. Extra clauses mention a choice twice
        # and use an unrelated variable outside the coloring.
        with tempfile.TemporaryDirectory() as d:
            path, proof = Path(d)/"lists.cnf", Path(d)/"proof.drat"
            for seed in range(6):
                rng = random.Random(2200 + seed)
                names = [v*rng.choice((-1, 1)) for v in range(1, 64)]
                rng.shuffle(names)
                rows = [{c: names.pop() for c in range(8) if c != i % 8} for i in range(9)]
                edges = [[-a[c], -b[c]] for a, b in combinations(rows, 2) for c in a if c in b]
                escape = [-rows[0][7], -rows[1][7]]
                clauses = [list(r.values()) for r in rows] + edges + [[next(iter(r.values())), 64]
                                                                      for r in rows]
                rng.shuffle(clauses)
                binary = seed % 2
                for code in (20, 10):
                    if code == 10:
                        clauses.remove(escape)
                    path.write_text(dimacs(64, clauses))
                    for flag in ("--auto-symmetry", "--color-choices"):
                        text = cli(flag, "--stats", "--no-probing", "-c", "200000",
                                   "--proof", proof, *(["--binary-proof"] if binary else []),
                                   path, code=code)
                        if code == 10:
                            self.assertRegex(text, r"Color core width +: 0")
                            self.assertTrue(model_valid(clauses, text))
                        else:
                            self.assertRegex(text, r"Color core width +: 8")
                            self.assertRegex(text, r"Conflicts +: 0\b")
                            if os.getenv("BSAT_AI_CHECKER"):
                                result = subprocess.run([os.environ["BSAT_AI_CHECKER"], path, proof],
                                                        capture_output=True, text=True, timeout=30)
                                self.assertTrue(checker_verified(result), result.stdout + result.stderr)
                        if seed < 2 and flag == "--auto-symmetry":
                            verify_proof(clauses, proof.read_bytes(), binary, require_empty=code == 20,
                                         allow_rat=True)

    def test_color_choices(self):
        # Complete graph with four colors, complete 3-uniform hypergraph
        # with three. A single edge of the wrong color breaks alignment.
        with tempfile.TemporaryDirectory() as d:
            path, proof = Path(d)/"colors.cnf", Path(d)/"colors.drat"
            for arity, colors, vertices, code in ((2, 4, 6, 20), (3, 3, 6, 10),
                                                   (3, 3, 7, 20), (2, 3, 65, 20)):
                rng = random.Random(2010 + vertices)
                n = vertices * colors
                xs = [v * rng.choice((-1, 1)) for v in range(1, n+1)]
                rng.shuffle(xs)
                rows = [xs[i:i+colors] for i in range(0, n, colors)]
                graph = list(combinations(range(min(vertices, 7)), arity))
                if vertices > 7:
                    graph.extend((i, (i+1) % vertices) for i in range(6, vertices))
                    graph.extend((0, i) for i in range(7, vertices-1))
                edges = [[-col[i] for i in edge] for col in zip(*rows) for edge in graph]
                mutex = [[-a, -b] for row in rows for a, b in combinations(row, 2)]
                clauses = rows + edges + (mutex if arity == 3 else [])
                rng.shuffle(clauses)
                path.write_text(dimacs(n, clauses))
                binary = vertices % 2
                args = ["--stats", "--no-probing", "-c", "10000", "--proof", proof]
                if binary:
                    args.append("--binary-proof")
                text = cli("--color-choices", *args, path, code=code)
                if arity == 2 and vertices == 6:
                    self.assertRegex(text, r"Color core width +: 4")
                else:
                    self.assertRegex(text, r"(Signed swaps|Color core width) +: [1-9]")
                if code == 10:
                    self.assertTrue(model_valid(clauses, text))
                if vertices <= 7:
                    verify_proof(clauses, proof.read_bytes(), binary, require_empty=code == 20,
                                 allow_rat=True)
                if code == 20 and os.getenv("BSAT_AI_CHECKER"):
                    result = subprocess.run([os.environ["BSAT_AI_CHECKER"], path, proof],
                                            capture_output=True, text=True, timeout=30)
                    self.assertTrue(checker_verified(result), result.stdout + result.stderr)
                if arity == 3:
                    # Components remain connected, but each color now
                    # lacks a different edge. No color swap is valid.
                    broken = [c for c in clauses if c not in
                              [edges[k*len(graph)+k] for k in range(colors)]]
                    path.write_text(dimacs(n, broken))
                    text = cli("--color-choices", *args, path, code=10)
                    self.assertTrue(model_valid(broken, text))
                    self.assertRegex(text, r"Signed swaps +: 0\b")

    def test_signed_choices(self):
        # No within-row exclusions. A switch enables all edges of K7.
        with tempfile.TemporaryDirectory() as d:
            path, proof = Path(d)/"choices.cnf", Path(d)/"proof.drat"
            for seed in range(4):
                rng = random.Random(1954 + seed)
                xs = [v * rng.choice((-1, 1)) for v in range(1, 29)]
                rng.shuffle(xs)
                rows = [xs[i:i+4] for i in range(0, 28, 4)]
                edges = [[-x, -y, -29] for col in zip(*rows) for x, y in combinations(col, 2)]
                for switch in (29, -29):
                    clauses = rows + edges + [[switch, 30], [switch, -30]]
                    rng.shuffle(clauses)
                    path.write_text(dimacs(30, clauses))
                    flags = ["--binary-proof"] if seed % 2 else []
                    code = 20 if switch == 29 else 10
                    args = ["--stats", "-c", "10000", "--no-probing", "--proof", proof, *flags, path]
                    exact = cli("--signed-rows", *args, code=code)
                    self.assertRegex(exact, r"Signed swaps +: 0\b")
                    text = cli("--signed-choices", *args, code=code)
                    self.assertRegex(text, r"Signed exclusions +: [1-9]")
                    direct = proof.read_bytes()
                    skipped = cli("--auto-choices", "--no-sym", *args, code=code)
                    self.assertRegex(skipped, r"Choices selected +: 0")
                    self.assertRegex(skipped, r"Signed swaps +: 0")
                    text = cli("--auto-choices", *args, code=code)
                    self.assertRegex(text, r"Choices selected +: 1")
                    self.assertEqual(direct, proof.read_bytes())
                    if code == 10:
                        self.assertTrue(model_valid(clauses, text))
                    verify_proof(clauses, proof.read_bytes(), seed % 2,
                                 require_empty=code == 20, allow_rat=True)
                    if code == 20 and os.getenv("BSAT_AI_CHECKER"):
                        result = subprocess.run([os.environ["BSAT_AI_CHECKER"], path, proof],
                                                capture_output=True, text=True, timeout=30)
                        self.assertTrue(checker_verified(result), result.stdout + result.stderr)

    def test_signed_rows_columns(self):
        # A five-vertex clique needs five colors. The last two clauses
        # require the edge switch, without an initial unit assignment.
        with tempfile.TemporaryDirectory() as d:
            path, proof = Path(d)/"columns.cnf", Path(d)/"proof.drat"
            for seed in range(4):
                rng = random.Random(1950 + seed)
                xs = [v * rng.choice((-1, 1)) for v in range(1, 21)]
                rng.shuffle(xs)
                rows = [xs[i:i+4] for i in range(0, 20, 4)]
                clauses = rows[:] + [[-x, -y] for row in rows for x, y in combinations(row, 2)]
                clauses += [[-x, -y, -21] for col in zip(*rows) for x, y in combinations(col, 2)]
                clauses += [[21, 22], [21, -22]]
                rng.shuffle(clauses)
                path.write_text(dimacs(22, clauses))
                binary = seed % 2
                flags = ["--binary-proof"] if binary else []
                text = cli("--signed-rows", "--no-probing", "--accounting", "--proof", proof,
                           *flags, path, code=20)
                counts = [int(line.split()[-1]) for line in text.splitlines()
                          if line.startswith("c Symmetry clauses:")]
                self.assertGreater(counts[-1], 0)
                verify_proof(clauses, proof.read_bytes(), binary, allow_rat=True)
                if os.getenv("BSAT_AI_CHECKER"):
                    result = subprocess.run([os.environ["BSAT_AI_CHECKER"], path, proof],
                                            capture_output=True, text=True, timeout=30)
                    self.assertTrue(checker_verified(result), result.stdout + result.stderr)

    def test_age_glue(self):
        args = ["--profile", "competition-auto"]
        default = cli(*args, "--show-profile")
        self.assertNotIn("age-glue=1", default)
        for opts in (["--age-glue", *args], [*args, "--age-glue"]):
            self.assertIn("age-glue=1", cli(*opts, "--show-profile"))
            self.assertEqual(default, cli(*opts, "--no-age-glue", "--show-profile"))

    def test_timetable_search(self):
        name = "timetable-search"
        self.assertIn(name, cli("--list-profiles").split())
        args = ["--profile", name]
        self.assertEqual(cli(*args, "--show-profile").replace(name, "competition"),
                         cli("--stable-conflicts", "--reuse-rank", "--show-profile"))
        for setting in ("stable-conflicts", "reuse-rank"):
            flag = "--no-" + setting
            for opts in ([flag, *args], [*args, flag]):
                self.assertNotIn(setting + "=1", cli(*opts, "--show-profile"))

    def test_project_scheduling(self):
        name = "project-scheduling"
        self.assertIn(name, cli("--list-profiles").split())
        args = ["--profile", name]
        control = ["--profile", "paired-modes", "--binary-cover",
                   "--stable-conflicts", "--selective-closure"]
        self.assertEqual(cli(*args, "--show-profile").replace(name, "paired-modes"),
                         cli(*control, "--show-profile"))
        for flag, setting in (("--no-binary-closure", "binary-closure=1"),
                              ("--binary-closure", "selective-closure=1"),
                              ("--no-stable-conflicts", "stable-conflicts=1"),
                              ("--no-binary-cover", "binary-cover=1"),
                              ("--no-alternating", "paired-modes=1"),
                              ("--no-restarts", "paired-modes=1")):
            self.assertNotIn(setting, cli(flag, *args, "--show-profile"))
            self.assertNotIn(setting, cli(*args, flag, "--show-profile"))
        with tempfile.TemporaryDirectory() as tmp:
            for seed, n, code in ((5362, 83, 20), (5465, 86, 10)):
                rng = random.Random(seed)
                rows = [[rng.choice((-v, v)) for v in rng.sample(range(1, n+1), size)]
                        for size in [2]*(n//4) + [3]*(4*n)]
                if code == 10:
                    for row in rows:
                        if all(x < 0 for x in row):
                            row[-1] *= -1
                path, proof = Path(tmp)/"input.cnf", Path(tmp)/"proof.drat"
                path.write_text(dimacs(n, rows))
                for binary in (False, True):
                    flags = ["--stats", "--no-probing", "--preprocess-budget=0", "--proof", proof]
                    if binary:
                        flags.append("--binary-proof")
                    out = cli(*args, *flags, path, code=code)
                    self.assertRegex(out, r"c Closure removed: [1-9]")
                    self.assertRegex(out, r"c Closure skipped: [1-9]")
                    if code == 10:
                        self.assertTrue(model_valid(rows, out))
                    verify_proof(rows, proof.read_bytes(), binary=binary, require_empty=code == 20)
                    if code == 20 and os.getenv("BSAT_AI_CHECKER"):
                        checked = subprocess.run([os.environ["BSAT_AI_CHECKER"], path, proof],
                                                 text=True, capture_output=True, timeout=20)
                        self.assertTrue(checker_verified(checked))

    def test_selective_closure(self):
        sel = "--selective-closure"
        show = "--show-profile"
        self.assertIn("selective-closure=1", cli(sel, show))
        self.assertIn("selective-closure=1", cli("--binary-closure", sel, show))
        full = cli(sel, "--binary-closure", show)
        self.assertIn("binary-closure=1", full)
        self.assertNotIn("selective-closure=1", full)
        self.assertNotIn("closure=1", cli(sel, "--no-binary-closure", show))

    def test_closure_proofs(self):
        # Force search and verify a removal was actually exercised in each proof.
        with tempfile.TemporaryDirectory() as tmp:
            for seed, code in ((2026, 10), (2034, 20)):
                rng = random.Random(seed)
                rows = [[rng.choice((-v, v)) for v in rng.sample(range(1, 11), size)]
                        for size in [2]*5 + [3]*40]
                for proof in ([], ["--binary-proof"]):
                    args = ["--binary-closure", "--no-probing", "--preprocess-budget=0",
                            "--no-shrink", *proof]
                    self.assertIsNone(run_case(SOLVER, 10, rows, args, Path(tmp),
                                                checker=os.getenv("BSAT_AI_CHECKER")))
                    output = cli(*args, "--stats", "--proof", Path(tmp)/"proof.drat",
                                 Path(tmp)/"input.cnf", code=code)
                    self.assertRegex(output, r"c Closure removed: [1-9]")

    def test_pair_resolution(self):
        flags = ["--profile", "pair-resolution"]
        self.assertIn("pair-resolution=1", cli(*flags, "--show-profile"))
        # Two alternatives imply a third pair, which in turn forces a
        # fourth. Deleting any of the four links removes the contradiction.
        links = [[-a, -b, 5, 6] for a in (1, 2) for b in (3, 4)]
        rows = [[1, 2], [3, 4], [-5, 7, 8], [-6, 7, 8], [-7], [-8]]
        rng = random.Random(857)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"chain.cnf"
            path.write_text(dimacs(8, rows+links))
            out = cli(*flags, "--stats", path, code=20)
            self.assertRegex(out, r"Pair resolvents +: [1-9]")
            self.assertRegex(out, r"Conflicts +: 0\n")
            for opt in ("--preprocess-budget=0", "--conflicts=100"):
                self.assertRegex(cli(*flags, opt, "--stats", path, code=20),
                                 r"Pair resolvents +: 0\n")
            for i in range(96):
                perm = rng.sample(range(1, 9), 8)
                signs = [rng.choice((-1, 1)) for _ in perm]
                def rename(x):
                    j = abs(x)-1
                    return perm[j]*signs[j]*(1 if x > 0 else -1)
                case = rows + [link for j, link in enumerate(links) if i & (1 << j)]
                case = [[rename(x) for x in row] for row in case]
                rng.shuffle(case)
                args = flags + (["--binary-proof"] if i % 32 >= 16 else [])
                failure = run_case(SOLVER, 8, case, args, Path(tmp),
                                   checker=os.getenv("BSAT_AI_CHECKER"))
                self.assertIsNone(failure, (i, failure))

    def test_mode_profiles(self):
        for name in ("paired-modes", "search-clock"):
            flags = ["--profile", name, "--show-profile"]
            self.assertIn("search-clock=1", cli(*flags))
            self.assertEqual(name == "paired-modes", "paired-modes=1" in cli(*flags))
            for flag in ("--no-alternating", "--no-restarts"):
                self.assertNotIn("search-clock=1", cli(*flags, flag))
                self.assertEqual(cli(*flags, flag), cli(flag, *flags))

    def test_focused_averages(self):
        flags = ["--profile", "focused-averages", "--show-profile"]
        self.assertIn("focused-averages=1", cli(*flags))
        for flag in ("--no-restarts", "--no-alternating", "--luby-restart"):
            self.assertNotIn("focused-averages=1", cli(*flags, flag))
            self.assertEqual(cli(flag, *flags), cli(*flags, flag))

    @staticmethod
    def conflict_input():
        rng = random.Random(193)
        rows = [[v*rng.choice((-1, 1)) for v in rng.sample(range(1, 301), 3)]
                for _ in range(1280)]
        return dimacs(300, rows)

    def test_reason_bump(self):
        cli("--reason-bump=bad", "--show-profile", code=1)
        with tempfile.TemporaryDirectory() as tmp:
            path, proof = Path(tmp)/"case.cnf", Path(tmp)/"prefix.drat"
            path.write_text(self.conflict_input())

            def prefix(*flags):
                cli(*flags, "--seed=601", "-c", "2500", "--binary-proof", "--proof", proof, path)
                data = proof.read_bytes()
                self.assertTrue(data)
                return data

            activity, both, off = ("--reason-bump="+m for m in ("activity", "both", "off"))
            self.assertEqual(prefix(), prefix(activity))
            self.assertEqual(prefix("--vmtf", off), prefix("--vmtf", activity))
            self.assertNotEqual(prefix("--vmtf", off), prefix("--vmtf", both))
            self.assertEqual(prefix("--no-alternating", both), prefix("--no-alternating", activity))
            self.assertNotEqual(prefix("--no-alternating", off), prefix("--no-alternating", activity))

    def test_stall_intervention(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"stall.cnf"
            path.write_text(self.conflict_input())
            args = ["--profile", "diversify", "--vsids-rounding=split", "--stats",
                    "--seed=601", "-c", "16000"]
            self.assertRegex(cli(*args, path), r"c Stall restarts +: [1-9]")
            self.assertNotIn("Stall restarts", cli(*args, "--no-restarts", path))

    def test_vsids_rounding(self):
        cli("--vsids-rounding=random", "--show-profile", code=1)
        self.assertEqual(cli("--show-profile"), cli("--vsids-rounding=native", "--show-profile"))
        with tempfile.TemporaryDirectory() as tmp:
            for mode in ("fused", "split"):
                flag = "--vsids-rounding="+mode
                self.assertIn(flag[2:], cli(flag, "--show-profile"))
                for rows in ([[1, 2], [-1, 2], [1, -2]],
                             [[1, 2], [-1, 2], [1, -2], [-1, -2]]):
                    self.assertIsNone(run_case(SOLVER, 2, rows, [flag], Path(tmp)))

    def test_square_cover(self):
        # Parallel classes of lines on a 5 by 5 board. Any two cells in
        # different columns share a line. Omitting one slope allows a model.
        rng = random.Random(2092)
        name = rng.sample(range(1, 26), 25)
        bans = [[-a, -b] for j in range(0, 25, 5)
                for a, b in combinations(name[j:j+5], 2)]
        lines = [[name[5*j + (shift+slope*j) % 5] for j in range(5)]
                 for slope in range(5) for shift in range(5)]
        for line in lines:
            rng.shuffle(line)
        with tempfile.TemporaryDirectory() as tmp:
            path, proof = Path(tmp)/"test.cnf", Path(tmp)/"test.drat"
            flags = ["--profile", "competition-auto", "--stats", "--proof", proof]
            for binary in (False, True):
                rows = bans + lines
                rng.shuffle(rows)
                path.write_text(dimacs(25, rows))
                text = cli(*flags, *(["--binary-proof"] if binary else []), path, code=20)
                self.assertIn("c Cover exclusions   : 250\n", text)
                self.assertTrue(any(not delete and not clause for delete, clause in
                                    proof_steps(proof.read_bytes(), binary)))
                checker = os.getenv("BSAT_AI_CHECKER")
                if checker:
                    result = subprocess.run([checker, path, proof], capture_output=True,
                                            text=True, timeout=30)
                    self.assertTrue(checker_verified(result), result.stdout[-300:])
            for rows, expected in ((bans + lines[5:], 200), (bans[1:] + lines[5:], 0)):
                path.write_text(dimacs(25, rows))
                text = cli(*flags, path, code=10)
                self.assertIn(f"c Cover exclusions   : {expected}\n", text)
                self.assertTrue(model_valid(rows, text))

    def test_square_cover_differential(self):
        rng = random.Random(2093)
        checker = os.getenv("BSAT_AI_CHECKER")
        with tempfile.TemporaryDirectory() as tmp:
            path, proof = Path(tmp)/"case.cnf", Path(tmp)/"case.drat"
            for case in range(12):
                n = 5
                names = rng.sample(range(1, n*n+1), n*n)
                groups = [names[j:j+n] for j in range(0, n*n, n)]
                bans = [[-a, -b] for group in groups for a, b in combinations(group, 2)]
                lines = []
                for _ in range(3 + case % 3):
                    cols = []
                    for j, group in enumerate(groups):
                        col = rng.sample(group, n)
                        if case % 2:
                            # Plant a transversal, still shuffling each column.
                            k = col.index(group[0])
                            col[j], col[k] = col[k], col[j]
                        cols.append(col)
                    for line in zip(*cols):
                        lines.append(rng.sample(line, n))
                # Picking an unused group member can only help a positive
                # cover. Check all full assignments to the five groups.
                required = [set(line) for line in lines]
                sat = any(all(not line.isdisjoint(pick) for line in required)
                          for pick in product(*groups))
                rows = bans + lines
                path.write_text(dimacs(n*n, rows))
                text = cli("--profile", "competition-auto", "--stats", "--binary-proof",
                           "--proof", proof, path, code=10 if sat else 20)
                self.assertIn(f"c Cover exclusions   : {10*len(lines)}\n", text)
                if sat:
                    self.assertTrue(model_valid(rows, text))
                elif checker:
                    result = subprocess.run([checker, path, proof], capture_output=True,
                                            text=True, timeout=30)
                    self.assertTrue(checker_verified(result), result.stdout[-300:])

    def test_group_cover(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"cover.cnf"
            def solve(clauses, code, *flags):
                p.write_text("p cnf 8 %d\n" % len(clauses) +
                             "".join(" ".join(map(str, row))+" 0\n" for row in clauses))
                return cli("--profile", "group-cover", "--stats", *flags, p, code=code)
            rows = [[1, 3, 5, 7], [2, 4, 6, 8], [1, 4, 5, 8], [2, 3, 6, 7]]
            exclusions = [[-i, -i-1] for i in range(1, 9, 2)]
            out = solve(rows+exclusions, 10)
            self.assertIn("moves, solved", out)
            values = {int(v) for line in out.splitlines() if line.startswith("v ")
                      for v in line.split()[1:]}
            self.assertTrue(all(set(row) & values for row in rows+exclusions))
            # Extra exclusions invalidate every cover. Only CDCL can refute it.
            impossible = [[-a, -b] for a, b in combinations(range(1, 9), 2)]
            self.assertIn("moves, fallback", solve(rows+impossible, 20))
            for flags in (("-c", "100"), ("--preprocess-budget=0",)):
                self.assertIn("0 moves, fallback", solve(rows+exclusions, 10, *flags))
            self.assertIn("0 moves, fallback", solve(rows+exclusions+[[3, 1, 5, 7]], 10))

    def test_group_cover_differential(self):
        # Include extra exclusions between columns. The heuristic does
        # not use these to score moves, but every accepted model must.
        rng = random.Random(293)
        pairs = list(combinations(range(-8, 0), 2))
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(128):
                rows = [[a+rng.randrange(2) for a in (1, 3, 5, 7)] for _ in range(8)]
                rows.extend([[-a, -a-1] for a in (1, 3, 5, 7)])
                rows.extend(map(list, rng.sample(pairs, i % 24)))
                flags = ["--profile", "group-cover", "--seed=607"]
                if i % 2:
                    flags.append("--binary-proof")
                failure = run_case(SOLVER, 8, rows, flags, Path(tmp),
                                   checker=os.getenv("BSAT_AI_CHECKER"))
                self.assertIsNone(failure, (i, failure))

    def test_conventional_profiles(self):
        for mode, key, flag in (("watch-local", "watch-cache=1", "--no-watch-cache"),
                                ("packing-static", "inprocess=0", "--inprocess"),
                                ("mode-tiers", "mode-tiers=1", "--no-protect-used"),
                                ("mode-tiers", "mode-tiers=1", "--glue-lbd=3"),
                                ("eager-prep", "early-elim=1", "--preprocess-budget=0"),
                                ("eager-prep", "early-elim=1", "--no-inprocess"),
                                ("eager-prep", "factor-max-variables=4096", "--factor-max-variables=33")):
            args = ["--profile", mode, "--show-profile"]
            self.assertIn(key, cli(*args))
            self.assertNotIn(key, cli(flag, *args))
            self.assertEqual(cli(*args, flag), cli(flag, *args))
        # --no-elim controls the standalone pass only.
        self.assertIn("early-elim=1", cli("--profile", "eager-prep", "--no-elim", "--show-profile"))
        self.assertIn("factor-max-variables=33", cli("--profile", "eager-prep",
                                                     "--factor-max-variables=33", "--show-profile"))

    def test_tight_profile(self):
        args = ["--profile", "watch-tight", "--show-profile"]
        for key in ("lean", "compact-watches", "watch-cache"):
            self.assertIn(key+"=1", cli(*args))
        for key in ("compact-watches", "watch-cache"):
            flag = "--no-"+key
            self.assertNotIn(key+"=1", cli(flag, *args))
            self.assertEqual(cli(*args, flag), cli(flag, *args))

    def test_learned_decisions(self):
        from decision_report import parameters, predict
        from diverse import instance
        params = parameters()
        meta = json.loads((Path(__file__).parent/"results/decision.json").read_text())
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"uniform.cnf"
            path.write_bytes(instance("uniform", 0)[0])
            for policy in ("linear", "net", "repeat"):
                model = "linear" if policy == "linear" else "net"
                expected = meta["pick_"+model]["logits"]
                for a, b in zip(expected, predict(model, params, meta["features"])):
                    self.assertAlmostEqual(a, b, delta=1e-4)
                p = subprocess.run([SOLVER, "--profile", "decision-"+policy, "--stats",
                                    "--seed", "503", "--training-trace", "-c", "1500", path],
                                   capture_output=True, text=True)
                self.assertIn(p.returncode, (0, 10, 20))
                events = [l.split()[2:] for l in p.stdout.splitlines() if l.startswith("c decision-point")]
                scores = [l.split()[2:] for l in p.stdout.splitlines() if l.startswith("c decision-logits")]
                self.assertEqual(len(events), len(scores))
                if policy == "repeat":
                    self.assertTrue(1 < len(events) <= 8)
                    self.assertTrue(all(int(b[0])-int(a[0]) >= 256 for a, b in zip(events, events[1:])))
                else:
                    self.assertEqual(len(events), 1)
                for e, values in zip(events, scores):
                    predicted = predict(model, params, list(map(float, e[5:])))
                    for a, b in zip(predicted, values):
                        self.assertAlmostEqual(a, float(b), delta=1e-4)
                    self.assertEqual(int(e[4]), predicted.index(max(predicted)))

    def test_diverse_selector(self):
        from diverse import instance, FAMILIES, MODES
        from diverse_eval import prediction, rule
        meta = json.loads((Path(__file__).parent/"results/diverse.json").read_text())
        params = meta["parameters"][meta["selected"]]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"input.cnf"
            for family in FAMILIES:
                data, row = instance(family, 750)
                path.write_bytes(data)
                raw = cli("--profile", "diverse", "--stats", "--features", "--training-trace", path)
                fields = {line.split()[1]: line.split()[2:] for line in raw.splitlines()
                          if line.startswith(("c features ", "c diverse-"))}
                row["features"] = list(map(float, fields["features"]))
                scores = prediction(params, row["features"])
                self.assertEqual(len(fields["diverse-logits"]), 4)
                for a, b in zip(scores, fields["diverse-logits"]):
                    self.assertAlmostEqual(a, float(b), delta=1e-4)
                self.assertEqual(fields["diverse-choice"], [MODES[scores.index(max(scores))]])
                control = cli("--profile", "diverse-rules", "--stats", "--features", path)
                self.assertIn("c diverse-choice "+rule(row), control)
            path.write_text("p cnf 0 0\n")
            for mode in ("diverse", "diverse-rules"):
                self.assertIn("c diverse-choice default", cli("--profile", mode, "--stats",
                                                              "--features", path))

    def test_runtime_selector(self):
        from runtime_pack import case
        import lzma
        with tempfile.TemporaryDirectory() as d:
            record = case((Path(d), "cost", 168))
            path = Path(d)/"validation.cnf"
            path.write_bytes(lzma.decompress((Path(d)/(record["gbd"]+".cnf.xz")).read_bytes()))
            args = ["--stats", "--training-trace", "--profile", "walk-time"]
            out = cli(*args, path, code=10)
            raw = next(l for l in out.splitlines() if l.startswith("c time-logits"))
            ref = json.loads((Path(__file__).parent/"results/runtime.json").read_text())
            scores = list(map(float, raw.split()[2:]))
            self.assertEqual(len(scores), len(ref["actions"]))
            for actual, expected in zip(scores, ref["logits"]):
                self.assertAlmostEqual(actual, expected, delta=2e-5)
            self.assertIn("c time-choice "+ref["actions"][scores.index(max(scores))], out)
            # Mixed clause lengths can have exactly four words per clause on average.
            path.write_text(dimacs(4, [[1, 2], [1, 2, 3, 4]]))
            out = cli(*args, path, code=10)
            self.assertNotIn("time-logits", out)
            self.assertIn("c time-choice default", out)

    def test_walk_memory(self):
        from walk_data import formula
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"triples.cnf"
            for i in range(4):
                _, clauses = formula(18540+i, 600, 4.5)
                path.write_text(dimacs(601, clauses))  # Include an unused variable.
                for mode in ("walk-vector", "walk-future", "walk-table", "walk-short"):
                    out = cli("--profile", mode, "--stats", path, code=10)
                    check_model(601, clauses, out)

    def test_walk_handoff(self):
        n, clauses = generate("uniform", 1)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"uniform.cnf"
            path.write_text(dimacs(n, clauses))
            for policy in ("walk-progress", "walk-patience"):
                out = cli("--profile", policy, "--stats", path, code=10)
                self.assertIn("1 cut", out)
                check_model(n, clauses, out)

    def test_training_corpus(self):
        for family in FAMILIES:
            n, clauses = instance(family, 7)
            self.assertEqual((n, clauses), instance(family, 7))
            self.assertTrue(all(1 <= abs(v) <= n for c in clauses for v in c))

    def test_new_families(self):
        self.assertFalse(set(FAMILIES) & set(TRANSFER_FAMILIES))
        for family in TRANSFER_FAMILIES:
            n, clauses = formula(family, 4)
            self.assertTrue(all(1 <= abs(v) <= n for c in clauses for v in c))

    def test_larger_models(self):
        cases = [("lessons", 212), ("latin-grid", 203), ("rooks", 202),
                 ("traffic", 200), ("independent", 208)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"input.cnf"
            for family, index in cases:
                n, clauses = scale_formula(family, index)
                self.assertEqual((n, clauses), scale_formula(family, index))
                self.assertTrue(all(c and all(0 < abs(v) <= n for v in c) for c in clauses))
                path.write_text(dimacs(n, clauses))
                out = cli("--profile", "coloring", path, code=10)
                check_model(n, clauses, out)

    def test_assignment_walk(self):
        self.assertEqual(cli("--show-profile"),
                         cli("--assignment-walk", "--no-assignment-walk", "--show-profile"))
        with tempfile.TemporaryDirectory() as tmp:
            # Exhaust every binary exclusion graph on two pairs of choices.
            for mask in range(16):
                clauses = [[1, 2], [3, 4], [-1, 5], [-2, 6]]
                clauses.extend([-(5+i//2), -(3+i%2)] for i in range(4) if mask & (1 << i))
                for binary in (False, True):
                    flags = ["--assignment-walk"]
                    if binary:
                        flags.append("--binary-proof")
                    failure = run_case(SOLVER, 6, clauses, flags, Path(tmp),
                                       checker=os.getenv("BSAT_AI_CHECKER"))
                    self.assertIsNone(failure, (mask, binary, failure))
            n, clauses = scale_formula("lessons", 212)
            path = Path(tmp)/"input.cnf"
            path.write_text(dimacs(n, clauses))
            out = cli("--profile", "timed", "--assignment-walk", "--stats", path, code=10)
            self.assertRegex(out, r"Assignment walk +: [0-9]+ moves, solved")
            check_model(n, clauses, out)

    def test_cover_bp(self):
        self.assertEqual(cli("--show-profile"),
                         cli("--cover-bp", "--no-cover-bp", "--show-profile"))
        self.assertIn("cover-bp=1", cli("--profile", "hybrid", "--cover-bp", "--show-profile"))
        self.assertIn("cover-bp=deep", cli("--cover-bp-deep", "--show-profile"))
        self.assertEqual(cli("--show-profile"),
                         cli("--cover-bp-deep", "--no-cover-bp", "--show-profile"))
        self.assertEqual(cli("--cover-bp", "--show-profile"),
                         cli("--cover-bp-deep", "--cover-bp", "--show-profile"))
        # Distinct pairs of blocks share at most one option. The first
        # and third groups form a cover using every offset-one edge.
        rng = random.Random(196)
        with tempfile.TemporaryDirectory() as tmp:
            path, proof = Path(tmp)/"input.cnf", Path(tmp)/"proof"
            for degree in (2, 3):
                count = 4*degree + 1
                n = 2*degree*count
                keys = list(range(1, n+1))
                rng.shuffle(keys)
                keys = [rng.choice((v, -v)) for v in keys]
                rows = []
                for i in range(count):
                    ports = [[], [], [], []]
                    for k in range(2*degree):
                        ports[k//degree].append(keys[2*degree*i+k])
                        ports[2+k//degree].append(keys[2*degree*((i-1-k)%count)+k])
                    rows.extend(ports[j] + ports[(j+1)%4] for j in range(4))
                pairs = [[-u, -v] for r in rows for u, v in combinations(r, 2)]
                for bad in (False, True):
                    clauses = rows + pairs
                    if bad:
                        # Force two choices in an at-most-one row. The
                        # private candidate must be rejected before CDCL.
                        clauses.extend([u, v] for u, v in combinations(rows[0][:3], 2))
                    for c in clauses:
                        rng.shuffle(c)
                    rng.shuffle(clauses)
                    path.write_text(dimacs(n, clauses))
                    mode = "--cover-bp" if degree == 2 else "--cover-bp-deep"
                    args = [mode, "--proof", proof]
                    if degree == 3:
                        args.append("--binary-proof")
                    out = cli(*args, path, code=20 if bad else 10)
                    info = {"cover_bp": True}
                    record_choice(info, out)
                    self.assertEqual(info["selected"], "fallback" if bad else "solved")
                    self.assertRegex(out, r"Cover BP +: [1-9]\d* guided, [1-9]\d* nodes")
                    if not bad:
                        check_model(n, clauses, out)
                        self.assertFalse(proof.read_bytes())
                    else:
                        verify_proof(clauses, proof.read_bytes(), degree == 3)
                        if checker := os.getenv("BSAT_AI_CHECKER"):
                            checked = subprocess.run([checker, path, proof], capture_output=True, text=True)
                            self.assertTrue(checker_verified(checked))

    def test_label_tables(self):
        self.assertEqual(cli("--show-profile"),
                         cli("--label-tables", "--no-label-tables", "--show-profile"))
        self.assertIn("label-tables=1", cli("--label-tables", "--show-profile"))
        # Label a path. Input labels and the absolute differences between
        # neighbors must each be distinct. Encode the relation as a table
        # split on an auxiliary variable, with a parity bit for each input.
        size = 8
        inputs = [list(range(i*9+1, i*9+10)) for i in range(size+1)]
        outputs = [list(range(i*8+82, i*8+90)) for i in range(size)]
        bits, gates = range(146, 155), range(155, 163)
        clauses = inputs + outputs + list(map(list, zip(*outputs)))
        for row in clauses + list(zip(*inputs)):
            clauses.extend([-x, -y] for x, y in combinations(row, 2))
        for row, bit in zip(inputs, bits):
            clauses.extend([-x, bit if a % 2 else -bit] for a, x in enumerate(row))
        for i, gate in enumerate(gates):
            clauses.append([bits[i], bits[i+1], gate])
            for a, x in enumerate(inputs[i]):
                for b, y in enumerate(inputs[i+1]):
                    if a != b:
                        z = outputs[i][abs(a-b)-1]
                        clauses.extend([[-x, -y, gate, z], [-x, -y, -gate, z]])
        rng = random.Random(8331)
        with tempfile.TemporaryDirectory() as tmp:
            path, proof = Path(tmp)/"case.cnf", Path(tmp)/"proof"
            for binary in (False, True):
                perm = list(range(1, 163))
                rng.shuffle(perm)
                perm = [0] + [rng.choice((x, -x)) for x in perm]
                rows = [[perm[abs(x)] * (1 if x > 0 else -1) for x in c] for c in clauses]
                for row in rows:
                    rng.shuffle(row)
                rng.shuffle(rows)
                args = ["--label-tables", "--proof", proof]
                if binary:
                    args.append("--binary-proof")
                path.write_text(dimacs(162, rows))
                out = cli(*args, path, code=10)
                self.assertRegex(out, r"Label tables +: 8 relations, [1-9]\d* nodes, solved")
                check_model(162, rows, out)
                self.assertEqual(proof.read_bytes(), b"")
                # A separate contradiction invalidates every candidate.
                # Only the original proof-producing search may refute it.
                rows.extend([[x, y] for x in (163, -163) for y in (164, -164)])
                path.write_text(dimacs(164, rows))
                out = cli(*args, path, code=20)
                self.assertRegex(out, r"Label tables +: 8 relations, [1-9]\d* nodes, fallback")
                verify_proof(rows, proof.read_bytes(), binary)
                if checker := os.getenv("BSAT_AI_CHECKER"):
                    checked = subprocess.run([checker, path, proof], capture_output=True, text=True)
                    self.assertTrue(checker_verified(checked))

    def test_label_encodings(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"input.cnf"
            for family, size, edges in graphs():
                if (family, size) not in {("path", 8), ("grid", 33)}:
                    continue
                for split in (False, True):
                    n, rows = label_formula(edges, split, 57)
                    path.write_text(dimacs(n, rows))
                    out = cli("--label-tables", path, code=10)
                    self.assertRegex(out, rf"Label tables +: {len(edges)} relations, [1-9]\d* nodes, solved")
                    check_model(n, rows, out)
                    if split or family != "path":
                        continue
                    for opts in (("--conflicts", "100000"), ("--preprocess-budget", "0")):
                        out = cli("--label-tables", *opts, path, code=10)
                        self.assertRegex(out, r"Label tables +: 0 relations, 0 nodes, fallback")
                        check_model(n, rows, out)
                    # A missing table cell leaves a weaker satisfiable formula.
                    rows.remove(next(c for c in rows if len(c) == 3))
                    path.write_text(dimacs(n, rows))
                    out = cli("--label-tables", path, code=10)
                    self.assertRegex(out, r"Label tables +: \d+ relations, 0 nodes, fallback")
                    check_model(n, rows, out)

    def test_assignment_cover(self):
        self.assertEqual(cli("--show-profile"),
                         cli("--assignment-cover", "--no-assignment-cover", "--show-profile"))
        rng = random.Random(4242)
        with tempfile.TemporaryDirectory() as tmp:
            for size in (4, 5):
                n = 2*size+1
                for twist in (0, 1):
                    clauses = [[1, 2], [-1, n], [-n, -3], [-2, -4]]
                    for i in range(1, size):
                        x, y = 2*i + 1, 2*((i+1) % size) + 1
                        flip = twist if y == 1 else 0
                        clauses.extend([[x, x+1], [-x, -y-flip], [-x-1, -y-1+flip]])
                    for binary in (False, True):
                        ids = [0] + rng.sample(range(1, n+1), n)
                        permuted = [[ids[v] if v > 0 else -ids[-v] for v in row] for row in clauses]
                        rng.shuffle(permuted)
                        flags = ["--assignment-cover"]
                        if binary:
                            flags.append("--binary-proof")
                        failure = run_case(SOLVER, n, permuted, flags, Path(tmp),
                                           checker=os.getenv("BSAT_AI_CHECKER"))
                        self.assertIsNone(failure, (size, twist, binary, failure))
                        sat = size % 2 == twist
                        out = cli(*flags, "--stats", Path(tmp)/"input.cnf", code=10 if sat else 20)
                        outcome = "solved" if sat else "fallback"
                        self.assertRegex(out, rf"Assignment cover +: [1-9][0-9]* nodes, {outcome}")

    def test_assignment_reporting(self):
        cover = "c Assignment cover   : 82 nodes, "
        walk = "c Assignment walk    : 415 moves, "
        for output, result in [
                ("", "unreported"),
                (cover + "solved", "cover"),
                (cover + "fallback", "fallback"),
                (cover + "fallback\n" + walk + "solved", "walk"),
                (cover + "fallback\n" + walk + "fallback", "fallback")]:
            info = {"cover": True}
            record_choice(info, output)
            self.assertEqual(info["selected"], result)

    def test_unplanted_timetable(self):
        n, clauses = scale_formula("timetable", 160)
        self.assertEqual((n, clauses), scale_formula("timetable", 160))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"input.cnf"
            path.write_text(dimacs(n, clauses))
            out = cli("--profile", "assignment", "--stats", "--seed=13", path, code=10)
            self.assertRegex(out, r"Assignment cover +: [1-9][0-9]* nodes, solved")
            check_model(n, clauses, out)

    def test_assignment_profile(self):
        args = ["--profile", "assignment", "--show-profile"]
        self.assertIn("assignment", cli("--list-profiles").split())
        for key in ("assignment-cover", "assignment-walk"):
            flag = "--no-" + key
            self.assertIn(key + "=1", cli(*args))
            self.assertNotIn(key + "=1", cli(flag, *args))
            self.assertEqual(cli(flag, *args), cli(*args, flag))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"input.cnf"
            for family in ("lessons", "latin-grid", "independent"):
                n, clauses = scale_formula(family, 96)
                path.write_text(dimacs(n, clauses))
                opts = ["--features", "-q", path]
                explicit = cli("--profile", "timed", "--assignment-cover",
                               "--assignment-walk", "--show-profile", *opts)
                self.assertEqual(explicit, cli(*args, *opts))
                disabled = cli(*args, "--no-random-bursts", *opts)
                self.assertIn("random-bursts=0", disabled)
                self.assertEqual(disabled, cli("--no-random-bursts", *args, *opts))
                self.assertEqual(cli("--profile", "timed", "--show-profile", *opts),
                                 cli(*args, "--no-assignment-cover", "--no-assignment-walk", *opts))

    def test_root_projection(self):
        from structure import inspect
        # Two disjoint rows are exposed by one positive unit. Both
        # selected options force a chain through a wider Horn clause.
        cnf = [[5], [-5, 1, 2], [-5, 3, 4], [-1, 6], [-2, 6],
               [-3, 7], [-4, 7], [-8, 9], [-6, -7, 8]]
        shape = inspect(9, cnf)
        self.assertEqual((shape["fixed"], shape["positive"], shape["blocker"]),
                         (1, 2, "passes initial shape"))
        self.assertEqual(inspect(9, cnf + [[-6, 3, 4]])["blocker"], "multiple positive heads")
        self.assertEqual(inspect(9, cnf + [[1, 3]])["blocker"], "overlapping rows")
        self.assertEqual(inspect(9, cnf + [[-5]])["blocker"], "root conflict")
        with tempfile.TemporaryDirectory() as tmp:
            # The final tuple can prevent the Horn completion. Only
            # ordinary solving may refute the input in that case.
            for extra in ([], [[-6, -7, -9]], [[-6, -7, -1]]):
                for binary in (False, True):
                    flags = ["--profile", "assignment"]
                    if binary:
                        flags.append("--binary-proof")
                    err = run_case(SOLVER, 9, cnf + extra, flags, Path(tmp),
                                   checker=os.getenv("BSAT_AI_CHECKER"), allow_rat=True)
                    self.assertIsNone(err, (binary, extra, err))

    def test_assignment_restarts(self):
        # Development case that requires multiple reshuffles with this seed.
        n, clauses = scale_formula("latin-grid", 114)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"input.cnf"
            path.write_text(dimacs(n, clauses))
            out = cli("--profile", "assignment", "--seed=8",
                      "--stats", path, code=10)
            self.assertRegex(out, r"Assignment cover +: [1-9][0-9]* nodes, solved")
            self.assertNotIn("Assignment walk ", out)
            check_model(n, clauses, out)

    def test_training_split(self):
        rows = [dict(family="lessons", index=i, limit=1.5, runs={"a": [[10, .1, .2]]})
                for i in (0, 2)]
        def validate(records):
            validate_split(records, ["lessons"], range(0, 4, 2), 1.5)

        validate(rows)
        for replacement in (dict(index=1), dict(index=0), dict(index=80),
                            dict(limit=.35), dict(runs={"a": [[20, .1, .2]]})):
            with self.assertRaises(ValueError):
                validate([rows[0], {**rows[1], **replacement}])
        with self.assertRaises(ValueError):
            validate(rows[:1])

    def test_pairs(self):
        baseline = dict(family="example", index=1, seed=1, mode="competition", status=0, par2=2.)
        win = dict(baseline, mode="timed", status=10, par2=.2)
        rows = [baseline, win, dict(baseline, seed=2), dict(win, seed=2)]
        grouped, modes = pair(rows)
        result = list(summary(grouped, modes))[1]
        self.assertEqual((result["gains"], result["improved"]), (2, 1))
        for broken in (rows[:-1], rows + [win], [*rows[:-1], dict(win, seed=2, status=20)]):
            with self.assertRaises(ValueError):
                pair(broken)

    def test_family_comparison(self):
        rows = [dict(family=f, index=0, seed=1, mode=m, status=10 if f == m else 0, par2=1.)
                for f in ("a", "b") for m in ("a", "b")]
        grouped, modes = pair(rows, reference="b")
        groups = by_family(grouped)
        total, a, b = [next(summary(g, modes, "b")) for g in (grouped, groups["a"], groups["b"])]
        self.assertEqual((total["gains"], total["losses"]), (1, 1))
        self.assertEqual((a["gains"], a["losses"]), (1, 0))
        self.assertEqual((b["gains"], b["losses"]), (0, 1))

    def test_paired_interval(self):
        # Opposite seed effects on a formula must stay paired in every draw.
        rows = [dict(family="f", index=0, seed=i, mode=m, status=10, par2=v)
                for i, times in enumerate(((1., 2.), (3., 1.)))
                for m, v in zip(("competition", "trial"), times)]
        grouped, _ = pair(rows)
        self.assertEqual(par2_reduction(grouped, "trial", "competition"), (25., 25., 25.))

    def test_profiles(self):
        cli("--ai-rank", "--ai-reuse", "--show-profile", code=1)
        self.assertIn("ai-reuse=0", cli("--ai-reuse", "--no-ai-reuse", "--show-profile"))
        cli("--profile", "unknown", "--show-profile", code=1)
        baseline = cli("--show-profile")
        self.assertEqual(baseline, cli("--profile=default", "--show-profile"))
        for name, flag, setting in [
                ("backbone", "--no-ai-phase", "backbone=0"),
                ("backbone-random", "--no-ai-phase", "backbone=0"),
                ("neural", "--no-ai-phase", "ai-phase=0"),
                ("neural", "--no-ai-order", "ai-order=0"),
                ("adaptive", "--no-ai-bandit", "ai-bandit=0"),
                ("adaptive", "--random-bursts", "ai-bandit=0"),
                ("structured", "--no-factor", "factor=0"),
                ("random", "--alternating", "alternating=1"),
                ("random", "--sym", "sym=1"),
                ("random", "--probing", "probing=1"),
                ("coloring", "--no-random-bursts", "random-bursts=0"),
                ("scheduling", "--alternating", "alternating=1")]:
            args = ["--profile", name, "--show-profile"]
            self.assertNotIn(setting, cli(*args))
            self.assertIn(setting, cli(flag, *args))
            self.assertEqual(cli(flag, *args), cli(*args, flag))

    def test_stall_examples(self):
        import math
        from stall_data import check, examples, FIRST, SPAN, plan, jobs
        a, b = map(jobs, ("ai01", "ai02"))
        self.assertEqual(len(set(a+b)), 8000)
        self.assertFalse(set(a) & set(b))
        key = next(k for k in a if plan(*k)[0] == 2 and k[1] % 5 == 4)
        step, seed = plan(*key)
        target = FIRST + step*SPAN
        end = target + 2*SPAN
        history = [[0, 0, math.log1p(FIRST+j*SPAN)/12, j, *([0]*11), int(j > 0), 0, 0]
                   for j in range(5)]
        row = dict(family=key[0], index=key[1], seed=seed, formula="0"*64, digest="1"*64,
                   target=target, history=history, status=0, conflicts=end,
                   runs=[[10, 1, target+1], *([[0, 200, end]]*3)])
        check(row)
        early, late = examples(row)
        self.assertTrue(early["valid"] and late["valid"])
        self.assertIsNone(early["rewards"])
        self.assertEqual(late["rewards"], [1., 0., 0.])
        self.assertEqual(late["x"][15], 1)
        self.assertEqual((early["stalled"], late["stalled"]), (1, 1))
        # A later solve can change labels but cannot alter pre-action features.
        solved = dict(row, status=10, conflicts=end-1, history=history[:-1],
                      runs=[row["runs"][0], [10, 100, end-1], *row["runs"][2:]])
        check(solved)
        first, second = examples(solved)
        self.assertEqual((first["stalled"], second["stalled"]), (1, 0))
        self.assertEqual(second["x"], late["x"])
        for bad in (dict(seed=0), dict(conflicts=end-1), dict(history=history[:2]),
                    dict(runs=[]), dict(runs=[*row["runs"][:3], [20, 2, end-1]])):
            with self.assertRaises(ValueError):
                check(dict(row, **bad))

    def test_stall_profile(self):
        from horizon import problem
        flags = ["--profile", "stall"]
        self.assertIn("horizon=stall", cli(*flags, "--show-profile"))
        for override in ("--vsids", "--ai-bandit", "--random-bursts", "--no-alternating"):
            self.assertIn("horizon=off", cli(override, *flags, "--show-profile"))
        cli(*flags, "--heap-after", "0", "--show-profile", code=1)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"input.cnf"
            path.write_text(dimacs(*problem("triples", 20264)))
            args = [*flags, "--stats", "--seed=2452", "-c", "17409", path]
            out = cli(*args)
            # Heap, one burst window, forced heap recovery.
            self.assertIn("c stall 9216 3 1 ", out)
            self.assertEqual(out.count("c stall "), 1)
            self.assertIn("0 keep 2 heap 0 queue 1 burst", out)
            veto = cli("--no-random-bursts", *args)
            self.assertIn("c stall 9216 1 1 ", veto)
            self.assertIn("0 burst", veto)

    def test_heap_policy(self):
        from horizon import problem
        from heap_train import check
        flags = ["--profile", "heap-policy"]
        self.assertIn("horizon=heap-policy", cli(*flags, "--show-profile"))
        self.assertIn("horizon=off", cli("--vsids", *flags, "--show-profile"))
        cli(*flags, "--heap-after", "0", "--show-profile", code=1)
        with self.assertRaises(ValueError):
            check([{"prefix": "2"}])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"input.cnf"
            path.write_text(dimacs(*problem("uniform", 20)))
            args = [*flags, "--seed=9", "--training-trace", "-c", "1030", path]
            out = cli(*args, code=0)
            row = next(s.split() for s in out.splitlines() if s.startswith("c horizon "))
            self.assertEqual(row[2:4], ["1024", "3"])
            for v, expected in zip(row[4:], [.04238416, .01498884, .05781803]):
                self.assertAlmostEqual(float(v), expected, delta=3e-5)
            self.assertIn("0 keep 1 heap 0 queue 0 burst", cli("--no-random-bursts", *args, code=0))
            # Out of range must fall back to heap, not ordinary alternation.
            path.write_text(dimacs(18000, problem("uniform", 2)[1]))
            self.assertIn("0 keep 1 heap 0 queue 0 burst", cli(*args, code=0))

    def test_heap_recovery(self):
        from horizon import problem
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"partition.cnf"
            path.write_text(dimacs(*problem("partition", 12056)))
            out = cli("--profile", "heap-policy", "--seed=1", "-c", "17410",
                      "--training-trace", "--binary-proof", "--proof", path.with_suffix(".drat"),
                      path, code=0)
            events = [s.split()[2:] for s in out.splitlines() if s.startswith("c horizon ")]
            self.assertEqual([r[:2] for r in events], [["1024", "1"], ["9216", "3"], ["17408", "1"]])
            # After the burst window the next action is forced heap without a second prediction.
            self.assertEqual(list(map(float, events[-1][2:])), [0., 0., 0.])

    def test_heap_after(self):
        from horizon import problem
        flags = ["--profile", "horizon-heap"]
        self.assertIn("heap-after=1024", cli(*flags, "--show-profile"))
        self.assertEqual(cli("--heap-after=0", *flags, "--show-profile"),
                         cli(*flags, "--heap-after", "0", "--show-profile"))
        for invalid in ("-1", "4294967296", "x"):
            cli(*flags, "--heap-after", invalid, "--show-profile", code=1)
        for conflict in ([], ["--profile", "horizon"], [*flags, "--vsids"]):
            cli(*conflict, "--heap-after", "0", "--show-profile", code=1)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"input.cnf"
            path.write_text(dimacs(*problem("uniform", 2)))
            for delay in (0, 256, 1024, 1031, 2**32-1):
                out = cli(*flags, "--heap-after", str(delay), "--training-trace", "-c", "1030",
                          "--seed=41728", path, code=0)
                events = [int(s.split()[2]) for s in out.splitlines() if s.startswith("c horizon ")]
                self.assertEqual(events, [delay] if delay <= 1030 else [])

    def test_horizon(self):
        from horizon import problem
        from horizon_train import gain
        self.assertEqual(gain([0, 100, 8192], [0, 10, 8192]), 0)
        self.assertEqual(gain([0, 100, 8192], [10, 100, 4096]), 1)
        flags = ["--profile", "horizon"]
        self.assertNotIn("horizon", cli("--show-profile"))
        for opt in ("--no-alternating", "--vmtf", "--vsids", "--lrb",
                    "--random-bursts", "--ai-bandit"):
            self.assertIn("horizon=off", cli(opt, *flags, "--show-profile"))
            self.assertEqual(cli(opt, *flags, "--show-profile"), cli(*flags, opt, "--show-profile"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"input.cnf"
            path.write_text(dimacs(*problem("uniform", 0)))
            args = ["--seed=41728", "--stats", path]
            before = cli(*flags, "-c", "1023", *args, code=0)
            self.assertIn("0 keep 0 heap 0 queue 0 burst", before)
            trace = cli(*flags, "--training-trace", "-c", "1030", *args, code=0)
            first = next(s.split() for s in trace.splitlines() if s.startswith("c horizon "))
            self.assertEqual(first[2:4], ["1024", "3"])
            self.assertEqual(len(first), 7)
            for value, ref in zip(first[4:], [.03641845, -.00379194, .05994344]):
                self.assertAlmostEqual(float(value), ref, delta=3e-5)
            off = cli(*flags, "--no-random-bursts", "-c", "1030", *args, code=0)
            self.assertIn("1 keep 0 heap 0 queue 0 burst", off)
            path.write_text(dimacs(*problem("uniform", 2)))
            for mode, counts in (("horizon", "2 keep 0 heap 0 queue 1 burst"),
                                 ("horizon-heap", "0 keep 3 heap 0 queue 0 burst")):
                self.assertIn(counts, cli("--profile", mode, "-c", "17410", *args, code=0))
            # A variable count beyond the training envelope forces abstention.
            path.write_text(dimacs(18000, problem("uniform", 2)[1]))
            guarded = cli(*flags, "-c", "1030", *args, code=0)
            self.assertIn("1 keep 0 heap 0 queue 0 burst", guarded)

    def test_general(self):
        from general_corpus import formula, HOLDOUT, FAMILIES
        from general_policy import reward
        self.assertEqual(reward((10, 100), (0, 10)), -1)
        self.assertEqual(reward((0, 15), (20, 45)), 1)
        self.assertFalse(set(FAMILIES) & set(HOLDOUT))
        for family in FAMILIES + HOLDOUT:
            n, clauses = formula(family, 17)
            self.assertEqual((n, clauses), formula(family, 17))
            self.assertTrue(all(c and all(0 < abs(v) <= n for v in c) for c in clauses))
        flags = ["--profile", "general"]
        self.assertNotIn("general-", cli("--show-profile"))
        for head in ("phase", "order", "retain"):
            switch = "--no-general-" + head
            self.assertEqual(cli(switch, *flags, "--show-profile"),
                             cli(*flags, switch, "--show-profile"))
            self.assertNotIn("general-" + head, cli(switch, *flags, "--show-profile"))
        for flag in ("--ai-phase", "--ai-order", "--ai-rank", "--ai-reuse"):
            cli(*flags, flag, "--show-profile", code=1)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"input.cnf"
            path.write_text(dimacs(4, [[1, -2], [2, 3, -4], [-1, 2, 4], [3, 4]]))
            out = cli(*flags, "--training-trace", "--preprocess-budget", "0", path, code=10)
            self.assertIn("4 scored 2 phase 0 order", out)
            predictions = [list(map(float, line.split()[3:])) for line in out.splitlines()
                           if line.startswith("c general ")]
            # Quantized PyTorch reference from general_distill.py.
            expected = [[-.78470993, -5.78574276, -1.38772821],
                        [.49867055, -4.78103399, -.46422333],
                        [3.18773651, -4.28643703, -1.17346525],
                        [.92374611, -4.07589340, -.79555315]]
            self.assertEqual(len(predictions), len(expected))
            for row, ref in zip(predictions, expected):
                self.assertEqual(len(row), 3)
                for actual, value in zip(row, ref):
                    self.assertAlmostEqual(actual, value, delta=2e-5)

    def test_general_trace_and_policy(self):
        from general_corpus import formula
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"input.cnf"
            path.write_text(dimacs(*formula("uniform", 42)))
            flags = ["--preprocess-budget", "0", "--training-trace", "--stats"]
            out = cli("--profile", "general-hybrid", *flags, path, code=10)
            logits = next(s for s in out.splitlines() if s.startswith("c general-policy "))
            expected = [3.22313952, -3.58500671, 4.30427885, -3.29905295]
            self.assertEqual(len(logits.split()), 6)
            for actual, ref in zip(logits.split()[2:], expected):
                self.assertAlmostEqual(float(actual), ref, delta=5e-5)
            self.assertIn("0 phase", out)
            off = cli("--no-general-order", "--profile", "general-hybrid", *flags, path, code=10)
            self.assertIn("0 scored", off)
            self.assertNotIn("c general ", off)
            path.write_text(dimacs(*formula("uniform", 1)))
            out = cli("--profile", "general", *flags, "--reduce-interval", "16",
                      "-c", "384", path, code=0)
            for event in ("decide", "jump", "checkpoint", "restart", "credit", "finish"):
                self.assertIn("c " + event + " ", out)
            self.assertRegex(out, r"[1-9][0-9]* ranked ")
            self.assertNotIn("c general ", cli("-c", "1", path, code=0))

    def test_stable_phase_targets(self):
        from study import special_input
        target = "--backbone-target"
        cli(target, "--show-profile", code=1)
        cli(target, "--profile", "backbone", "--no-ai-phase", "--show-profile", code=1)
        for name in ("backbone", "backbone-random", "backbone-listcolor", "backbone-planted"):
            opts = ["--profile", name, "--show-profile"]
            self.assertIn("backbone-target=1", cli(target, *opts))
            self.assertEqual(cli(target, *opts), cli(*opts, target))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"input.cnf"
            path.write_bytes(special_input(107))

            def trace(profile, *extra):
                out = cli("--profile", profile, *extra, "--training-trace",
                          "--stats", "-c", "30", path, code=0)
                return [line for line in out.splitlines() if line.startswith("c decide ")][:48]

            predicted = trace("backbone", target)
            self.assertTrue(predicted)
            self.assertEqual(predicted, trace("backbone", target))
            self.assertNotEqual(predicted, trace("backbone-random", target))
            self.assertNotEqual(predicted, trace("backbone"))

    def test_dynamic(self):
        from general_corpus import formula as sample
        flags = ["--profile", "dynamic"]
        self.assertIn("dynamic-chrono=1", cli(*flags, "--show-profile"))
        for opt in ["--no-chrono", "--chrono-levels=10"]:
            for args in [flags+[opt], [opt]+flags]:
                self.assertIn("dynamic-chrono=0", cli(*args, "--show-profile"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"input.cnf"
            path.write_text(dimacs(*sample("uniform", 1)))
            args = ["--preprocess-budget", "0", "--training-trace", "--stats", path]
            def picks(options):
                out = cli(*options, *args, code=20)
                return [tuple(map(int, line.split()[2:])) for line in out.splitlines()
                        if line.startswith("c dynamic ")]
            self.assertEqual(picks([]), [])
            self.assertEqual(picks(flags + ["--chrono-levels=100"]), [])
            trace = picks(flags)
            self.assertEqual(trace, picks(flags))
            self.assertEqual([arm for _, arm in trace[:4]], list(range(4)))
            self.assertTrue(all(i % 100 == 0 and 0 <= arm <= 3 for i, arm in trace))

    def test_features(self):
        with tempfile.TemporaryDirectory() as tmp:
            cnf = Path(tmp) / "tiny.cnf"
            cnf.write_text("p cnf 3 2\n1 -2 0\n1 2 3 0\n")
            row = cli("--features", "-q", cnf).split()
            self.assertEqual(row[:2], ["c", "features"])
            self.assertEqual(list(map(float, row[5:9])), [0, .5, .5, 0])
            self.assertAlmostEqual(float(row[9]), .8)
            for name in cli("--list-profiles").split():
                out = cli("--profile", name, cnf, code=10)
                check_model(3, [[1, -2], [1, 2, 3]], out)

    def test_scaled_overrides(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"input.cnf"
            path.write_text(dimacs(3, [[1, -2], [2, 3]]))
            flags = ["--show-profile", "--features", "-q"]
            for name in ("auto", "timed", "scaled", "assignment", "race", "hybrid"):
                profile = ["--profile", name]
                original = cli(*profile, *flags, path).splitlines()[0]
                self.assertIn(original.split()[2], ("competition", "structured", "coloring",
                                                     "scheduling", "random"))
                override = "--no-probing" if "probing=1" in original else "--probing"
                after = cli(*profile, override, *flags, path)
                self.assertNotEqual(original, after.splitlines()[0])
                self.assertEqual(after, cli(override, *profile, *flags, path))

    def test_competition_split(self):
        from competition import TRAIN, TEST, validate_training
        records = [dict(family=pack, index=i) for pack, indices in TRAIN.items() for i in indices]
        self.assertFalse(set(TRAIN) & set(TEST))
        self.assertEqual(len(records), 155)
        self.assertEqual(sum(map(len, TEST.values())), 99)
        validate_training(records)
        for bad in [records[:-1], records[1:]+[records[1]],
                    records[1:]+[dict(family="satcomp-holdout", index=0)]]:
            with self.assertRaises(ValueError):
                validate_training(bad)

    def test_hybrid(self):
        flags = ["--profile", "hybrid", "--show-profile"]
        for name in ("assignment-cover", "assignment-walk", "ai-partial", "adaptive-walk"):
            self.assertIn(name + "=1", cli(*flags))
            off = "--no-" + name
            self.assertNotIn(name + "=1", cli(off, *flags))
            self.assertEqual(cli(off, *flags), cli(*flags, off))
        self.assertEqual(cli("--show-profile"), cli("--watch-cache", "--no-watch-cache", "--show-profile"))
        with tempfile.TemporaryDirectory() as tmp:
            cnf = Path(tmp)/"input.cnf"
            n, clauses = generate("uniform", 368, large=True)
            cnf.write_text(dimacs(n, clauses))
            args = ["--adaptive-walk", "--ai-partial", "--stats", "--no-alternating",
                    "--preprocess-budget", "0", "--rephase-interval", "50"]
            out = cli(*args, cnf, code=10)
            check_model(n, clauses, out)
            self.assertRegex(out, r"Partial phases +: [1-9][0-9]* scored")
            self.assertRegex(out, r"Adaptive rephase +: [1-9][0-9]* kept")
            cached = cli(*args, "--watch-cache", cnf, code=10)
            check_model(n, clauses, cached)
            for prefix in ("v ", "c Decisions ", "c Conflicts ", "c Propagations "):
                self.assertEqual([l for l in out.splitlines() if l.startswith(prefix)],
                                 [l for l in cached.splitlines() if l.startswith(prefix)])

    def test_online(self):
        args = ["--profile", "online"]
        cli("--continuation", "lrb", "--show-profile", code=1)
        cli(*args, "--continuation", "invalid", "--show-profile", code=1)
        for flag, action in [("--no-random-bursts", "bursts"), ("--ai-rank", "reuse"),
                             ("--random-bursts", "vsids"), ("--vmtf", "lrb")]:
            cli(flag, *args, "--continuation", action, "--show-profile", code=1)
            cli(*args, "--continuation", action, flag, "--show-profile", code=1)
        with tempfile.TemporaryDirectory() as tmp:
            path, proof = Path(tmp)/"input.cnf", Path(tmp)/"proof.drat"
            path.write_text(dimacs(1, [[1]]))
            cli(*args, "--threads", "2", path, code=1)
            self.assertNotIn("c prefix", cli(*args, "--stats", path, code=10))
            # Six pigeons, five holes. Check a proof across every transition.
            rows = [list(range(i, i+5)) for i in range(1, 31, 5)]
            clauses = rows + [[-a, -b] for col in zip(*rows) for a, b in combinations(col, 2)]
            path.write_text(dimacs(30, clauses))
            prefixes = set()
            for name in (*ACTIONS, "learned", "guarded", "masked"):
                flags = (["--no-random-bursts", "--no-ai-reuse", "--alternating"]
                         if name == "masked" else ["--continuation", name])
                out = cli(*args, *flags, "--stats", "--preprocess-budget", "0",
                          "--binary-proof", "--proof", proof, path, code=20)
                lines = [s for s in out.splitlines() if s.startswith("c prefix ")]
                self.assertEqual(len(lines), 1)
                self.assertEqual(len(lines[0].split()), 14)
                prefixes.add(lines[0])
                selected = [s.split()[2] for s in out.splitlines() if s.startswith("c continuation ")]
                self.assertEqual(len(selected), 1)
                self.assertIn(selected[0], ACTIONS)
                if name == "guarded":
                    self.assertIn("c prefix-outside-training-range", out)
                    self.assertEqual(selected, ["keep"])
                elif name != "learned":
                    self.assertEqual(selected[0], "keep" if name == "masked" else name)
                verify_proof(clauses, proof.read_bytes(), binary=True)
                if checker := os.getenv("BSAT_AI_CHECKER"):
                    checked = subprocess.run([checker, path, proof], capture_output=True,
                                             text=True, timeout=20)
                    self.assertTrue(checker_verified(checked))
            self.assertEqual(len(prefixes), 1)

    def test_guarded_in_range(self):
        n, clauses = instance("uniform", 38)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"input.cnf"
            path.write_text(dimacs(n, clauses))
            args = ["--profile", "online", "--seed", "2", "--stats", path]
            for policy in ("learned", "guarded"):
                out = cli("--continuation", policy, *args, code=10)
                self.assertIn("c continuation lrb", out)
                self.assertNotIn("c prefix-outside-training-range", out)
                check_model(n, clauses, out)

    def test_factor_selection(self):
        rows = [[i, j] for i in range(1, 4) for j in range(4, 9) if (i, j) != (3, 8)]
        with tempfile.TemporaryDirectory() as tmp:
            path, proof = Path(tmp)/"input.cnf", Path(tmp)/"proof"
            flags = ["--factor", "--factor-degree", "--factor-refine", "--factor-max-variables=1",
                     "--support-budget=0", "--no-probing", "--stats", "--binary-proof", "--proof", proof, path]
            for unsat in (False, True):
                clauses = rows + ([[-1, -2, -3], [-4, -5, -6, -7]] if unsat else [])
                path.write_text(dimacs(8, clauses))
                out = cli("--show-profile", *flags, code=20 if unsat else 10)
                self.assertIn("factor-degree=1 factor-refine=1", out)
                self.assertIn("c Factoring deleted: 12", out)
                if not unsat:
                    self.assertTrue(model_valid(clauses, out))
                verify_proof(clauses, proof.read_bytes(), binary=True,
                             require_empty=unsat, allow_rat=True)

    def test_repeat_factoring(self):
        rows = [[a, b] for a in range(1, 5) for b in
                ([5, 6, 7, 8, 9] if a <= 2 else [5, 6, 7, 10, 11])]
        with tempfile.TemporaryDirectory() as tmp:
            path, proof = Path(tmp)/"input.cnf", Path(tmp)/"proof"
            flags = ["--factor-repeat", "--factor", "--vivify-used", "--no-probing",
                     "--support-budget=0", "--stats", "--show-profile", "--proof", proof, path]
            for binary in (False, True):
                for unsat in (False, True):
                    clauses = rows + ([[-1, -2], [-5, -6, -7]] if unsat else [])
                    path.write_text(dimacs(11, clauses))
                    out = cli(*(["--binary-proof"] if binary else []), *flags, code=20 if unsat else 10)
                    self.assertIn("factor-repeat=1 vivify-used=1", out)
                    self.assertIn("c Factoring variables: 3", out)
                    if not unsat:
                        self.assertTrue(model_valid(clauses, out))
                    verify_proof(clauses, proof.read_bytes(), binary=binary,
                                 require_empty=unsat, allow_rat=True)

    def test_factoring_proof_steps(self):
        # The fresh pivot is legal, the reverse direction needs [1, 2].
        prefix = b"-3 1 0\n3 2 0\n"
        verify_proof([[1, 2]], prefix, require_empty=False, allow_rat=True)
        for base, proof in [([], prefix), ([[-1]], b"1 -3 0\n"), ([], b"0\n")]:
            with self.assertRaises(AssertionError):
                verify_proof(base, proof, require_empty=False, allow_rat=True)
        with self.assertRaises(AssertionError):
            verify_proof([[1, 2]], prefix, require_empty=False)

    def test_small_proofs(self):
        rng = random.Random(142)
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(32):
                n = rng.randrange(4, 9)
                clauses = [[rng.choice((-1, 1)) * v for v in rng.sample(range(1, n+1), 3)]
                           for _ in range(rng.randrange(3*n, 7*n))]
                for profile in ["dynamic", "compact", "backbone", "backbone-random", "auto", "adaptive", "neural", "timed", "online", "scaled", "assignment", "race", "hybrid", "structured", "general", "general-hybrid"]:
                    scorer = "--ai-reuse" if profile == "timed" else "--ai-rank"
                    flags = ["--profile", profile, scorer, "--reduce-interval", "2"]
                    if profile in ("general", "general-hybrid"):
                        flags.remove(scorer)
                    if profile == "hybrid":
                        flags.append("--watch-cache")
                    if i % 2:
                        flags.extend(["--preprocess-budget", "0", "--binary-proof"])
                    # Factoring introduces fresh variables with RAT steps.
                    can_factor = profile in ("auto", "timed", "scaled", "assignment", "race", "hybrid", "structured")
                    failure = run_case(SOLVER, n, clauses, flags, Path(tmp),
                                       checker=os.getenv("BSAT_AI_CHECKER"), allow_rat=can_factor)
                    self.assertIsNone(failure, (profile, i, failure))

    def test_torch_reference(self):
        # CPU PyTorch projections of the two saved checkpoints on a signed graph.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "graph.cnf"
            clauses = [[1, -2], [1, 2, 3], [-3, 2, -4], [4, -2, 1]]
            path.write_text(dimacs(4, clauses))
            out = cli("--profile", "auto", "--training-trace", "--ai-phase",
                      "--ai-order", "--preprocess-budget", "0", path, code=10)
            check_model(4, clauses, out)
            scores = [float(x) for line in out.splitlines() if line.startswith("c logits ")
                      for x in line.split()[2:]]
            hints = [float(x) for line in out.splitlines() if line.startswith("c hint ")
                     for x in line.split()[3:]]
            expected = [-.80039543, -1.08638453, 1.12430704, -1.17023635, 1.27702117,
                        2.06550527, -.52897561, -.21050003, -.61075383,
                        -.27068591, -1.94071150, -.30749804, -1.87411487]
            self.assertEqual(len(scores+hints), len(expected))
            for actual, ref in zip(scores+hints, expected):
                self.assertAlmostEqual(actual, ref, delta=1e-5)
            flags = ["-q", "--profile=auto", "--features", "--show-profile"]
            self.assertIn("alternating=1", cli("--alternating", *flags, path))
            self.assertEqual(cli("--alternating", *flags, path),
                             cli(*flags, "--alternating", path))

    def test_adaptation_and_ranking(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "search.cnf"
            path.write_text(dimacs(*generate("uniform", 3)))
            p = subprocess.run([SOLVER, "--profile", "adaptive", "--ai-rank",
                                "--preprocess-budget", "0", "--reduce-interval", "80",
                                "--luby-restart", "--luby-unit", "16", "-c", "3600", path],
                               text=True, capture_output=True)
            self.assertIn(p.returncode, (0, 10, 20))
            self.assertRegex(p.stdout, r"Ranked clauses +: [1-9]")
            self.assertRegex(p.stdout, r"Burst decisions +: [1-9]")
            self.assertRegex(p.stdout, r"Bandit windows +: [1-9]")

    @patch("cooling.time.sleep")
    @patch("cooling.temperature", side_effect=[40, 78, 69, 65, 42, 42, 43])
    def test_cooling(self, read, sleep):
        with Cooling(lambda: None) as guard:
            guard.last -= 6
            guard.check()
            self.assertEqual([c.args[0] for c in sleep.call_args_list], [120, 15])
            guard.start -= 601
            guard.last -= 6
            guard.check()
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [120, 15, 120, 120])

    @patch("cooling.temperature", side_effect=RuntimeError)
    def test_no_sensor(self, read):
        with self.assertRaises(RuntimeError):
            with Cooling(lambda: None):
                self.fail("ran without temperature data")


if __name__ == "__main__":
    unittest.main()
