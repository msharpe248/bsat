#include "solver.h"
#include <assert.h>
#include <stdio.h>

/* The five colors are independent additive components. For each of the
 * first 'blocked' reflected pairs, prevent every common color. */
static Solver *sequence(unsigned blocked) {
    SolverOpts opts = default_opts();
    opts.relaxed_mirror = true;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    Lit rows[16][5];
    for (unsigned i = 0; i < 16; ++i) {
        for (unsigned c = 0; c < 5; ++c)
            rows[i][c] = mkLit(solver_new_var(s), false);
        assert(solver_add_clause(s, rows[i], 5));
    }
    for (unsigned i = 0; i < 16; ++i)
        for (unsigned j = i+1; i+j+1 < 16; ++j)
            for (unsigned c = 0; c < 5; ++c) {
                Lit t[] = {neg(rows[i][c]), neg(rows[j][c]), neg(rows[i+j+1][c])};
                assert(solver_add_clause(s, t, 3));
            }
    for (unsigned i = 0; i < blocked; ++i)
        for (unsigned c = 0; c < 5; ++c) {
            Lit pair[] = {neg(rows[i][c]), neg(rows[15-i][c])};
            assert(solver_add_clause(s, pair, 2));
        }
    return s;
}

static int stop(void *p) {
    return !--*(unsigned *)p;
}

int main(void) {
    for (unsigned blocked = 0; blocked <= 2; ++blocked) {
        Solver *s = sequence(blocked);
        size_t size = s->input_size;
        unsigned clauses = s->num_clauses;
        bool found = solver_try_mirror(s);
        assert(!s->error && !s->interrupted && s->num_vars == 80);
        assert(s->num_clauses == clauses && s->input_size == size);
        assert(s->stats.mirror_limit == 1 && found == (blocked <= 1));
        if (found) {
            assert(s->stats.mirror_mismatches == blocked && solver_check_model(s));
        } else {
            assert(!s->trail_size && !s->num_learnts && !s->base_unsat);
            assert(solver_solve(s) == TRUE && solver_check_model(s));
        }
        solver_free(s);
    }
    Solver *s = sequence(1);
    /* Budget polls during the copy and inside the private search both
     * have to cancel the parent without publishing a partial model. */
    unsigned remaining = s->num_clauses + 5;
    solver_set_terminate(s, &remaining, stop);
    assert(!solver_try_mirror(s) && s->cancelled && s->interrupted && !s->error);
    assert(!s->trail_size && !s->num_learnts && s->num_vars == 80);
    solver_free(s);
    s = sequence(1);
    Lit assumption = mkLit(1, true);
    lbool res = solver_solve_with_assumptions(s, &assumption, 1);
    assert(res == TRUE && solver_check_model(s) && !s->stats.mirror_pairs);
    solver_free(s);
    puts("PASS: reflected exceptions, private state, cancellation and assumptions");
}
