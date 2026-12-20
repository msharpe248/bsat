#include "../include/solver.h"
#include <assert.h>
#include <stdio.h>

/* Move the first watch, then compact satisfied watches of all three
 * encodings over it. Only the long blocker contributes to skipped. */
static void check_wrap(bool live, bool circular, uint32_t cursor) {
    Solver *s = solver_new();
    assert(s);
    s->opts.circular = circular;
    for (unsigned v = 1; v <= 6; ++v) assert(solver_new_var(s));
    Lit a = mkLit(1, false), b = mkLit(2, false), c = mkLit(3, false);
    Lit d = mkLit(4, false), e = mkLit(5, false), f = mkLit(6, false);
    Lit moving[] = {a, b, c, d, e}, satisfied[] = {a, f, b};
    CRef cr = arena_alloc(s->arena, moving, 5, false);
    CRef bin = arena_alloc(s->arena, satisfied, 2, true);
    CRef other = arena_alloc(s->arena, satisfied, 3, false);
    assert(cr != INVALID_CLAUSE && bin != INVALID_CLAUSE && other != INVALID_CLAUSE);
    CLAUSE_HEADER(s->arena, cr)->search = cursor;
    watch_add(s->watches, a, cr, b);
    watch_add(s->watches, a, INVALID_CLAUSE, f);
    watch_add(s->watches, a, arena_binary_watch_ref(bin), f);
    watch_add(s->watches, a, other, f);

    Lit assigned[] = {neg(d), neg(e), f, neg(a)};
    for (unsigned i = 0; i < 4; ++i) {
        Lit lit = assigned[i];
        s->values[var(lit)] = sign(lit) ? FALSE : TRUE;
        s->lit_values[lit] = TRUE;
        s->lit_values[neg(lit)] = FALSE;
        s->trail[s->trail_size++] = (Trail){lit};
    }
    s->qhead = 3;
    s->lit_values_live = live;
    assert(solver_propagate(s) == INVALID_CLAUSE);
    assert(s->watches->visits == 4 && s->watches->skipped == 1);
    assert(s->work == 5 + (circular && cursor >= 3 && cursor < 5 ? 5 - cursor : 0));
    assert(CLAUSE_HEADER(s->arena, cr)->search == 2);
    assert(CLAUSE_LITS(s->arena, cr)[1] == c);
    assert(watch_list(s->watches, c)->size == 1);
    WatchList *list = watch_list(s->watches, a);
    assert(list->size == 3);
    assert(list->watches[0].cref == INVALID_CLAUSE);
    assert(list->watches[1].cref == arena_binary_watch_ref(bin));
    assert(list->watches[2].cref == other);
    solver_free(s);
}

/* Mix all watch encodings around short-list/read-ahead boundaries. */
int main(void) {
    for (unsigned live = 0; live <= 1; ++live)
        for (unsigned circular = 0; circular <= 1; ++circular)
            for (unsigned cursor = 0; cursor <= 6; ++cursor)
                check_wrap(live, circular, cursor);

    unsigned checks=0;
    for(unsigned cache=0;cache<=2;++cache)
    for(unsigned compact=0;compact<=2;++compact)
    for(unsigned count=0;count<=16;++count)
    for(unsigned rotation=0;rotation<3;++rotation)
    for(unsigned conflict=0;conflict<=count;++conflict) {
        Solver *s=solver_new();assert(s);
        s->watches->compact=compact;
        s->opts.watch_cache=cache!=0;
        s->opts.local_watches=cache==2;
        for(unsigned v=0;v<2*count+1;++v) assert(solver_new_var(s));
        CRef refs[16];unsigned kinds[16];
        unsigned moved=0, scans=0;
        for(unsigned i=0;i<count;++i) {
            kinds[i]=(i+rotation)%3;
            Lit lits[]={mkLit(1,false),mkLit(2+i,false),mkLit(2+count+i,false)};
            if(kinds[i]==2 && i<=conflict) ++scans;
            refs[i]=arena_alloc(s->arena,lits,kinds[i]==2?3:2,kinds[i]==1);
            assert(refs[i]!=INVALID_CLAUSE);
            CRef w=kinds[i]==0?INVALID_CLAUSE:kinds[i]==1?arena_binary_watch_ref(refs[i]):refs[i];
            watch_add(s->watches,lits[0],w,lits[1]);
            watch_add(s->watches,lits[1],w,lits[0]);
            if(compact==2 && kinds[i]==2 && i<conflict) ++moved;
            else if(kinds[i]==2) {
                s->values[2+count+i]=FALSE;
                s->trail[s->trail_size++]=(Trail){neg(lits[2])};
            }
        }
        if(conflict<count) {
            s->values[2+conflict]=FALSE;
            s->trail[s->trail_size++]=(Trail){mkLit(2+conflict,true)};
        }
        s->qhead=s->trail_size;
        s->values[1]=FALSE;s->trail[s->trail_size++]=(Trail){mkLit(1,true)};
        if(compact) {
            for(unsigned v=1;v<=s->num_vars;++v) {
                s->lit_values[2*v]=s->values[v];
                s->lit_values[2*v+1]=lnot(s->values[v]);
            }
            s->lit_values_live=true;
        }
        CRef result=solver_propagate(s);
        unsigned visited=conflict+(conflict<count);
        assert(s->watches->visits==visited);
        assert(s->watches->skipped==0);
        assert(s->work==visited+scans);
        if(conflict==count) assert(result==INVALID_CLAUSE);
        else assert(result==(kinds[conflict]==0?BINARY_CONFLICT:refs[conflict]));
        for(unsigned i=0;i<conflict;++i) {
            if(kinds[i]==2 && compact) {
                const Lit *lits=CLAUSE_LITS(s->arena,refs[i]);
                assert(lits[0]==mkLit(2+i,false));
                assert(lits[1]==mkLit(compact==2?2+count+i:1,false));
            }
            if(compact==2 && kinds[i]==2) continue;
            assert(s->values[2+i]==TRUE);
            assert(s->vars[2+i].reason==(kinds[i]==0?INVALID_CLAUSE:refs[i]));
        }
        WatchList *list=watch_list(s->watches,mkLit(1,false));
        assert(list->size==count-moved);
        for(unsigned i=conflict;i<count;++i)
            assert(list->watches[i-moved].blocker==mkLit(2+i,false));
        solver_free(s);++checks;
    }
    printf("PASS: %u mixed-watch boundary, unit and conflict cases\n",checks);
}
