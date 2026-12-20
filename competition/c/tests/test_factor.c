#include "solver.h"
#include <assert.h>
#include <stdio.h>
static Solver *formula(unsigned signs,bool unsat,uint64_t budget) {
    SolverOpts o=default_opts();o.factor=true;o.factor_budget=budget;o.probing=false;
    o.chrono=signs&2;o.chrono_levels=0;o.vmtf=signs&4;o.alternating=signs&8;
    o.reuse_learnts=true;Solver *s=solver_new_with_opts(&o);assert(s);
    for(unsigned i=0;i<6;++i)assert(solver_new_var(s));
    Lit v[6];for(unsigned i=0;i<6;++i)v[i]=mkLit(i+1,(signs>>i)&1);
    for(unsigned i=0;i<3;++i)for(unsigned j=3;j<6;++j) {
        Lit c[]={v[i],v[j]};assert(solver_add_clause(s,c,2));
        if(signs&1)assert(solver_add_clause(s,c,2)); /* duplicates are not extra edges */
    }
    if(unsat) {
        Lit a[]={neg(v[0]),neg(v[1]),neg(v[2])},b[]={neg(v[3]),neg(v[4]),neg(v[5])};
        assert(solver_add_clause(s,a,3));assert(solver_add_clause(s,b,3));
    }
    return s;
}
static int cancel(void *p){return ++*(unsigned *)p==5;}
static Solver *ternary(unsigned signs,bool bad,uint64_t budget) {
    SolverOpts o=default_opts();o.factor=true;o.probing=false;o.factor_budget=budget;
    o.chrono=signs&1;o.vmtf=signs&2;o.reuse_learnts=true;
    Solver *s=solver_new_with_opts(&o);assert(s);
    Lit v[9];for(unsigned i=0;i<9;++i){assert(solver_new_var(s));v[i]=mkLit(i+1,(signs>>(i%3))&1);}
    for(unsigned i=0;i<3;++i)for(unsigned j=3;j<9;j+=2) {
        Lit c[]={v[i],v[j],v[j+1]};assert(solver_add_clause(s,c,3));
    }
    if(bad) {
        Lit a[]={neg(v[0]),neg(v[1]),neg(v[2])},b[]={neg(v[3]),neg(v[5]),neg(v[7])};
        assert(solver_add_clause(s,a,3));assert(solver_add_clause(s,b,3));
        for(unsigned j=3;j<9;j+=2) {
            Lit x[]={neg(v[j]),v[j+1]},y[]={v[j],neg(v[j+1])};
            assert(solver_add_clause(s,x,2));assert(solver_add_clause(s,y,2));
        }
    }
    return s;
}
static bool original_value(Solver *s,unsigned bits) {
    bool sat=false;
    for(size_t i=0;i<s->input_size;++i) {
        Lit l=s->input[i];if(!l){if(!sat)return false;sat=false;}
        else sat|=((bits>>(var(l)-1))&1u)!=sign(l);
    }
    return true;
}
static void auxiliary_growth(void) {
    SolverOpts o=default_opts();o.factor=true;o.probing=false;o.vmtf=true;o.chrono=true;
    Solver *s=solver_new_with_opts(&o);assert(s);
    for(unsigned i=0;i<128;++i)assert(solver_new_var(s));
    for(unsigned block=0;block<20;++block)for(unsigned a=0;a<3;++a)for(unsigned b=3;b<6;++b) {
        Lit c[]={mkLit(1+block*6+a,false),mkLit(1+block*6+b,false)};
        assert(solver_add_clause(s,c,2));
    }
    assert(solver_solve(s)==TRUE && !s->error && solver_check_model(s));
    assert(s->stats.factor_variables==20 && s->num_vars==148);
    assert(solver_new_var(s)==129);
    Lit unit=mkLit(129,true);assert(solver_add_clause(s,&unit,1));
    assert(solver_solve(s)==TRUE && solver_model_value(s,129)==FALSE && solver_check_model(s));
    solver_free(s);
}
static void two_columns(void) {
    for(unsigned gain=1;gain<=2;++gain)for(unsigned signs=0;signs<8;++signs)
    for(unsigned bits=0;bits<128;++bits) {
        SolverOpts o=default_opts();o.factor=true;o.probing=false;o.factor_min_gain=gain;
        Solver *s=solver_new_with_opts(&o);assert(s);Lit v[7];
        for(unsigned i=0;i<7;++i){assert(solver_new_var(s));v[i]=mkLit(i+1,(signs>>(i%3))&1);}
        for(unsigned row=0;row<3;++row)for(unsigned col=3;col<7;col+=2){Lit c[]={v[row],v[col],v[col+1]};assert(solver_add_clause(s,c,3));}
        bool expected=original_value(s,bits);
        assert(solver_factor(s)==(gain==1?1u:0u));
        if(gain==1)assert(s->stats.factor_deleted==6 && s->stats.factor_added==5);
        else assert(s->stats.factor_pruned>0);
        Lit a[7];for(unsigned i=0;i<7;++i)a[i]=mkLit(i+1,!((bits>>i)&1));
        assert(solver_solve_with_assumptions(s,a,7)==(expected?TRUE:FALSE));solver_free(s);
    }
}
/* Avoid both uniform lucky assignments without forcing a root unit.
 * The remaining complete bipartite graph lies just above the SBVA cap. */
static void automatic_factoring(void) {
    SolverOpts opts = default_opts();
    assert(!opts.auto_factor);
    opts.auto_factor = true;
    opts.sym = opts.probing = false;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    for (Var v = 1; v <= 1004; ++v) assert(solver_new_var(s) == v);
    for (int sign = 0; sign < 2; ++sign) {
        Lit a[] = {mkLit(1, false), mkLit(2, sign)};
        Lit b[] = {mkLit(3, true), mkLit(4, sign)};
        assert(solver_add_clause(s, a, 2) && solver_add_clause(s, b, 2));
    }
    for (Var x = 5; x < 505; ++x)
        for (Var y = 505; y <= 1004; ++y) {
            Lit pair[] = {mkLit(x, false), mkLit(y, false)};
            assert(solver_add_clause(s, pair, 2));
        }
    assert(solver_solve(s) == TRUE && solver_check_model(s));
    assert(s->stats.factor_deleted == 250000 && s->factor_original_vars == 1004);
    solver_free(s);
}

static Solver *selection_solver(unsigned n, unsigned mode) {
    SolverOpts opts = default_opts();
    assert(!opts.factor_degree && !opts.factor_refine);
    opts.factor = true;
    opts.probing = false;
    opts.factor_max_variables = 1;
    opts.factor_degree = mode & 1;
    opts.factor_refine = mode & 2;
    Solver *s = solver_new_with_opts(&opts);
    assert(s);
    for (unsigned i = 0; i < n; ++i) assert(solver_new_var(s));
    return s;
}

static void link_row(Solver *s, unsigned row, unsigned start, unsigned end) {
    for (unsigned j = start; j <= end; ++j) {
        Lit pair[] = { mkLit(row, false), mkLit(j, true) };
        assert(solver_add_clause(s, pair, 2));
    }
}

static void selection(void) {
    /* Three profitable intersections. A fourth would shrink the saving. */
    Solver *nested = selection_solver(14, 2);
    link_row(nested, 1, 7, 14);
    for (unsigned i = 2; i <= 6; ++i) link_row(nested, i, 7, 16-i);
    assert(solver_factor(nested) == 1);
    assert(nested->stats.factor_deleted == 25 && nested->stats.factor_added == 10);
    solver_free(nested);

    for (unsigned mode = 0; mode < 4; ++mode) {
        /* Only one auxiliary is available. The 3x4 block is denser. */
        Solver *s = selection_solver(12, mode);
        for (unsigned i = 1; i <= 2; ++i) link_row(s, i, 3, 5);
        for (unsigned i = 6; i <= 8; ++i) link_row(s, i, 9, 12);
        assert(solver_factor(s) == 1);
        assert(s->stats.factor_deleted == ((mode & 1) ? 12u : 6u));
        solver_free(s);

        /* Dropping the last column turns 2x5 into 3x4. Check that the
           two clauses outside the narrowed block are still enforced. */
        for (unsigned bits = 0; bits < 256; ++bits) {
            s = selection_solver(8, mode);
            for (unsigned i = 1; i <= 3; ++i) link_row(s, i, 4, i == 3 ? 7 : 8);
            bool sat = original_value(s, bits);
            assert(solver_factor(s) == 1);
            assert(s->stats.factor_deleted == ((mode & 2) ? 12u : 10u));
            assert(s->stats.factor_added == 7);
            Lit assumptions[8];
            for (unsigned i = 0; i < 8; ++i) assumptions[i] = mkLit(i+1, !((bits>>i)&1));
            assert(solver_solve_with_assumptions(s, assumptions, 8) == (sat ? TRUE : FALSE));
            solver_free(s);
        }
    }
}

static void repeat_pass(void) {
    for (unsigned mode = 0; mode < 4; ++mode) {
        Solver *s = selection_solver(11, 0);
        assert(!s->opts.factor_repeat);
        s->opts.factor_repeat = mode != 0;
        s->opts.factor_max_variables = mode == 1 ? 2 : 10;
        /* Two 2x5 blocks yield two auxiliary rows sharing three columns.
           A new graph can see this last 2x3 block. */
        for (unsigned row = 1; row <= 4; ++row) {
            link_row(s, row, 5, 7);
            link_row(s, row, row <= 2 ? 8 : 10, row <= 2 ? 9 : 11);
        }
        if (mode == 2) s->work_limit = s->work + 500;
        assert(solver_factor(s) == (mode == 3 ? 3u : 2u));
        if (mode == 2) assert(s->stats.factor_work == 500);
        s->work_limit = 0;
        assert(s->factor_original_vars == 11);
        assert(s->stats.factor_deleted == (mode == 3 ? 26u : 20u));
        assert(solver_solve(s) == TRUE && solver_check_model(s));
        assert(solver_new_var(s) == 12);
        solver_free(s);
    }
}

int main(void) {
    repeat_pass();
    selection();
    automatic_factoring();
    two_columns();
    auxiliary_growth();
    unsigned cases=2048+1024; /* two-column and selection projection cases */
    for(unsigned signs=0;signs<64;++signs)for(unsigned bad=0;bad<2;++bad)
    for(unsigned cutoff=0;cutoff<20;++cutoff) {
        Solver *s=formula(signs,bad,cutoff==19?100000:cutoff*17);
        assert(solver_solve(s)==(bad?FALSE:TRUE) && !s->error);
        if(!bad)assert(solver_check_model(s));
        if(cutoff==19)assert(s->stats.factor_variables && s->stats.factor_deleted==9);
        /* Fresh user variables must reclaim the private auxiliary namespace. */
        assert(solver_new_var(s)==7);
        assert(solver_solve(s)==(bad?FALSE:TRUE) && !s->error);
        solver_free(s);++cases;
    }
    Solver *s=formula(0,false,100000);unsigned polls=0;
    solver_set_terminate(s,&polls,cancel);assert(solver_solve(s)==UNDEF&&!s->error);
    solver_set_terminate(s,NULL,NULL);assert(solver_solve(s)==TRUE&&solver_check_model(s));
    solver_free(s);
    for(unsigned kind=0;kind<2;++kind)for(unsigned signs=0;signs<8;++signs) {
        unsigned n=kind?9:6;
        for(unsigned bits=0;bits<(1u<<n);++bits) {
            s=kind?ternary(signs,false,100000):formula(signs,false,100000);
            bool expected=original_value(s,bits);
            assert(solver_factor(s)>0 && !s->error);
            Lit assumptions[9];for(unsigned v=0;v<n;++v)assumptions[v]=mkLit(v+1,!((bits>>v)&1));
            assert(solver_solve_with_assumptions(s,assumptions,n)==(expected?TRUE:FALSE));
            solver_free(s);++cases;
        }
        if(kind)for(unsigned cut=0;cut<40;++cut) {
            s=ternary(signs,true,cut==39?100000:cut*17);
            s->opts.factor_degree=signs&1;s->opts.factor_refine=signs&2;
            assert(solver_solve(s)==FALSE && !s->error);
            if(cut==39)assert(s->stats.factor_variables>0);
            assert(solver_new_var(s)==10);solver_free(s);++cases;
        }
    }
    printf("PASS: %u factoring projection/cutoff cases, auxiliary growth, namespace rebuilds and cancellation retry\n",cases);
}
