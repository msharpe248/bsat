#include "solver.h"
#include <assert.h>
#include <stdio.h>

/* Three rows with two choices. Enumerate all subsets of the six column
   exclusions. Removing any one lets its two rows share that column. */
static void check(unsigned mask, bool chains) {
    SolverOpts opts = default_opts();
    opts.matching = true;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    for (Var v = 1; v <= 12; ++v) assert(solver_new_var(s) == v);
    for (unsigned r = 0; r < 3; r++) {
        Lit row[] = {mkLit(1+2*r,false), mkLit(2+2*r,false)};
        assert(solver_add_clause(s, row, 2));
    }
    for (unsigned i = 0; i < 64; i++) {
        Lit filler[] = {mkLit(11,true), mkLit(12,true)};
        assert(solver_add_clause(s, filler, 2));
    }
    unsigned bit = 0;
    for (Var v = 1; v <= 4; v++) {
        for (Var u = v+2; u <= 6; u += 2) {
            if (!(mask & (1u << bit++))) continue;
            Lit edge[] = {mkLit(v,true), mkLit(u,true)};
            if (chains) {
                Lit imply[] = {edge[0], mkLit(v+6,false)};
                assert(solver_add_clause(s, imply, 2));
                edge[0] = neg(imply[1]);
            }
            assert(solver_add_clause(s, edge, 2));
        }
    }
    assert(solver_matching_conflict(s) == (mask == 63));
    assert(solver_solve(s) == (mask == 63 ? FALSE : TRUE));
    if (mask != 63) assert(solver_check_model(s));
    else assert(!s->stats.conflicts);
    solver_free(s);
}

int main(void) {
    for (unsigned mask = 0; mask < 64; mask++) {
        check(mask, false);
        check(mask, true);
    }
    puts("PASS: direct and implied matching exclusions and missing-edge controls");
}
