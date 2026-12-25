#include "solver.h"
#include "dimacs.h"
#include "inprocess.h"
#include <assert.h>
#include <stdio.h>

static void blocker_denominator(void) {
    Solver *s=solver_new();assert(s);
    for (unsigned v=1;v<=22;++v) assert(solver_new_var(s)==v);
    for (unsigned v=3;v<=22;++v) {
        Lit c[]={fromDimacs(1),fromDimacs(2),mkLit(v,false)};
        CRef cr=arena_alloc(s->arena,c,3,false);assert(cr!=INVALID_CLAUSE);
        watch_add(s->watches,c[0],cr,c[1]);watch_add(s->watches,c[1],cr,c[0]);
    }
    s->values[2]=TRUE;s->trail[s->trail_size++]=(Trail){fromDimacs(2)};
    s->qhead=s->trail_size;
    s->values[1]=FALSE;s->trail[s->trail_size++]=(Trail){fromDimacs(-1)};
    assert(solver_propagate(s)==INVALID_CLAUSE);
    assert(s->stats.propagations==1 && s->watches->skipped==20 && s->watches->visits==20);
    WatchStats stats=watch_stats(s->watches);assert(stats.skip_rate==100.0);
    solver_free(s);
}

static void propagation_counters(void) {
    for (unsigned enabled=0; enabled<2; ++enabled) {
        SolverOpts o=default_opts();o.accounting=enabled;o.probing=false;
        Solver *s=solver_new_with_opts(&o);assert(s);
        assert(dimacs_parse_string(s,"p cnf 6 3\n1 2 3 4 0\n-1 5 0\n-2 6 0\n")==DIMACS_OK);
        Lit assumptions[]={fromDimacs(-1),fromDimacs(-2),fromDimacs(-3)};
        assert(solver_solve_with_assumptions(s,assumptions,3)==TRUE);
        assert(solver_check_model(s) && solver_model_value(s,4)==TRUE);
        bool counters=SEARCH_DIAGNOSTICS(s);
        assert((s->accounting.binary_visits>0)==counters);
        assert((s->accounting.long_visits>0)==counters);
        assert((s->accounting.replacement_scans>0)==counters);
        assert((s->accounting.long_units>0)==counters);
        assert(s->accounting.replacement_scans==s->accounting.scan_size_3+
               s->accounting.scan_size_4_8+s->accounting.scan_size_9_plus);
        assert(s->accounting.blocker_hits+s->accounting.first_hits+
               s->accounting.long_units+s->accounting.long_conflicts+
               s->accounting.replacement_moves==s->accounting.long_visits);
        assert(s->accounting.replacement_scans==s->accounting.original_scans+s->accounting.learned_scans);
        assert(s->accounting.replacement_scans==s->accounting.scan_age_0_99+s->accounting.scan_age_100_999+s->accounting.scan_age_1000_plus);
        assert(s->accounting.replacement_scans==s->accounting.scans_before_unit_or_analysis+s->accounting.scans_after_unit_or_analysis);
        solver_free(s);
    }
}

static void work_split(void) {
    SolverOpts o = default_opts();
    o.preprocess_budget = 0;
    Solver *s = solver_new_with_opts(&o);
    assert(s && dimacs_parse_string(s, "p cnf 4 2\n1 2 3 0\n-1 2 4 0\n") == DIMACS_OK);
    s->next_inprocess_ticks = 0;
    assert(solver_solve(s) == TRUE && solver_check_model(s));
    assert(s->stats.periodic_passes == 1 && s->stats.periodic_work);
    assert(s->stats.startup_work + s->stats.search_work + s->stats.periodic_work == s->work);
    solver_free(s);

    s = solver_new_with_opts(&o);
    assert(s && dimacs_parse_string(s, "p cnf 3 3\n-1 2 0\n-1 -2 0\n1 0\n") == DIMACS_OK);
    assert(solver_solve(s) == FALSE);
    assert(s->stats.startup_work && s->stats.startup_work == s->work);
    assert(!s->stats.search_work && !s->stats.periodic_work);
    solver_free(s);

    o.reuse_learnts = true;
    o.elim = o.bce = o.local_search = false;
    s = solver_new_with_opts(&o);
    assert(s && dimacs_parse_string(s, "p cnf 3 1\n1 2 3 0\n") == DIMACS_OK);
    Lit assumptions[] = {fromDimacs(-1), fromDimacs(-2), fromDimacs(-3)};
    for (int i = 0; i < 2; ++i) {
        uint64_t before = s->work;
        assert(solver_solve_with_assumptions(s, assumptions, 3) == FALSE);
        assert(s->stats.search_work && !s->stats.periodic_work);
        assert(s->stats.startup_work + s->stats.search_work == s->work - before);
    }
    assert(s->reused_solves == 1);
    solver_free(s);
}

static void periodic_pass_counters(void) {
    for (unsigned enabled = 0; enabled < 2; ++enabled) {
        SolverOpts opts = default_opts();
        opts.accounting = enabled;
        Solver *s = solver_new_with_opts(&opts);
        assert(s);
        assert(dimacs_parse_string(s, "p cnf 4 2\n1 2 3 0\n-1 2 4 0\n") == DIMACS_OK);
        assert(solver_inprocess(s, false));
        assert(s->accounting.calls[ACCOUNT_SIMPLIFY] == enabled);
        assert(s->accounting.calls[ACCOUNT_PERIODIC_ROOT] == enabled);
        assert(s->accounting.calls[ACCOUNT_PERIODIC_VIVIFY] == enabled);
        assert(s->accounting.passes[ACCOUNT_PERIODIC_ROOT].unchanged == enabled);
        assert(s->accounting.passes[ACCOUNT_PERIODIC_BVE].deletions == 2u * enabled);
        assert(!s->accounting.passes[ACCOUNT_PERIODIC_BVE].unchanged);
        for (unsigned i = ACCOUNT_PRE_CONGRUENCE; i < ACCOUNT_PERIODIC_ROOT; ++i)
            assert(!s->accounting.calls[i]);
        for (unsigned i = ACCOUNT_PERIODIC_ROOT; i < ACCOUNT_PHASES; ++i)
            assert(s->accounting.seconds[i] <= s->accounting.seconds[ACCOUNT_SIMPLIFY]);
        solver_free(s);
    }
}

static void initial_pass_counters(void) {
    for (unsigned mode = 0; mode < 3; ++mode) {
        bool enabled = mode != 0;
        SolverOpts opts = default_opts();
        opts.accounting = enabled;
        opts.congruence = mode != 2;
        opts.no_congruence = mode == 2;
        Solver *s = solver_new_with_opts(&opts);
        assert(s);
        assert(dimacs_parse_string(s, "p cnf 4 2\n1 2 3 0\n-1 2 4 0\n") == DIMACS_OK);
        assert(solver_solve(s) == TRUE);
        assert(s->accounting.calls[ACCOUNT_PRE_CONGRUENCE] == (mode == 1));
        assert(s->accounting.calls[ACCOUNT_PRE_NARY] == (mode == 1));
        assert(s->accounting.calls[ACCOUNT_PRE_PROBING] == enabled);
        assert(s->accounting.calls[ACCOUNT_PRE_ROOT] == enabled);
        assert(s->accounting.calls[ACCOUNT_PRE_GAUSS] == enabled);
        assert(s->accounting.calls[ACCOUNT_PRE_VIVIFY] == enabled);
        assert(s->accounting.passes[ACCOUNT_PRE_ROOT].unchanged == enabled);
        assert(s->accounting.passes[ACCOUNT_PRE_BVE].deletions == 2u * enabled);
        assert(!s->accounting.passes[ACCOUNT_PRE_BVE].unchanged);
        assert(s->accounting.calls[ACCOUNT_PRE_SYMMETRY] == enabled);
        assert(!s->accounting.calls[ACCOUNT_PRE_COVER_WALK]);
        for (unsigned i = ACCOUNT_PRE_CONGRUENCE; i < ACCOUNT_PERIODIC_ROOT; ++i)
            assert(s->accounting.seconds[i] <= s->accounting.seconds[ACCOUNT_PREPROCESS]);
        solver_free(s);
    }
}

#ifdef BSAT_SEARCH_DIAGNOSTICS
static void mode_counters(void) {
    for (int enabled = 0; enabled < 2; ++enabled) {
        SolverOpts o = default_opts();
        o.accounting = enabled;
        o.preprocess_budget = 0;
        Solver *s = solver_new_with_opts(&o);
        assert(s && dimacs_parse_string(s, "p cnf 2 4\n1 2 0\n1 -2 0\n-1 2 0\n-1 -2 0\n") == DIMACS_OK);
        s->next_mode_ticks = 0;
        assert(solver_solve(s) == FALSE);
        assert(s->accounting.mode_switches == (unsigned)enabled);
        assert(s->accounting.stable_decisions == (unsigned)enabled);
        assert(s->accounting.stable_learned == (unsigned)enabled);
        assert(s->accounting.stable_glue == (unsigned)enabled);
        assert(!s->accounting.focused_lbd && !s->accounting.stable_restarts);
        solver_free(s);
    }
}
#endif

static void pool_capacity(void) {
    Solver *s = solver_new();
    assert(s && solver_new_var(s) && solver_new_var(s) && s->lit_values);
    WatchManager *wm = s->watches;
    SolverMemory base = solver_memory(s);
    uint8_t *saved = s->lit_values;
    s->lit_values = NULL;
    assert(base.variables - solver_memory(s).variables ==
           2 * ((size_t)s->var_capacity + 1) * sizeof *saved);
    s->lit_values = saved;
    Lit a = fromDimacs(1), b = fromDimacs(2);
    watch_list(wm, a)->size = watch_list(wm, b)->size = 1;
    assert(watch_allocate_pool(wm) && wm->pool_size == 2);
    watch_add(wm, a, INVALID_CLAUSE, b);
    watch_add(wm, b, INVALID_CLAUSE, a);
    uint64_t pooled = base.watches + 2 * sizeof(Watch) + wm->pool_lists;
    assert(solver_memory(s).watches == pooled);
    Watch *neighbor = watch_list(wm, b)->watches;
    watch_add(wm, a, INVALID_CLAUSE, neg(b));
    WatchList *list = watch_list(wm, a);
    assert(!wm->failed && !wm->pooled[toInt(a)] && wm->pooled[toInt(b)]);
    assert(list->size == 2 && list->watches[0].blocker == b && list->watches[1].blocker == neg(b));
    assert(solver_memory(s).watches == pooled + list->capacity * sizeof(Watch));
    assert(watch_resize(wm, wm->num_vars + 1));
    watch_add(wm, mkLit(wm->num_vars, false), INVALID_CLAUSE, b);
    assert(watch_list(wm, b)->watches == neighbor && neighbor->blocker == a);
    watch_clear(wm);
    watch_add(wm, b, INVALID_CLAUSE, neg(a));
    assert(!wm->failed && neighbor->blocker == neg(a));
    solver_free(s);
}

/* A checkpoint must size from the normalized input even after a borrowed
   slice detaches and the variable range grows beyond the original pool. */
static void rebuild_pool(void) {
    Solver *s = solver_new();
    assert(s);
    for (unsigned v = 1; v <= 5; ++v) assert(solver_new_var(s) == v);
    Lit a = fromDimacs(1);
    s->defer_watches = true;
    for (int i = 2; i <= 5; ++i) {
        Lit row[] = {a, fromDimacs(i), a};
        assert(solver_add_clause(s, row, 3));
    }
    s->defer_watches = false;
    assert(watch_allocate_pool(s->watches));
    solver_replay_watches(s);
    assert(s->watches->compact && s->watches->pool_size == 8);
    while (s->num_vars <= (s->watches->pool_lists / 2)) assert(solver_new_var(s));
    Lit extra[] = {a, mkLit(s->num_vars, false)};
    assert(solver_add_clause(s, extra, 2));
    assert(watch_list(s->watches, a)->capacity == 6 && !s->watches->pooled[toInt(a)]);
    Lit *input = s->input;
    for (int i = 0; i < 2; ++i) {
        assert(solver_reset_learning(s));
        assert(s->input == input && s->input_size == 19 && s->input_clauses == 5);
        WatchManager *wm = s->watches;
        assert(wm->pool_size == 10 && wm->compact && wm->pooled[toInt(a)]);
        assert(watch_list(wm, a)->capacity == 5 && watch_list(wm, a)->size == 5);
        assert(wm->pooled[toInt(extra[1])]);
        assert(solver_memory(s).watches == sizeof *wm + wm->pool_lists *
               (sizeof(WatchList) + sizeof *wm->pooled) + 10 * sizeof(Watch));
        Lit assumption = neg(a);
        assert(solver_solve_with_assumptions(s, &assumption, 1) == TRUE);
        assert(solver_model_value(s, s->num_vars) == TRUE && solver_check_model(s));
    }
    solver_free(s);
}

int main(void) {
    rebuild_pool();
    pool_capacity();
#ifdef BSAT_SEARCH_DIAGNOSTICS
    mode_counters();
#endif
    work_split();
    initial_pass_counters();
    periodic_pass_counters();
    blocker_denominator();propagation_counters();
    for(unsigned enabled=0;enabled<2;++enabled) {
        SolverOpts o=default_opts();o.accounting=enabled;o.equiv=true;
        Solver *s=solver_new_with_opts(&o);assert(s);
        assert(dimacs_parse_string(s,"p cnf 3 3\n-1 2 0\n1 -2 0\n2 3 0\n")==DIMACS_OK);
        SolverMemory parsed=solver_memory(s);assert(parsed.complete);
        assert(parsed.input>=9*sizeof(Lit) && parsed.watches>0 && parsed.variables>0);
        assert(solver_solve(s)==TRUE);assert(solver_check_model(s));
        assert(s->accounting.calls[ACCOUNT_PARSE]==enabled);
        assert(s->accounting.calls[ACCOUNT_SEARCH]==enabled);
        assert(s->accounting.calls[ACCOUNT_MODEL]==enabled);
        assert(solver_solve(s)==TRUE);
        assert(s->accounting.calls[ACCOUNT_SEARCH]==2*enabled);
        assert(s->accounting.calls[ACCOUNT_PARSE]==enabled);
        for(unsigned i=0;i<ACCOUNT_PHASES;++i) assert(s->accounting.seconds[i]>=0);
        SolverMemory final=solver_memory(s);assert(final.complete && final.total>0);
        s->error=true;assert(!solver_memory(s).complete);
        solver_free(s);
    }
    puts("PASS: accounting survives equivalence/rebuilds and marks incomplete allocation states");
}
