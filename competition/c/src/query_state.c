/* Restoring permanent input and preparing per-query search state. */
#include "query_state.h"
#include <math.h>
#include <stdlib.h>
#include <string.h>

bool solver_rebuild_timed(Solver *s, double start_time, double max_time) {
    if (s->error || s->watches->failed) return false;
    /* Restore input after destructive preprocessing or an assumption solve.
       This deliberately sacrifices learned-clause reuse for a simple, safe API. */
    SolverOpts opts = s->opts;
    const char *path = opts.proof_path;
    opts.proof_path = NULL;
    Solver *fresh = solver_new_with_opts(&opts);
    if (!fresh) { s->error = true; return false; }
    fresh->proof_journal=s->proof_journal;
    fresh->journal_bytes=s->journal_bytes;fresh->journal_limit=s->journal_limit;
    fresh->terminate=s->terminate;fresh->terminate_state=s->terminate_state;
    fresh->learn_callback=s->learn_callback;fresh->learn_state=s->learn_state;fresh->learn_max_length=s->learn_max_length;
    fresh->opts.proof_path = path;
    fresh->stats.start_time = start_time;
    fresh->opts.max_time = max_time;
    Var original_vars=s->factor_original_vars?s->factor_original_vars:s->num_vars;
    if (s->watches->pool && !s->lrat) {
        if (solver_budget_exhausted_now(fresh)) goto incomplete;
        if (!solver_reserve_variables(fresh, original_vars)) goto incomplete;
    }
    while (fresh->num_vars < original_vars) {
        if (solver_budget_exhausted(fresh)) goto incomplete;
        if (!solver_new_var(fresh)) { solver_free(fresh); s->error=true; return false; }
    }
    if (s->frozen && fresh->frozen) {
        for (Var v = 1; v <= original_vars; ++v) fresh->frozen[v] = s->frozen[v];
    }
    fresh->replaying_input=true;
    fresh->internal_add=true; /* Borrow original input until commit, never duplicate it. */
    /* Count the rebuilt endpoints from permanent clauses. A previous
       search can move watches and detach lists, so its sizes are stale. */
    fresh->defer_watches = s->watches->pool && !s->lrat;
    if (fresh->defer_watches) {
        if (solver_budget_exhausted_now(fresh)) goto incomplete;
        if (!arena_reserve_input(fresh->arena, s->input_size, s->input_clauses, s->arena->capacity)) {
            fresh->error = true;
            goto incomplete;
        }
    }
    size_t start = 0;
    for (size_t i = 0; i < s->input_size; ++i) {
        if (!(i & 1023) && solver_budget_exhausted_now(fresh)) goto incomplete;
        if (!s->input[i]) {
            solver_add_clause(fresh, s->input+start, (uint32_t)(i-start)); start=i+1;
        }
    }
    if (fresh->defer_watches) {
        fresh->defer_watches = false;
        if (solver_budget_exhausted_now(fresh)) goto incomplete;
        if (!watch_allocate_pool(fresh->watches)) {
            fresh->error = true;
            goto incomplete;
        }
        solver_replay_watches(fresh);
    }
    if (fresh->error) { solver_free(fresh); s->error=true; return false; }
    if (solver_budget_exhausted_now(fresh)) goto incomplete;
    fresh->opts.max_time = opts.max_time;
    if (s->proof_file) {
        int failed = fclose(s->proof_file); s->proof_file=NULL;
        if (failed) { solver_free(fresh); s->error=true; return false; }
    }
    if (path) {
        fresh->proof_file=fopen(path, opts.binary_proof ? "wb" : "w");
        if (!fresh->proof_file) { solver_free(fresh); s->error=true; return false; }
    }
    fresh->replaying_input=false;
    fresh->internal_add=false;
    fresh->input=s->input;fresh->input_size=s->input_size;
    fresh->input_capacity=s->input_capacity;fresh->input_clauses=s->input_clauses;
    s->input=NULL;s->input_size=s->input_capacity=0;s->input_clauses=0;
    if (s->opts.accounting) {
        uint64_t overlap=solver_memory(s).total+solver_memory(fresh).total;
        fresh->accounting.rebuild_overlap_peak=MAX(overlap,s->accounting.rebuild_overlap_peak);
        fresh->accounting.congruence_temporary_peak=MAX(fresh->accounting.congruence_temporary_peak,s->accounting.congruence_temporary_peak);
    }
    for (unsigned phase=0;phase<ACCOUNT_PHASES;++phase) {
        fresh->accounting.seconds[phase] += s->accounting.seconds[phase];
        fresh->accounting.calls[phase] += s->accounting.calls[phase];
        fresh->accounting.passes[phase] = s->accounting.passes[phase];
    }
    fresh->reused_solves=s->reused_solves;
    Solver old = *s; *s = *fresh; *fresh = old; solver_free(fresh);
    return true;
incomplete:
    s->error |= fresh->error;
    s->interrupted |= fresh->interrupted;
    s->cancelled |= fresh->cancelled;
    solver_free(fresh);
    return false;
}

static bool solver_rebuild(Solver *s) { return solver_rebuild_timed(s, 0, 0); }
bool solver_reset_learning(Solver *s) {
    if (!s || s->error || s->watches->failed) return false;
    return solver_rebuild_timed(s,solver_cpu_time(),s->opts.max_time);
}

/* Fast reuse is deliberately conservative. Reconstruction state, destructive
   preprocessing modes, local search's model trail, proofs and interrupted
   propagation retain the rebuild path. CDCL learning treats assumptions as
   decisions, so learned clauses remain consequences of the permanent formula
   even after conditional UNSAT. Congruence's entailed additions are compatible;
   actual equivalence substitution records reconstruction state and falls back. */
bool solver_prepare_next(Solver *s, double start) {
    if (s->error || s->watches->failed) return false;
    bool reuse=!s->parallel_model && !s->lrat && s->opts.reuse_learnts && !s->factor_original_vars && !s->proof_file && !s->opts.proof_path &&
        !s->elim && !s->gauss && !s->opts.elim && !s->opts.bce && !s->opts.local_search &&
        !s->interrupted;
    if (!reuse) return start<0 ? solver_rebuild(s) : solver_rebuild_timed(s,start,s->opts.max_time);
    bool unsat=s->base_unsat || (s->result==FALSE && !s->last_assumptions);
    /* Database maintenance follows the retained database across short queries,
       while public work counters and query budgets still restart at zero. */
    s->reduce_conflict_offset+=MIN(s->stats.conflicts,UINT64_MAX-s->reduce_conflict_offset);
    memset(&s->stats,0,sizeof s->stats);
    s->stats.start_time=start<0 ? solver_cpu_time() : start;
    s->work_limit=0;s->clock_initialized=false;s->clock_polls=0;
    solver_backtrack(s,0);
    s->qhead=0; /* Replay root assignments against retained/new watches. */
    free(s->conflict_clause);s->conflict_clause=NULL;s->conflict_size=0;
    uint32_t *recent=s->restart.recent_lbds;
    memset(&s->restart,0,sizeof s->restart);
    s->restart.recent_lbds=recent;s->restart.threshold=s->opts.restart_first;
    s->restart.reluctant_u=1;s->restart.reluctant_v=1;s->restart.reluctant_countdown=STABLE_RESTART_BASE;
    if (s->lrb_last_conflict) memset(s->lrb_last_conflict,0,((size_t)s->var_capacity+1)*sizeof *s->lrb_last_conflict);
    s->last_vivify=0;s->lbd_samples=0;s->recent_lbd_sum=0;
    s->rephase.conflicts_since=0;s->next_rephase=s->opts.rephase_interval;
    s->mode_limit=1000;s->mode_ticks_span=1000000;s->next_mode_ticks=s->work+1000000;s->stable_mode=false;
    s->inprocess_ticks_span=5000000;s->next_inprocess_ticks=s->work+5000000;s->inprocess_rounds=0;s->ignore_clause=INVALID_CLAUSE;
    memset(s->tier_used,0,sizeof s->tier_used);s->tier1_lbd[0]=s->tier1_lbd[1]=2;
    s->tier2_lbd[0]=s->tier2_lbd[1]=6;
    s->has_solved=false;s->last_assumptions=0;s->result=unsat?FALSE:UNDEF;
    ++s->reused_solves;
    return true;
}

bool solver_begin_query(Solver *s, double start, bool parallel) {
    if (s->error || s->watches->failed || !isfinite(start) ||
        (parallel && solver_has_certificate(s))) {
        s->error = true;
        s->result = UNDEF;
        return false;
    }
    if (s->has_solved) {
        /* Workers receive permanent input only. Charge replay to this query. */
        bool ready = parallel ? solver_rebuild_timed(s, start, s->opts.max_time)
                              : solver_prepare_next(s, start);
        if (!ready) {
            s->result = UNDEF;
            return false;
        }
    }
    s->policy = (BurstPolicy){0};
    s->stats.start_time = start;
    s->work_limit = 0;
    s->interrupted = s->cancelled = false;
    s->clock_initialized = false;
    s->clock_polls = 0;
    s->random_state = s->opts.seed;
    s->portfolio_attempts = 0;
    s->portfolio_first_conflicts = s->portfolio_first_decisions = 0;
    free(s->conflict_clause);
    s->conflict_clause = NULL;
    s->conflict_size = 0;
    return true;
}
