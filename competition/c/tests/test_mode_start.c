#include "../include/solver.h"
#include <assert.h>
#include <stdio.h>

static void schedule(bool queue, bool average) {
    SolverOpts o = default_opts();
    o.alternating = true;o.vmtf = queue;o.glucose_use_ema = !average;
    Solver *s = solver_new_with_opts(&o);assert(s);
    assert(!s->stable_mode && s->next_mode_ticks == 1000000);
    assert(!solver_should_restart(s));
    for (unsigned step = 0; step < 6; ++step) {
        bool before = s->stable_mode;
        uint64_t boundary = s->next_mode_ticks;
        s->work = boundary - 1;s->restart.conflicts_since = 0;
        assert(!solver_should_restart(s) && s->stable_mode == before);
        s->work = boundary;s->restart.conflicts_since = 17;
        assert(solver_should_restart(s) && s->stable_mode != before);
        assert(s->next_mode_ticks > boundary && !s->restart.conflicts_since);
        assert(!solver_should_restart(s));
    }
    solver_free(s);
}

static void phases(bool queue) {
    SolverOpts o = default_opts();o.alternating = true;o.vmtf = queue;
    Solver *s = solver_new_with_opts(&o);assert(s);
    assert(solver_new_var(s) == 1);s->rephase.best_phase[1] = TRUE;
    assert(!solver_should_restart(s));
    assert(solver_decide(s) && s->values[1] == FALSE);
    solver_backtrack(s, 0);s->work = s->next_mode_ticks;
    assert(solver_should_restart(s));
    assert(solver_decide(s) && s->values[1] == TRUE);
    solver_free(s);
}

static void disabled(void) {
    SolverOpts o = default_opts();o.alternating = false;
    Solver *s = solver_new_with_opts(&o);assert(s);
    s->work = s->next_mode_ticks;
    assert(!solver_should_restart(s) && !s->stable_mode);
    solver_free(s);
    o.alternating = true;o.restart_first = UINT32_MAX;
    s = solver_new_with_opts(&o);assert(s);
    s->work = s->next_mode_ticks;
    assert(!solver_should_restart(s) && !s->stable_mode);
    solver_free(s);
}

static void search_clock(bool paired) {
    SolverOpts o = default_opts();
    o.alternating = o.search_clock = true;
    o.paired_modes = paired;
    Solver *s = solver_new_with_opts(&o);assert(s);
    s->work = 5000000; /* Simulate a large preprocessing bill. */
    assert(solver_new_var(s) == 1 && solver_solve(s) == TRUE);
    uint64_t start = s->focus_start_work;
    assert(start >= 5000000 && !s->stable_mode);
    assert(s->next_mode_ticks == start + 1000000);
    if (paired) {
        s->work = start + 2000001;
        s->stats.conflicts = 999;
        assert(!solver_should_restart(s));
        s->stats.conflicts++;
        assert(solver_should_restart(s) && s->stable_mode);
        assert(s->next_mode_ticks == start + 4000002);
        s->work = s->next_mode_ticks - 1;
        s->stats.conflicts = 3377;
        assert(!solver_should_restart(s));
        ++s->work;
        assert(solver_should_restart(s) && !s->stable_mode);
        assert(s->focus_start_work == s->work && s->mode_limit == 5377);
    } else {
        s->work = start + 1000000;
        assert(solver_should_restart(s) && s->stable_mode);
        assert(s->next_mode_ticks == start + 2500000);
    }
    solver_free(s);
}

static void adaptive_restarts(void) {
    SolverOpts o = default_opts();
    assert(!o.adaptive_restarts);
    o.adaptive_restarts = true;
    o.glucose_k = 0.8;
    Solver *s = solver_new_with_opts(&o);
    assert(s);
    s->stable_mode = true;
    s->decision_level = STABLE_RESTART_BASE;
    s->restart.reluctant_countdown = 1;
    s->restart.slow_ma = 8;
    s->restart.fast_ma = 11;
    s->lbd_samples = 200;
    s->restart.conflicts_since = 31;
    assert(!solver_should_restart(s));
    s->restart.conflicts_since++;
    s->opts.focused_averages = true;
    assert(!solver_should_restart(s));
    s->opts.focused_averages = false;
    s->restart.fast_ma = 10;
    assert(!solver_should_restart(s));
    s->restart.fast_ma = 11;
    assert(solver_should_restart(s));
    assert(s->stats.restart_releases == 1 && s->stats.deep_restart_delays == 3);
    assert(!s->restart.conflicts_since && s->restart.reluctant_u == 2);
    s->decision_level = 0;
    solver_free(s);
}

static void deep_restarts(void) {
    SolverOpts opts = default_opts();
    assert(!opts.deep_restarts);
    opts.deep_restarts = true;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    s->stable_mode = true;
    s->decision_level = STABLE_RESTART_BASE;
    s->restart.reluctant_countdown = 2;
    assert(!solver_should_restart(s) && s->restart.reluctant_countdown == 1);
    assert(!solver_should_restart(s));
    s->restart.conflicts_since = STABLE_RESTART_BASE - 1;
    assert(!solver_should_restart(s));
    assert(s->stats.deep_restart_delays == 2);
    assert(s->restart.reluctant_countdown == 1 && s->restart.reluctant_u == 1);
    ++s->restart.conflicts_since;
    assert(solver_should_restart(s) && !s->restart.conflicts_since);
    assert(s->restart.reluctant_countdown == STABLE_RESTART_BASE && s->restart.reluctant_u == 2);

    s->restart.reluctant_countdown = 1;
    assert(!solver_should_restart(s));
    --s->decision_level;
    assert(solver_should_restart(s));
    ++s->decision_level;
    s->restart.reluctant_countdown = 1;
    s->opts.stable_conflicts = true;
    s->restart.conflicts_since = 1;
    assert(solver_should_restart(s));
    s->opts.stable_conflicts = false;
    s->restart.reluctant_countdown = 1;
    s->work = s->next_mode_ticks;
    assert(solver_should_restart(s) && !s->stable_mode);
    assert(s->stats.deep_restart_delays == 3);
    s->decision_level = 0;
    solver_free(s);
}

/* An uninterrupted stable dive must be able to finish a model even
 * when the decision count exceeds the next reluctant interval. */
static void deep_model(bool enabled) {
    SolverOpts opts = default_opts();
    opts.deep_restarts = enabled;
    opts.preprocess_budget = 0;
    opts.probing = opts.inprocess = false;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    unsigned n = 2 * STABLE_RESTART_BASE + 8;
    for (Var v = 1; v <= n; ++v) assert(solver_new_var(s) == v);
    s->stable_mode = true;
    s->restart.reluctant_countdown = 2 * STABLE_RESTART_BASE;
    assert(solver_solve(s) == TRUE && solver_check_model(s));
    assert(!s->stats.conflicts);
    if (enabled) {
        assert(s->stats.decisions == n && !s->stats.restarts);
        assert(s->stats.deep_restart_delays > 0);
    } else {
        assert(s->stats.decisions > n && s->stats.restarts > 0);
        assert(!s->stats.deep_restart_delays);
    }
    solver_free(s);
}

int main(void) {
    adaptive_restarts();
    deep_restarts();
    deep_model(false);
    deep_model(true);
    search_clock(false);
    search_clock(true);
    for (unsigned q = 0; q < 2; ++q) {
        for (unsigned a = 0; a < 2; ++a) schedule(q, a);
        phases(q);
    }
    disabled();
    puts("PASS: default and paired alternating boundaries, focused/target phases and disabled policies");
}
