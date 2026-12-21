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

/* A conflicting pair of implications visits a choice and an auxiliary.
   Both earn activity, only the choice moves in the filtered queue. */
static void check_promotions(bool filter) {
    SolverOpts opts = default_opts();
    opts.alternating = true;
    opts.phase_saving = false;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    for (Var v = 1; v <= 3; ++v) assert(solver_new_var(s) == v);
    Lit left[] = {mkLit(1, true), mkLit(2, false)};
    Lit right[] = {mkLit(1, true), mkLit(2, true)};
    assert(solver_add_clause(s, left, 2) && solver_add_clause(s, right, 2));
    solver_vmtf_bump(s, 1);
    s->vmtf.choices = filter;
    s->vars[1].choice = true;
    uint64_t old = s->vmtf.nodes[2].stamp;
    assert(solver_decide(s));
    CRef conflict = solver_propagate(s);
    assert(conflict == BINARY_CONFLICT);
    Lit learned[3];
    uint32_t size;
    Level level;
    solver_analyze(s, conflict, learned, &size, &level);
    assert(size == 1 && learned[0] == mkLit(1, true));
    assert(s->vars[1].activity > 0 && s->vars[2].activity > 0);
    assert((s->vmtf.nodes[2].stamp == old) == filter);
    solver_free(s);
}

int main(void) {
    check_choices(true);
    check_choices(false);
    check_promotions(true);
    check_promotions(false);
    return 0;
}
