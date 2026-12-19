#include "../include/decision.h"
#include "../ai/models/decision.h"
#include <math.h>
#include <stdio.h>

static double watches(const Solver *s, Var v, bool negative) {
    return s->watches->lists[toInt(mkLit(v, negative))].size;
}

static double load(const Solver *s, Var v) {
    return watches(s, v, true) + watches(s, v, false);
}

/* Only inspect the queue in focused VMTF mode. Leave both the selected
   variable and its alternative in the queue for ordinary unassignment. */
bool decision_point(Solver *s, DecisionPoint *p) {
    Var a = solver_vmtf_pick(s);
    if (!a || s->error || s->interrupted) return false;
    Var b = 0;
    unsigned free_vars = 0, scanned = 0;
    for (Var v = s->vmtf.nodes[a].next; v && scanned < 64; v = s->vmtf.nodes[v].next) {
        ++scanned;
        if (s->values[v] != UNDEF || (s->elim && s->elim->eliminated[v])) continue;
        if (!b || load(s, v) > load(s, b)) b = v;
        if (++free_vars == 4) break;
    }
    if (!b) return false;
    p->first = a;
    p->alternate = b;
    double n = s->num_vars;
    double va = s->vars[a].activity, vb = s->vars[b].activity;
    double wa = load(s, a), wb = load(s, b);
    double positive = watches(s, a, false), negative = watches(s, a, true);
    float *x = p->x;
    x[0] = log1p(n);
    x[1] = log1p(s->input_clauses/n);
    x[2] = s->trail_size/n;
    x[3] = s->decision_level/n;
    x[4] = log1p(s->stats.decisions/(1.0+s->stats.conflicts));
    x[5] = log1p(s->stats.propagations/(1.0+s->stats.conflicts));
    x[6] = s->restart.fast_ma/(1.0+s->restart.slow_ma);
    x[7] = log1p(s->restart.conflicts_since);
    x[8] = s->trail_size/(1.0+s->restart.trail_ma);
    x[9] = s->rephase.best_trail_size/n;
    x[10] = (va-vb)/(1+fabs(va)+fabs(vb));
    x[11] = (wa-wb)/(1+wa+wb);
    x[12] = log1p(wa);
    x[13] = (positive-negative)/(1+wa);
    x[14] = s->vars[a].polarity ? 1 : -1;
    x[15] = free_vars/(double)scanned;
    return true;
}

static void layer(const float *x, const float *weights, const float *bias,
                  unsigned inputs, unsigned outputs, float *y) {
    for (unsigned i = 0; i < outputs; ++i) {
        float v = bias[i];
        for (unsigned j = 0; j < inputs; ++j) v += x[j] * *weights++;
        y[i] = v;
    }
}

static DecisionAction learned(const Solver *s, const float *x) {
    float scores[4];
    if (s->opts.decision_policy == DECISION_LINEAR) {
        layer(x, ai_pick_linear_0_weight, ai_pick_linear_0_bias, DECISION_INPUTS, 4, scores);
    } else {
        float h[24];
        layer(x, ai_pick_net_0_weight, ai_pick_net_0_bias, DECISION_INPUTS, 24, h);
        for (unsigned i = 0; i < 24; ++i) h[i] = fmaxf(h[i], 0);
        layer(h, ai_pick_net_2_weight, ai_pick_net_2_bias, 24, 4, scores);
    }
    if (s->opts.training_trace)
        printf("c decision-logits %.9g %.9g %.9g %.9g\n",
               scores[0], scores[1], scores[2], scores[3]);
    unsigned best = 0;
    for (unsigned i = 1; i < 4; ++i) if (scores[i] > scores[best]) best = i;
    return (DecisionAction)best;
}

DecisionAction decision_action(const Solver *s, const DecisionPoint *p) {
    const float *x = p->x;
    DecisionAction action = KEEP_PICK;
    unsigned mode = s->opts.decision_policy;
    if (mode == PHASE_TRANSIENT || mode == PHASE_SPARSE) action = FLIP_SIGN;
    else if (mode >= DECISION_HOLD && mode <= DECISION_RESTART)
        action = (DecisionAction)(mode - DECISION_HOLD);
    else if (mode == DECISION_LINEAR || mode == DECISION_NET || mode == DECISION_REPEAT)
        action = learned(s, x);
    else if (x[6] > 1.15f && x[8] < .8f) action = ROOT_RESTART;
    else if (x[11] < -.25f) action = CHANGE_VAR;
    else if (x[13]*x[14] < -.25f) action = FLIP_SIGN;
    if (s->opts.stats && !s->opts.quiet) {
        printf("c decision-point %llu %llu %u %u %u", (unsigned long long)s->stats.conflicts,
               (unsigned long long)s->stats.decisions, p->first, p->alternate, (unsigned)action);
        for (unsigned i = 0; i < DECISION_INPUTS; ++i) printf(" %.9g", x[i]);
        putchar('\n');
        fflush(stdout);
    }
    return action;
}
