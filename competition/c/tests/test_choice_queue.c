#include "../include/solver.h"
#include <assert.h>

static void check_choices(bool eligible) {
    SolverOpts opts = default_opts();
    opts.choice_queue = true;
    opts.preprocess_budget = 0;
    opts.probing = false;
    opts.alternating = true;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    for (Var v = 1; v <= 12; ++v) assert(solver_new_var(s) == v);
    Lit positive[] = {mkLit(1, false), mkLit(2, false)};
    Lit guarded[] = {mkLit(3, true), mkLit(4, false), mkLit(5, false),
                     mkLit(6, false), mkLit(7, false)};
    Lit short_row[] = {mkLit(8, true), mkLit(9, false), mkLit(10, false), mkLit(11, false)};
    Lit two_guards[] = {mkLit(8, true), mkLit(9, true), mkLit(10, false),
                         mkLit(11, false), mkLit(12, false)};
    assert(solver_add_clause(s, positive, 2));
    assert(solver_add_clause(s, guarded, 5));
    assert(solver_add_clause(s, short_row, 4));
    assert(solver_add_clause(s, two_guards, 5));
    Lit assumption = mkLit(12, false);
    assert((eligible ? solver_solve(s) : solver_solve_with_assumptions(s, &assumption, 1)) == TRUE);
    assert(solver_check_model(s) && !s->vmtf.choices);
    if (eligible) {
        for (Var v = 1; v <= 12; ++v) assert(s->vars[v].choice == (v <= 7));
        assert(s->vmtf.count == 12);
    } else assert(s->vars[1].activity == 0);
    solver_free(s);
}

int main(void) {
    check_choices(true);
    check_choices(false);
    return 0;
}
