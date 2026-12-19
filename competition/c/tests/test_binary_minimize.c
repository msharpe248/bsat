#include "../include/solver.h"
#include "../include/dimacs.h"
#include <assert.h>
#include <stdio.h>

static bool satisfied(const Lit *lits, unsigned n, unsigned assignment) {
    for (unsigned i = 0; i < n; ++i)
        if (((assignment >> (var(lits[i])-1)) & 1) != sign(lits[i])) return true;
    return false;
}

static void resolution(unsigned signs, bool tagged, unsigned budget) {
    SolverOpts o = default_opts();o.binary_minimize = true;o.minimize_budget = budget;
    Solver *s = solver_new_with_opts(&o);assert(s);
    for (unsigned v = 1; v <= 5; ++v) assert(solver_new_var(s) == v);
    Lit original[4];for (unsigned i=0;i<4;++i) original[i]=mkLit(i+1,(signs>>i)&1);
    Lit bins[2][2]={{original[0],neg(original[1])},{original[0],neg(original[2])}};
    for (unsigned i=0;i<2;++i) {
        CRef cr = INVALID_CLAUSE;
        if (tagged) { cr=arena_alloc(s->arena,bins[i],2,true);assert(cr!=INVALID_CLAUSE);cr=arena_binary_watch_ref(cr); }
        watch_add(s->watches,bins[i][0],cr,bins[i][1]);
        watch_add(s->watches,bins[i][1],cr,bins[i][0]);
    }
    // Duplicate hits must remove a literal only once; wrong polarity cannot remove d.
    watch_add(s->watches,original[0],INVALID_CLAUSE,neg(original[1]));
    watch_add(s->watches,original[0],INVALID_CLAUSE,original[3]);
    Lit long_clause[]={original[0],neg(original[3]),mkLit(5,false)};
    CRef long_ref=arena_alloc(s->arena,long_clause,3,false);assert(long_ref!=INVALID_CLAUSE);
    watch_add(s->watches,original[0],long_ref,neg(original[3]));
    watch_add(s->watches,neg(original[3]),long_ref,original[0]);
    Lit deleted[]={original[0],neg(original[3])};
    CRef gone=arena_alloc(s->arena,deleted,2,true);assert(gone!=INVALID_CLAUSE);
    watch_add(s->watches,deleted[0],arena_binary_watch_ref(gone),deleted[1]);
    watch_add(s->watches,deleted[1],arena_binary_watch_ref(gone),deleted[0]);
    solver_delete_clause(s,gone);
    Lit learnt[4];memcpy(learnt,original,sizeof learnt);uint32_t n=4;
    unsigned removed=budget==0?0:budget==1?1:2;
    assert(solver_minimize_binary(s,learnt,&n,4)==removed && n==4-removed);
    assert(learnt[0]==original[0] && learnt[n-1]==original[3]);
    for (unsigned v=1;v<=5;++v) assert(!s->seen[v]);
    for (unsigned a=0;a<32;++a)
        if (satisfied(original,4,a)&&satisfied(bins[0],2,a)&&satisfied(bins[1],2,a))
            assert(satisfied(learnt,n,a));
    for (unsigned mode=0;mode<4;++mode) {
        memcpy(learnt,original,sizeof learnt);n=4;
        s->opts.minimize=mode!=0;s->opts.binary_minimize=mode!=1;s->interrupted=mode==2;
        assert(!solver_minimize_binary(s,learnt,&n,mode==3?7:4) && n==4);
        assert(!memcmp(learnt,original,sizeof learnt));
    }
    solver_free(s);
}

static int cancel_second_poll(void *state) {
    return ++*(unsigned *)state == 2;
}

static void closure(unsigned signs, unsigned budget, bool cancel) {
    SolverOpts o = default_opts();
    assert(!o.binary_closure);
    o.binary_closure = true;
    o.minimize_budget = budget;
    Solver *s = solver_new_with_opts(&o);
    assert(s);
    Lit x[6];
    for (unsigned i = 0; i < 6; ++i) {
        assert(solver_new_var(s) == i + 1);
        x[i] = mkLit(i + 1, (signs >> i) & 1);
    }
    /* a -> e -> b -> f in the graph of false literals. c and d
       form a separate cycle. Keep c as its root. */
    Lit bins[][2] = {{x[0], neg(x[4])}, {x[4], neg(x[1])}, {x[1], neg(x[5])},
                     {x[5], neg(x[0])}, {x[2], neg(x[3])}, {x[3], neg(x[2])}};
    for (unsigned i = 0; i < 6; ++i) {
        CRef cr = INVALID_CLAUSE;
        if (i & 1) {
            cr = arena_alloc(s->arena, bins[i], 2, true);
            assert(cr != INVALID_CLAUSE);
            cr = arena_binary_watch_ref(cr);
        }
        watch_add(s->watches, bins[i][0], cr, bins[i][1]);
        watch_add(s->watches, bins[i][1], cr, bins[i][0]);
    }
    unsigned polls = 0;
    if (cancel) {
        s->stats.minimize_inspections = 1021;
        solver_set_terminate(s, &polls, cancel_second_poll);
    }
    Lit original[] = {x[0], x[1], x[2], x[3], x[5]};
    Lit learnt[5];
    memcpy(learnt, original, sizeof learnt);
    uint32_t n = 5;
    unsigned expected = cancel ? 1 : budget == 1 ? 0 : 3;
    assert(solver_minimize_binary(s, learnt, &n, 5) == expected);
    assert(n == 5 - expected && learnt[0] == x[0]);
    if (n == 2) assert(learnt[1] == x[2]);
    assert(s->stats.closure_removed == expected);
    assert(s->stats.closure_checks + 1 <= budget);
    assert(!cancel || (s->interrupted && polls == 2));
    for (unsigned i = 1; i <= 6; ++i) assert(!s->seen[i]);
    for (unsigned a = 0; a < 64; ++a) {
        bool ok = satisfied(original, 5, a);
        for (unsigned i = 0; i < 6; ++i) ok &= satisfied(bins[i], 2, a);
        if (ok) assert(satisfied(learnt, n, a));
    }
    solver_free(s);
}

static void closure_limit(void) {
    SolverOpts o = default_opts();
    o.binary_closure = true;
    Solver *s = solver_new_with_opts(&o);
    assert(s);
    for (unsigned v = 1; v <= 72; ++v) assert(solver_new_var(s) == v);
    Lit a = mkLit(1, false), b = mkLit(2, false), learnt[] = {a, b};
    for (unsigned v = 3; v <= 72; ++v)
        watch_add(s->watches, a, INVALID_CLAUSE, mkLit(v, true));
    /* Wrong sign throughout the extra budget. The valid edge is too late. */
    for (unsigned i = 0; i < 256; ++i)
        watch_add(s->watches, mkLit(3, false), INVALID_CLAUSE, b);
    watch_add(s->watches, mkLit(3, false), INVALID_CLAUSE, neg(b));
    uint32_t n = 2;
    assert(!solver_minimize_binary(s, learnt, &n, 2) && n == 2);
    assert(s->stats.binary_minimize_checks == 70 && s->stats.closure_checks == 256);
    for (unsigned v = 1; v <= 72; ++v) assert(!s->seen[v]);
    solver_free(s);
}

static void selective_closure(void) {
    SolverOpts o = default_opts();
    assert(!o.selective_closure);
    o.binary_closure = o.selective_closure = true;
    Solver *s = solver_new_with_opts(&o);
    assert(s);
    for (unsigned v = 1; v <= 32; ++v) assert(solver_new_var(s) == v);
    Lit a = mkLit(1, false), b = mkLit(2, false), c = mkLit(3, false);
    Lit via = mkLit(32, true);
    watch_add(s->watches, a, INVALID_CLAUSE, neg(b));
    watch_add(s->watches, a, INVALID_CLAUSE, neg(via));
    watch_add(s->watches, via, INVALID_CLAUSE, neg(c));
    const unsigned sizes[] = {10, 11, 30, 31};
    for (unsigned i = 0; i < 4; ++i) {
        Lit learnt[31];
        uint32_t n = sizes[i];
        for (unsigned j = 0; j < n; ++j) learnt[j] = mkLit(j + 1, false);
        // Test the original size, before the direct removal.
        unsigned removed = i == 0 ? 1 : i == 3 ? 0 : 2;
        assert(solver_minimize_binary(s, learnt, &n, 6) == removed);
        assert(n == sizes[i] - removed && learnt[0] == a);
        for (unsigned j = 1; j < n; ++j) assert(var(learnt[j]) == j + 1 + removed);
        for (unsigned v = 1; v <= 32; ++v) assert(!s->seen[v]);
    }
    assert(s->stats.closure_calls == 2 && s->stats.closure_skipped == 1);
    assert(s->stats.closure_removed == 2 && s->stats.binary_minimize_removed == 5);
    solver_free(s);
}

static void closure_unit(void) {
    SolverOpts o = default_opts();
    o.binary_closure = true;
    Solver *s = solver_new_with_opts(&o);
    assert(s);
    for (unsigned v = 1; v <= 3; ++v) assert(solver_new_var(s) == v);
    Lit a = mkLit(1, false), b = mkLit(2, false), c = mkLit(3, true);
    watch_add(s->watches, a, INVALID_CLAUSE, neg(c));
    watch_add(s->watches, c, INVALID_CLAUSE, neg(b));
    Lit learnt[] = {a, b};
    uint32_t n = 2;
    s->opts.binary_minimize = false;
    assert(!solver_minimize_binary(s, learnt, &n, 2) && n == 2);
    s->opts.binary_minimize = true;
    assert(solver_minimize_binary(s, learnt, &n, 2) == 1 && n == 1 && learnt[0] == a);
    assert(s->stats.closure_removed == 1);
    for (unsigned v = 1; v <= 3; ++v) assert(!s->seen[v]);
    solver_free(s);
}

static void unit_result(void) {
    SolverOpts o=default_opts();o.binary_minimize=true;
    Solver *s=solver_new_with_opts(&o);assert(s);
    assert(solver_new_var(s)==1 && solver_new_var(s)==2);
    Lit a=mkLit(1,false),b=mkLit(2,false),learnt[]={a,b};
    watch_add(s->watches,a,INVALID_CLAUSE,neg(b));
    uint32_t n=2;assert(solver_minimize_binary(s,learnt,&n,2)==1 && n==1 && learnt[0]==a);
    assert(!s->seen[1] && !s->seen[2]);solver_free(s);
}
static void integration(void) {
    const char *inputs[] = {
        "p cnf 8 30\n-5 3 -2 0\n4 -6 1 0\n4 3 5 0\n1 2 -4 0\n8 4 -1 0\n-3 -2 0\n-6 -2 4 0\n-6 2 -8 0\n8 1 6 0\n-1 -3 0\n8 -1 -2 0\n3 8 6 0\n1 7 -8 0\n-5 4 3 0\n6 4 3 0\n-5 4 -8 0\n6 2 3 0\n6 8 4 0\n-4 -6 -7 0\n-6 -3 4 0\n-4 1 -6 0\n3 7 -6 0\n-4 3 6 0\n-4 -1 0\n-5 8 -3 0\n5 1 -2 0\n-2 -4 -5 0\n5 -2 0\n4 7 5 0\n-2 -1 5 0\n",
        "p cnf 8 36\n2 6 7 0\n4 -3 5 0\n-2 -8 -5 0\n-3 -6 2 0\n-1 5 -6 0\n-5 2 7 0\n6 -3 0\n-6 -2 0\n2 6 8 0\n-3 7 8 0\n6 -7 0\n8 1 -4 0\n1 -3 0\n8 -6 -2 0\n-7 -6 2 0\n2 -7 3 0\n2 -8 -4 0\n-7 4 0\n8 -6 0\n4 8 5 0\n-2 1 7 0\n8 3 -4 0\n3 -2 8 0\n-1 -5 -2 0\n-7 4 0\n-1 4 3 0\n-5 4 8 0\n-7 4 1 0\n-1 3 7 0\n-1 8 -5 0\n8 -4 5 0\n-3 -6 0\n2 -1 0\n5 4 -6 0\n2 -3 0\n-4 7 -1 0\n"
    };
    for (unsigned i=0;i<2;++i) {
        SolverOpts o=default_opts();o.binary_minimize=true;o.probing=false;o.inprocess=false;o.shrink=false;o.alternating=false;o.chrono=false;o.random_phase=true;
        Solver *s=solver_new_with_opts(&o);assert(s);
        assert(dimacs_parse_string(s,inputs[i])==DIMACS_OK);
        assert(solver_solve(s)==(i?FALSE:TRUE));
        assert(s->stats.binary_minimize_removed>0);
        if (!i) assert(solver_check_model(s));
        for (Var v=1;v<=s->num_vars;++v) assert(!s->seen[v]);
        solver_free(s);
    }
}

int main(void) {
    for (unsigned signs=0;signs<16;++signs)
        for (unsigned kind=0;kind<2;++kind)
            for (unsigned budget=0;budget<3;++budget) resolution(signs,kind,budget==2?100:budget);
    for (unsigned signs = 0; signs < 64; ++signs) {
        closure(signs, 1, false);
        closure(signs, 100, false);
        closure(signs, 100, true);
    }
    closure_limit();
    closure_unit();
    selective_closure();
    unit_result();integration();
    puts("PASS: signed binary resolution, duplicate/deleted/long watches, budgets, cancellation and truth tables");
    return 0;
}
