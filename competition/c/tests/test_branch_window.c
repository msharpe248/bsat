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

int main(void) {
    compare();
    periodic();
    search(true, false, false);
    search(false, false, false);
    search(true, false, true);
    search(false, true, false);
    search(true, true, false);
    puts("PASS: paired branching samples, ties, order reversal and query guards");
}
