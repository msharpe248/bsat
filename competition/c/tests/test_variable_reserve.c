#include "bsat.h"
#include "../src/query_state.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void check_initialization(void) {
    for (int lrb = 0; lrb <= 1; ++lrb) {
        SolverOpts opts = default_opts();
        opts.lrb = lrb;
        opts.rephase = true;
        Solver *s = solver_new_with_opts(&opts);
        Solver *ordinary = solver_new_with_opts(&opts);
        assert(s && ordinary);
        assert(solver_reserve_variables(s, 0) && !s->var_capacity);
        assert(solver_reserve_variables(s, 257));
        assert(s->var_capacity == 257 && s->watches->num_vars == 257);
        assert(!s->num_vars && !s->order.size && !s->trail_size);
        for (Var v = 1; v <= 257; ++v) {
            assert(solver_new_var(s) == v && solver_new_var(ordinary) == v);
            assert(s->vars[v].heap_pos == ordinary->vars[v].heap_pos);
            assert(s->order.heap[v - 1] == ordinary->order.heap[v - 1]);
            assert(s->vars[v].level == INVALID_LEVEL && s->vars[v].reason == INVALID_CLAUSE);
            assert(!s->vars[v].polarity && !s->frozen[v] && !s->seen[v]);
            assert(s->values[v] == UNDEF && s->binary_reasons[v] == LIT_UNDEF);
            assert(s->lit_values[2*v] == UNDEF && s->lit_values[2*v+1] == UNDEF);
            assert(s->rephase.best_phase[v] == UNDEF && s->rephase.target_phase[v] == UNDEF);
            if (lrb) assert(s->lrb_last_conflict[v] == 0);
        }
        assert(solver_memory(s).variables < solver_memory(ordinary).variables);
        assert(solver_memory(s).watches < solver_memory(ordinary).watches);
        solver_free(ordinary);
        solver_free(s);
    }
    Solver *invalid = solver_new();
    assert(invalid && !solver_reserve_variables(invalid, MAX_VARS + 1));
    assert(invalid->error && !invalid->num_vars && !invalid->var_capacity);
    solver_free(invalid);
}

static void check_assumption_levels(void) {
    SolverOpts opts = default_opts();
    opts.reuse_learnts = true;
    opts.elim = opts.bce = opts.local_search = false;
    Solver *s = solver_new_with_opts(&opts);
    assert(s && solver_reserve_variables(s, 129));
    for (Var i = 1; i <= 129; ++i) assert(solver_new_var(s) == i);
    Lit assumptions[200];
    for (unsigned i = 0; i < 200; ++i) assumptions[i] = mkLit(129, false);
    assert(solver_solve_with_assumptions(s, assumptions, 200) == TRUE);
    assert(solver_model_value(s, 129) == TRUE);
    size_t capacity = s->trail_limits_capacity;
    assert(capacity > 329);
    assert(solver_solve_with_assumptions(s, assumptions, 1) == TRUE);
    assert(s->reused_solves && s->trail_limits_capacity == capacity);
    assumptions[1] = neg(assumptions[0]);
    assert(solver_solve_with_assumptions(s, assumptions, 2) == FALSE);
    assert(solver_solve(s) == TRUE && !s->error);
    solver_free(s);
}

static void check_transferred_input(void) {
    /* A negative highest ID in each column. Include it in a tautology
       as well: normalization does not define the public namespace. */
    const int rows[][3] = {{-257, 1, 2}, {1, -257, 2}, {1, 2, -257}, {257, -257}};
    for (unsigned index = 0; index < 4; ++index) {
        for (int frozen = 0; frozen <= 1; ++frozen) {
            bsat *s = bsat_create(BSAT_ABI_VERSION, BSAT_REUSE_LEARNTS | BSAT_CERTIFICATES);
            assert(s && (!frozen || bsat_freeze(s, 1)));
            int (*buffer)[3] = malloc(2 * sizeof *buffer);
            assert(buffer);
            memcpy(buffer[0], rows[index], sizeof *buffer);
            memcpy(buffer[1], (int[3]){1, 2, 0}, sizeof *buffer);
            assert(bsat_take_clauses3(s, &buffer, 2) && !buffer);
            int force = 257;
            assert(bsat_solve(s, &force, 1) == BSAT_SAT && bsat_value(s, 257) == 257);
            int extra[] = {-257, 258};
            assert(bsat_add_clause(s, extra, 2));
            assert(bsat_freeze(s, 258));
            assert(bsat_checkpoint(s) && bsat_is_frozen(s, 258));
            if (frozen) assert(bsat_is_frozen(s, 1));
            int reject[] = {257, -258};
            assert(bsat_solve(s, reject, 2) == BSAT_UNSAT);
            assert(bsat_solve(s, &force, 1) == BSAT_SAT && bsat_value(s, 258) == 258);
            bsat_destroy(s);
        }
    }
}

int main(void) {
    check_initialization();
    check_assumption_levels();
    check_transferred_input();
    puts("PASS: exact variable capacity, initialization, heap order, assumptions and checkpoint growth");
}
