#include "solver.h"
#include <assert.h>

int main(void) {
    /* Each polarity pattern forbids exactly one of eight assignments. */
    unsigned repairs = 0;
    for (unsigned mask = 1; mask <= 255; ++mask) {
        SolverOpts o = default_opts();
        o.seed = mask;
        o.witness = true;
        Solver *s = solver_new_with_opts(&o);
        assert(s);
        for (Var v = 1; v <= 3; ++v) assert(solver_new_var(s));
        for (unsigned i = 0; i < 8; ++i) {
            if (!(mask & (1u << i))) continue;
            Lit c[] = {mkLit(1, !!(i&1)), mkLit(2, !!(i&2)), mkLit(3, !!(i&4))};
            assert(solver_add_clause(s, c, 3));
        }
        assert(solver_solve(s) == (mask == 255 ? FALSE : TRUE));
        if (mask < 255) assert(solver_check_model(s));
        else assert(!s->stats.witness_found);
        repairs += s->stats.witness_found && s->stats.witness_moves;
        solver_free(s);
    }
    assert(repairs);
    return 0;
}
