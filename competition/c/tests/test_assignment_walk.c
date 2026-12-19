#include "solver.h"
#include <assert.h>
#include <stdio.h>

static void pair(Solver *s, int a, int b) {
    Lit ls[] = {mkLit(abs(a), a < 0), mkLit(abs(b), b < 0)};
    assert(solver_add_clause(s, ls, 2));
}

static Solver *fixture(unsigned seed, bool impossible) {
    SolverOpts opts = default_opts();
    assert(!opts.assignment_walk);
    opts.assignment_walk = true;
    opts.seed = seed;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    for (Var v = 1; v <= 8; ++v) assert(solver_new_var(s) == v);
    pair(s, 1, 2);
    pair(s, 3, 4);
    /* The exclusions between 1 and 3 and between 2 and 4 are indirect.
       The cycle and duplicate arc exercise closure deduplication. */
    pair(s, -1, 5);
    pair(s, -5, 7);
    pair(s, -7, 5);
    pair(s, -7, -3);
    pair(s, -2, 6);
    pair(s, -2, 6);
    pair(s, -6, 8);
    pair(s, -8, -4);
    if (impossible) {
        pair(s, -1, -4);
        pair(s, -2, -3);
    }
    return s;
}

static int stop(void *state) {
    return ((Solver *)state)->stats.assignment_moves > 0;
}

int main(void) {
    for (unsigned seed = 1; seed <= 32; ++seed) {
        Solver *s = fixture(seed, false);
        assert(solver_solve(s) == TRUE && s->stats.assignment_found);
        assert(solver_check_model(s));
        assert(s->qhead == 8 && s->trail_size == 8);
        assert(s->values[1] == s->values[7] && s->values[2] == s->values[8]);
        solver_free(s);
    }
    Solver *s = fixture(1, true);
    solver_set_terminate(s, s, stop);
    assert(!solver_assignment_walk(s) && s->cancelled && s->stats.assignment_moves);
    assert(!s->trail_size && !s->base_unsat);
    for (Var v = 1; v <= 8; ++v) assert(s->values[v] == UNDEF);
    solver_free(s);

    s = fixture(2, true);
    assert(solver_solve(s) == FALSE);
    assert(s->stats.assignment_moves && !s->stats.assignment_found);
    solver_free(s);

    s = fixture(3, false);
    pair(s, 1, 4);  /* Overlapping rows are unsupported. */
    assert(!solver_assignment_walk(s) && !s->trail_size);
    assert(solver_solve(s) == TRUE && solver_check_model(s));
    solver_free(s);

    s = fixture(4, false);
    Lit assumptions[] = {mkLit(1, false), mkLit(3, false)};
    assert(solver_solve_with_assumptions(s, assumptions, 2) == FALSE);
    assert(!s->stats.assignment_found && !s->stats.assignment_moves);
    solver_free(s);

    s = fixture(5, false);
    Lit root = mkLit(1, false);
    assert(solver_add_clause(s, &root, 1));
    assert(solver_solve(s) == TRUE && !s->stats.assignment_found);
    assert(solver_check_model(s) && s->values[1] == TRUE);
    solver_free(s);
    puts("PASS: binary implication closure, model check, fallback and cancellation");
}
