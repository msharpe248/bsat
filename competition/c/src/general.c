#include "../include/advice.h"
#include "../include/elim.h"
#include "../ai/models/general.h"
#include "../ai/models/general_policy.h"
#include <math.h>
#include <stdlib.h>

/* Weights are stored input-major so the 16 independent accumulators can
   vectorize without reordering floating-point reductions. */
static void predict(const float x[8], float y[3]) {
    float h[16] = {0};
    for (unsigned i = 0; i < 8; ++i)
        for (unsigned j = 0; j < 16; ++j)
            h[j] += x[i] * general_hidden[16*i+j];
    for (unsigned i = 0; i < 16; ++i) {
        float a = h[i]*general_hidden_scale[i] + general_hidden_bias[i];
        h[i] = a > 0 ? a : 0;
    }
    for (unsigned j = 0; j < 3; ++j) {
        float sum = 0;
        for (unsigned i = 0; i < 16; ++i) sum += h[i]*general_out[3*i+j];
        y[j] = sum*general_out_scale[j] + general_out_bias[j];
    }
}

typedef struct {
    float x[8];
    Var next;
} Features;

static void guide(Solver *s, Features *nodes, unsigned heads) {
    size_t begin = 0, pos = 0;
    for (size_t i = 0; i < s->input_size; ++i) {
        if (!(i & 4095) && solver_budget_exhausted(s)) return;
        Lit l = s->input[i];
        if (l) {
            if (var(l) > s->num_vars) return;
            pos += !sign(l);
            continue;
        }
        size_t width = i-begin;
        float inv = width ? 1.0f/width : 0, fraction = pos*inv;
        for (size_t k = begin; k < i; ++k) {
            Lit p = s->input[k];
            float *x = nodes[var(p)].x;
            x[0]++;
            x[1] += !sign(p);
            x[2] += width == 2;
            x[3] += width == 3;
            x[4] += inv;
            x[5] += sign(p) ? 0 : inv;
            x[6] += fraction;
            x[7] += sign(p) ? 1-fraction : fraction;
        }
        begin = i+1;
        pos = 0;
    }
    if (heads & GENERAL_RETAIN) {
        s->general_credit = calloc((size_t)s->num_vars+1, sizeof(float));
        if (s->general_credit) s->general_limit = s->num_vars;
    }
    Var buckets[64] = {0};
    for (Var v = 1; v <= s->num_vars; ++v) {
        if (!(v & 1023) && solver_budget_exhausted(s)) return;
        float *x = nodes[v].x, y[3];
        if (!x[0] || s->values[v] != UNDEF || (s->elim && s->elim->eliminated[v])) continue;
        for (unsigned j = 1; j < 8; ++j) x[j] /= x[0];
        x[0] = log1pf(x[0])/3;
        predict(x, y);
        if (!isfinite(y[0]) || !isfinite(y[1]) || !isfinite(y[2])) continue;
        ++s->stats.general_scored;
        if (s->opts.training_trace)
            printf("c general %u %.9g %.9g %.9g\n", v, y[0], y[1], y[2]);
        if ((heads & GENERAL_PHASE) && s->opts.phase_saving && fabsf(y[0]) >= .85f) {
            s->vars[v].polarity = y[0] > 0;
            ++s->stats.general_phases;
        }
        if ((heads & GENERAL_ORDER) && y[1] >= .55f) {
            x[0] = 1/(1+expf(-y[1]));
            unsigned b = (unsigned)(63*x[0]);
            nodes[v].next = buckets[b];
            buckets[b] = v;
            ++s->stats.general_ordered;
        }
        if (s->general_credit && fabsf(y[2]) >= .3f)
            s->general_credit[v] = fmaxf(-2, fminf(2, y[2]));
    }
    for (unsigned i = 0; i < 64; ++i)
        for (Var v = buckets[i]; v; v = nodes[v].next) {
            if (s->error || s->interrupted) return;
            solver_seed_priority(s, v, nodes[v].x[0]);
        }
}

/* The policy only removes enabled heads. No forced exploration at solve time. */
static unsigned select_heads(Solver *s) {
    if (s->num_vars > 16000 || s->input_size > 170000) return 0;
    float x[FEATURE_COUNT], h[16], z[4];
    formula_features(s, x);
    for (unsigned i = 0; i < 16; ++i) {
        float sum = general_policy_bias[i];
        for (unsigned j = 0; j < FEATURE_COUNT; ++j)
            sum += general_policy[FEATURE_COUNT*i+j]*x[j];
        h[i] = tanhf(sum);
    }
    unsigned best = 0;
    for (unsigned i = 0; i < 4; ++i) {
        z[i] = general_action_bias[i];
        for (unsigned j = 0; j < 16; ++j) z[i] += general_action[16*i+j]*h[j];
        if (!isfinite(z[i])) return 0;
        if (z[i] > z[best]) best = i;
    }
    if (s->opts.training_trace)
        printf("c general-policy %.9g %.9g %.9g %.9g\n", z[0], z[1], z[2], z[3]);
    for (unsigned i = 0; i < 4; ++i)
        if (i != best && z[best]-z[i] < .3f) return 0;
    const unsigned masks[] = {0, GENERAL_PHASE, GENERAL_ORDER, GENERAL_ALL};
    return masks[best] & s->opts.general;
}

void general_guide(Solver *s) {
    free(s->general_credit);
    s->general_credit = NULL;
    if (!s->input_size || s->input_size > 4000000 || s->num_vars > 500000) return;
    double start = solver_cpu_time();
    unsigned heads = s->opts.general_policy ? select_heads(s) : s->opts.general;
    if (heads) {
        Features *nodes = calloc((size_t)s->num_vars+1, sizeof *nodes);
        if (nodes) guide(s, nodes, heads);
        free(nodes);
    }
    s->stats.general_seconds += solver_cpu_time()-start;
}

/* Only called after the usual protection tests. LBD stays the primary key.
   Credit from a prior variable domain never indexes a newly introduced var. */
float general_rank(Solver *s, CRef cr, float activity) {
    const Lit *lits = CLAUSE_LITS(s->arena, cr);
    unsigned n = CLAUSE_SIZE(s->arena, cr);
    if (n > 32) n = 32;
    float sum = 0;
    for (unsigned i = 0; i < n; ++i) {
        Var v = var(lits[i]);
        if (v <= s->general_limit) sum += s->general_credit[v];
    }
    if (fabsf(sum) < .3f*n || !n) return activity;
    ++s->stats.general_ranked;
    return activity + .1f*(1+activity)*(sum/n);
}
