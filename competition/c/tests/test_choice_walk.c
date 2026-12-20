#include "solver.h"
#include "local_search.h"
#include <assert.h>
#include <stdio.h>

static Solver *fixture(void) {
    SolverOpts opts = default_opts();
    assert(!opts.choice_walk);
    opts.choice_walk = true;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    for (Var v = 1; v <= 10; ++v) assert(solver_new_var(s) == v);
    for (Var v = 1; v <= 7; v += 3) {
        Lit row[] = {mkLit(v, false), mkLit(v + 1, false), mkLit(v + 2, false)};
        assert(solver_add_clause(s, row, 3));
    }
    return s;
}

static void forbid(Solver *s, unsigned i) {
    Lit tuple[] = {mkLit(1 + i % 3, true), mkLit(4 + i / 3 % 3, true),
                   mkLit(7 + i / 9, true)};
    assert(solver_add_clause(s, tuple, 3));
}

static int stop(void *state) {
    Solver *s = state;
    return s->stats.choice_moves > 0;
}

/* Seven pinned rows constrain the last row with tuples of every supported
 * width. Rotate the only valid choice through all eight positions. */
static void wide_rows(void) {
    for (unsigned allowed = 0; allowed < 8; ++allowed) {
        SolverOpts opts = default_opts();
        opts.seed = allowed + 1;
        Solver *s = solver_new_with_opts(&opts);
        assert(s);
        Lit tuple[8];
        Var last = 0;
        for (unsigned i = 0; i < 8; ++i) {
            Lit row[8];
            unsigned size = i < 5 ? i + 3 : 8;
            for (unsigned j = 0; j < size; ++j)
                row[j] = mkLit(solver_new_var(s), false);
            assert(solver_add_clause(s, row, size));
            if (i == 7) last = var(row[0]);
            else tuple[i + 1] = mkLit(var(row[i]), true);
        }
        for (unsigned j = 0; j < 8; ++j) {
            if (j == allowed) continue;
            tuple[0] = mkLit(last + j, true);
            assert(solver_add_clause(s, tuple, 3 + j % 6));
        }
        for (unsigned i = 1; i < 8; ++i) {
            Lit fixed = mkLit(var(tuple[i]), false);
            assert(solver_add_clause(s, &fixed, 1));
        }
        assert(solver_choice_walk(s) && solver_check_model(s));
        for (unsigned j = 0; j < 8; ++j)
            assert(s->values[last + j] == (j == allowed ? TRUE : FALSE));
        solver_free(s);
    }
}

/* Every assignment violates the same number of tuples. The cutoff
 * is a scheduling decision only. CDCL still has to derive UNSAT. */
static void stalled_walk(void) {
    Solver *s = fixture();
    s->opts.adaptive_choice_walk = true;
    for (unsigned repeat = 0; repeat < 40; ++repeat)
        for (unsigned j = 0; j < 27; ++j) forbid(s, j);
    assert(!solver_choice_walk(s));
    assert(s->stats.choice_stalled && s->stats.choice_moves == 16384);
    assert(!s->trail_size && !s->base_unsat && !s->interrupted);
    for (Var x = 1; x <= 10; ++x) assert(s->values[x] == UNDEF);
    s->opts.preprocess_budget = 0;
    assert(solver_solve(s) == FALSE && s->stats.conflicts);
    solver_free(s);
}

int main(void) {
    stalled_walk();
    wide_rows();
    /* Leave exactly one color tuple available. The tenth variable appears
     * only as a unit. Pin one option and remove another at the root. */
    for (unsigned i = 0; i < 27; ++i) {
        Solver *s = fixture();
        for (unsigned j = 0; j < 27; ++j)
            if (i != j) forbid(s, j);
        Lit fixed = mkLit(1 + i % 3, false), removed = mkLit(4 + (i / 3 + 1) % 3, true);
        Lit extra = mkLit(10, false);
        assert(solver_add_clause(s, &fixed, 1));
        assert(solver_add_clause(s, &removed, 1));
        assert(solver_add_clause(s, &extra, 1));
        assert(solver_choice_walk(s));
        assert(solver_check_model(s) && s->values[10] == TRUE);
        assert(s->qhead == s->trail_size && s->trail_size == 10);
        solver_free(s);
    }
    Solver *s = fixture();
    for (unsigned j = 0; j < 27; ++j) forbid(s, j);
    bool invalid[11] = {0};
    assert(!solver_try_model(s, invalid));
    solver_set_terminate(s, s, stop);
    assert(!solver_choice_walk(s) && s->cancelled && s->stats.choice_moves);
    assert(!s->trail_size && !s->base_unsat);
    for (Var x = 1; x <= 10; ++x) assert(s->values[x] == UNDEF);
    solver_free(s);

    s = fixture();
    Lit overlap[] = {mkLit(1, true), mkLit(2, true), mkLit(7, true)};
    assert(solver_add_clause(s, overlap, 3));
    assert(!solver_choice_walk(s) && !s->trail_size);
    solver_free(s);

    s = fixture();
    for (unsigned j = 0; j < 1024; ++j) forbid(s, 3);
    Lit assumptions[] = {mkLit(1, false), mkLit(5, false), mkLit(7, false)};
    assert(solver_solve_with_assumptions(s, assumptions, 3) == FALSE);
    assert(!s->stats.choice_moves);
    assert(solver_solve(s) == TRUE && solver_check_model(s));
    assert(s->stats.choice_moves && !s->stats.conflicts);
    solver_free(s);
    puts("PASS: disjoint row models, root locks, cancellation, overlap and assumptions");
}
