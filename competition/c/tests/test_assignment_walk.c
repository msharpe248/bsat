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

/* Two-color a cycle. Each option consumes one incident edge of each
 * direction for its color. Split one exclusion through an auxiliary. */
static Solver *cycle(unsigned n) {
    SolverOpts opts = default_opts();
    assert(!opts.assignment_cover);
    opts.assignment_cover = true;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    int aux = 2*n + 1;
    for (int i = 1; i <= aux; ++i) assert(solver_new_var(s) == (Var)i);
    for (unsigned i = 0; i < n; ++i) {
        int x = 2*i+1, y = 2*((i+1)%n)+1;
        pair(s, x, x+1);
        if (i) pair(s, -x, -y);
        else {
            pair(s, -x, aux);
            pair(s, -aux, -y);
        }
        pair(s, -x-1, -y-1);
    }
    return s;
}

static int stop_cover(void *state) {
    return ((Solver *)state)->stats.assignment_cover_nodes > 0;
}

static void test_cover(void) {
    Solver *s = cycle(4);
    assert(solver_solve(s) == TRUE && s->stats.assignment_cover_found);
    assert(s->stats.assignment_cover_nodes == 4 && solver_check_model(s));
    solver_free(s);

    s = cycle(5);
    assert(!solver_assignment_walk(s) && s->stats.assignment_cover_nodes >= 2);
    assert(!s->base_unsat && !s->trail_size && !s->stats.assignment_cover_found);
    assert(solver_solve(s) == FALSE);
    solver_free(s);

    s = cycle(4);
    Lit assumptions[] = {mkLit(1, false), mkLit(3, false)};
    assert(solver_solve_with_assumptions(s, assumptions, 2) == FALSE);
    assert(!s->stats.assignment_cover_nodes);
    solver_free(s);

    s = cycle(4097);
    solver_set_terminate(s, s, stop_cover);
    assert(!solver_assignment_walk(s) && s->cancelled && s->stats.assignment_cover_nodes);
    assert(!s->base_unsat && !s->trail_size);
    for (Var v = 1; v <= s->num_vars; ++v) assert(s->values[v] == UNDEF);
    solver_free(s);

    s = fixture(1, false);
    s->opts.assignment_cover = true;
    assert(solver_solve(s) == TRUE && s->stats.assignment_found);
    assert(!s->stats.assignment_cover_nodes && solver_check_model(s));
    solver_free(s);
}

static int stop(void *state) {
    return ((Solver *)state)->stats.assignment_moves > 0;
}

int main(void) {
    test_cover();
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

    /* Root reduction creates two choice rows. A two-premise Horn rule
       and a binary implication restore both auxiliaries. */
    SolverOpts opts = default_opts();
    opts.assignment_walk = true;
    s = solver_new_with_opts(&opts);
    for (Var v = 1; v <= 9; ++v) assert(solver_new_var(s) == v);
    Lit unit = mkLit(5, false);
    assert(solver_add_clause(s, &unit, 1));
    Lit rows[][3] = {{neg(unit), mkLit(1, false), mkLit(2, false)},
                     {neg(unit), mkLit(3, false), mkLit(4, false)}};
    for (int i = 0; i < 2; ++i) assert(solver_add_clause(s, rows[i], 3));
    for (int x = 1; x <= 2; ++x) pair(s, -x, 6);
    for (int x = 3; x <= 4; ++x) pair(s, -x, 7);
    pair(s, -8, 9);
    Lit rule[] = {mkLit(6, true), mkLit(7, true), mkLit(8, false)};
    assert(solver_add_clause(s, rule, 3));
    assert(solver_solve(s) == TRUE && s->stats.assignment_found);
    for (Var v = 5; v <= 9; ++v) assert(s->values[v] == TRUE);
    assert(solver_check_model(s));
    solver_free(s);

    s = fixture(5, false);
    Lit root = mkLit(1, false);
    assert(solver_add_clause(s, &root, 1));
    assert(solver_solve(s) == TRUE);
    assert(solver_check_model(s) && s->values[1] == TRUE);
    solver_free(s);
    puts("PASS: binary implication closure, model check, fallback and cancellation");
}
