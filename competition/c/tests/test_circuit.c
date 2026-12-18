#include "solver.h"
#include <assert.h>
#include <stdio.h>

static Solver *create(Var n) {
    SolverOpts opts = default_opts();
    Solver *s = solver_new_with_opts(&opts);
    for (Var i = 1; i <= n; ++i) assert(solver_new_var(s) == i);
    return s;
}

/* For each input pattern exactly one clause requires a value for out. */
static void gate(Solver *s, Var out, unsigned table) {
    for (unsigned i = 0; i < 8; ++i) {
        Lit clause[] = {mkLit(1, i & 1), mkLit(2, (i >> 1) & 1),
                        mkLit(3, (i >> 2) & 1), mkLit(out, !((table >> i) & 1))};
        assert(solver_add_clause(s, clause, 4));
    }
}

static void compare(unsigned left, unsigned right) {
    Solver *s = create(6);
    gate(s, 4, left);
    gate(s, 5, right);
    /* 6 = 4 XOR 5, asserted true. */
    for (unsigned i = 0; i < 4; i++) {
        Lit row[] = {mkLit(4, i & 1), mkLit(5, i >> 1), mkLit(6, i == 0 || i == 3)};
        assert(solver_add_clause(s, row, 3));
    }
    Lit unit = mkLit(6, false);
    assert(solver_add_clause(s, &unit, 1));
    assert(solver_circuit_conflict(s) == (left == right));
    assert(solver_solve(s) == (left == right ? FALSE : TRUE));
    if (left != right) assert(solver_check_model(s));
    solver_free(s);
}

static void wide(Var n, bool sat) {
    Solver *s = create(n);
    Lit row[34];
    for (Var v = 1; v <= n; ++v) row[v-1] = mkLit(v, true);
    assert(solver_add_clause(s, row, n));
    for (Var v = 1; v <= n; ++v) {
        Lit clause[] = {mkLit(v, false), mkLit(v, false), mkLit(v, false),
                        mkLit(v, false), mkLit(v, false)};
        if (!sat || v < n) solver_add_clause(s, clause, 5);
    }
    /* For the SAT control, the only live lane is in the last batch. */
    assert(solver_circuit_conflict(s) == (!sat && n <= 32));
    if (n <= 32 && !sat) {
        s->proof_file = stdout;
        assert(!solver_circuit_conflict(s));
        s->proof_file = NULL;
        s->interrupted = true;
        assert(!solver_circuit_conflict(s));
    }
    solver_free(s);
}

int main(void) {
    for (unsigned t = 0; t < 256; ++t) {
        compare(t, t);
        compare(t, t ^ (1u << (t % 8)));
    }
    wide(14, false);
    wide(14, true);
    wide(33, false);
    Solver *s = create(2);
    Lit implication[] = {mkLit(1, true), mkLit(2, false)};
    assert(solver_add_clause(s, implication, 2));
    assert(!solver_circuit_conflict(s));
    solver_free(s);
    puts("PASS: circuit truth tables, late witnesses, residual clauses and guards");
}
