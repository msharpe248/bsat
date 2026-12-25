"""Reconstruct a previous control in a new directory and check its source identity."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

from fetch import digest
from holdout import require
from run import LOGIC, source_digest


def restore(text, start, end, original=""):
    i = text.index(start)
    return text[:i] + original + text[text.index(end, i):]


def copy_sources(folder):
    for part in ("logic/src", "logic/include", "competition/c/src", "competition/c/include",
                 "competition/c/ai/models"):
        shutil.copytree(LOGIC.parent / part, folder / part)
    for part in ("logic/Makefile", "competition/c/Makefile", "competition/c/VERSION",
                 "competition/c/ai/walk_table.h"):
        shutil.copyfile(LOGIC.parent / part, folder / part)


def build(folder, prefix):
    folder.mkdir()
    copy_sources(folder)
    lower = folder / "logic/src/lower.c"
    solver = folder / "logic/src/solve.c"
    if "int **original" in lower.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/translation_control.patch"],
                       cwd=folder, check=True)
    if prefix == "translation":
        from order_pair import SOURCE
        require(source_digest(folder) == SOURCE, "changed translation control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "strict_order" in (lower.parent / "smt/session.h").read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/order_control.patch"],
                       cwd=folder, check=True)
    if prefix == "order":
        from channel_pair import SOURCE
        require(source_digest(folder) == SOURCE, "changed order control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "output_channel" in (lower.parent / "smt/reader.h").read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/channel_control.patch"],
                       cwd=folder, check=True)
    if prefix == "channel":
        from namespace_pair import SOURCE
        require(source_digest(folder) == SOURCE, "changed channel control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "name_table sorts;" in (lower.parent / "smt/session.h").read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/namespace_control.patch"],
                       cwd=folder, check=True)
    if prefix == "namespace":
        from info_pair import SOURCE
        require(source_digest(folder) == SOURCE, "changed namespace control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "level_blocks" in (lower.parent / "smt/session.h").read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/info_control.patch"],
                       cwd=folder, check=True)
    if prefix == "info":
        from assertion_pair import SOURCE
        require(source_digest(folder) == SOURCE, "changed solver information control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "produce_assertions" in (lower.parent / "smt/session.h").read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/assertion_control.patch"],
                       cwd=folder, check=True)
    if prefix == "assertions":
        from assignment_pair import SOURCE
        require(source_digest(folder) == SOURCE, "changed assertion control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "boolean_label" in (lower.parent / "smt/session.h").read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/assignment_control.patch"],
                       cwd=folder, check=True)
    if prefix == "assignments":
        from model_label_pair import SOURCE
        require(source_digest(folder) == SOURCE, "changed assignment control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "first_label" in (lower.parent / "smt/session.h").read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/model_label_control.patch"],
                       cwd=folder, check=True)
    if prefix == "model-labels":
        from command_pair import SOURCE
        require(source_digest(folder) == SOURCE, "changed model label control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "REUSE_LABELS" in (lower.parent / "smt/session.h").read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/command_control.patch"],
                       cwd=folder, check=True)
    if prefix == "command-labels":
        from inline_pair import SOURCE
        require(source_digest(folder) == SOURCE, "changed command label control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "name_table globals, locals" in (lower.parent / "smt/session.h").read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/inline_control.patch"],
                       cwd=folder, check=True)
    if prefix == "inline":
        from shift_pair import SOURCE
        require(source_digest(folder) == SOURCE, "changed inline control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "static bool forced_shift_conflict(" in solver.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/forced_shift_control.patch"],
                       cwd=folder, check=True)
    if prefix == "forced-shift":
        from division_pair import SOURCE
        require(source_digest(folder) == SOURCE, "changed forced shift control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "static bool divisor_guards(" in lower.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/division_control.patch"],
                       cwd=folder, check=True)
    if prefix == "division":
        from label_recheck import SOURCE
        require(source_digest(folder) == SOURCE, "changed division control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "expand_let_names" in (lower.parent / "smt/session.h").read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/labels_control.patch"],
                       cwd=folder, check=True)
    if prefix == "labels":
        from release import FIFTH
        require(source_digest(folder) == FIFTH["sources"], "changed fifth control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "static bool reflected_change(" in lower.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/gray_control.patch"],
                       cwd=folder, check=True)
    if prefix == "gray":
        from gray_profile import BASE
        require(source_digest(folder) == BASE, "changed Gray control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "static void mark_priority_chains(" in lower.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/priority_control.patch"],
                       cwd=folder, check=True)
    if prefix == "priority":
        from release import FOURTH
        BASE = FOURTH["sources"]
        require(source_digest(folder) == BASE, "changed priority control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "bool bl_unit_conflict(" in solver.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/unit_control.patch"],
                       cwd=folder, check=True)
    if prefix == "units":
        from unit_study import BASE
        require(source_digest(folder) == BASE, "changed unit control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "Lean DIMACS reservations are best effort." in (folder / "competition/c/src/solver.c").read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/replay_control.patch"],
                       cwd=folder, check=True)
    if prefix == "replay":
        from replay_study import BASE
        require(source_digest(folder) == BASE, "changed replay control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "bool solver_import_checked_rows(" in (folder / "competition/c/src/query_state.h").read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/submission_control.patch"],
                       cwd=folder, check=True)
    if prefix == "submission":
        from submission_study import BASE
        require(source_digest(folder) == BASE, "changed submission control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "bool solver_reserve_variables(" in (folder / "competition/c/src/query_state.h").read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/variable_control.patch"],
                       cwd=folder, check=True)
    if prefix == "variables":
        from variable_study import BASE
        require(source_digest(folder) == BASE, "changed variable control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if prefix == "import":
        from arena_retry import BASE
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/import_control.patch"],
                       cwd=folder, check=True)
        require(source_digest(folder) == BASE, "changed import control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "bsat_take_clauses3(" in solver.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/arena_control.patch"],
                       cwd=folder, check=True)
    if prefix == "arena":
        from arena_study import BASE
        require(source_digest(folder) == BASE, "changed arena control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "fresh->defer_watches" in (folder / "competition/c/src/query_state.c").read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/growth_control.patch"],
                       cwd=folder, check=True)
    if prefix == "growth":
        from growth_study import BASE
        require(source_digest(folder) == BASE, "changed growth control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "bsat_load_clauses3(" in solver.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/watch_control.patch"],
                       cwd=folder, check=True)
    if prefix == "watch":
        from watch_study import BASE
        require(source_digest(folder) == BASE, "changed watch control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "static int reversed_literal(" in solver.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/eventlog_control.patch"],
                       cwd=folder, check=True)
    if prefix == "eventlog":
        from eventlog_profile import BASE
        require(source_digest(folder) == BASE, "changed eventlog control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "static bool assert_equation(" in lower.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/calysto_control.patch"],
                       cwd=folder, check=True)
    if prefix == "calysto":
        from release import THIRD
        require(source_digest(folder) == THIRD["sources"], "changed Calysto control")
        subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True)
        return
    if "static bool counter_pairs(" in lower.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/border_control.patch"],
                       cwd=folder, check=True)
    if prefix == "border":
        from word_study import LOAD
        require(source_digest(folder) == LOAD, "changed border control")
        subprocess.run(["make", "-C", folder / "logic", "smt"], check=True)
        return
    if "BSAT_NO_SHRINK" in solver.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/load_control.patch"],
                       cwd=folder, check=True)
    if prefix == "load":
        from word_study import RESIDUAL
        require(source_digest(folder) == RESIDUAL, "changed load control")
        subprocess.run(["make", "-C", folder / "logic", "smt"], check=True)
        return
    if "static bool bind_equations(" in lower.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/residual_control.patch"],
                       cwd=folder, check=True)
    if prefix == "residual":
        from word_study import LOOPS
        require(source_digest(folder) == LOOPS, "changed residual control")
        subprocess.run(["make", "-C", folder / "logic", "smt"], check=True)
        return
    if "static unsigned magnitude_width(" in lower.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/loops_control.patch"],
                       cwd=folder, check=True)
    if prefix == "loops":
        from word_study import GATES
        require(source_digest(folder) == GATES, "changed loops control")
        subprocess.run(["make", "-C", folder / "logic", "smt"], check=True)
        return
    if "static bool control_conflict(" in lower.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/gates_control.patch"],
                       cwd=folder, check=True)
    if prefix == "gates":
        from word_study import OVERFLOW
        require(source_digest(folder) == OVERFLOW, "changed gates control")
        subprocess.run(["make", "-C", folder / "logic", "smt"], check=True)
        return
    if "static bool product_bound(" in lower.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/overflow_control.patch"],
                       cwd=folder, check=True)
    if prefix == "overflow":
        from word_study import WORDS
        require(source_digest(folder) == WORDS, "changed overflow control")
        subprocess.run(["make", "-C", folder / "logic", "smt"], check=True)
        return
    if "static bool collect_product(" in lower.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/words_control.patch"],
                       cwd=folder, check=True)
    if prefix == "words":
        from word_study import BASE
        require(source_digest(folder) == BASE, "changed word control")
        subprocess.run(["make", "-C", folder / "logic", "smt"], check=True)
        return
    if "static bool mask_conflict(" in lower.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/clique_control.patch"],
                       cwd=folder, check=True)
    if prefix == "mask":
        from mask_profile import BASE
        require(source_digest(folder) == BASE, "changed mask control")
        subprocess.run(["make", "-C", folder / "logic", "smt"], check=True)
        return
    if "static bool mask_model(" in solver.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/mask_control.patch"],
                       cwd=folder, check=True)
    if prefix != "disjoint" and "facts & DISJOINT" in lower.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/disjoint_control.patch"],
                       cwd=folder, check=True)
    if prefix in ("disjoint", "holdout2"):
        from release import PROTOCOL
        expected = PROTOCOL["sources"]
        if prefix == "disjoint":
            expected = json.loads((LOGIC / "benchmark_results/disjoint-1-ai01.json").read_text())["sources"]
        require(source_digest(folder) == expected, "changed control sources")
        subprocess.run(["make", "-C", folder / "logic", "smt"], check=True)
        return
    report = "float-1-final-ai01" if prefix == "float" else f"{prefix}-1-dimacs"
    old = json.loads((LOGIC / f"benchmark_results/{report}.json").read_text())
    if "static bool guarded_model(" in solver.read_text():
        restore_float(solver)
    if prefix != "float" and "bool padded = f->scaled" in lower.read_text():
        subprocess.run(["patch", "-p0", "-i", LOGIC / "benchmarks/columns_control.patch"],
                       cwd=folder / "logic", check=True)
    text = lower.read_text()
    if prefix not in ("columns", "float"):
        text = restore(text, "/* Track a sum of bit weights", "static int strengthen(")
        text = restore(text, "    if (query && f->cache && products && root->op", "    if (!query) goto failed;")
    if prefix not in ("split", "columns", "float"):
        text = restore(text, "/* A literal map records", "static bool encode(")
        text = restore(text, "    if (query != -1 && top_test", "    /* A folded comparison")
    lower.write_text(text)
    if prefix == "rematch":
        restore_interval(lower, solver)
    if prefix != "float":
        require(digest(lower) == old["new_lower"], "changed lowering control")
    require(source_digest(folder) == old["sources"], "changed control sources")
    (folder / "source").write_text(old["sources"] + "\n")
    subprocess.run(["make", "-C", folder / "logic", "smt"], check=True)


def restore_float(solver):
    text = restore(solver.read_text(), "/* A required (guard or x = value)", "/* A miss proves nothing.")
    text = text.replace("bool shifts = false, guarded = false;", "bool shifts = false;")
    text = restore(text, "        if (t->op == OR && (t->a->op == EQ", "        if (t->op == SHL")
    text = restore(text, "    if (guarded && root->op", "    return shifts && shift_model")
    solver.write_text(text)


def restore_interval(lower, solver):
    text = restore(lower.read_text(), "/* A positive AND", "static bool encode(")
    text = restore(text, "            unsigned facts = f->slots[t->a->id]", "            b = wires(f, selected")
    text = text.replace("        if (top_test) path_facts(ctx, f, root);\n", "")
    text = text.replace("    range ranges[16] = {0};\n", "")
    text = restore(text, "        bl_expr t = ctx->terms[i];\n        if (top_test && f->reduce_words",
                   "        /* Encode the premise", "        if (!encode(f, ctx->terms[i])) goto failed;\n")
    lower.write_text(text)
    text = restore(solver.read_text(), "/* Look for a short chain", "/* A miss proves nothing.")
    text = text.replace("try_model(", "try_wide_model(").replace("root->id >= 65536", "root->id >= 16384")
    text = restore(text, "    bool shifts = false;", "/* The SAT ABI", """    for (size_t i = 0; i <= root->id; ++i)
        if (wide_arithmetic(ctx->terms[i]))
            return wide_seed(ctx, root, false) || wide_seed(ctx, root, true);
    return false;
}

""")
    solver.write_text(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    stage = parser.add_mutually_exclusive_group()
    stage.add_argument("--gates", dest="prefix", action="store_const", const="gates")
    stage.add_argument("--loops", dest="prefix", action="store_const", const="loops")
    stage.add_argument("--residual", dest="prefix", action="store_const", const="residual")
    stage.add_argument("--load", dest="prefix", action="store_const", const="load")
    stage.add_argument("--overflow", dest="prefix", action="store_const", const="overflow")
    stage.add_argument("--words", dest="prefix", action="store_const", const="words")
    stage.add_argument("--mask", dest="prefix", action="store_const", const="mask")
    stage.add_argument("--holdout2", dest="prefix", action="store_const", const="holdout2")
    stage.add_argument("--disjoint", dest="prefix", action="store_const", const="disjoint")
    stage.add_argument("--split", dest="prefix", action="store_const", const="scan")
    stage.add_argument("--float", dest="prefix", action="store_const", const="columns")
    stage.add_argument("--newton", dest="prefix", action="store_const", const="float")
    stage.add_argument("--columns", dest="prefix", action="store_const", const="split")
    parser.set_defaults(prefix="rematch")
    stage.add_argument("--border", dest="prefix", action="store_const", const="border")
    stage.add_argument("--calysto", dest="prefix", action="store_const", const="calysto")
    stage.add_argument("--import-only", dest="prefix", action="store_const", const="import")
    stage.add_argument("--translation", dest="prefix", action="store_const", const="translation")
    stage.add_argument("--order", dest="prefix", action="store_const", const="order")
    stage.add_argument("--channel", dest="prefix", action="store_const", const="channel")
    stage.add_argument("--namespace", dest="prefix", action="store_const", const="namespace")
    stage.add_argument("--info", dest="prefix", action="store_const", const="info")
    stage.add_argument("--assertions", dest="prefix", action="store_const", const="assertions")
    stage.add_argument("--assignments", dest="prefix", action="store_const", const="assignments")
    stage.add_argument("--model-labels", dest="prefix", action="store_const", const="model-labels")
    stage.add_argument("--command-labels", dest="prefix", action="store_const", const="command-labels")
    stage.add_argument("--inline", dest="prefix", action="store_const", const="inline")
    stage.add_argument("--forced-shift", dest="prefix", action="store_const", const="forced-shift")
    stage.add_argument("--division", dest="prefix", action="store_const", const="division")
    stage.add_argument("--labels", dest="prefix", action="store_const", const="labels")
    stage.add_argument("--gray", dest="prefix", action="store_const", const="gray")
    stage.add_argument("--priority", dest="prefix", action="store_const", const="priority")
    stage.add_argument("--units", dest="prefix", action="store_const", const="units")
    stage.add_argument("--replay", dest="prefix", action="store_const", const="replay")
    stage.add_argument("--submission", dest="prefix", action="store_const", const="submission")
    stage.add_argument("--variables", dest="prefix", action="store_const", const="variables")
    stage.add_argument("--arena", dest="prefix", action="store_const", const="arena")
    stage.add_argument("--growth", dest="prefix", action="store_const", const="growth")
    stage.add_argument("--watch", dest="prefix", action="store_const", const="watch")
    stage.add_argument("--eventlog", dest="prefix", action="store_const", const="eventlog")
    args = parser.parse_args()
    build(args.folder.resolve(), args.prefix)
