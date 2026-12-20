#include "../include/solver.h"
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

int main(void) {
    check(4095, 3000, 1000000, 1000000, true, false);
    check(4096, 1023, 1000000, 1000000, true, false);
    check(4096, 1024, 1000000, 250000, true, false);
    check(4096, 2047, 15000, 15000, true, false);
    check(4096, 2048, 1000000, 0, true, true);
    check(4096, 2048, 1000000, 0, false, false);
    check(4096, 2048, 0, 0, true, false);
    puts("PASS: root propagation, startup budget thresholds, restoration and assumptions");
}
