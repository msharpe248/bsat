"""Checks for the competition study and its controls."""
import unittest

from hashlib import sha256

from study import J30, ROOT, SPECIALIST, archive_cases, schedule, special_input
import jobshop
from validate import truth
from study_report import combined_panel, head_to_head, project_sample, selections, validated


class Study(unittest.TestCase):
    def test_generated_pins(self):
        used = set()
        for stage in ("special", "large", "target", "repeat"):
            cases = {k["index"]: pin for k, pin in schedule(stage)}
            self.assertFalse(used.intersection(cases))
            used.update(cases)
            i = min(cases)
            self.assertEqual(sha256(special_input(i)).hexdigest(), cases[i])
        self.assertEqual(len(used), 384)

    def test_neural(self):
        rows = [dict(k, cpu=.1, rss_kib=10, status=10, par2=1, scored=3, phase=1,
                     changed=1, advice=.01) for k, _ in schedule("neural")]
        groups = validated("neural", rows)
        self.assertEqual(len(groups[10][0]), 288)
        self.assertEqual(len(groups[300][0]), 36)
        self.assertEqual(len({key[0] for key in groups[300][0]}), 24)
        next(r for r in rows if r["mode"] == "backbone-random")["phase"] = 2
        with self.assertRaises(ValueError):
            validated("neural", rows)

    def test_holdout(self):
        baseline = {k["gbd"] for k, _ in schedule("baseline")}
        cells = [k for k, _ in schedule("final")]
        final = {k["gbd"] for k in cells}
        self.assertFalse(final & baseline)
        self.assertEqual(len(final), 72)
        self.assertEqual(len(cells), 720)
        groups = validated("final", [dict(k, status=0, cpu=59., rss_kib=10, par2=120)
                                     for k in cells])
        self.assertEqual(len(groups[60][0]), 144)
        self.assertEqual({k["mode"] for k in cells},
                         {"auto", "jump110", "backbone", "default", "kissat"})

    def test_focus(self):
        rows = []
        for key, pin in schedule("focus"):
            row = dict(key, cpu=.1, rss_kib=10, status=10, par2=1)
            if key["mode"] == "specialist":
                row.update(profile=SPECIALIST[key["family"]], moves=1, direct=True)
            rows.append(row)
        self.assertEqual(len(rows), 576)
        self.assertEqual(len({pin for _, pin in schedule("focus")}), 72)
        self.assertEqual(len(validated("focus", rows)[8][0]), 144)
        next(r for r in rows if r["mode"] == "specialist")["profile"] = "default"
        with self.assertRaises(ValueError):
            validated("focus", rows)

    def test_interventions(self):
        for stage, count in (("route", 720), ("walk", 1080)):
            rows = []
            for key, _ in schedule(stage):
                row = dict(key, cpu=.1, rss_kib=10, status=10, par2=1)
                if key["mode"] in ("specialist", "router", "router-rules"):
                    row["profile"] = SPECIALIST[key["family"]]
                rows.append(row)
            self.assertEqual(len(rows), count)
            validated(stage, rows)
            if stage == "route":
                next(r for r in rows if r["mode"] == "router").pop("profile")
            else:
                next(r for r in rows if r["mode"] == "restart-neural")["restarts"] = [[1, 2, 3]]
            with self.assertRaises(ValueError):
                validated(stage, rows)

    def test_runtime_panel(self):
        train = {pin for _, pin in schedule("cost")}
        test = {pin for _, pin in schedule("runtime")}
        self.assertEqual((len(train), len(test)), (216, 72))
        self.assertFalse(train & test)
        rows = [dict(k, cpu=.01, rss_kib=100, status=10, par2=.1,
                     samples=[[.11, 10, .01, 100], [.1, 10, .01, 100], [.09, 10, .01, 100]])
                for k, _ in schedule("cost")]
        self.assertEqual(len(validated("cost", rows)[.25][0]), 432)
        rows[0]["samples"][0][0] = .01
        with self.assertRaises(ValueError):
            validated("cost", rows)
        rows[0]["samples"][0] = [.11, 20, .01, 100]
        with self.assertRaises(ValueError):
            validated("cost", rows)

    def test_runtime_choices(self):
        rows = [dict(k, cpu=.01, rss_kib=100, status=10, par2=.1, action="witness",
                     moves=123, direct=True) for k, _ in schedule("runtime")]
        self.assertEqual(len(validated("runtime", rows)[1][0]), 216)
        r = next(r for r in rows if r["mode"] == "walk-time")
        del r["moves"]
        with self.assertRaises(ValueError):
            validated("runtime", rows)
        r["moves"] = 124
        with self.assertRaises(ValueError):
            validated("runtime", rows)
        r.update(moves=123, action="walk-table")
        with self.assertRaises(ValueError):
            validated("runtime", rows)

    def test_phase_panels(self):
        from collections import Counter
        classic = {r["gbd"] for r, _ in schedule("classic") if r["seconds"] == 30}
        self.assertEqual(len(classic), 18)
        for stage, counts in (("classic", {5: 864, 30: 108}), ("phases", {4: 720}),
                              ("extended", {30: 192})):
            rows = [dict(k, cpu=.01, par2=.01, status=10, rss_kib=100)
                    for k, _ in schedule(stage)]
            self.assertEqual(Counter(r["seconds"] for r in rows), counts)
            if stage == "extended":
                self.assertEqual(len({r["family"] for r in rows}), 24)
                self.assertEqual(len({r["gbd"] for r in rows}), 24)
                self.assertFalse(classic & {r["gbd"] for r in rows})
            self.assertEqual(len({(r["host"], r["core"]) for r in rows}),
                             11 if stage == "extended" else 18)
            for r in rows:
                if r["mode"].startswith(("decision-", "phase-")):
                    action = {"decision-branch": 1, "decision-restart": 3, "decision-hold": 0}.get(r["mode"], 2)
                    r["point"] = [33, 70, 4, 9, action]
                if r["mode"] == "phase-sparse":
                    r.update(point=[33, 70, 4, 9, 2], flips=[33, 264])
            validated(stage, rows)
            r = next(r for r in rows if r["mode"] == "decision-phase")
            point = r.pop("point")
            with self.assertRaises(ValueError):
                validated(stage, rows)
            r["point"] = point
            if stage == "phases":
                next(r for r in rows if r["mode"] == "phase-sparse")["flips"][1] = 263
            else:
                next(r for r in rows if r["mode"] == "decision-phase")["point"][4] = 1
            with self.assertRaises(ValueError):
                validated(stage, rows)

    def test_repair(self):
        from study import REPAIR_OPTIONS
        rows = [dict(k, cpu=1., par2=1., rss_kib=100, status=10,
                     options=REPAIR_OPTIONS[k["family"]], direct=True, moves=12)
                for k, _ in schedule("repair")]
        self.assertEqual(len(validated("repair", rows)[60][0]), 20)
        cover = next(r for r in rows if r["mode"] == "family-policy" and r["index"] == 4)
        cover["moves"] = 8193
        with self.assertRaises(ValueError):
            validated("repair", rows)
        cover.update(moves=1, options=["default"])
        with self.assertRaises(ValueError):
            validated("repair", rows)

    def test_school(self):
        rows = [dict(k, cpu=180., par2=360., rss_kib=100, status=0, counters={})
                for k, _ in schedule("school")]
        groups, _ = validated("school", rows)[180]
        self.assertEqual(len(groups), 4)
        self.assertEqual(len({(r["host"], r["core"]) for r in rows}), 12)
        for g in groups.values():
            self.assertEqual(len({r["host"] for r in g.values()}), 1)

    def test_tiles(self):
        counters = dict.fromkeys(("Conflicts", "Decisions", "Propagations", "Reductions",
                                  "Deleted clauses", "Eliminated variables"), 2)
        rows = [dict(k, cpu=1., par2=1., rss_kib=100, status=20, counters=counters.copy(),
                     proof_bytes=92, check_seconds=.2) for k, _ in schedule("tiles")]
        groups, _ = validated("tiles", rows)[150]
        self.assertEqual(len(groups), 4)
        next(r for r in rows if r["mode"] == "kissat")["counters"].pop("Conflicts")
        with self.assertRaises(ValueError):
            validated("tiles", rows)

    def test_block(self):
        counters = dict.fromkeys(("Conflicts", "Decisions", "Propagations", "Reductions",
                                  "Deleted clauses", "Eliminated variables"), 2)
        rows = [dict(k, cpu=1., par2=1., rss_kib=100, status=20, counters=counters,
                     proof_bytes=92, check_seconds=.2) for k, _ in schedule("block")]
        groups, _ = validated("block", rows)[150]
        self.assertEqual(len(groups), 4)
        for g in groups.values():
            self.assertEqual(len({r["host"] for r in g.values()}), 1)
        rows[0]["proof_bytes"] = 0
        with self.assertRaises(ValueError):
            validated("block", rows)

    def test_head_to_head(self):
        def run(time):
            return dict(status=10 if time else 0, par2=time or 120)
        pairs = [(1, 0), (0, 1), (0, 0), (3, 4), (4, 3), (3, 3)]
        groups = {i: dict(default=run(a), kissat=run(b)) for i, (a, b) in enumerate(pairs)}
        self.assertEqual(head_to_head(groups, "default"),
                         dict(only=[0], missed=[1], neither=1, faster=1, slower=1, tied=1))

    def test_switch_and_wide(self):
        old = {pin for stage in ("baseline", "fresh", "final", "focus") for _, pin in schedule(stage)}
        wide = {pin for _, pin in schedule("wide")}
        self.assertFalse(old & wide)
        self.assertEqual(len(wide), 46)
        for stage, n, seconds in (("switch", 180, 10), ("reasons", 144, 15), ("averages", 72, 30),
                                  ("scheduling", 54, 45), ("crosscheck", 180, 12), ("implications", 90, 20), ("modes", 72, 25),
                                  ("grid", 36, 6), ("wide", 184, 60), ("recheck", 368, 60)):
            rows = [dict(k, cpu=seconds, par2=2*seconds, status=0, rss_kib=22, counters={})
                    for k, _ in schedule(stage)]
            self.assertEqual(len(rows), n)
            groups, _ = validated(stage, rows)[seconds]
            for g in groups.values():
                self.assertEqual(len({(r["host"], r["core"]) for r in g.values()}), 1)
            with self.assertRaises(ValueError):
                validated(stage, rows[1:])

    def test_breadth(self):
        cases = list(schedule("breadth"))
        pins = {pin for _, pin in cases}
        self.assertEqual(len(pins), 69)
        self.assertEqual(pins, {pin for _, pin in schedule("fresh")})
        self.assertFalse(pins.intersection(pin for stage in ("mixed", "modes", "implications")
                                           for _, pin in schedule(stage)))
        rows = [dict(k, cpu=6, par2=12, status=0, rss_kib=22, counters={},
                     profile="paired-modes" if k["mode"] == "mixed" else "default")
                for k, _ in cases]
        groups, _ = validated("breadth", rows)[6]
        self.assertEqual(len(groups), 138)
        for g in groups.values():
            self.assertEqual(len({(r["host"], r["core"]) for r in g.values()}), 1)
        next(r for r in rows if r["mode"] == "mixed")["profile"] = "group-cover"
        with self.assertRaisesRegex(ValueError, "inconsistent selectors"):
            validated("breadth", rows)

    def test_unseen(self):
        previous = {pin for stage in ("baseline", "wide", "fresh", "final", "focus", "walk", "cost", "runtime")
                    for _, pin in schedule(stage)}
        cases = list(schedule("general"))
        self.assertEqual(len(cases), 54)
        self.assertEqual(len({k["family"] for k, _ in cases}), 18)
        self.assertEqual(len({(k["host"], k["core"]) for k, _ in cases}), 18)
        general = {pin for _, pin in cases}
        projects = {r["sha256"] for r in archive_cases(ROOT, "j30", J30)}
        self.assertEqual((len(general), len(projects)), (18, 7))
        self.assertFalse(general & projects)
        self.assertFalse(previous & (general | projects))
        rows = [dict(k, cpu=180, par2=360, status=0, rss_kib=1, counters={}, profile="paired-modes")
                for k, _ in cases]
        groups, _ = validated("general", rows)[180]
        self.assertEqual(len(groups), 18)
        for g in groups.values():
            self.assertEqual(set(g), {"default", "mixed", "kissat"})
            self.assertEqual(len({(r["host"], r["core"]) for r in g.values()}), 1)
        next(r for r in rows if r["mode"] == "mixed").pop("profile")
        with self.assertRaisesRegex(ValueError, "missing mixed route"):
            validated("general", rows)

    def test_proof_panel(self):
        cases = list(schedule("proofs"))
        used = {pin for stage in ("general", "j30", "baseline", "wide", "fresh", "final",
                                  "focus", "walk", "cost", "runtime") for _, pin in schedule(stage)}
        pins = {pin for _, pin in cases}
        self.assertFalse(used & pins)
        self.assertEqual(len(pins), 12)
        self.assertEqual(len(cases), 24)
        counts = dict.fromkeys(("Conflicts", "Decisions", "Propagations", "Reductions",
                                "Deleted clauses", "Eliminated variables"), 2)
        rows = [dict(k, status=20, proof_bytes=24, check_seconds=.1, par2=1, cpu=1,
                     rss_kib=128, counters=counts) for k, _ in cases]
        groups, _ = validated("proofs", rows)[90]
        self.assertEqual(len({k[0] for k in groups}), 6)
        for g in groups.values():
            self.assertEqual(set(g), {"default", "kissat"})
            self.assertEqual(len({(r["host"], r["core"]) for r in g.values()}), 1)
        rows[0]["proof_bytes"] = 0
        with self.assertRaisesRegex(ValueError, "missing proof measurements"):
            validated("proofs", rows)

    def test_closure_cost(self):
        from closure_cost import CAP, MODES, plan, validated_pairs
        rows = [[*key, mode, 0, CAP, 10, 0, 200, 5] for key, _ in plan() for mode in MODES]
        self.assertEqual(len(validated_pairs(rows)), 22)
        for bad in (rows[1:], rows + rows[:1]):
            with self.assertRaises(ValueError):
                validated_pairs(bad)
        rows[0][5] -= 1
        with self.assertRaises(ValueError):
            validated_pairs(rows)
        rows[0][4] = 10
        rows[1][4] = 20
        with self.assertRaises(ValueError):
            validated_pairs(rows)

    def test_matched_startup_groups(self):
        from study_report import startup_groups
        groups = {}
        for i, budget in enumerate((0, 250000, 0)):
            groups[i] = {m: dict(status=20, counters={"Startup budget": budget})
                         for m in ("budget", "deferred", "no-pre")}
        groups[2]["no-pre"]["status"] = 0
        self.assertEqual(startup_groups(groups), {0: [groups[0]], 250000: [groups[1]]})

    def test_startup_panels(self):
        used = {p for stage in ("jobshop", "budgets") for _, p in schedule(stage)}
        self.assertTrue(used.isdisjoint(p for _, p in schedule("startup")))
        self.assertEqual({p for _, p in schedule("startup-repeat")}, {p for _, p in schedule("jobshop")})
        for stage in ("startup", "startup-repeat"):
            cases = list(schedule(stage))
            self.assertEqual(len(cases), 90)
            self.assertEqual(len({(k["host"], k["core"]) for k, _ in cases}), 18)
            rows = [dict(k, cpu=20, par2=40, status=0, rss_kib=32, counters={}) for k, _ in cases]
            row = next(r for r in rows if r["mode"] == "deferred")
            row.update(status=10, par2=1, schedule_checked=True,
                       counters={"Conflicts": 123, "Decisions": 123, "Propagations": 345,
                                 "Reductions": 0, "Deleted clauses": 0, "Eliminated variables": 0,
                                 "Startup conflicts": 1024, "Periodic passes": 0, "First pass conflicts": 0,
                                 "Startup budget": 0, "Startup delay": 5000000})
            self.assertEqual(len(validated(stage, rows)[20][0]), 18)
            row["counters"]["First pass conflicts"] = 10
            with self.assertRaisesRegex(ValueError, "invalid first periodic pass"):
                validated(stage, rows)

    def test_shop_passes(self):
        cases = list(schedule("shop-passes"))
        self.assertEqual(len(cases), 36)
        self.assertEqual({p for _, p in cases}, {p for _, p in schedule("shop-gap")})
        self.assertEqual({k["host"] for k, _ in cases}, {"local"})
        rows = [dict(k, cpu=20, par2=40, status=0, rss_kib=32, counters={}) for k, _ in cases]
        groups, _ = validated("shop-passes", rows)[20]
        for g in groups.values():
            self.assertEqual(set(g), {"default", "work", "work-no-sub", "work-no-probe"})
            self.assertEqual(len({r["core"] for r in g.values()}), 1)

    def test_host_completions(self):
        from study_report import compare_searches
        a = dict(status=20, proof_sha256="a"*64, counters={"Conflicts": 2}, par2=3)
        b = dict(a, par2=1)
        c = dict(a, par2=6, proof_sha256="b"*64)
        t = dict(status=0, par2=40)
        self.assertIsNone(compare_searches([(t, t)])["median_ratio"])
        self.assertEqual(compare_searches([(a, b), (a, c), (a, t), (t, a), (t, t)]),
                         dict(pairs=5, shared=2, same_proof=1, same_counters=2,
                              left_only=1, right_only=1, neither=1, left_faster=1,
                              right_faster=1, left_seconds=6, right_seconds=7, median_ratio=1.75))

    def test_target_order_control(self):
        first = list(schedule("target-ai02"))
        repeat = list(schedule("target-reverse"))
        self.assertEqual(len(repeat), len(first))
        for start in range(0, len(first), 4):
            self.assertEqual(first[start:start+4], repeat[start:start+4][::-1])

    def test_shared_target(self):
        from study import TARGET_HOSTS
        for stage, host in TARGET_HOSTS.items():
            cases = list(schedule(stage))
            self.assertEqual(len(cases), 24)
            self.assertEqual({k["host"] for k, _ in cases}, {host})
            self.assertEqual({k["core"] for k, _ in cases}, set(range(1, 7)))
            rows = [dict(k, status=0, cpu=40, par2=80, rss_kib=64, counters={}) for k, _ in cases]
            groups, modes = validated(stage, rows)[40]
            self.assertEqual(set(modes), {"default", "work", "v3", "v3-work"})
            self.assertEqual(len(groups), 6)
            for g in groups.values():
                self.assertEqual(len({r["core"] for r in g.values()}), 1)
            row = next(r for r in rows if r["mode"] == "v3-work")
            row.update(status=20, par2=1, proof_bytes=100, check_seconds=1, proof_sha256="1"*64,
                       counters={"Conflicts": 1, "Decisions": 1, "Propagations": 10,
                                 "Reductions": 0, "Deleted clauses": 0, "Eliminated variables": 0})
            with self.assertRaisesRegex(ValueError, "invalid startup budget"):
                validated(stage, rows)

    def test_shop_host_repeats(self):
        from study import SHOP_HOSTS, KISSAT_CONTROLS
        def blocks(stage):
            return [(k["index"], k["seed"], k["seconds"], k["mode"], pin)
                    for k, pin in schedule(stage)]
        for stage, host in SHOP_HOSTS.items():
            self.assertEqual(blocks(stage), blocks("shop-gap"))
            cases = list(schedule(stage))
            self.assertEqual({k["host"] for k, _ in cases}, {host})
            self.assertTrue(all(k["core"] == k["seed"] - 1560 for k, _ in cases))
            rows = [dict(k, status=0, cpu=20, par2=40, rss_kib=64, counters={},
                         options=KISSAT_CONTROLS.get(k["mode"])) for k, _ in cases]
            row = next(r for r in rows if r["mode"] == "kissat")
            row["proof_sha256"] = "0"*64
            with self.assertRaisesRegex(ValueError, "incomplete search"):
                validated(stage, rows)
            row.update(status=20, par2=1, proof_bytes=512, check_seconds=1,
                       counters={"Conflicts": 100, "Decisions": 150, "Propagations": 200,
                                 "Factored": 0, "Vivified": 0})
            self.assertEqual(len(validated(stage, rows)[20][0]), 18)
            row["proof_sha256"] = "missing"
            with self.assertRaisesRegex(ValueError, "invalid job-shop refutation"):
                validated(stage, rows)

    def test_shop_gap(self):
        from study import KISSAT_CONTROLS
        cases = list(schedule("shop-gap"))
        self.assertEqual(len(cases), 126)
        self.assertEqual({k["index"] for k, _ in cases}, {4, 6, 7})
        self.assertEqual(len({(k["host"], k["core"]) for k, _ in cases}), 18)
        rows = [dict(k, cpu=20, par2=40, status=0, rss_kib=32, counters={},
                     options=KISSAT_CONTROLS.get(k["mode"])) for k, _ in cases]
        row = next(r for r in rows if r["mode"] == "k-no-factor")
        row.update(par2=1, status=20, check_seconds=1, proof_bytes=10,
                   counters={"Conflicts": 1, "Decisions": 1, "Propagations": 10,
                             "Factored": 0, "Vivified": 1})
        self.assertEqual(len(validated("shop-gap", rows)[20][0]), 18)
        row["counters"]["Factored"] = 1
        with self.assertRaisesRegex(ValueError, "disabled Kissat pass"):
            validated("shop-gap", rows)
        row["options"] = ["--stable=0"]
        with self.assertRaisesRegex(ValueError, "wrong Kissat options"):
            validated("shop-gap", rows)

    def test_work_panels(self):
        from study_report import work_comparison
        for stage, original in (("work-delay", "startup"), ("work-repeat", "jobshop")):
            cases = list(schedule(stage))
            self.assertEqual(len(cases), 90)
            self.assertEqual({p for _, p in cases}, {p for _, p in schedule(original)})
            rows = [dict(k, cpu=20, par2=40, status=0, rss_kib=32, counters={}) for k, _ in cases]
            work = next(r for r in rows if r["mode"] == "work")
            counters = {"Conflicts": 5, "Decisions": 123, "Propagations": 345, "Reductions": 0,
                        "Deleted clauses": 0, "Eliminated variables": 0, "Startup budget": 0,
                        "Startup conflicts": 0, "Periodic passes": 1, "First pass conflicts": 3,
                        "Startup delay": 37000000}
            work.update(status=10, par2=1, schedule_checked=True, counters=counters)
            deferred = next(r for r in rows if r["mode"] == "deferred" and
                            (r["index"], r["seed"]) == (work["index"], work["seed"]))
            deferred.update(status=10, par2=1, schedule_checked=True,
                            counters={**counters, "Startup conflicts": 1024, "Startup delay": 5000000})
            groups, _ = validated(stage, rows)[20]
            self.assertEqual(work_comparison(groups), (1, 1))
            counters["Decisions"] += 1
            self.assertEqual(work_comparison(groups), (1, 0))
            counters["Startup delay"] -= 1
            with self.assertRaisesRegex(ValueError, "invalid startup budget"):
                validated(stage, rows)

    def test_budget_panels(self):
        old = {pin for _, pin in schedule("jobshop")}
        self.assertTrue(old.isdisjoint(pin for _, pin in schedule("budgets")))
        self.assertEqual(old, {pin for _, pin in schedule("budget-repeat")})
        for stage, limit, n in (("budgets", 20, 9), ("budget-repeat", 20, 9), ("adaptive-check", 15, 18)):
            cases = list(schedule(stage))
            self.assertEqual(len(cases), 90)
            self.assertEqual(len({pin for _, pin in cases}), n)
            self.assertEqual(len({(k["host"], k["core"]) for k, _ in cases}), 18)
            rows = [dict(k, cpu=limit, par2=limit*2, status=0, rss_kib=32, counters={}) for k, _ in cases]
            row = next(r for r in rows if r["mode"] == "both")
            row.update(status=10, par2=1, schedule_checked=True,
                       counters={"Conflicts": 5, "Decisions": 123, "Propagations": 345,
                                 "Reductions": 0, "Deleted clauses": 0, "Eliminated variables": 0,
                                 "Learned clauses": 5, "Branch heap wins": 0, "Branch queue wins": 0,
                                 "Startup budget": 0, "Startup delay": 5000000})
            self.assertEqual(len(validated(stage, rows)[limit][0]), 18)
            row["counters"]["Startup budget"] = 250000
            with self.assertRaisesRegex(ValueError, "invalid startup budget"):
                validated(stage, rows)

    def test_gripper_check(self):
        cases = list(schedule("gripper-check"))
        self.assertEqual(len(cases), 90)
        self.assertEqual({k["family"] for k, _ in cases}, {"gripper"})
        self.assertEqual(len({pin for _, pin in cases}), 3)
        self.assertFalse({pin for _, pin in cases} & {pin for _, pin in schedule("gripper")})
        self.assertEqual(len({(k["host"], k["core"]) for k, _ in cases}), 18)
        rows = [dict(k, cpu=30, par2=60, status=0, rss_kib=32, counters={}) for k, _ in cases]
        self.assertEqual(len(validated("gripper-check", rows)[30][0]), 18)

    def test_focus_search(self):
        cases = list(schedule("focus-search"))
        self.assertEqual(len(cases), 162)
        self.assertEqual(len({(k["host"], k["core"]) for k, _ in cases}), 18)
        self.assertEqual({k["index"] for k, _ in cases}, {17, 29, 44, 67, 68, 126})
        self.assertEqual({k["mode"] for k, _ in cases},
                         {k["mode"] for k, _ in schedule("focus-transfer")})
        rows = [dict(k, cpu=10, par2=20, status=0, rss_kib=32, counters={}) for k, _ in cases]
        self.assertEqual(len(validated("focus-search", rows)[10][0]), 18)

    def test_focus_transfer(self):
        cases = list(schedule("focus-transfer"))
        self.assertEqual(len(cases), 306)
        families = {k["family"] for k, _ in cases}
        self.assertEqual(len(families), 17)
        self.assertNotIn("gripper", families)
        rows = [dict(k, cpu=15, par2=30, status=0, rss_kib=32, counters={}) for k, _ in cases]
        groups, _ = validated("focus-transfer", rows)[15]
        self.assertEqual(len(groups), 34)
        for group in groups.values():
            self.assertEqual(len({(r["host"], r["core"]) for r in group.values()}), 1)
            self.assertEqual(set(group), {"default", "heap-only", "adaptive", "saved", "triggers",
                                          "saved-triggers", "adaptive-focused", "periodic", "kissat"})

    def test_phase_controls(self):
        cases = list(schedule("phase-controls"))
        self.assertEqual(len(cases), 36)
        self.assertEqual({k["host"] for k, _ in cases}, {"local"})
        self.assertEqual({pin for _, pin in cases}, {pin for _, pin in schedule("gripper")})
        rows = [dict(k, cpu=40, par2=80, status=0, rss_kib=32, counters={}) for k, _ in cases]
        groups, _ = validated("phase-controls", rows)[40]
        self.assertEqual(len(groups), 6)
        for g in groups.values():
            self.assertEqual(set(g), {"default", "adaptive", "saved", "triggers", "saved-triggers", "adaptive-focused"})
            self.assertEqual(len({r["core"] for r in g.values()}), 1)

    def test_gripper(self):
        cases = list(schedule("gripper"))
        self.assertEqual(len(cases), 162)
        self.assertEqual({k["index"] for k, _ in cases}, {4})
        self.assertEqual(len({(k["host"], k["core"]) for k, _ in cases}), 18)
        rows = [dict(k, cpu=30, par2=60, status=0, rss_kib=32, counters={}) for k, _ in cases]
        row = next(r for r in rows if r["mode"] == "periodic")
        row.update(status=20, par2=2, proof_bytes=8, check_seconds=1,
                   counters={"Conflicts": 1025, "Decisions": 123, "Propagations": 345,
                             "Reductions": 1, "Deleted clauses": 0, "Eliminated variables": 0,
                             "Learned clauses": 1024, "Learned literals": 2048,
                             "Reused levels": 0, "Restarts": 5,
                             "Branch heap holds": 1, "Branch queue holds": 0})
        self.assertEqual(len(validated("gripper", rows)[30][0]), 18)
        row["counters"]["Branch queue holds"] = 1
        with self.assertRaisesRegex(ValueError, "invalid periodic holds"):
            validated("gripper", rows)

    def test_focused_order(self):
        cases = list(schedule("focused-order"))
        self.assertEqual(len(cases), 90)
        self.assertEqual({p for _, p in cases}, {p for _, p in schedule("branching")})
        self.assertFalse({k["seed"] for k, _ in cases} & {k["seed"] for k, _ in schedule("branching")})
        rows = [dict(k, cpu=30, par2=60, status=0, rss_kib=32, counters={}) for k, _ in cases]
        for group in validated("focused-order", rows)[30][0].values():
            self.assertEqual(set(group), {"adaptive", "adaptive-focused", "heap-only", "default", "kissat"})
            self.assertEqual(len({(r["host"], r["core"]) for r in group.values()}), 1)

    def test_branching(self):
        cases = list(schedule("branching"))
        self.assertEqual(len(cases), 90)
        self.assertEqual({p for _, p in cases}, {p for _, p in schedule("refute-repeat")})
        self.assertFalse({k["seed"] for k, _ in cases} & {k["seed"] for k, _ in schedule("refute-repeat")})
        rows = [dict(k, cpu=30, par2=60, status=0, rss_kib=32, counters={}) for k, _ in cases]
        row = next(r for r in rows if r["mode"] == "adaptive")
        row.update(status=20, par2=2, proof_bytes=8, check_seconds=1,
                   counters={"Conflicts": 5121, "Decisions": 123, "Propagations": 345,
                             "Reductions": 1, "Deleted clauses": 0, "Eliminated variables": 0,
                             "Learned clauses": 5120, "Branch heap wins": 1, "Branch queue wins": 1})
        self.assertEqual(len(validated("branching", rows)[30][0]), 18)
        row["counters"]["Learned clauses"] -= 1
        with self.assertRaisesRegex(ValueError, "invalid branching samples"):
            validated("branching", rows)

    def test_refute_repeat(self):
        from study import CONTROLS
        cases = list(schedule("refute-repeat"))
        self.assertEqual(len(cases), 90)
        self.assertEqual(CONTROLS["heap-thin-short"], CONTROLS["heap-only"] + CONTROLS["thin-short"][1:])
        self.assertEqual(len({(k["host"], k["core"]) for k, _ in cases}), 18)
        self.assertEqual(len({k["seed"] for k, _ in cases}), 6)
        self.assertFalse({k["seed"] for k, _ in schedule("refute")} & {k["seed"] for k, _ in cases})
        rows = [dict(k, cpu=30, par2=60, status=0, rss_kib=32, counters={}) for k, _ in cases]
        groups, _ = validated("refute-repeat", rows)[30]
        self.assertEqual(len(groups), 18)
        for group in groups.values():
            self.assertEqual(set(group), {"default", "thin-short", "heap-only", "heap-thin-short", "kissat"})
            self.assertEqual(len({(r["host"], r["core"]) for r in group.values()}), 1)

    def test_refute(self):
        cases = list(schedule("refute"))
        self.assertEqual(len(cases), 108)
        self.assertTrue({pin for _, pin in cases} < {pin for _, pin in schedule("proofs")})
        rows = [dict(k, cpu=30, par2=60, status=0, rss_kib=32, counters={}) for k, _ in cases]
        groups, _ = validated("refute", rows)[30]
        self.assertEqual(len(groups), 18)
        for group in groups.values():
            self.assertEqual(set(group), {"default", "thin", "short", "thin-short", "heap-only", "kissat"})
            self.assertEqual(len({(r["host"], r["core"]) for r in group.values()}), 1)
        rows[0].update(status=20, par2=1)
        with self.assertRaisesRegex(ValueError, "missing proof measurements"):
            validated("refute", rows)

    def test_jobshop_encoding(self):
        parallel = [[(0, 1)], [(1, 1)]]
        shared = [[(0, 1)], [(0, 1)]]
        serial = [[(0, 1), (1, 1)]]
        self.assertTrue(truth(*jobshop.encode(parallel, 1)))
        for jobs in (shared, serial):
            self.assertFalse(truth(*jobshop.encode(jobs, 1)))
            self.assertTrue(truth(*jobshop.encode(jobs, 2)))
            jobshop.verify_schedule(jobs, 2, {1: True, 5: True})
            with self.assertRaises(ValueError):
                jobshop.verify_schedule(jobs, 2, {1: True, 4: True})
            with self.assertRaises(ValueError):
                jobshop.verify_schedule(jobs, 2, {1: True, 6: True})
        self.assertFalse(truth(*jobshop.encode([[(0, 3)]], 2)))
        jobshop.verify_schedule(shared, 2, {2: True, 4: True})
        with self.assertRaises(ValueError):
            jobshop.verify_schedule(serial, 2, {2: True, 4: True})

    def test_jobshop_cost(self):
        cases = list(schedule("jobshop-cost"))
        self.assertEqual(len(cases), 72)
        self.assertEqual({pin for _, pin in cases}, {pin for _, pin in schedule("jobshop")})
        self.assertFalse({k["seed"] for k, _ in cases} & {k["seed"] for k, _ in schedule("jobshop")})
        rows = [dict(k, cpu=20, par2=40, status=0, rss_kib=32, counters={}) for k, _ in cases]
        groups, _ = validated("jobshop-cost", rows)[20]
        for group in groups.values():
            self.assertEqual(set(group), {"default", "no-pre", "no-pre-static", "kissat"})
        rows[0].update(status=20, par2=1)
        with self.assertRaisesRegex(ValueError, "missing proof measurements"):
            validated("jobshop-cost", rows)

    def test_jobshop_panel(self):
        cases = list(schedule("jobshop"))
        self.assertEqual(len(cases), 90)
        self.assertEqual(len({pin for _, pin in cases}), 9)
        rows = [dict(k, cpu=20, par2=40, status=0, rss_kib=32, counters={}) for k, _ in cases]
        groups, _ = validated("jobshop", rows)[20]
        self.assertEqual(len(groups), 18)
        row = next(r for r in rows if r["mode"] == "kissat")
        row.update(status=10, par2=1)
        with self.assertRaisesRegex(ValueError, "unchecked schedule"):
            validated("jobshop", rows)
        row.update(schedule_checked=True)
        validated("jobshop", rows)

    def test_calendar(self):
        cases = list(schedule("calendar"))
        used = {pin for stage in ("general", "proofs", "j30", "wide", "fresh", "baseline",
                                  "walk", "cost", "runtime", "focus", "final")
                for _, pin in schedule(stage)}
        self.assertEqual(len(cases), 90)
        self.assertEqual(len({pin for _, pin in cases}), 9)
        self.assertFalse(used.intersection(pin for _, pin in cases))
        self.assertEqual(len({(k["host"], k["core"]) for k, _ in cases}), 18)
        rows = [dict(k, cpu=60, par2=120, status=0, rss_kib=32, counters={}) for k, _ in cases]
        groups, _ = validated("calendar", rows)[60]
        for group in groups.values():
            self.assertEqual(set(group), {"default", "cover-paired", "cover-selective",
                                          "project-scheduling", "kissat"})
            self.assertEqual(len({(r["host"], r["core"]) for r in group.values()}), 1)

    def test_j30(self):
        rows = []
        for k, _ in schedule("j30"):
            counts = dict.fromkeys(("Conflicts", "Decisions", "Propagations", "Reductions",
                                    "Deleted clauses", "Eliminated variables", "Binary covers"), 2)
            if k["mode"] in ("cover-full", "cover-selective", "project-scheduling"):
                counts.update({"Closure calls": 1, "Closure checks": 256, "Closure removed": 1,
                               "Closure skipped": 0, "Binary minimize removed": 1})
            rows.append(dict(k, cpu=1, par2=1, status=10, rss_kib=32, counters=counts))
        self.assertEqual(len(rows), 98)
        groups, _ = validated("j30", rows)[45]
        self.assertEqual(len(groups), 14)
        for g in groups.values():
            self.assertEqual(len({(r["host"], r["core"]) for r in g.values()}), 1)
        for i in range(7):
            self.assertEqual({r["host"] for r in rows if r["index"] == i}, {"ai01", "ai02"})
        sample = project_sample(groups)
        self.assertEqual(len(sample), 14)
        self.assertEqual({k[1] for k in sample}, {"j3037_1", "j3037_9", "j3037_10"})
        row = next(r for r in rows if r["mode"] == "cover-full")
        row["counters"]["Closure skipped"] = 1
        with self.assertRaisesRegex(ValueError, "invalid scheduling closure counts"):
            validated("j30", rows)
        row["counters"]["Closure skipped"] = 0
        row["counters"]["Closure checks"] = 257
        with self.assertRaisesRegex(ValueError, "invalid scheduling closure counts"):
            validated("j30", rows)

    def test_endurance(self):
        cases = list(schedule("endurance"))
        self.assertEqual(len(cases), 72)
        self.assertEqual(len({pin for _, pin in cases}), 9)
        self.assertTrue({pin for _, pin in cases} < {pin for _, pin in schedule("breadth")})
        self.assertEqual({k["seed"] for k, _ in cases}, {977, 983})
        rows = [dict(k, cpu=120, par2=240, status=0, rss_kib=22, counters={},
                     profile="paired-modes" if k["mode"] == "mixed" else "default")
                for k, _ in cases]
        groups, _ = validated("endurance", rows)[120]
        self.assertEqual(len({(r["host"], r["core"]) for r in rows}), len(groups))
        for g in groups.values():
            self.assertEqual(set(g), {"default", "specialists", "mixed", "kissat"})
            self.assertEqual(len({(r["host"], r["core"]) for r in g.values()}), 1)
        next(r for r in rows if r["mode"] == "mixed")["profile"] = "default"
        with self.assertRaisesRegex(ValueError, "inconsistent selectors"):
            validated("endurance", rows)

    def test_closure(self):
        counts = dict.fromkeys(("Conflicts", "Decisions", "Propagations", "Reductions",
                                "Deleted clauses", "Eliminated variables", "Binary minimize removed"), 10)
        first = {pin for _, pin in schedule("closure")}
        second = {pin for _, pin in schedule("closure-repeat")}
        self.assertFalse(first & second)
        self.assertEqual((len(first), len(second)), (9, 18))
        self.assertEqual(second, {pin for _, pin in schedule("mixed")})
        for stage, seconds, pairs in (("closure", 20, 18), ("closure-repeat", 12, 36)):
            rows = []
            for k, _ in schedule(stage):
                metrics = counts.copy()
                if k["mode"] in ("closure", "mixed-closure"):
                    metrics.update({"Closure removed": 3, "Closure checks": 8})
                rows.append(dict(k, cpu=1, par2=1, status=10, rss_kib=22, counters=metrics,
                                 profile="paired-modes"))
            self.assertEqual(len(rows), pairs * 5)
            groups, _ = validated(stage, rows)[seconds]
            self.assertEqual(len(groups), pairs)
            for g in groups.values():
                self.assertEqual(len({(r["host"], r["core"]) for r in g.values()}), 1)
            row = next(r for r in rows if r["mode"] == "mixed-closure")
            row["profile"] = "factored"
            with self.assertRaisesRegex(ValueError, "inconsistent closure routes"):
                validated(stage, rows)
            row["profile"] = "paired-modes"
            row["counters"]["Closure removed"] = 9
            with self.assertRaisesRegex(ValueError, "invalid closure counts"):
                validated(stage, rows)

    def test_mixed_control(self):
        rows = []
        for key, _ in schedule("mixed"):
            row = dict(key, status=0, cpu=12, par2=24, rss_kib=22, counters={})
            if key["mode"] in ("specialists", "mixed"):
                row["profile"] = ("packing-sweep" if key["index"] in (6, 9) else
                                  "group-cover" if key["index"] in (4, 36, 37) else
                                  "default" if key["mode"] == "specialists" else "paired-modes")
            if key["index"] == 17 and key["mode"] in ("mixed", "cover-paired"):
                row.update(status=10, cpu=1, par2=1, counters=dict.fromkeys(
                    ("Conflicts", "Decisions", "Propagations", "Reductions",
                     "Deleted clauses", "Eliminated variables", "Binary covers"), 0))
            rows.append(row)
        self.assertEqual(len(rows), 180)
        groups, _ = validated("mixed", rows)[12]
        for g in groups.values():
            self.assertEqual(len({(r["host"], r["core"]) for r in g.values()}), 1)
        next(r for r in rows if r["mode"] == "mixed" and r["index"] == 17)["counters"]["Conflicts"] = 1
        with self.assertRaisesRegex(ValueError, "mixed search changed"):
            validated("mixed", rows)

    def test_implication_controls(self):
        first = {pin for _, pin in schedule("implications")}
        repeat = {pin for _, pin in schedule("crosscheck")}
        self.assertEqual((len(first), len(repeat)), (9, 18))
        self.assertTrue(first.isdisjoint(repeat))
        rows = [dict(k, cpu=20, par2=40, status=0, rss_kib=22, counters={})
                for k, _ in schedule("implications")]
        row = next(r for r in rows if r["mode"] == "cover-paired")
        row.update(status=10, cpu=.5, par2=.5, counters=dict.fromkeys(
            ("Conflicts", "Decisions", "Propagations", "Reductions",
             "Deleted clauses", "Eliminated variables"), 0))
        with self.assertRaisesRegex(ValueError, "missing binary covers"):
            validated("implications", rows)
        row["counters"]["Binary covers"] = 0
        validated("implications", rows)

    def test_specialist_panel(self):
        from specialists import cases, validate, LIMIT, PACKING, MODES, SEED
        panel = list(cases())
        pins = {c["sha256"] for _, _, c in panel}
        self.assertEqual(len(pins), 82)
        self.assertFalse(pins & {pin for s in ("baseline", "wide") for _, pin in schedule(s)})
        rows = [dict(pack=p, index=i, family=c["family"], sha256=c["sha256"],
                     seed=SEED, mode=m, choice=m if m != "specialists" else "default",
                     cpu=LIMIT, par2=2*LIMIT, status=0, rss_kib=22)
                for p, i, c in panel for m in (MODES if p == "fresh" else MODES + PACKING)]
        validate(rows)
        for bad in (rows[1:], rows + rows[:1], [dict(rows[0], choice="factored")]+rows[1:]):
            with self.assertRaises(ValueError):
                validate(bad)
        rows[0].update(status=10, par2=1.)
        rows[1].update(status=20, par2=1.)
        with self.assertRaises(ValueError):
            validate(rows)

    def test_picks(self):
        rows = [dict(k, cpu=60., par2=120., status=0, rss_kib=22, counters={},
                     profile="factored" if k["family"] == "pcmax" else "group-cover")
                for k, _ in schedule("picks")]
        groups, _ = validated("picks", rows)[60]
        self.assertEqual(len(groups), 12)
        self.assertEqual(len({(r["host"], r["core"]) for r in rows}), 12)
        next(r for r in rows if r["mode"] == "specialists")["profile"] = "default"
        with self.assertRaises(ValueError):
            validated("picks", rows)

    def test_combined_panel(self):
        def make(stage):
            return [dict(k, cpu=60., par2=120., status=0, rss_kib=22, counters={})
                    for k, _ in schedule(stage)]
        original, repeat = make("wide"), make("recheck")
        groups, modes = combined_panel(original, repeat)
        self.assertEqual(len(groups), 138)
        self.assertEqual(set(modes), {"default", "stable-conflicts", "diversify", "kissat"})
        for family, i, seed in groups:
            slots = {(r["host"], r["core"]) for r in repeat if r["index"] == i}
            self.assertEqual(len(slots), 2)
        for rows, verdict in ((original, 10), (repeat, 20)):
            next(r for r in rows if r["index"] == 0 and r["mode"] == "kissat").update(
                status=verdict, par2=1.)
        with self.assertRaises(ValueError):
            combined_panel(original, repeat)

    def test_fresh(self):
        from collections import Counter
        old = {pin for stage in ("baseline", "focus", "final") for _, pin in schedule(stage)}
        panel = list(schedule("fresh"))
        self.assertFalse(old & {pin for _, pin in panel})
        self.assertEqual(len(panel), 414)
        self.assertEqual(len({pin for _, pin in panel}), 69)
        self.assertEqual(set(Counter(r["family"] for r, _ in panel).values()), {18})
        rows = [dict(k, cpu=12., par2=24., rss_kib=100, status=0, counters={}) for k, _ in panel]
        self.assertEqual(len(validated("fresh", rows)[12][0]), 138)
        rows[0].update(status=10, par2=1.)
        with self.assertRaises(ValueError):
            validated("fresh", rows)

    def test_cdcl(self):
        counters = dict.fromkeys(("Conflicts", "Decisions", "Propagations", "Reductions",
                                  "Deleted clauses", "Eliminated variables"), 2)
        rows = [dict(k, cpu=1., par2=1., rss_kib=100, status=10, counters=counters.copy())
                for k, _ in schedule("cdcl")]
        self.assertEqual(len(rows), 90)
        self.assertEqual(len({r["gbd"] for r in rows}), 9)
        self.assertEqual(len({(r["host"], r["core"]) for r in rows}), 18)
        groups, _ = validated("cdcl", rows)[180]
        for group in groups.values():
            self.assertEqual(len({(r["host"], r["core"]) for r in group.values()}), 1)
        local = next(r for r in rows if r["mode"] == "watch-local")
        local["counters"]["Decisions"] += 1
        with self.assertRaises(ValueError):
            validated("cdcl", rows)
        local.update(status=0, par2=360, counters={})
        validated("cdcl", rows)
        rows.append(local)
        with self.assertRaises(ValueError):
            validated("cdcl", rows)

    def test_schedule(self):
        rows = [dict(k, cpu=.1, rss_kib=10, status=10, par2=1) for k, _ in schedule("baseline")]
        self.assertEqual(len(rows), 6480)
        self.assertEqual(len(validated("baseline", rows)[3][0]), 288)
        for bad in [rows[:-1], rows+[rows[0]], [dict(rows[0], status=20)]+rows[1:],
                    [dict(rows[0], status=0)]+rows[1:], [dict(rows[0], core=99)]+rows[1:]]:
            with self.assertRaises(ValueError):
                validated("baseline", bad)

    def test_excludes_both_test_seeds_and_kissat(self):
        groups = {("a", index, seed): {"default": {"par2": 3}, "other": {"par2": value},
                                       "kissat": {"par2": .1}}
                  for index, costs in enumerate([[1, 6], [1, 1]]) for seed, value in enumerate(costs)}
        fixed, result, _ = selections(groups, list(next(iter(groups.values()))))
        self.assertEqual(fixed, "other")
        for seed in (0, 1):
            group = result["a", 0, seed]
            self.assertEqual(group["loo-family"]["selected"], "other")
            self.assertEqual(group["oracle-formula"]["selected"], "default")
            self.assertEqual(group["oracle-run"]["selected"], ["other", "default"][seed])


if __name__ == "__main__":
    unittest.main()
