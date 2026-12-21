#include "solver.h"
#include <assert.h>
#include <stdio.h>

static void pair(Solver *s, int a, int b) {
    Lit ls[] = {mkLit(abs(a), a < 0), mkLit(abs(b), b < 0)};
    assert(solver_add_clause(s, ls, 2));
}

static Solver *fixture(unsigned seed, bool impossible) {
    SolverOpts opts = default_opts();
    assert(!opts.assignment_walk);
    opts.assignment_walk = true;
    opts.seed = seed;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    for (Var v = 1; v <= 8; ++v) assert(solver_new_var(s) == v);
    pair(s, 1, 2);
    pair(s, 3, 4);
    /* The exclusions between 1 and 3 and between 2 and 4 are indirect.
       The cycle and duplicate arc exercise closure deduplication. */
    pair(s, -1, 5);
    pair(s, -5, 7);
    pair(s, -7, 5);
    pair(s, -7, -3);
    pair(s, -2, 6);
    pair(s, -2, 6);
    pair(s, -6, 8);
    pair(s, -8, -4);
    if (impossible) {
        pair(s, -1, -4);
        pair(s, -2, -3);
    }
    return s;
}

/* Two-color a cycle. Each option consumes one incident edge of each
 * direction for its color. Split one exclusion through an auxiliary. */
static Solver *cycle(unsigned n) {
    SolverOpts opts = default_opts();
    assert(!opts.assignment_cover);
    opts.assignment_cover = true;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    int aux = 2*n + 1;
    for (int i = 1; i <= aux; ++i) assert(solver_new_var(s) == (Var)i);
    for (unsigned i = 0; i < n; ++i) {
        int x = 2*i+1, y = 2*((i+1)%n)+1;
        pair(s, x, x+1);
        if (i) pair(s, -x, -y);
        else {
            pair(s, -x, aux);
            pair(s, -aux, -y);
        }
        pair(s, -x-1, -y-1);
    }
    return s;
}

static int stop_cover(void *state) {
    return ((Solver *)state)->stats.assignment_cover_nodes > 0;
}

static void test_cover(void) {
    Solver *s = cycle(4);
    assert(solver_solve(s) == TRUE && s->stats.assignment_cover_found);
    assert(s->stats.assignment_cover_nodes == 4 && solver_check_model(s));
    solver_free(s);

    s = cycle(5);
    assert(!solver_assignment_walk(s) && s->stats.assignment_cover_nodes >= 2);
    assert(!s->base_unsat && !s->trail_size && !s->stats.assignment_cover_found);
    assert(solver_solve(s) == FALSE);
    solver_free(s);

    s = cycle(4);
    Lit assumptions[] = {mkLit(1, false), mkLit(3, false)};
    assert(solver_solve_with_assumptions(s, assumptions, 2) == FALSE);
    assert(!s->stats.assignment_cover_nodes);
    solver_free(s);

    s = cycle(4097);
    solver_set_terminate(s, s, stop_cover);
    assert(!solver_assignment_walk(s) && s->cancelled && s->stats.assignment_cover_nodes);
    assert(!s->base_unsat && !s->trail_size);
    for (Var v = 1; v <= s->num_vars; ++v) assert(s->values[v] == UNDEF);
    solver_free(s);

    s = fixture(1, false);
    s->opts.assignment_cover = true;
    assert(solver_solve(s) == TRUE && s->stats.assignment_found);
    assert(!s->stats.assignment_cover_nodes && solver_check_model(s));
    solver_free(s);
}

/* Each block uses all eight incident edges of K9. Group opposite
 * directions together so the edges of offset one form a cover. */
static Solver *overlap(void) {
    SolverOpts opts = default_opts();
    assert(!opts.cover_bp);
    opts.cover_bp = COVER_BP_STANDARD;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    for (Var v = 1; v <= 36; ++v) assert(solver_new_var(s) == v);
    for (unsigned i = 0; i < 9; ++i) {
        Lit port[4][2];
        for (unsigned k = 0; k < 4; ++k) {
            port[k/2][k%2] = mkLit(4*i+k+1, false);
            port[2+k/2][k%2] = mkLit(4*((i+8-k)%9)+k+1, false);
        }
        for (unsigned j = 0; j < 4; ++j) {
            unsigned h = (j+1)%4;
            Lit row[] = {port[j][0], port[j][1], port[h][0], port[h][1]};
            assert(solver_add_clause(s, row, 4));
        }
    }
    return s;
}

/* A regular graph with no planted choice. Shuffle the ten incident
 * edges at each vertex into four groups of size two or three. */
static Solver *shuffled_cover(void) {
    enum { N = 81 };
    Solver *s = solver_new();
    assert(s);
    s->opts.cover_bp = COVER_BP_DEEP;
    for (Var v = 1; v <= 5*N; ++v) assert(solver_new_var(s) == v);
    const unsigned offset[] = {1, 5, 13, 24, 36};
    uint32_t rng = 105;
    for (unsigned i = 0; i < N; ++i) {
        Lit edges[10];
        for (unsigned j = 0; j < 5; ++j) {
            edges[j] = mkLit(5*i+j+1, false);
            edges[j+5] = mkLit(5*((i+N-offset[j])%N)+j+1, false);
        }
        for (unsigned j = 10; j > 1; --j) {
            unsigned k = bsat_random(&rng)%j;
            Lit tmp = edges[k]; edges[k] = edges[j-1]; edges[j-1] = tmp;
        }
        const unsigned start[] = {0, 2, 5, 8, 10, 12};
        for (unsigned j = 0; j < 4; ++j) {
            Lit row[6];
            unsigned size = 0;
            for (unsigned k = start[j]; k < start[j+2]; ++k) row[size++] = edges[k%10];
            assert(solver_add_clause(s, row, size));
        }
    }
    return s;
}

static int stop_deep(void *state) {
    return ((Solver *)state)->stats.cover_bp_nodes > 256*2048 + 64*700;
}

static void test_deep(void) {
    Solver *s = shuffled_cover();
    solver_set_terminate(s, s, stop_deep);
    assert(!solver_cover_bp(s));
    assert(s->interrupted && s->cancelled && stop_deep(s));
    assert(!s->trail_size && !s->base_unsat);
    for (Var v = 1; v <= s->num_vars; ++v) assert(s->values[v] == UNDEF);
    solver_free(s);
}

static int stop_bp(void *state) {
    return ((Solver *)state)->stats.cover_bp_nodes > 0;
}

static void test_overlap(void) {
    Solver *s = overlap();
    assert(solver_solve(s) == TRUE && s->stats.cover_bp_found);
    assert(s->stats.cover_bp_decisions && solver_check_model(s));
    solver_free(s);

    s = overlap();
    solver_set_terminate(s, s, stop_bp);
    assert(!solver_cover_bp(s) && s->cancelled && s->interrupted);
    assert(!s->trail_size && !s->base_unsat);
    for (Var v = 1; v <= 36; ++v) assert(s->values[v] == UNDEF);
    solver_free(s);

    /* The input permits more than one choice per row. A triangle
     * of positive pairs forces at least two, invalidating any cover. */
    s = overlap();
    pair(s, 1, 2);
    pair(s, 1, 3);
    pair(s, 2, 3);
    assert(!solver_cover_bp(s) && s->stats.cover_bp_nodes);
    assert(!s->trail_size && !s->base_unsat);
    assert(solver_solve(s) == TRUE && !s->stats.cover_bp_found && solver_check_model(s));
    solver_free(s);

    s = overlap();
    Lit assumption = mkLit(1, true);
    assert(solver_solve_with_assumptions(s, &assumption, 1) == TRUE);
    assert(!s->stats.cover_bp_nodes && solver_check_model(s));
    solver_free(s);
}

static int stop(void *state) {
    return ((Solver *)state)->stats.assignment_moves > 0;
}

static Solver *direct_cycle(unsigned n, unsigned seed) {
    SolverOpts o = default_opts();
    assert(!o.tabu_walk);
    o.seed = seed;
    o.assignment_walk = o.direct_walk = o.tabu_walk = true;
    Solver *s = solver_new_with_opts(&o);
    assert(s);
    for (unsigned i = 1; i <= 2*n; ++i) assert(solver_new_var(s) == i);
    /* Visit alternate vertices first so the initial choices can clash. */
    for (unsigned side = 0; side < 2; ++side)
        for (unsigned i = side; i < n; i += 2) pair(s, 2*i+1, 2*i+2);
    for (unsigned i = 0; i < n; ++i) {
        int x = 2*i+1, y = 2*((i+1)%n)+1;
        pair(s, -x, -y);
        pair(s, -x-1, -y-1);
    }
    return s;
}

static int stop_long_walk(void *state) {
    return ((Solver *)state)->stats.assignment_moves >= 400000;
}

static void test_graph_budget(void) {
    /* K9 cannot use eight colors. The other rows lift the row count
       above the extended budget threshold. Each move charges at least
       65 rows and 16 incident edges, so 400k moves exceed 32M work. */
    for (unsigned automatic = 0; automatic < 2; ++automatic) {
        Solver *s = solver_new();
        assert(s);
        s->opts.assignment_walk = s->opts.direct_walk = true;
        s->opts.graph_tabu = automatic;
        s->opts.tabu_walk = !automatic;
        for (unsigned i = 1; i <= 65*8; ++i) assert(solver_new_var(s) == i);
        for (int i = 0; i < 65; ++i) {
            Lit row[8];
            for (int j = 0; j < 8; ++j) {
                int v = 8*i+j+1;
                row[j] = mkLit(v, false);
                if (i < 9)
                    for (int k = 0; k < i; ++k) pair(s, -v, -(8*k+j+1));
            }
            assert(solver_add_clause(s, row, 8));
        }
        solver_set_terminate(s, s, stop_long_walk);
        assert(!solver_assignment_walk(s) && s->stats.tabu_used);
        assert(s->cancelled == automatic && stop_long_walk(s) == (int)automatic);
        assert(!s->base_unsat && !s->trail_size && !s->stats.assignment_found);
        solver_free(s);
    }
}

static void test_matching_exclusions(void) {
    /* A cycle with permuted edge labels, then three near misses. */
    for (unsigned variant = 0; variant < 4; ++variant) {
        Solver *s = solver_new();
        assert(s && !s->opts.graph_tabu);
        s->opts.assignment_walk = s->opts.direct_walk = s->opts.graph_tabu = true;
        for (unsigned i = 1; i <= 24; ++i) assert(solver_new_var(s) == i);
        for (int i = 0; i < 6; ++i) {
            Lit row[4];
            for (int j = 0; j < 4; ++j) row[j] = mkLit(4*i+j+1, false);
            assert(solver_add_clause(s, row, 4));
            for (int j = 0; j < 4; ++j) {
                if (variant == 1 && !i && !j) continue; /* Missing edge */
                int other = (i+1)%6;
                if (variant == 2 && !i && !j) other = 5; /* Two peers in one row */
                if (variant == 3 && !i && j == 1) other = 3; /* Different neighbors */
                pair(s, -(4*i+j+1), -(4*other+(j+1)%4+1));
            }
        }
        assert(solver_solve(s) == TRUE && solver_check_model(s));
        assert(s->stats.assignment_found && s->stats.tabu_used == (variant == 0));
        solver_free(s);
    }
}

static void test_tabu_walk(void) {
    bool moved = false;
    for (unsigned seed = 1; seed <= 8; ++seed) {
        Solver *s = direct_cycle(12, seed);
        assert(solver_solve(s) == TRUE && solver_check_model(s));
        moved |= s->stats.assignment_found && s->stats.assignment_moves;
        solver_free(s);
    }
    assert(moved);
    Solver *s = direct_cycle(11, 1);
    solver_set_terminate(s, s, stop);
    assert(!solver_assignment_walk(s) && s->cancelled && s->stats.assignment_moves);
    assert(!s->trail_size && !s->base_unsat);
    for (Var v = 1; v <= s->num_vars; ++v) assert(s->values[v] == UNDEF);
    solver_free(s);

    s = direct_cycle(5, 1);
    assert(solver_solve(s) == FALSE && !s->stats.assignment_found);
    solver_free(s);
}

int main(void) {
    test_graph_budget();
    test_matching_exclusions();
    test_tabu_walk();
    test_cover();
    test_overlap();
    test_deep();
    for (unsigned seed = 1; seed <= 32; ++seed) {
        Solver *s = fixture(seed, false);
        assert(solver_solve(s) == TRUE && s->stats.assignment_found);
        assert(solver_check_model(s));
        assert(s->qhead == 8 && s->trail_size == 8);
        assert(s->values[1] == s->values[7] && s->values[2] == s->values[8]);
        solver_free(s);
    }
    Solver *s = fixture(1, true);
    solver_set_terminate(s, s, stop);
    assert(!solver_assignment_walk(s) && s->cancelled && s->stats.assignment_moves);
    assert(!s->trail_size && !s->base_unsat);
    for (Var v = 1; v <= 8; ++v) assert(s->values[v] == UNDEF);
    solver_free(s);

    s = fixture(2, true);
    assert(solver_solve(s) == FALSE);
    assert(s->stats.assignment_moves && !s->stats.assignment_found);
    solver_free(s);

    s = fixture(3, false);
    pair(s, 1, 4);  /* Overlapping rows are unsupported. */
    assert(!solver_assignment_walk(s) && !s->trail_size);
    assert(solver_solve(s) == TRUE && solver_check_model(s));
    solver_free(s);

    s = fixture(4, false);
    Lit assumptions[] = {mkLit(1, false), mkLit(3, false)};
    assert(solver_solve_with_assumptions(s, assumptions, 2) == FALSE);
    assert(!s->stats.assignment_found && !s->stats.assignment_moves);
    solver_free(s);

    /* Root reduction creates two choice rows. A two-premise Horn rule
       and a binary implication restore both auxiliaries. */
    SolverOpts opts = default_opts();
    opts.assignment_walk = true;
    s = solver_new_with_opts(&opts);
    for (Var v = 1; v <= 9; ++v) assert(solver_new_var(s) == v);
    Lit unit = mkLit(5, false);
    assert(solver_add_clause(s, &unit, 1));
    Lit rows[][3] = {{neg(unit), mkLit(1, false), mkLit(2, false)},
                     {neg(unit), mkLit(3, false), mkLit(4, false)}};
    for (int i = 0; i < 2; ++i) assert(solver_add_clause(s, rows[i], 3));
    for (int x = 1; x <= 2; ++x) pair(s, -x, 6);
    for (int x = 3; x <= 4; ++x) pair(s, -x, 7);
    pair(s, -8, 9);
    Lit rule[] = {mkLit(6, true), mkLit(7, true), mkLit(8, false)};
    assert(solver_add_clause(s, rule, 3));
    assert(solver_solve(s) == TRUE && s->stats.assignment_found);
    for (Var v = 5; v <= 9; ++v) assert(s->values[v] == TRUE);
    assert(solver_check_model(s));
    solver_free(s);

    s = fixture(5, false);
    Lit root = mkLit(1, false);
    assert(solver_add_clause(s, &root, 1));
    assert(solver_solve(s) == TRUE);
    assert(solver_check_model(s) && s->values[1] == TRUE);
    solver_free(s);
    puts("PASS: binary implication closure, model check, fallback and cancellation");
}
