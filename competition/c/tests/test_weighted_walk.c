#include "solver.h"
#include "dimacs.h"
#include <assert.h>
#include <stdio.h>

/* Each clause forbids exactly one assignment on the first three variables.
   With all eight present, a walk must exhaust its budget and CDCL must refute. */
static void cubes(unsigned mask, unsigned limit) {
    SolverOpts opts = default_opts();
    opts.weighted_walk = limit;
    opts.seed = mask + 1;
    opts.accounting = true;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    for (Var v = 1; v <= 3; ++v) assert(solver_new_var(s) == v);
    for (unsigned bits = 0; bits < 8; ++bits) {
        if (!(mask & (1u << bits))) continue;
        Lit c[3];
        for (unsigned j = 0; j < 3; ++j) c[j] = mkLit(j+1, (bits >> j) & 1);
        assert(solver_add_clause(s, c, 3));
    }
    assert(solver_solve(s) == (mask == 255 ? FALSE : TRUE));
    assert(!s->error && !s->local_search.state);
    assert(s->local_search.weighted_flips <= limit);
    if (mask == 255) assert(s->local_search.weighted_flips == limit);
    else assert(solver_check_model(s));
    assert(s->accounting.calls[ACCOUNT_PRE_WEIGHTED_WALK] == !!limit);
    solver_free(s);
}

int main(void) {
    for (unsigned mask = 1; mask <= 255; ++mask) {
        cubes(mask, 1);
        cubes(mask, 128);
    }
    cubes(255, 0);
    for (int mode = 0; mode <= 7; ++mode) {
        SolverOpts opts = default_opts();
        assert(!opts.weighted_walk);
        opts.weighted_walk = 100;
        if (mode == 1) opts.max_decisions = 10;
        if (mode == 2) opts.max_conflicts = 10;
        if (mode == 3) opts.reuse_learnts = true;
        if (mode == 4) opts.preprocess_budget = 0;
        if (mode == 5) opts.auto_weighted_walk = true;
        Solver *s = solver_new_with_opts(&opts);
        assert(s);
        assert(dimacs_parse_string(s, "p cnf 4 2\n1 2 3 4 0\n-1 -2 -3 0\n") == DIMACS_OK);
        if (mode == 6) {
            Lit unit = mkLit(1, true);
            assert(solver_add_clause(s, &unit, 1));
        } else if (mode == 7) {
            Lit pair[] = {mkLit(1, true), mkLit(2, true)};
            assert(solver_add_clause(s, pair, 2));
        }
        Lit assumptions[] = {mkLit(1,true), mkLit(2,true), mkLit(3,true), mkLit(4,true)};
        assert(solver_solve_with_assumptions(s, assumptions, 4) == FALSE);
        assert(!s->local_search.weighted_flips);
        assert(solver_solve(s) == TRUE && solver_check_model(s));
        assert(!!s->local_search.weighted_flips == (mode == 0));
        solver_free(s);
    }
    puts("PASS: weighted walk, fallback, root and assumption guards");
}
