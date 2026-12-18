#include "solver.h"
#include <assert.h>
#include <stdio.h>

static Solver *create(Var n) {
    SolverOpts opts = default_opts();
    opts.exact_cover = 100;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    for (Var i = 1; i <= n; ++i) assert(solver_new_var(s) == i);
    return s;
}

static void row(Solver *s, Var a, Var b, Var c) {
    Lit lits[] = {mkLit(a, false), mkLit(b, false), mkLit(c, false)};
    assert(solver_add_clause(s, lits, 3));
}

static void exclude(Solver *s, Var a, Var b) {
    Lit pair[] = {mkLit(a, true), mkLit(b, true)};
    assert(solver_add_clause(s, pair, 2));
}

static void regular(bool impossible) {
    Solver *s = create(6);
    for (int repeat = 0; repeat < 2; ++repeat) {
        row(s, 1, 2, 3);
        row(s, 4, 5, 6);
    }
    for (Var i = 1; i <= 4; i += 3) {
        exclude(s, i, i+1);
        exclude(s, i, i+2);
        exclude(s, i+1, i+2);
    }
    if (impossible)
        for (Var i = 1; i <= 3; ++i)
            for (Var j = 4; j <= 6; ++j) exclude(s, i, j);
    assert(solver_try_exact_cover(s) == !impossible);
    if (!impossible) assert(solver_check_model(s));
    else {
        for (Var v = 1; v <= 6; ++v) assert(s->values[v] == UNDEF);
        assert(solver_solve(s) == FALSE);
    }
    solver_free(s);
}

static void weaker(void) {
    /* Every three of four variables need a true literal. Exactly one per
     * row is impossible, while the original has a two-variable cover. */
    Solver *s = create(4);
    row(s, 1, 2, 3); row(s, 1, 2, 4);
    row(s, 1, 3, 4); row(s, 2, 3, 4);
    for (int i = 0; i < 2; ++i) {
        exclude(s, 1, 2); exclude(s, 1, 3); exclude(s, 1, 4);
    }
    assert(!solver_try_exact_cover(s));
    assert(!s->base_unsat && !s->error && !s->interrupted);
    assert(solver_solve(s) == TRUE && solver_check_model(s));
    solver_free(s);
}

int main(void) {
    regular(false);
    regular(true);
    weaker();
    Solver *s = create(1);
    s->opts.cover_trial = true;
    s->stable_mode = true;
    for (unsigned i = 0; i < 2048; ++i) assert(!solver_should_restart(s));
    s->restart.conflicts_since = 1024;
    assert(solver_should_restart(s));
    assert(!s->restart.conflicts_since);
    solver_free(s);
    puts("PASS: regular cover validation, incomplete trials and stable intervals");
}
