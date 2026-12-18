#include "solver.h"
#include <assert.h>
#include <stdio.h>

/* Two groups of three choices, with arbitrary exclusions across groups.
   Guard 7 is true. The second group is either required unconditionally
   (8 or 9 with 9 false), or triggered by selecting any first option. */
static void trial(unsigned mask, bool conditional, unsigned budget) {
    SolverOpts opts = default_opts();
    assert(!opts.support_budget);
    opts.support_budget = budget;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    for (unsigned v = 1; v <= 9; ++v) assert(solver_new_var(s) == v);
    Lit root = mkLit(7, false);
    assert(solver_add_clause(s, &root, 1));
    for (unsigned i = 0; i < 2; i++) {
        Lit row[] = {mkLit(7+i, true), mkLit(1+3*i, false),
                     mkLit(2+3*i, false), mkLit(3+3*i, false)};
        assert(solver_add_clause(s, row, 4));
    }
    if (conditional) {
        for (Var v = 1; v <= 3; v++) {
            Lit imply[] = {mkLit(v,true), mkLit(8,false)};
            assert(solver_add_clause(s, imply, 2));
        }
    } else {
        Lit force[] = {mkLit(8,false), mkLit(9,false)}, unit = mkLit(9,true);
        assert(solver_add_clause(s, force, 2));
        assert(solver_add_clause(s, &unit, 1));
    }
    for (unsigned k = 0; k < 9; k++) if (mask & (1u << k)) {
        Lit pair[] = {mkLit(1+k/3,true), mkLit(4+k%3,true)};
        assert(solver_add_clause(s, pair, 2));
    }
    /* Redundant within-row exclusions put the tiny test above the filter. */
    for (unsigned k = 0; k < 64; k++) {
        Lit pair[] = {mkLit(1,true), mkLit(2,true)};
        assert(solver_add_clause(s, pair, 2));
    }
    bool sat = mask != 511;
    assert(solver_solve(s) == (sat ? TRUE : FALSE));
    assert(!s->error && s->stats.support_nodes <= budget);
    if (sat) assert(solver_check_model(s));
    if (!sat && budget > 1) {
        assert(s->stats.support_nodes > 1);
        assert(!s->stats.conflicts);
    }
    solver_free(s);
}

/* The first two alternatives conflict immediately. The third can survive
 * or the node budget can end the search. Neither can leave proof clauses. */
static void no_partial_proof(unsigned budget, bool unsat) {
    SolverOpts opts = default_opts();
    opts.support_budget = budget;
    Solver *s = solver_new_with_opts(&opts);
    for (Var v = 1; v <= 6; ++v) assert(solver_new_var(s) == v);
    for (Var a = 1; a <= 4; a += 3) {
        Lit row[] = {mkLit(a, false), mkLit(a + 1, false), mkLit(a + 2, false)};
        assert(solver_add_clause(s, row, 3));
    }
    for (Var a = 1; a <= (unsat ? 3u : 2u); ++a)
        for (Var b = 4; b <= 6; ++b) {
            Lit pair[] = {mkLit(a, true), mkLit(b, true)};
            assert(solver_add_clause(s, pair, 2));
        }
    s->proof_file = tmpfile();
    assert(s->proof_file);
    assert(solver_support_conflict(s) == unsat);
    assert((ftell(s->proof_file) > 0) == unsat);
    assert(s->stats.support_nodes == (unsat || budget == 1 ? 1u : 3u));
    assert(!s->error);
    solver_free(s);
}

int main(void) {
    no_partial_proof(1, false);
    no_partial_proof(100, false);
    no_partial_proof(100, true);
    for (unsigned mask = 0; mask <= 511; ++mask) {
        trial(mask, false, 100);
        trial(mask, true, 100);
    }
    trial(511, true, 1);
    trial(511, false, 0);
    puts("PASS: conditional supports, exclusions, satisfiable controls and fallback");
}
