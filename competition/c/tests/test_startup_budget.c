#include "../include/solver.h"
#include "../include/inprocess.h"
#include <assert.h>
#include <stdio.h>

static void check(unsigned vars, unsigned fixed, uint64_t budget, uint64_t target,
                  bool inprocess, bool delayed) {
    SolverOpts opts = default_opts();
    assert(!opts.adaptive_preprocess);
    opts.adaptive_preprocess = true;
    opts.preprocess_budget = budget;
    opts.inprocess = inprocess;
    opts.max_decisions = 1;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    for (unsigned i = 1; i <= vars; ++i) assert(solver_new_var(s) == i);
    // A single unit propagates through the implication chain.
    for (unsigned i = 1; i < fixed; ++i) {
        Lit pair[] = {mkLit(i, true), mkLit(i+1, false)};
        assert(solver_add_clause(s, pair, 2));
    }
    Lit unit = mkLit(1, false);
    assert(solver_add_clause(s, &unit, 1));
    assert(solver_solve(s) != FALSE && !s->error);
    assert(s->stats.startup_budget == target && s->opts.preprocess_budget == budget);
    assert(s->stats.startup_delay == (delayed ? 5000000 : 0));
    Lit assumption = mkLit(vars, false);
    assert(solver_solve_with_assumptions(s, &assumption, 1) != FALSE && !s->error);
    assert(s->opts.preprocess_budget == budget && s->stats.startup_budget == budget);
    assert(!s->stats.startup_delay);
    solver_free(s);
}

static void deferred(unsigned n, unsigned fixed, uint64_t gate) {
    SolverOpts o = default_opts();
    assert(!o.deferred_preprocess);
    o.deferred_preprocess = true;
    o.max_decisions = 1;
    Solver *s = solver_new_with_opts(&o);
    assert(s);
    for (Var v = 1; v <= n; ++v) {
        assert(solver_new_var(s) == v);
        if (v <= fixed) {
            Lit lit = mkLit(v, false);
            assert(solver_add_clause(s, &lit, 1));
        }
    }
    assert(solver_solve(s) != FALSE && !s->error);
    assert(s->opts.preprocess_budget == o.preprocess_budget);
    assert(s->stats.startup_budget == (gate ? 0 : o.preprocess_budget));
    assert(s->stats.startup_conflicts == gate);
    if (gate) {
        s->work = s->next_inprocess_ticks - 1;
        s->stats.conflicts = gate;
        assert(!solver_inprocess_due(s));
        ++s->work;
        assert(solver_inprocess_due(s));
        --s->stats.conflicts;
        assert(!solver_inprocess_due(s));
        s->stats.periodic_passes = 1;
        assert(solver_inprocess_due(s));
        s->stats.periodic_passes = 0;
        s->work += 31999999;
        assert(!solver_inprocess_due(s));
        ++s->work;
        assert(solver_inprocess_due(s));
    }
    solver_free(s);
}

static void work_only(void) {
    SolverOpts o = default_opts();
    assert(!o.work_preprocess);
    o.work_preprocess = true;
    o.max_decisions = 1;
    Solver *s = solver_new_with_opts(&o);
    assert(s);
    for (Var v = 1; v <= 4096; ++v) {
        assert(solver_new_var(s) == v);
        if (v <= 1024) {
            Lit lit = mkLit(v, false);
            assert(solver_add_clause(s, &lit, 1));
        }
    }
    assert(solver_solve(s) != FALSE && !s->error);
    assert(!s->stats.startup_budget && s->stats.startup_delay == 37000000);
    assert(!s->stats.startup_conflicts && s->opts.preprocess_budget == o.preprocess_budget);
    s->work = s->next_inprocess_ticks - 1;
    s->stats.conflicts = 8192;
    assert(!solver_inprocess_due(s));
    ++s->work;
    s->stats.conflicts = 0;
    assert(solver_inprocess_due(s));
    Lit assumption = mkLit(4096, false);
    assert(solver_solve_with_assumptions(s, &assumption, 1) != FALSE && !s->error);
    assert(s->stats.startup_budget == o.preprocess_budget && !s->stats.startup_delay);
    solver_free(s);
}

static void lean_startup(void) {
    Solver s = {0};
    s.opts = default_opts();
    assert(!s.opts.lean_startup);
    s.num_clauses = 250000;
    assert(solver_inprocess_budget(&s, true) == 50000000);
    s.opts.lean_startup = true;
    assert(solver_inprocess_budget(&s, true) == 4000000);
    assert(solver_inprocess_budget(&s, false) == 25000000);
    --s.num_clauses;
    assert(solver_inprocess_budget(&s, true) == 49999800);
    s.num_clauses = 1400000;
    assert(solver_inprocess_budget(&s, true) == 5600000);
    s.num_clauses = UINT32_MAX;
    assert(solver_inprocess_budget(&s, true) == 100000000);
    s.opts.preprocess_budget = 15000;
    assert(solver_inprocess_budget(&s, true) == 15000);
    assert(solver_inprocess_budget(&s, false) == 30000000);
}

/* Identical variable signatures force comparisons, but these distinct
 * binary clauses cannot subsume one another. */
static void adaptive_passes(bool enabled, bool startup) {
    SolverOpts o = default_opts();
    assert(!o.adaptive_passes);
    o.adaptive_passes = enabled;
    o.accounting = true;
    o.var_elim = o.probing = false;
    Solver *s = solver_new_with_opts(&o);
    assert(s);
    for (Var v = 1; v <= 112 * 64; ++v) assert(solver_new_var(s) == v);
    for (Var a = 64; a <= s->num_vars; a += 64) {
        for (Var b = 64; b < a; b += 64) {
            Lit c[] = {mkLit(a, false), mkLit(b, false)};
            assert(solver_add_clause(s, c, 2));
        }
    }
    assert(solver_inprocess(s, startup));
    AccountPhase phase = startup ? ACCOUNT_PRE_SUBSUME : ACCOUNT_PERIODIC_SUBSUME;
    PassStats p = s->accounting.passes[phase];
    assert(p.unchanged == 1 && p.work >= 1000000);
    assert(s->stats.subsume_stops == (enabled && startup));
    assert((p.work < 1100000) == (enabled && startup));
    assert(!s->stats.vivify_stops && !s->error);
    solver_free(s);
}

int main(void) {
    adaptive_passes(false, true);
    adaptive_passes(true, true);
    adaptive_passes(true, false);
    lean_startup();
    work_only();
    deferred(4096, 1023, 0);
    deferred(4096, 1024, 1536);
    deferred(4096, 3500, 1024);
    deferred(32768, 8192, 8192);
    check(4095, 3000, 1000000, 1000000, true, false);
    check(4096, 1023, 1000000, 1000000, true, false);
    check(4096, 1024, 1000000, 250000, true, false);
    check(4096, 2047, 15000, 15000, true, false);
    check(4096, 2048, 1000000, 0, true, true);
    check(4096, 2048, 1000000, 0, false, false);
    check(4096, 2048, 0, 0, true, false);
    puts("PASS: root propagation, startup budget thresholds, restoration and assumptions");
}
