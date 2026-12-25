#include "solver.h"
#include "ipasir.h"
#include <assert.h>
#include <errno.h>
#include <stdio.h>

static size_t calls, fail_at;
static bool failed;
static bool reject(void) {
    if (++calls != fail_at) return false;
    failed = true; errno = ENOMEM; return true;
}
void *fault_malloc(size_t n) { return reject() ? NULL : malloc(n); }
void *fault_calloc(size_t n, size_t z) { return reject() ? NULL : calloc(n,z); }
void *fault_realloc(void *p, size_t n) { return reject() ? NULL : realloc(p,n); }

/* Exclude every assignment to six variables, or leave only all-true.
   Independent closed-form oracle; inspect the original clauses for SAT. */
static size_t attempt(unsigned profile, bool sat, size_t cutoff) {
    calls=0;fail_at=cutoff;failed=false;
    SolverOpts o=default_opts();
    o.reduce_interval=2;o.restart_first=2;o.luby_unit=2;
    o.probing=profile==1;o.elim=profile==2;o.bce=profile==2;
    o.equiv=profile==3;o.congruence=profile==3;
    o.chrono=profile==4;o.chrono_levels=0;o.vmtf=profile==4;
    o.reuse_learnts=profile==6;
    o.lrb=profile==5;o.rephase=profile==5;
    o.factor=profile==7;
    if (profile==8) o.cover_walk=64;
    if (profile==9) o.weighted_walk=64;
    if (profile==0) o.matching=true;
    Solver *s=solver_new_with_opts(&o);
    if (!s) { assert(failed); return calls; }
    for (unsigned v=0;v<8;++v) if (!solver_new_var(s)) goto done;
    if (profile==9) {
        for (unsigned bits=0;bits<8-(unsigned)sat;++bits) {
            Lit c[3];for(unsigned v=0;v<3;++v)c[v]=mkLit(v+1,(bits>>v)&1);
            if (!solver_add_clause(s,c,3)) goto done;
        }
    } else if (profile==8) {
        Lit a[]={mkLit(1,false),mkLit(2,false),mkLit(3,false)};
        Lit b[]={mkLit(4,false),mkLit(5,false),mkLit(6,false)};
        Lit c[]={mkLit(2,false),mkLit(3,false),mkLit(6,false)};
        if (!solver_add_clause(s,a,3) || !solver_add_clause(s,b,3) || !solver_add_clause(s,c,3)) goto done;
        for (unsigned i=0;i<9u-(unsigned)sat;++i) {
            Lit pair[]={mkLit(1+i/3,true),mkLit(4+i%3,true)};
            if (!solver_add_clause(s,pair,2)) goto done;
        }
    } else if(profile==7) {
        for(Var a=1;a<=3;++a)for(Var b=4;b<=6;++b) {
            Lit c[]={mkLit(a,false),mkLit(b,false)};solver_add_clause(s,c,2);
            if(s->error || s->watches->failed)goto done;
        }
        if(!sat) {
            Lit a[]={mkLit(1,true),mkLit(2,true),mkLit(3,true)};
            Lit b[]={mkLit(4,true),mkLit(5,true),mkLit(6,true)};
            solver_add_clause(s,a,3);solver_add_clause(s,b,3);
            if(s->error || s->watches->failed)goto done;
        }
    } else for (unsigned bits=0;bits<64-(unsigned)sat;++bits) {
        Lit c[6];for(unsigned v=0;v<6;++v)c[v]=mkLit(v+1,(bits>>v)&1);
        solver_add_clause(s,c,6);
        if(s->error || s->watches->failed) goto done;
    }
    if (profile!=9) { Lit a[]={mkLit(7,true),mkLit(8,false)},b[]={mkLit(7,false),mkLit(8,true)};
      solver_add_clause(s,a,2);solver_add_clause(s,b,2); }
    for(unsigned repeat=0;repeat<2;++repeat) {
        if(profile==6 && repeat==1)
            while(s->num_vars<130)if(!solver_new_var(s))goto done;
        lbool r=solver_solve(s);
        if(s->error || s->watches->failed) {assert(r==UNDEF);break;}
        assert(r==(sat?TRUE:FALSE));
        if(sat) {
            assert(solver_check_model(s));
            if(profile<7)for(unsigned v=1;v<=6;++v)assert(solver_model_value(s,v)==TRUE);
        }
        if(profile==6 && sat && repeat==0) {
            Lit assumption=mkLit(1,true);
            r=solver_solve_with_assumptions(s,&assumption,1);
            if(s->error || s->watches->failed){assert(r==UNDEF);break;}
            assert(r==FALSE); /* Next growth/solve must clear only conditional UNSAT. */
        }
    }
done:
    if(s->error || s->watches->failed) {
        bool error=s->error,watch=s->watches->failed;
        lbool r=solver_solve(s);
        if(r!=UNDEF)fprintf(stderr,"conclusive after failure: error=%d watch=%d result=%d solved=%d\n",error,watch,r,s->has_solved);
        assert(r==UNDEF);
    }
    solver_free(s);
    return calls;
}
static void receive(void *state,int *clause) { (void)state;while(*clause)++clause; }
static size_t ipasir_attempt(bool sat,size_t cutoff) {
    calls=0;fail_at=cutoff;failed=false;
    void *s=ipasir_init();if(!s){assert(failed);return calls;}
    ipasir_set_learn(s,NULL,6,receive);
    for(unsigned bits=0;bits<64-(unsigned)sat;++bits) {
        for(unsigned v=0;v<6;++v)ipasir_add(s,(bits>>v)&1?-(int)(v+1):(int)(v+1));
        ipasir_add(s,0);
    }
    for(unsigned repeat=0;repeat<2;++repeat) {
        int r=ipasir_solve(s);assert(r==(failed?0:sat?10:20));
        if(sat && r==10)for(int v=1;v<=6;++v)assert(ipasir_val(s,v)==v);
        ipasir_assume(s,7); /* Growth and assumption buffer allocations. */
    }
    ipasir_release(s);return calls;
}
/* Exercise both n-ary gate tables and the majority adjacency arrays.
   Sweep solve allocations so changes to allocation order cannot hide a failure. */
static size_t gate_attempt(size_t cutoff) {
    fail_at = 0;
    bsat *s = bsat_create(1, 0);
    assert(s);
    for (int v = 1; v <= 14; ++v) {
        int clause[] = {v, v + 1, v + 2, v + 3};
        assert(bsat_add_clause(s, clause, v <= 6 ? 3 : 4));
    }
    calls = 0;
    failed = false;
    fail_at = cutoff;
    int r = bsat_solve(s, NULL, 0);
    size_t count = calls;
    fail_at = 0;
    if (failed) {
        assert(r == BSAT_UNKNOWN && bsat_error(s));
        assert(bsat_solve(s, NULL, 0) == BSAT_UNKNOWN);
    } else {
        assert(r == BSAT_SAT && !bsat_error(s));
    }
    bsat_destroy(s);
    return count;
}

static size_t certificate_attempt(bool reuse,bool probing,size_t cutoff) {
    calls=0;fail_at=cutoff;failed=false;
    bsat *s=bsat_create(1,BSAT_CERTIFICATES|(reuse?BSAT_REUSE_LEARNTS:0)|(probing?BSAT_CERTIFIED_PROBING:0));
    if(!s){assert(failed);return calls;}
    int a[]={1,2},b[]={-1,2},unit=-2;
    bsat_add_clause(s,a,2);bsat_add_clause(s,b,2);
    for(unsigned i=0;i<4;++i) {
        int r=bsat_solve(s,i&1?NULL:&unit,i&1?0:1);
        assert(r==(failed?0:i&1?10:20));
        if(i==1){int completed=bsat_checkpoint(s);assert(completed==!failed);}
    }
    bsat_destroy(s);return calls;
}
#ifdef BSAT_CERTIFIED_SSR
static size_t ssr_attempt(size_t cutoff) {
    fail_at=0;calls=0;failed=false;
    SolverOpts o=default_opts();o.probing=false;o.assumption_lbd=true;
    Solver *s=solver_new_with_opts(&o);assert(s);
    for(unsigned v=0;v<202;++v)assert(solver_new_var(s));
    Lit source[]={mkLit(1,true),mkLit(2,false)};assert(solver_add_clause(s,source,2));
    for(unsigned v=3;v<=202;++v) {
        Lit target[]={mkLit(1,false),mkLit(2,false),mkLit(v,false)};
        assert(solver_add_clause(s,target,3));
    }
    FILE *journal=tmpfile();assert(journal);s->proof_journal=journal;s->opts.binary_proof=true;
    s->work_limit=1000000;calls=0;fail_at=cutoff;failed=false;
    bool okay=solver_certified_ssr(s);size_t count=calls;fail_at=0;
    if(failed)assert(!okay&&s->error);
    else assert(okay&&s->ssr_strengthened==200);
    s->work_limit=0;lbool result=solver_solve(s);
    if(failed)assert(result==UNDEF);
    else assert(result==TRUE&&solver_check_model(s));
    solver_free(s);fclose(journal);return count;
}
#endif
/* A lean DIMACS load may reach replay without reserved storage. Fail
   each side of the first pair independently. A partial pair must never
   be used for search. An exact pool needs no allocations during replay. */
static void replay_allocations(void) {
    for (unsigned cutoff = 0; cutoff <= 2; ++cutoff) {
        fail_at = 0;
        Solver *s = solver_new();
        assert(s && solver_new_var(s) == 1 && solver_new_var(s) == 2);
        Lit row[] = {fromDimacs(1), fromDimacs(-2)};
        s->defer_watches = true;
        assert(solver_add_clause(s, row, 2));
        s->defer_watches = false;
        if (!cutoff) assert(watch_allocate_pool(s->watches));
        else watch_clear(s->watches);
        calls = 0;
        failed = false;
        fail_at = cutoff ? cutoff : 1;
        solver_replay_watches(s);
        fail_at = 0;
        if (cutoff) {
            assert(failed && s->error && s->watches->failed);
            assert(solver_solve(s) == UNDEF);
        } else {
            assert(!failed && !calls && !s->error && s->watches->updates == 2);
            assert(solver_solve(s) == TRUE);
        }
        solver_free(s);
    }
}

static size_t batch_attempt(size_t cutoff, bool transfer) {
    const int rows[][3] = {{1, 2}, {-1, 3, 4}, {-2, 3}, {3, 4}};
    int extra[] = {1, 200};
    calls = 0;
    fail_at = cutoff;
    failed = false;
    bsat *s = bsat_create(BSAT_ABI_VERSION, BSAT_REUSE_LEARNTS);
    if (!s) { assert(failed); return calls; }
    int loaded;
    if (transfer) {
        /* Exceed the initial arena to cover the reservation itself. */
        int (*buffer)[3] = malloc(64 * sizeof rows);
        assert(buffer);
        for (unsigned i = 0; i < 64; ++i) memcpy(buffer + 4*i, rows, sizeof rows);
        /* Reserve beyond the initial 128, then force growth by adding 200.
           The high ID counts even though this last tautology is dropped. */
        buffer[255][0] = -199;
        buffer[255][1] = 199;
        loaded = bsat_take_clauses3(s, &buffer, 256);
        assert(!buffer);
    } else loaded = bsat_load_clauses3(s, rows, 4);
    if (loaded) bsat_add_clause(s, extra, 2);
    int result = bsat_solve(s, NULL, 0);
    assert(result == (failed ? BSAT_UNKNOWN : BSAT_SAT));
    assert(!!bsat_error(s) == failed);
    if (!failed) {
        int reset = bsat_checkpoint(s);
        assert(!!reset == !failed);
        int assumptions[] = {-1, -200};
        result = bsat_solve(s, assumptions, 2);
        assert(result == (failed ? BSAT_UNKNOWN : BSAT_UNSAT));
        assert(!!bsat_error(s) == failed);
    }
    bsat_destroy(s);
    return calls;
}

int main(void) {
    replay_allocations();
    for (unsigned take = 0; take <= 1; ++take) {
        size_t batch_count = batch_attempt(0, take);
        assert(batch_count);
        for (size_t i = 1; i <= batch_count; ++i) {
            batch_attempt(i, take);
            assert(failed);
        }
        printf("PASS: %zu %s batch allocation failures including checkpoint and retry\n",
               batch_count, take ? "transferred" : "borrowed");
    }
    size_t injected=0;
#ifdef BSAT_CERTIFIED_SSR
    size_t ssr_count=ssr_attempt(0);assert(ssr_count>0);
    for(size_t i=1;i<=ssr_count;++i){ssr_attempt(i);assert(failed);++injected;}
    printf("PASS: %zu SSR replacement allocation failures preserve UNKNOWN/error\n",ssr_count);
#endif
    for(unsigned p=0;p<10;++p)for(unsigned sat=0;sat<2;++sat) {
        size_t count=attempt(p,sat,0);
        for(size_t i=1;i<=count;++i) {
            fprintf(stderr,"fault profile=%u sat=%u allocation=%zu/%zu\n",p,sat,i,count);
            attempt(p,sat,i);assert(failed);++injected;
        }
    }
    for(unsigned sat=0;sat<2;++sat) {
        size_t count=ipasir_attempt(sat,0);
        for(size_t i=1;i<=count;++i){ipasir_attempt(sat,i);assert(failed);++injected;}
    }
    size_t gate_count = gate_attempt(0);
    assert(gate_count > 0);
    for (size_t i = 1; i <= gate_count; ++i) {
        gate_attempt(i);
        assert(failed);
        ++injected;
    }
    for(unsigned reuse=0;reuse<2;++reuse)for(unsigned probing=0;probing<2;++probing) {
        size_t count=certificate_attempt(reuse,probing,0);
        for(size_t i=1;i<=count;++i){certificate_attempt(reuse,probing,i);assert(failed);++injected;}
    }
    printf("PASS: %zu single-allocation failures across 27 profiles/formulas and repeated solves\n",injected);
}
