/* A model heuristic for regular covers. Strengthening a cover to exactly
 * one choice per row is incomplete. Only an independently validated model
 * leaves the private solver. All other outcomes resume the original query. */
#include "../include/solver.h"

enum { MAX_VARIABLES = 4096, MAX_WIDTH = 16, MAX_PAIRS = 65536 };

static bool regular_cover(Solver *s) {
    if (s->trail_size || !s->num_vars || s->num_vars > MAX_VARIABLES ||
        !s->input_size || s->input_size > 300000) return false;
    unsigned occurrences[MAX_VARIABLES + 1] = {0};
    unsigned pairs = 0, exclusions = 0;
    for (size_t i = 0; i < s->input_size; ) {
        size_t start = i;
        bool negative = sign(s->input[i]);
        while (s->input[i]) {
            Lit x = s->input[i++];
            if (sign(x) != negative || var(x) > s->num_vars) return false;
            if (!negative) ++occurrences[var(x)];
        }
        size_t width = i++ - start;
        if (width > MAX_WIDTH || width < 2) return false;
        if (negative) exclusions += width == 2;
        else {
            if (width < 3) return false;
            pairs += (unsigned)(width * (width - 1) / 2);
            if (pairs > MAX_PAIRS) return false;
        }
    }
    if (occurrences[1] < 2 || exclusions < pairs / 2) return false;
    for (Var v = 2; v <= s->num_vars; ++v)
        if (occurrences[v] != occurrences[1]) return false;
    return true;
}

bool solver_try_exact_cover(Solver *s) {
    if (!s->opts.exact_cover || !regular_cover(s) || solver_budget_exhausted_now(s))
        return false;
    SolverOpts opts = s->opts;
    opts.exact_cover = 0;
    opts.cover_trial = true;
    opts.max_conflicts = s->opts.exact_cover;
    opts.proof_path = opts.lrat_path = NULL;
    opts.quiet = true;
    opts.accounting = false;
    Solver *trial = solver_new_with_opts(&opts);
    if (!trial) { s->error = true; return false; }
    bool found = false;
    solver_set_terminate(trial, s->terminate_state, s->terminate);
    for (Var v = 1; v <= s->num_vars; ++v)
        if (!solver_new_var(trial)) goto done;
    /* Emit positive rows first, then their pairwise exclusions. This
     * formula can also omit original constraints, so validate every clause. */
    for (unsigned pass = 0; pass < 2; ++pass) {
        for (size_t i = 0; i < s->input_size; ) {
            size_t first = i;
            while (s->input[i]) ++i;
            size_t end = i++;
            if (sign(s->input[first])) continue;
            if (solver_budget_exhausted(s)) goto done;
            if (!pass) {
                if (!solver_add_clause(trial, s->input + first, (uint32_t)(end - first))) goto done;
            } else {
                for (size_t j = first; j < end; ++j)
                    for (size_t k = j + 1; k < end; ++k) {
                        Lit pair[] = {neg(s->input[j]), neg(s->input[k])};
                        if (!solver_add_clause(trial, pair, 2)) goto done;
                    }
            }
        }
    }
    if (opts.max_time > 0) {
        trial->opts.max_time -= solver_cpu_time() - s->stats.start_time;
        if (trial->opts.max_time <= 0) { s->interrupted = true; goto done; }
    }
    if (solver_solve(trial) == TRUE && !solver_budget_exhausted_now(s)) {
        bool satisfied = false;
        for (size_t i = 0; i < s->input_size; ++i) {
            Lit x = s->input[i];
            if (!x) {
                if (!satisfied) goto done;
                satisfied = false;
            } else if (lxor(trial->values[var(x)], sign(x)) == TRUE) satisfied = true;
        }
        memcpy(s->values + 1, trial->values + 1, s->num_vars * sizeof *s->values);
        found = true;
    }
done:
    s->stats.cover_conflicts = trial->stats.conflicts;
    s->error |= trial->error;
    s->interrupted |= trial->interrupted;
    s->cancelled |= trial->cancelled;
    solver_free(trial);
    return found;
}
