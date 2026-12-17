/* Two disjoint triples and a third overlapping both. A satisfying pair
   must be allowed across the first two groups and meet the third. */
#include "solver.h"
#include "dimacs.h"
#include <assert.h>
#include <stdio.h>

static void pairs(unsigned mask, uint32_t limit) {
    SolverOpts opts = default_opts();
    opts.cover_walk = limit;
    opts.seed = mask + 1;
    opts.accounting = true;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    assert(dimacs_parse_string(s, "p cnf 6 3\n1 2 3 0\n4 5 6 0\n1 2 4 0\n") == DIMACS_OK);
    bool sat = false;
    for (unsigned i = 0; i < 9; ++i) {
        if (!(mask & (1u << i))) {
            if (i / 3 < 2 || i % 3 == 0) sat = true;
            continue;
        }
        Lit pair[] = {mkLit(1 + i / 3, true), mkLit(4 + i % 3, true)};
        assert(solver_add_clause(s, pair, 2));
    }
    assert(solver_solve(s) == (sat ? TRUE : FALSE));
    assert(!s->error && !s->local_search.state);
    assert(s->local_search.cover_flips <= limit);
    assert(s->accounting.calls[ACCOUNT_PRE_COVER_WALK] == (limit != 0));
    assert(s->accounting.seconds[ACCOUNT_PRE_COVER_WALK] <= s->accounting.seconds[ACCOUNT_PREPROCESS]);
    if (!sat || (limit == 1 && mask)) assert(s->local_search.cover_flips == limit);
    if (!mask) assert(!s->local_search.cover_flips);
    if (sat) assert(solver_check_model(s));
    solver_free(s);
}

int main(void) {
    for (unsigned mask = 0; mask < 512; ++mask) {
        pairs(mask, 1);  /* A single flip cannot satisfy both triples. */
        pairs(mask, 64);
    }
    pairs(1, 0);
    for (int mode = 0; mode < 8; ++mode) {
        SolverOpts opts = default_opts();
        opts.cover_walk = 100;
        if (mode == 1) opts.max_conflicts = 10;
        if (mode == 2) opts.max_decisions = 10;
        if (mode == 3) opts.preprocess_budget = 0;
        if (mode == 4) opts.reuse_learnts = true;
        Solver *s = solver_new_with_opts(&opts);
        assert(s);
        assert(dimacs_parse_string(s, "p cnf 4 2\n1 2 3 0\n-2 -4 0\n") == DIMACS_OK);
        if (mode != 7) {
            Lit group[] = {mkLit(1, false), mkLit(2, false), mkLit(4, false)};
            assert(solver_add_clause(s, group, 3));
        }
        if (mode == 5) {
            Lit mixed[] = {mkLit(3, true), mkLit(2, false)};
            assert(solver_add_clause(s, mixed, 2));
        }
        if (mode == 6) {
            Lit unit = mkLit(1, true);
            assert(solver_add_clause(s, &unit, 1));
        }
        assert(solver_solve(s) == TRUE && solver_check_model(s));
        if (mode == 6) assert(solver_model_value(s, 1) == FALSE);
        if (mode == 0) assert(s->local_search.cover_flips && !s->stats.conflicts);
        else assert(!s->local_search.cover_flips);
        Lit assumptions[] = {mkLit(1, true), mkLit(2, true), mkLit(3, true)};
        assert(solver_solve_with_assumptions(s, assumptions, 3) == FALSE);
        assert(!s->local_search.cover_flips);
        solver_free(s);
    }
    puts("PASS: cover walk, exact flip bounds, CDCL fallback, roots and query isolation");
}
