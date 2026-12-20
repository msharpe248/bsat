/* Try a reflected model on sequences with forbidden same-color sums.
 * Reflection is a guess, never a symmetry claim. Only a checked model
 * leaves the private solver. Failed trials cannot change the original CNF. */
#include "../include/solver.h"
#include "../include/local_search.h"

enum { MAX_ROWS = 512, MAX_WIDTH = 8, MIRROR_VARS = 4096, CONFLICTS = 350000 };

typedef struct {
    const Lit *row[MAX_ROWS];
    unsigned width[MAX_ROWS], count, boundary, offset;
    unsigned index[MIRROR_VARS+1];
    Var component[MIRROR_VARS+1];
} Sequence;

static Var color(Sequence *q, Var x) {
    while (x != q->component[x]) {
        q->component[x] = q->component[q->component[x]];
        x = q->component[x];
    }
    return x;
}

/* Positive clauses give the sequence order. Boundary clauses can share
 * variables, so use their last occurrence and skip the overlapping prefix
 * when proposing equalities. Negative triples must agree on an offset d:
 * with zero-based row indices i < j < k, i + j + d = k. */
static bool sequence(Solver *s, Sequence *q) {
    for (Var x = 1; x <= s->num_vars; ++x) q->component[x] = x;
    for (size_t i = 0; i < s->input_size; ) {
        size_t start = i;
        bool positive = true;
        while (s->input[i]) {
            Lit l = s->input[i++];
            if (var(l) > s->num_vars) return false;
            if (sign(l)) positive = false;
        }
        size_t width = i++ - start;
        if (!positive) continue;
        if (q->count == MAX_ROWS || width < 2 || width > MAX_WIDTH) return false;
        q->row[q->count] = s->input + start;
        q->width[q->count++] = (unsigned)width;
        for (size_t j = start; j < start+width; ++j) {
            Var x = var(s->input[j]);
            if (q->index[x]) q->boundary = q->count;
            q->index[x] = q->count;
        }
    }
    if (q->count < 16 || q->boundary > q->count/4) return false;
    unsigned triples = 0;
    for (size_t i = 0; i < s->input_size; ) {
        size_t start = i;
        while (s->input[i]) ++i;
        if (i++ - start != 3) continue;
        const Lit *ls = s->input + start;
        if (!sign(ls[0]) || !sign(ls[1]) || !sign(ls[2])) continue;
        Var a = var(ls[0]), b = var(ls[1]), c = var(ls[2]);
        unsigned x = q->index[a], y = q->index[b], z = q->index[c];
        if (!x || !y || !z || x == y || x == z || y == z) return false;
        unsigned high = MAX(MAX(x, y), z);
        unsigned sum = x + y + z - high;
        if (sum > high) return false;
        unsigned d = high - sum + 1;
        if (triples && q->offset != d) return false;
        q->offset = d;
        Var root = color(q, c);
        q->component[color(q, a)] = root;
        q->component[color(q, b)] = root;
        ++triples;
    }
    return triples >= 3*q->count && q->offset < q->count/2;
}

/* For values d..n+d-1, complementary pairs sum to n+d. */
static bool constrain(Solver *trial, Sequence *q, unsigned *pairs) {
    unsigned axis = q->count - q->offset;
    for (unsigned i = q->boundary; 2*i < axis; ++i) {
        unsigned j = axis-i;
        for (unsigned a = 0; a < q->width[i]; ++a) {
            Lit x = q->row[i][a];
            for (unsigned b = 0; b < q->width[j]; ++b) {
                Lit y = q->row[j][b];
                if (color(q, var(x)) != color(q, var(y))) continue;
                Lit fwd[] = {neg(x), y}, rev[] = {x, neg(y)};
                if (!solver_add_clause(trial, fwd, 2) || !solver_add_clause(trial, rev, 2))
                    return false;
                ++*pairs;
            }
        }
    }
    return *pairs >= q->count;
}

static int stop_trial(void *state) {
    return solver_budget_exhausted(state);
}

bool solver_try_mirror(Solver *s) {
    if (!s->input || s->input_size > 300000 || s->num_vars > MIRROR_VARS ||
        s->trail_size || solver_budget_exhausted_now(s)) return false;
    Sequence q = {0};
    if (!sequence(s, &q) || solver_budget_exhausted_now(s)) return false;

    SolverOpts opts = default_opts();
    opts.max_conflicts = CONFLICTS;
    opts.seed = s->opts.seed;
    opts.quiet = true;
    Solver *trial = solver_new_with_opts(&opts);
    if (!trial) { s->error = true; return false; }
    solver_set_terminate(trial, s, stop_trial);
    bool found = false;
    unsigned pairs = 0;
    for (Var v = 1; v <= s->num_vars; ++v)
        if (!solver_new_var(trial)) goto done;
    for (size_t i = 0; i < s->input_size; ) {
        size_t start = i;
        while (s->input[i]) ++i;
        if (solver_budget_exhausted(s) ||
            !solver_add_clause(trial, s->input + start, (uint32_t)(i-start))) goto done;
        ++i;
    }
    if (!constrain(trial, &q, &pairs)) goto done;
    if (solver_solve(trial) == TRUE && !trial->error) {
        bool model[MIRROR_VARS+1];
        for (Var v = 1; v <= s->num_vars; ++v)
            model[v] = trial->values[v] == TRUE;
        found = solver_try_model(s, model);
    }
done:
    s->stats.mirror_pairs = pairs;
    s->stats.mirror_conflicts = trial->stats.conflicts;
    s->stats.mirror_found = found;
    s->error |= trial->error;
    solver_free(trial);
    return found;
}
