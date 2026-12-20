"""Matched proof-producing competition study on the managed Linux hosts."""
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import json
import lzma
import os
from pathlib import Path
import random
import shutil
import sys
import tempfile
from types import SimpleNamespace

from backbone_data import FAMILIES, generate
from corpus import dimacs
from competition import ROOT
from general_eval import trial
from suite_runner import parse_model_from_output
import jobshop
from long_eval import KISSAT, digest

WORK_PANELS = ("work-delay", "work-repeat")
KISSAT_CONTROLS = {
    "k-no-pre": ["--preprocess=0"],
    "k-no-factor": ["--factor=0"],
    "k-no-vivify": ["--vivify=0"],
    "k-focused": ["--stable=0"],
}
KISSAT_MODES = ("kissat", *KISSAT_CONTROLS)
SHOP_HOSTS = {"shop-ai01": "ai01", "shop-ai02": "ai02"}
TARGET_HOSTS = {"target-ai01": "ai01", "target-ai02": "ai02"}
TARGET_RUNS = {**TARGET_HOSTS, "target-reverse": "ai02"}
V3_MODES = ("v3", "v3-work")
GAP_PANELS = ("shop-gap", *SHOP_HOSTS)
KISSAT_STATS = ("tiles", "reasons", "grid", *GAP_PANELS, *WORK_PANELS)
STARTUP_PANELS = ("startup", "startup-repeat")
BUDGET_PANELS = ("budgets", "budget-repeat", *STARTUP_PANELS)
SHOP_PANELS = (*TARGET_RUNS, "shop-passes", *GAP_PANELS, *WORK_PANELS, "jobshop", "jobshop-cost", *BUDGET_PANELS)
BRANCH_PANELS = ("branching", "focused-order", "gripper-check")
FOCUS_PANELS = ("focus-transfer", "focus-search")
SHARED_PROOFS = (*FOCUS_PANELS, "phase-controls", "gripper", "proofs", "refute", "refute-repeat", *BRANCH_PANELS, *SHOP_PANELS, "adaptive-check")
PROOF_METRICS = ("block", "tiles", "grid", *SHARED_PROOFS)
GRIPPER_CHECK = "34c5cad486f50fee3235c9cab3d264e1af02c18389457ac27d69081a79a486a9"
STARTUP = "8cc6c04008f6e35eb5b0937bf5b2de5d7b156bbdbddc4a166860297a46fddad1"
BUDGETS = "9f640960e703ba6c565115a35a7c9423d7b3f7c94d7082501b88b8514425f7b6"
JOBSHOP = "7813f92e5bdae1b98d372b3b95ae4832a0beedef23c94e07ff75c81ad56ee537"
CALENDAR = "14a72cfed56f7b751320e68a70df6f43c5ee78533f3fa5b0b3f7c1f839132c4b"
PROOFS = "fbb9c453b51516caaf725213da9314a564f8d3843a1d3468d1fac14b80ecd926"
GENERAL = "58c3125f50b4db3618efb7849e0f1e8bb8347ca6b5e944ad0d901a12176dfeb2"
J30 = "a18dc545ebd95c9cd8fcfa77b4be08b38321f16fb40ba41e3cb1bef1abc5fd03"
BASE = "9b46a72c218929ec60bbb87a8386c1bbffe0b8dda28f2d4a6477339fdc139b97"
FRESH = "ff9627f409dd6b72d2269981c22e8c41a594b2fc32f3753a60f2a17b772773f7"
HOLDOUT = "c3d593de80a028fbe0ec97b3ddf5760b4966a8dbb92942f8edf73f41ec0eabd6"
FINAL = ("default", "jump110", "auto", "backbone", "kissat")
BROAD = tuple("""default structured coloring scheduling random neural adaptive auto timed
online scaled assignment race hybrid general general-hybrid horizon horizon-heap
heap-policy stall kissat""".split())
LONG = ("default", "horizon-heap", "kissat")


FIXED = {
    "jump90": ["default", "--chrono-levels=90"],
    "jump110": ["default", "--chrono-levels=110"],
    "jump-off": ["default", "--chrono-levels=4294967295"],
    "no-probe": ["default", "--no-probing"],
    "heap-no-probe": ["horizon-heap", "--no-probing"],
}
NATIVE = ("default", "compact", "dynamic", "horizon-heap", *FIXED)


CONTROLS = {
    **FIXED,
    "no-pre": ["default", "--preprocess-budget=0"],
    "no-pre-static": ["default", "--preprocess-budget=0", "--no-inprocess"],
    "short": ["default", "--short-clauses"],
    "thin": ["default", "--reduce-fraction=.25", "--reduce-increment=25"],
    "thin-short": ["default", "--short-clauses", "--reduce-fraction=.25", "--reduce-increment=25"],
    "work": ["default", "--work-preprocess"],
    "v3": ["default"],
    "v3-work": ["default", "--work-preprocess"],
    "work-no-sub": ["default", "--work-preprocess", "--no-subsumption"],
    "work-no-probe": ["default", "--work-preprocess", "--no-probing"],
    "deferred": ["default", "--deferred-preprocess"],
    "budget": ["default", "--adaptive-preprocess"],
    "both": ["default", "--adaptive-preprocess", "--adaptive-branch"],
    "saved": ["default", "--adaptive-branch", "--stable-saved-phases"],
    "triggers": ["default", "--adaptive-branch", "--stable-focused-restarts"],
    "saved-triggers": ["default", "--adaptive-branch", "--stable-saved-phases", "--stable-focused-restarts"],
    "periodic": ["default", "--periodic-branch", "--no-alternating"],
    "queue-only": ["default", "--vmtf", "--no-alternating"],
    "root-restart": ["default", "--adaptive-branch", "--no-alternating", "--no-reuse-trail"],
    "no-rephase": ["default", "--adaptive-branch", "--no-alternating", "--no-rephase"],
    "adaptive-focused": ["default", "--adaptive-branch", "--no-alternating"],
    "adaptive": ["default", "--adaptive-branch"],
    "heap-phases": ["horizon-heap", "--heap-after=0"],
    "heap-only": ["default", "--vsids", "--no-alternating"],
    "heap-thin-short": ["default", "--vsids", "--no-alternating", "--short-clauses",
                        "--reduce-fraction=.25", "--reduce-increment=25"],
    "closure": ["default", "--binary-closure"],
    "mixed-closure": ["mixed", "--binary-closure"],
    "cover-paired": ["paired-modes", "--binary-cover"],
    "cover-full": ["paired-modes", "--binary-cover", "--binary-closure"],
    "cover-selective": ["paired-modes", "--binary-cover", "--selective-closure"],
    "cover-stable": ["paired-modes", "--binary-cover", "--stable-conflicts"],
    "focused-stable": ["focused-averages", "--stable-conflicts"],
    "reason-off": ["default", "--reason-bump=off"],
    "reason-both": ["default", "--reason-bump=both"],
    "fused": ["default", "--vsids-rounding=fused"],
    "stable-conflicts": ["default", "--stable-conflicts"],
    "packing-static": ["packing", "--no-inprocess"],
    "sweep-only": ["watch-local", "--no-watch-cache"],
    "backbone-target": ["backbone", "--backbone-target"],
    "backbone-target-random": ["backbone-random", "--backbone-target"],
}
NEURAL = ("default", "backbone", "backbone-random")
TARGETS = NEURAL+("backbone-target", "backbone-target-random")
SPECIAL = NEURAL+("backbone-planted", "backbone-listcolor")


REPEAT = ("default", "backbone-target", "backbone-target-random")


FOCUS = "66159ba09e7779a0544373d8578a00682b7d0a1fce78419138e9860b515fbf06"
WALK = "f26944a7adb6c4f093ff09fdff5b0db95f0a949e87d7e163e48e53102fc700b2"
COST = "7a866f81fe0ff58395cc3d5986d9e462907f5932aa789b9be46cd57aa2f4992f"
RUNTIME = "9c078823213c7f485d52c773428b074d4de0c642bcd789265aadd9920d8cacd0"
COST_MODES = ("default", "witness", "walk-short", "walk-vector", "walk-table")
WALK_MODES = ("default", "witness", "walk-neural", "walk-future", "walk-progress",
              "walk-patience", "walk-evolved", "restart-neural", "restart-random", "kissat")
SPECIALIST = {"planted": "witness", "school": "timetable", "packing": "packing"}


CLASSIC = ("default", "decision-phase", "decision-branch", "decision-restart", "decision-net", "kissat")


PHASES = ("default", "decision-phase", "phase-transient", "phase-sparse", "watch-tight")


# Five historical misses and four controls from other families. One
# formula/seed per CPU, with all solvers on that same pinned CPU.
MISSES = (6, 9, 36, 47, 115)
CDCL_CASES = MISSES + (4, 15, 48, 59)
CDCL_MODES = ("default", "watch-local", "mode-tiers", "eager-prep", "kissat")


# Satisfiable Battleship cases and the whole SC23 school timetable family.
REPAIR_CASES = (1, 2, 4, 5, 114, 115, 116, 117, 118, 119)
REPAIR_OPTIONS = {"battleship": ["group-cover"],
                  "SC23_Timetable": ["default", "--stable-conflicts"]}


BLOCK_CASES = (6, 9)
SCHOOL_CASES = (115, 116)
SWITCH_CASES = (4, 15, 17, 29, 35, 36, 37, 43, 47, 48, 49, 51, 55, 59, 68, 70, 71, 115)
WIDE = "9d3d232cb908c0854eae03724f310ce0bdaa51cb872131f13879f5b7b4fec9d0"


# Descending total capped wall time on seed 757. Spread the longest
# four-mode blocks over all 18 cores and rotate by half a machine pool.
RECHECK_ORDER = (2, 3, 11, 15, 16, 17, 23, 24, 26, 27, 30, 31, 32, 33, 37, 38, 39, 40,
                 41, 45, 22, 36, 10, 0, 43, 42, 19, 18, 21, 13, 14, 44, 7, 20, 12, 9,
                 8, 5, 25, 35, 6, 29, 1, 28, 4, 34)


# Original specialist panel, frozen before the pair-resolution route.
PICKS = (0, 1, 10, 11, 22, 23)
# Nontrivial runs with variable search or restart outcomes on the wide panel.
AVERAGE_CASES = (0, 10, 13, 14, 16, 17, 21, 36, 45)


# Keep all modes on the same core per formula and seed.
MODE_CASES = (0, 8, 10, 14, 16, 17, 21, 36, 44)


CROSSCHECK = (4, 6, 9, 17, 29, 35, 36, 37, 48, 49, 51, 59, 66, 67, 68, 70, 71, 131)
PANELS = {
    "focus-search": (17, 29, 44, 67, 68, 126),
    "focus-transfer": tuple(i for i in range(18) if i != 7),  # general minus Gripper
    "shop-passes": (4, 6, 7),
    **{stage: (4, 6, 7) for stage in GAP_PANELS},
    **{stage: (4, 6) for stage in TARGET_RUNS},
    "work-delay": tuple(range(9)),
    "work-repeat": tuple(range(9)),
    "startup": tuple(range(9)),
    "startup-repeat": tuple(range(9)),
    "budgets": tuple(range(9)),
    "budget-repeat": tuple(range(9)),
    "adaptive-check": tuple(range(18)),
    "gripper-check": (0, 1, 2),
    "gripper": (4,),
    "phase-controls": (4,),
    "focused-order": (1, 2, 4),
    "branching": (1, 2, 4),
    "refute-repeat": (1, 2, 4),
    "refute": (0, 1, 2, 3, 4, 5, 7, 10, 11),
    "calendar": tuple(range(9)),
    "jobshop": tuple(range(9)),
    "jobshop-cost": tuple(range(9)),
    "proofs": tuple(range(12)),
    "general": tuple(range(18)),
    "j30": tuple(range(7)),
    "modes": MODE_CASES,
    "closure": MODE_CASES,
    "closure-repeat": CROSSCHECK,
    "scheduling": tuple(range(54, 60)),
    "crosscheck": CROSSCHECK,
    "mixed": CROSSCHECK,
    "breadth": tuple(range(69)),
    "endurance": (1, 15, 19, 22, 26, 32, 33, 54, 67),
    "implications": (5, 7, 8, 9, 10, 14, 16, 20, 21),
}


def design(stage):
    if stage in FOCUS_PANELS:
        modes = ("default", "heap-only", "adaptive", "saved", "triggers", "saved-triggers",
                 "adaptive-focused", "periodic", "kissat")
        if stage == "focus-search":
            return "baseline", BASE, [(10, (1531, 1543, 1549), modes)]
        return "general", GENERAL, [(15, (1481, 1483), modes)]
    if stage == "shop-passes":
        modes = ("default", "work", "work-no-sub", "work-no-probe")
        return "jobshop", JOBSHOP, [(20, (1571, 1579, 1583), modes)]
    if stage in TARGET_RUNS:
        # Include every BSAT timeout in the original shop-gap trial.
        return "jobshop", JOBSHOP, [(40, (1561, 1562, 1563), ("default", "work", *V3_MODES))]
    if stage in GAP_PANELS:
        modes = ("default", "work", *KISSAT_MODES)
        return "jobshop", JOBSHOP, [(20, tuple(range(1561, 1567)), modes)]
    if stage in WORK_PANELS:
        modes = ("default", "no-pre", "deferred", "work", "kissat")
        if stage == "work-repeat":
            return "jobshop", JOBSHOP, [(20, (1493, 1499), modes)]
        return "startup", STARTUP, [(20, (1511, 1523), modes)]
    if stage in STARTUP_PANELS:
        modes = ("default", "no-pre", "budget", "deferred", "kissat")
        if stage == "startup-repeat":
            return "jobshop", JOBSHOP, [(20, (1433, 1439), modes)]
        return stage, STARTUP, [(20, (1423, 1427), modes)]
    if stage in BUDGET_PANELS:
        modes = ("default", "no-pre", "budget", "both", "kissat")
        if stage == "budget-repeat":
            return "jobshop", JOBSHOP, [(20, (1321, 1327), modes)]
        return stage, BUDGETS, [(20, (1259, 1277), modes)]
    if stage == "adaptive-check":
        return "general", GENERAL, [(15, (1283,), ("default", "adaptive", "budget", "both", "kissat"))]
    if stage == "gripper-check":
        modes = ("default", "adaptive-focused", "periodic", "no-rephase", "kissat")
        return stage, GRIPPER_CHECK, [(30, tuple(range(1451, 1457)), modes)]
    if stage == "phase-controls":
        modes = ("default", "adaptive", "saved", "triggers", "saved-triggers", "adaptive-focused")
        return "proofs", PROOFS, [(40, tuple(range(1461, 1467)), modes)]
    if stage == "gripper":
        modes = ("default", "adaptive", "adaptive-focused", "heap-only", "queue-only",
                 "periodic", "root-restart", "no-rephase", "kissat")
        return "proofs", PROOFS, [(30, tuple(range(1401, 1419)), modes)]
    if stage == "focused-order":
        return "proofs", PROOFS, [(30, (1291, 1297, 1301, 1303, 1307, 1319),
                                   ("default", "heap-only", "adaptive-focused", "adaptive", "kissat"))]
    if stage == "branching":
        return "proofs", PROOFS, [(30, (1201, 1213, 1217, 1223, 1229, 1231),
                                   ("default", "heap-only", "heap-phases", "adaptive", "kissat"))]
    if stage == "refute-repeat":
        return "proofs", PROOFS, [(30, (1103, 1109, 1117, 1123, 1129, 1151),
                                   ("default", "heap-only", "thin-short", "heap-thin-short", "kissat"))]
    if stage == "refute":
        return "proofs", PROOFS, [(30, (1087, 1091), ("default", "short", "thin", "thin-short",
                                                       "heap-only", "kissat"))]
    if stage == "jobshop-cost":
        return "jobshop", JOBSHOP, [(20, (1181, 1187), ("default", "no-pre", "no-pre-static", "kissat"))]
    if stage in ("calendar", "jobshop"):
        modes = ("default", "cover-paired", "cover-selective", "project-scheduling", "kissat")
        if stage == "jobshop":
            return stage, JOBSHOP, [(20, (1093, 1097), modes)]
        return stage, CALENDAR, [(60, (1051, 1061), modes)]
    if stage == "proofs":
        return "proofs", PROOFS, [(90, (1049,), ("default", "kissat"))]
    if stage == "j30":
        return "j30", J30, [(45, (1033, 1039), ("default", "cover-paired", "cover-full",
                                               "cover-selective", "cover-stable",
                                               "project-scheduling", "kissat"))]
    if stage == "general":
        return "general", GENERAL, [(180, (1019,), ("default", "mixed", "kissat"))]
    if stage in ("closure", "closure-repeat"):
        modes = ("default", "closure", "mixed", "mixed-closure", "kissat")
        if stage == "closure":
            return "wide", WIDE, [(20, (991, 997), modes)]
        return "baseline", BASE, [(12, (1009, 1013), modes)]
    if stage == "endurance":
        return "fresh", FRESH, [(120, (977, 983), ("default", "specialists", "mixed", "kissat"))]
    if stage == "breadth":
        return "fresh", FRESH, [(6, (967, 971), ("default", "specialists", "mixed", "kissat"))]
    if stage == "mixed":
        return "baseline", BASE, [(12, (947, 953), ("default", "specialists", "cover-paired",
                                                    "mixed", "kissat"))]
    if stage == "scheduling":
        return "baseline", BASE, [(45, (929, 937, 941), ("default", "cover-paired", "kissat"))]
    if stage == "crosscheck":
        return "baseline", BASE, [(12, (911, 919), ("default", "binary-cover", "paired-modes",
                                                    "cover-paired", "kissat"))]
    if stage == "implications":
        return "wide", WIDE, [(20, (887, 907), ("default", "binary-cover", "paired-modes",
                                               "cover-paired", "kissat"))]
    if stage == "modes":
        return "wide", WIDE, [(25, (877, 881), ("default", "search-clock", "paired-modes", "kissat"))]
    if stage == "grid":
        return "baseline", BASE, [(6, (857, 859), ("default", "pair-resolution", "kissat"))]
    if stage == "averages":
        return "wide", WIDE, [(30, (839, 853), ("default", "stable-conflicts",
                                               "focused-averages", "focused-stable"))]
    if stage == "reasons":
        return "baseline", BASE, [(15, (821, 823), ("default", "reason-off", "reason-both", "kissat"))]
    if stage == "picks":
        return "wide", WIDE, [(60, (797, 809), ("default", "specialists"))]
    if stage == "recheck":
        return "wide", WIDE, [(60, (761, 769), ("default", "stable-conflicts", "diversify", "kissat"))]
    if stage == "tiles":
        return "baseline", BASE, [(150, (743, 751), ("default", "packing-static", "packing-vsids", "kissat"))]
    if stage == "switch":
        return "baseline", BASE, [(10, (733, 739), ("default", "fused", "stable-conflicts",
                                                   "fused-stable", "diversify"))]
    if stage == "wide":
        # The only fixed alternative to recover any misses in the switch screen.
        return "wide", WIDE, [(60, (757,), ("default", "stable-conflicts", "diversify", "kissat"))]
    if stage == "school":
        return "baseline", BASE, [(180, (601, 607), ("default", "stable-conflicts", "kissat"))]
    if stage == "block":
        return "baseline", BASE, [(150, (641, 643), ("default", "packing", "packing-static", "kissat"))]
    if stage == "repair":
        return "baseline", BASE, [(60, (601, 607), ("default", "family-policy", "kissat"))]
    if stage == "fresh":
        return "fresh", FRESH, [(12, (613, 617), ("default", "watch-local", "sweep-only"))]
    if stage == "cdcl":
        return "baseline", BASE, [(180, (601, 607), CDCL_MODES)]
    if stage == "extended":
        return "baseline", BASE, [(30, (587, 593), ("default", "decision-hold", "decision-net", "decision-phase"))]
    if stage == "phases":
        return "baseline", BASE, [(4, (571, 577), PHASES)]
    if stage == "classic":
        return "baseline", BASE, [(5, (557,), CLASSIC),
                                  (30, (563, 569), ("default", "decision-phase", "kissat"))]
    if stage == "cost":
        return "cost", COST, [(.25, (433, 439), COST_MODES)]
    if stage == "runtime":
        return "runtime", RUNTIME, [(1, (443, 449, 457), (*COST_MODES, "walk-future", "walk-time", "kissat"))]
    if stage == "walk":
        return "walk", WALK, [(2, (347, 349), WALK_MODES)]
    if stage == "route":
        return "focus", FOCUS, [(2, (353, 359), ("default", "specialist", "router", "router-rules", "kissat"))]
    if stage == "focus":
        return "focus", FOCUS, [(8, (317, 331), ("default", "lean", "specialist", "kissat"))]
    if stage == "baseline":
        return "baseline", BASE, [(3, (211, 223), BROAD), (90, (227,), LONG)]
    if stage == "final":
        return "final", HOLDOUT, [(60, (269, 271), FINAL)]
    if stage == "native":
        return "baseline", BASE, [(5, (229, 233), NATIVE)]
    if stage == "neural":
        return "baseline", BASE, [(10, (239, 241), NEURAL), (300, (251,), NEURAL)]
    if stage == "graphs":
        return "baseline", BASE, [(10, (277, 281), SPECIAL)]
    if stage == "repeat":
        return None, None, [(5, (307, 311), REPEAT)]
    if stage == "transfer":
        return "baseline", BASE, [(10, (307, 311), REPEAT)]
    if stage == "target":
        return None, None, [(5, (283, 293), TARGETS)]
    if stage == "large":
        return None, None, [(5, (277, 281), SPECIAL)]
    if stage == "special":
        return None, None, [(5, (257, 263), SPECIAL)]
    raise ValueError(stage)


def special_input(i):
    if i >= 96:
        n = (3000, 4500, 6000, 7500)[i % 4]
        offset = 50000 if i >= 192 else 40000 if i >= 144 else 30000
        return dimacs(n, generate("planted", offset+i, n)).encode()
    family = FAMILIES[i % 2]
    n = (180, 240, 300, 360)[(i//2) % 4]
    return dimacs(n, generate(family, 20000+i, n)).encode()


def classic_long(i):
    return i//18 == (5*(i%18)+3) % 8


def schedule(stage, root=ROOT):
    pack, pin, rounds = design(stage)
    start = 0
    if not pack:
        pins = ROOT/"ai/results/study-generated.sha256"
        if digest(pins) != "ba20962d0410fcbfdbe8527d571c4d2ab011a39b11c23cec6e761676901e8851":
            raise ValueError("generated pack mismatch")
        hashes = [line.split()[0] for line in pins.read_text().splitlines()]
        start, count = {"large": (96, 48), "target": (144, 48),
                        "special": (0, 96), "repeat": (192, 192)}[stage]
        cases = [dict(family="planted" if start else FAMILIES[i % 2], gbd=f"generated-{i}",
                      sha256=hashes[i]) for i in range(start, start+count)]
    else:
        cases = archive_cases(root, pack, pin)
    for seconds, seeds, modes in rounds:
        for i, case in enumerate(cases, start):
            if stage == "graphs" and case["family"] not in ("clqcolor", "fclqcolor", "grid", "frb"):
                continue
            # Two long cases on each core, rotating through the size strata.
            if stage == "neural" and seconds == 300 and (i%18+i//18) % 4:
                continue
            # Alternate size ranks across families, three cases from each.
            if stage == "phases" and (i//6+i) % 2:
                continue
            # One long case per pinned core, chosen without consulting outcomes.
            if stage == "classic" and seconds == 30 and not classic_long(i):
                continue
            slot = i*7 % 18
            host, core = ("ai01", slot+1) if slot < 7 else ("ai02", slot-6)
            if stage in PANELS:
                if i not in PANELS[stage]:
                    continue
            elif stage == "grid":
                if case["family"] != "grid":
                    continue
            elif stage == "averages":
                if i not in AVERAGE_CASES:
                    continue
            elif stage == "picks":
                if i not in PICKS:
                    continue
            elif stage in ("switch", "reasons"):
                if i not in SWITCH_CASES:
                    continue
            elif stage == "school":
                if i not in SCHOOL_CASES:
                    continue
            elif stage in ("block", "tiles"):
                if i not in BLOCK_CASES:
                    continue
            elif stage == "repair":
                if i not in REPAIR_CASES:
                    continue
            elif stage == "cdcl":
                if i not in CDCL_CASES:
                    continue
            elif stage == "extended":
                # Rotate size ranks by family, excluding the classic long panel.
                family = i//6
                pick = family*6 + family%6
                if classic_long(pick):
                    pick = family*6 + (family+1)%6
                if i != pick:
                    continue
                host, core = "ai02", 1 + family%11
            elif stage not in ("recheck", "wide", "fresh", "baseline", "classic", "phases", "neural", "final", "focus", "walk", "route", "cost", "runtime"):
                host, core = "local", (i if pack else i+i//8) % 8
            for seed in seeds:
                if stage in TARGET_RUNS:
                    host = TARGET_RUNS[stage]
                    core = 1 + len(seeds)*PANELS[stage].index(i) + seeds.index(seed)
                elif stage in SHOP_HOSTS:
                    # Repeat the same blocks in the same order on six physical cores per host.
                    host, core = SHOP_HOSTS[stage], 1 + seeds.index(seed)
                elif stage in ("phase-controls", "shop-passes"):
                    host, core = "local", seeds.index(seed) % 3
                elif stage == "proofs":
                    host, core = ("ai01", "ai02")[i % 2], i//2 + 1
                elif stage == "j30":
                    # One seed per host per formula, alternating which host starts.
                    host, core = ("ai01", "ai02")[(i + seeds.index(seed)) % 2], i + 1
                elif stage in PANELS:
                    panel = PANELS[stage]
                    slot = (panel.index(i) + (18//len(seeds))*seeds.index(seed)) % 18
                    host, core = ("ai01", slot+1) if slot < 7 else ("ai02", slot-6)
                elif stage == "grid":
                    host, core = ("ai01", "ai02")[seeds.index(seed)], 1 + i % 6
                elif stage == "averages":
                    slot = AVERAGE_CASES.index(i) + len(AVERAGE_CASES)*seeds.index(seed)
                    host, core = ("ai01", slot+1) if slot < 7 else ("ai02", slot-6)
                elif stage == "picks":
                    host = ("ai01", "ai02")[(PICKS.index(i)+seeds.index(seed)) % 2]
                    core = 1 + PICKS.index(i)
                elif stage == "recheck":
                    slot = (RECHECK_ORDER.index(i) + 9*seeds.index(seed)) % 18
                    host, core = ("ai01", slot+1) if slot < 7 else ("ai02", slot-6)
                elif stage in ("switch", "reasons"):
                    slot = (SWITCH_CASES.index(i) + 7*seeds.index(seed)) % 18
                    host, core = ("ai01", slot+1) if slot < 7 else ("ai02", slot-6)
                elif stage == "repair":
                    slot = (REPAIR_CASES.index(i) + len(REPAIR_CASES)*seeds.index(seed)) % 18
                    host, core = ("ai01", slot+1) if slot < 7 else ("ai02", slot-6)
                elif stage == "cdcl":
                    slot = CDCL_CASES.index(i) + len(CDCL_CASES)*seeds.index(seed)
                    host, core = ("ai01", slot+1) if slot < 7 else ("ai02", slot-6)
                order = list(modes)
                random.Random(f"{i}/{seed}").shuffle(order)
                if stage == "target-reverse":
                    order.reverse()
                for mode in order:
                    if stage == "school":
                        which = SCHOOL_CASES.index(i)
                        host = ("ai01", "ai02")[(which + seeds.index(seed)) % 2]
                        core = 1 + 3*which + (modes.index(mode)+seeds.index(seed)) % 3
                    elif stage in ("block", "tiles"):
                        # Same machine per formula/seed. Rotate three BSAT
                        # cores per puzzle. Share the seventh for Kissat.
                        host = ("ai01", "ai02")[(BLOCK_CASES.index(i)+seeds.index(seed)) % 2]
                        core = 7 if mode == "kissat" else (
                            1 + 3*BLOCK_CASES.index(i) + (modes.index(mode)+seeds.index(seed)) % 3)
                    yield dict(host=host, core=core, index=i, family=case["family"], gbd=case["gbd"],
                               seconds=seconds, seed=seed, mode=mode), case["sha256"]


def archive_cases(root, pack, pin):
    path = root/pack/"manifest.json"
    if not path.exists() and root == ROOT:
        path = ROOT/f"ai/results/study-{pack}.json"
    if digest(path) != pin:
        raise ValueError("pack mismatch")
    cases = json.loads(path.read_text())
    if pack == "focus":
        for case in cases:
            case["gbd"] = case["name"].removesuffix(".cnf.xz")
    return cases


def worker(job):
    run, root, pack, core, tasks, stage = job
    if tasks[0][0]["host"] != "local":
        os.sched_setaffinity(0, {core})
    cfg = SimpleNamespace(solver=root/"bin/bsat", kissat=KISSAT, checker=root/"checker",
                          profiles=CONTROLS, check_timeout=900, kissat_stats=stage in KISSAT_STATS,
                          kissat_options=KISSAT_CONTROLS)
    errors = 0
    known = {}
    with (run/f"core-{core}.jsonl").open("x") as out, tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"input.cnf"
        last = None
        for key, pin in tasks:
            gbd = key["gbd"]
            if last != gbd:
                if pack:
                    src = root/pack/(gbd+".cnf.xz")
                    if digest(src) != pin:
                        raise ValueError(src)
                    with lzma.open(src) as f, path.open("wb") as dest:
                        shutil.copyfileobj(f, dest)
                else:
                    path.write_bytes(special_input(key["index"]))
                    if digest(path) != pin:
                        raise ValueError(gbd)
                last = gbd
            cfg.seconds = key["seconds"]
            if stage in TARGET_RUNS:
                cfg.solver = root/"bin"/("bsat_v3" if key["mode"] in V3_MODES else "bsat")
            if stage == "repair":
                cfg.profiles = {"family-policy": REPAIR_OPTIONS[key["family"]]}
            if pack == "focus":
                cfg.profiles = {"specialist": [SPECIALIST[key["family"]]]}
            try:
                if pack == "cost":
                    # Three independent process launches at the same seed.
                    # Always verify each result before selecting the median.
                    runs = [trial(cfg, path, key["seed"], key["mode"]) for _ in range(3)]
                    if len({r["status"] for r in runs if r["status"]}) > 1:
                        raise ValueError("inconsistent repeated answers")
                    row = dict(sorted(runs, key=lambda r: r["par2"])[1])
                    row["samples"] = [[r["par2"], r["status"], r["cpu"], r["rss_kib"]] for r in runs]
                else:
                    row = trial(cfg, path, key["seed"], key["mode"])
                    if pack in ("jobshop", "budgets", "startup") and row["status"] == 10:
                        model = parse_model_from_output(path.with_suffix(".out").read_text())
                        jobshop.verify_schedule(*jobshop.project(key["index"], pack), model)
                        row["schedule_checked"] = True
            except Exception as err:
                print("failed", key, repr(err), flush=True)
                errors += 1
                continue
            if key["mode"].startswith("backbone"):
                for line in path.with_suffix(".out").read_text().splitlines():
                    if line.startswith("c backbone-event "):
                        _, _, count, selected, changed, elapsed = line.split()
                        row.update(scored=int(count), phase=int(selected), changed=int(changed),
                                   advice=float(elapsed))
            if key["mode"] == "family-policy":
                row["options"] = cfg.profiles["family-policy"]
                for line in path.with_suffix(".out").read_text().splitlines():
                    if line.startswith("c Group cover "):
                        row["moves"] = int(line.split(":")[1].split()[0])
                        row["direct"] = line.endswith(" solved")
            if key["mode"] == "specialist":
                profile = SPECIALIST[key["family"]]
                row["profile"] = profile
                for line in path.with_suffix(".out").read_text().splitlines():
                    if line.startswith("c "+profile.title()+" "):
                        row["moves"] = int(line.split(":")[1].split()[0])
                        row["direct"] = line.endswith(" solved")
            if pack in ("walk", "runtime") or key["mode"] in ("router", "router-rules", "specialists", "mixed", "mixed-closure"):
                for line in path.with_suffix(".out").read_text().splitlines():
                    if line.startswith("c time-choice "):
                        row["action"] = line.split()[2]
                    if line.startswith("c route "):
                        row["profile"] = line.split()[-1]
                    elif line.startswith("c restart-advice "):
                        row.setdefault("restarts", []).append(list(map(int, line.split()[2:])))
                    elif line.startswith("c Walk windows "):
                        row["cut"] = bool(int(line.split()[-2]))
                    elif line.startswith(("c Witness ", "c Packing ", "c Timetable ", "c Group cover ")):
                        row["moves"] = int(line.split(":")[1].split()[0])
                        row["direct"] = line.endswith(" solved")
            if key["mode"] in KISSAT_CONTROLS:
                row["options"] = KISSAT_CONTROLS[key["mode"]]
            if cfg.kissat_stats and key["mode"] in KISSAT_MODES:
                counters = {}
                for line in path.with_suffix(".out").read_text().splitlines():
                    label, sep, value = line.partition(":")
                    if sep and label in ("c conflicts", "c decisions", "c propagations", "c factored",
                                         "c eliminated", "c substituted", "c vivified"):
                        counters[label[2:].capitalize()] = int(value.split()[0])
                row["counters"] = counters
            if stage in PROOF_METRICS and row["status"] == 20:
                row["proof_bytes"] = path.with_suffix(".drat").stat().st_size
                row["check_seconds"] = cfg.last_check_seconds
                if stage in (*SHOP_HOSTS, *TARGET_RUNS):
                    row["proof_sha256"] = digest(path.with_suffix(".drat"))
            if stage in ("cdcl", "fresh", "block", "school", "switch", "wide", "recheck", "picks", "reasons", "averages", "tiles", "grid", *PANELS) and key["mode"] not in KISSAT_MODES:
                counters = {}
                for line in path.with_suffix(".out").read_text().splitlines():
                    label, sep, value = line.partition(":")
                    if sep and label.strip() in ("c Conflicts", "c Decisions", "c Propagations",
                            "c Deleted clauses", "c Eliminated variables", "c Factoring variables", "c Reductions",
                            "c Startup conflicts", "c Periodic passes", "c First pass conflicts",
                            "c Startup budget", "c Startup delay",
                            "c Branch heap holds", "c Branch queue holds",
                            "c Restarts", "c Reused levels", "c Learned literals",
                            "c Branch heap wins", "c Branch queue wins", "c Learned clauses",
                            "c Stall restarts", "c Pair resolvents", "c Binary covers",
                            "c Closure checks", "c Closure removed", "c Binary minimize removed",
                            "c Closure skipped", "c Closure calls"):
                        counters[label[2:].strip()] = int(value)
                row["counters"] = counters
            if key["mode"].startswith(("decision-", "phase-")):
                for line in path.with_suffix(".out").read_text().splitlines():
                    if line.startswith("c decision-point "):
                        fields = line.split()
                        point = list(map(int, fields[2:7]))
                        row.setdefault("point", point)
                        if key["mode"] == "phase-sparse":
                            row.setdefault("flips", []).append(point[0])
            if key["mode"] == "dynamic":
                for line in path.with_suffix(".out").read_text().splitlines():
                    if line.startswith("c Dynamic windows"):
                        row["picks"] = list(map(int, line.split()[-4:]))
            status = row["status"]
            if status and known.setdefault(gbd, status) != status:
                raise ValueError(("disagreement", key))
            print(json.dumps(dict(key, **row)), file=out, flush=True)
    return errors


def run(host, folder, stage, root=ROOT):
    if digest(root/"drat-trim.c") != "d834b649f437e091597f5347f259b9f681087f89ca0844d0cee250a1a1a0c2ee":
        raise ValueError("checker source mismatch")
    if design(stage)[0] and not (root/design(stage)[0]/"manifest.json").exists():
        raise ValueError("missing input pack")
    jobs = defaultdict(list)
    for key, pin in schedule(stage, root):
        if key["host"] == host:
            jobs[key["core"]].append((key, pin))
    if not jobs:
        raise ValueError(host)
    machine = dict(host=host, platform=os.uname().machine, solver=digest(root/"bin/bsat"),
                   checker=digest(root/"checker"), kissat=digest(KISSAT) if host != "local" else None)
    if stage in TARGET_RUNS:
        machine["solver_v3"] = digest(root/"bin/bsat_v3")
    (folder/"machine.json").write_text(json.dumps(machine)+"\n")
    print(stage, host, sum(map(len, jobs.values())), "trials", flush=True)
    pack = design(stage)[0]
    with ProcessPoolExecutor(len(jobs)) as pool:
        errors = sum(pool.map(worker, [(folder, root, pack, c, tasks, stage) for c, tasks in jobs.items()]))
    if errors:
        raise ValueError(f"{errors} unverified trials")
    print("completed", stage, host)


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]) if len(sys.argv) > 4 else ROOT)
