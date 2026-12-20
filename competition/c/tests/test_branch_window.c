#include "../include/solver.h"
#include <assert.h>
#include <stdio.h>

static BranchOrder block(BranchWindow *b, unsigned ticks, unsigned lbd) {
    unsigned left = b->left;
    BranchOrder order = b->order;
    uint64_t work = b->start;
    for (unsigned i = 1; i < left; ++i) {
        assert(branch_observe(b, work + i*ticks, lbd) == BRANCH_NORMAL);
        assert(b->order == order);
    }
    return branch_observe(b, work + left*ticks, lbd);
}

static void compare(void) {
    BranchWindow b = branch_begin(9000000);
    assert(b.order == BRANCH_HEAP && b.left == BRANCH_SAMPLE);
    assert(block(&b, 6, 6) == BRANCH_NORMAL && b.order == BRANCH_QUEUE);
    assert(block(&b, 8, 4) == BRANCH_QUEUE && b.left == BRANCH_HOLD);
    assert(block(&b, 19, 30) == BRANCH_NORMAL && b.order == BRANCH_QUEUE);
    assert(block(&b, 7, 3) == BRANCH_NORMAL && b.order == BRANCH_HEAP);
    assert(block(&b, 5, 5) == BRANCH_QUEUE && b.order == BRANCH_QUEUE);
    assert(block(&b, 5, 3) == BRANCH_NORMAL && b.order == BRANCH_HEAP);
    assert(block(&b, 2, 6) == BRANCH_NORMAL);
    assert(block(&b, 3, 4) == BRANCH_HEAP && b.order == BRANCH_HEAP);
}

static void periodic(void) {
    BranchWindow b = branch_begin(0);
    b.periodic = true;
    for (unsigned cycle = 0; cycle < 4; ++cycle) {
        BranchOrder first = cycle % 2 ? BRANCH_QUEUE : BRANCH_HEAP;
        assert(b.order == first);
        assert(block(&b, 10, 10) == BRANCH_NORMAL && b.order == branch_other(first));
        // The second order would win every score comparison.
        assert(block(&b, 1, 1) == first && b.order == first);
        assert(block(&b, 1, 1) == BRANCH_NORMAL);
    }
}

static void search(bool alternating, bool assume, bool fixed_queue) {
    SolverOpts opts = default_opts();
    assert(!opts.adaptive_branch);
    opts.adaptive_branch = true;
    opts.alternating = alternating;
    opts.vmtf = fixed_queue;
    opts.preprocess_budget = 0;
    opts.inprocess = false;
    opts.max_conflicts = 5400;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    // Eight pigeons and seven holes, with a spare assumption variable.
    for (unsigned i = 1; i <= 57; ++i) assert(solver_new_var(s) == i);
    for (unsigned i = 0; i < 8; ++i) {
        Lit row[7];
        for (unsigned j = 0; j < 7; ++j) {
            row[j] = mkLit(7*i+j+1, false);
            for (unsigned k = 0; k < i; ++k) {
                Lit pair[] = {neg(row[j]), mkLit(7*k+j+1, true)};
                assert(solver_add_clause(s, pair, 2));
            }
        }
        assert(solver_add_clause(s, row, 7));
    }
    Lit a = mkLit(57, false);
    lbool result = assume ? solver_solve_with_assumptions(s, &a, 1) : solver_solve(s);
    assert(result != TRUE && !s->error);
    assert(s->stats.learned_clauses >= 1024);
    uint64_t expected = (s->stats.learned_clauses + BRANCH_HOLD)/(BRANCH_HOLD + 2*BRANCH_SAMPLE);
    assert(s->stats.branch_heap + s->stats.branch_queue == (!fixed_queue && !assume ? expected : 0));
    solver_free(s);
}

static void stable_controls(bool saved, bool triggers) {
    SolverOpts o = default_opts();
    assert(!o.stable_saved_phases && !o.stable_focused_restarts);
    o.stable_saved_phases = saved;
    o.stable_focused_restarts = triggers;
    Solver *s = solver_new_with_opts(&o);
    assert(s && solver_new_var(s) == 1);
    s->stable_mode = true;
    s->vars[1].polarity = true;
    s->rephase.target_phase[1] = FALSE;
    assert(solver_decide(s));
    assert(s->trail[0].lit == mkLit(1, !saved));
    s->restart.reluctant_countdown = 10;
    s->restart.conflicts_since = 100;
    s->lbd_samples = 50;
    s->restart.fast_ma = 3;
    s->restart.slow_ma = 1;
    assert(solver_should_restart(s) == triggers);
    assert(s->stable_mode);
    // Phase changes keep their own schedule, regardless of either option.
    s->work = s->next_mode_ticks;
    assert(solver_should_restart(s) && !s->stable_mode);
    solver_free(s);
}

static void decision_guard(unsigned limit, unsigned mode) {
    SolverOpts o = default_opts();
    assert(!o.decision_guard);
    o.decision_guard = mode != 0;
    o.vmtf = mode == 2;
    o.alternating = mode != 3;
    o.preprocess_budget = 0;
    o.inprocess = false;
    o.max_decisions = limit;
    Solver *s = solver_new_with_opts(&o);
    assert(s);
    for (unsigned v = 1; v <= 65; ++v) assert(solver_new_var(s) == v);
    Lit clause[] = {mkLit(1, false), mkLit(2, false), mkLit(3, false)};
    assert(solver_add_clause(s, clause, 3));
    Lit a = mkLit(65, false);
    lbool result = mode == 4 ? solver_solve_with_assumptions(s, &a, 1) : solver_solve(s);
    assert(result == UNDEF && !s->error && s->stats.decisions == limit);
    assert(!s->stats.conflicts && !s->stats.restarts);
    assert(s->stats.guarded_decisions == (mode == 1 && limit > 32 ? limit - 32 : 0));
    assert(s->stats.branch_order == BRANCH_NORMAL);
    solver_free(s);
}

int main(void) {
    for (unsigned mode = 0; mode < 5; ++mode) {
        decision_guard(32, mode);
        decision_guard(33, mode);
        decision_guard(60, mode);
    }
    for (int mask = 0; mask < 4; ++mask)
        stable_controls(mask & 1, mask & 2);
    compare();
    periodic();
    search(true, false, false);
    search(false, false, false);
    search(true, false, true);
    search(false, true, false);
    search(true, true, false);
    puts("PASS: paired branching samples, ties, order reversal and query guards");
}
