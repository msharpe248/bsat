#include "solver.h"
#include "dimacs.h"
#include <assert.h>

static Solver *build(const char *input) {
    SolverOpts o = default_opts();
    o.packing = o.equiv = true;
    Solver *s = solver_new_with_opts(&o);
    assert(s && dimacs_parse_string(s, input) == DIMACS_OK);
    return s;
}

int main(void) {
    Solver *s = build("p cnf 4 6\n1 2 0\n3 4 0\n-1 3 0\n-3 1 0\n-1 -4 0\n-2 -3 0\n");
    assert(solver_solve(s) == TRUE && s->stats.packing_found && solver_check_model(s));
    solver_free(s);

    /* Six cells of a 2 by 3 grid in a non-geometric order. */
    s = build("p cnf 12 13\n7 8 0\n1 2 0\n11 12 0\n3 4 0\n9 10 0\n5 6 0\n"
              "-1 3 0\n-3 5 0\n-7 9 0\n-9 11 0\n-1 7 0\n-3 9 0\n-5 11 0\n");
    s->opts.packing_sweep = s->opts.packing_grid = true;
    assert(solver_solve(s) == TRUE && s->stats.packing_found && solver_check_model(s));
    solver_free(s);

    /* A one-way implication can incorrectly collapse choices together.
       No model in that restriction says nothing about the full formula. */
    s = build("p cnf 4 4\n1 2 0\n3 4 0\n-1 2 0\n-3 4 0\n");
    assert(solver_solve(s) == TRUE && !s->stats.packing_found && solver_check_model(s));
    solver_free(s);

    s = build("p cnf 4 8\n1 2 0\n3 4 0\n-1 3 0\n-3 1 0\n-1 -3 0\n-2 -4 0\n-2 -3 0\n-1 -4 0\n");
    assert(solver_solve(s) == FALSE && !s->stats.packing_found);
    solver_free(s);
    return 0;
}
