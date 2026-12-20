/* Try a reflected model on sequences with forbidden same-color sums.
 * Reflection is a guess, never a symmetry claim. Only a checked model
 * leaves the private solver. Failed trials cannot change the original CNF. */
#include "../include/solver.h"
#include "../include/local_search.h"
#include "../include/pb_enc.h"

enum { MAX_ROWS = 512, MAX_WIDTH = 8, MIRROR_VARS = 4096, CONFLICTS = 350000 };

typedef enum { STRICT, PARTIAL, RELAXED } Reflection;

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
static bool constrain(Solver *trial, Sequence *q, Reflection mode,
                      unsigned *pairs, unsigned *limit) {
    Lit exceptions[MAX_ROWS/2];
    unsigned used = 0;
    unsigned axis = q->count - q->offset;
    unsigned end = (axis + 1)/2;
    if (mode == PARTIAL) {
        /* Omit the innermost eighth before building the trial. There
         * are no selector variables or extra clauses for these rows. */
        *limit = (end - q->boundary + 7)/8;
        end -= *limit;
    }
    for (unsigned i = q->boundary; i < end; ++i) {
        unsigned j = axis-i;
        Lit exception = 0;
        for (unsigned a = 0; a < q->width[i]; ++a) {
            Lit x = q->row[i][a];
            for (unsigned b = 0; b < q->width[j]; ++b) {
                Lit y = q->row[j][b];
                if (color(q, var(x)) != color(q, var(y))) continue;
                /* Both directions for every shared color use the same
                 * exception. A color change costs one row, not two bits. */
                if (mode == RELAXED && !exception) {
                    Var v = solver_new_var(trial);
                    if (v == INVALID_VAR) return false;
                    exceptions[used++] = exception = mkLit(v, false);
                }
                Lit fwd[] = {neg(x), y, exception}, rev[] = {x, neg(y), exception};
                unsigned size = exception ? 3 : 2;
                if (!solver_add_clause(trial, fwd, size) || !solver_add_clause(trial, rev, size))
                    return false;
                ++*pairs;
            }
        }
    }
    if (*pairs < q->count) return false;
    if (mode != RELAXED) return true;
    *limit = (used + 15u)/16u;
    return pb_add_atmost_sinz(trial, exceptions, used, *limit);
}

/* A selector may be true even when its rows match. Count actual
 * disagreements on shared colors in the original-variable model. */
static unsigned mismatches(Sequence *q, const bool *model) {
    unsigned axis = q->count - q->offset, count = 0;
    for (unsigned i = q->boundary; 2*i < axis; ++i) {
        unsigned j = axis-i;
        bool different = false;
        for (unsigned a = 0; !different && a < q->width[i]; ++a) {
            Var x = var(q->row[i][a]);
            for (unsigned b = 0; b < q->width[j]; ++b) {
                Var y = var(q->row[j][b]);
                if (model[x] != model[y] && color(q, x) == color(q, y)) {
                    different = true;
                    break;
                }
            }
        }
        count += different;
    }
    return count;
}

static int stop_trial(void *state) {
    return solver_budget_exhausted(state);
}

static bool try_sequence(Solver *s, Sequence *q, Reflection mode) {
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
    s->stats.mirror_limit = 0;
    if (!constrain(trial, q, mode, &pairs, &s->stats.mirror_limit)) goto done;
    if (solver_solve(trial) == TRUE && !trial->error) {
        bool model[MIRROR_VARS+1];
        for (Var v = 1; v <= s->num_vars; ++v)
            model[v] = trial->values[v] == TRUE;
        unsigned differences = mismatches(q, model);
        if (differences <= s->stats.mirror_limit && solver_try_model(s, model)) {
            s->stats.mirror_mismatches = differences;
            found = true;
        }
    }
done:
    s->stats.mirror_pairs = pairs;
    s->stats.mirror_conflicts += trial->stats.conflicts;
    if (mode == RELAXED) s->stats.relaxed_conflicts = trial->stats.conflicts;
    if (mode == PARTIAL) s->stats.partial_conflicts = trial->stats.conflicts;
    s->stats.mirror_found = found;
    s->error |= trial->error;
    solver_free(trial);
    return found;
}

bool solver_try_mirror(Solver *s) {
    if (!s->input || s->input_size > 300000 || s->num_vars > MIRROR_VARS ||
        s->trail_size || solver_budget_exhausted_now(s)) return false;
    Sequence q = {0};
    if (!sequence(s, &q) || solver_budget_exhausted_now(s)) return false;

    if (s->opts.mirror_choices && try_sequence(s, &q, STRICT)) return true;
    if (s->opts.partial_mirror && !solver_budget_exhausted_now(s) &&
        try_sequence(s, &q, PARTIAL)) return true;
    return s->opts.relaxed_mirror && !solver_budget_exhausted_now(s) &&
           try_sequence(s, &q, RELAXED);
}
