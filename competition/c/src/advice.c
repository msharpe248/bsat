#include "../include/advice.h"
#include "../include/elim.h"
#include "../ai/models/backbone.h"
#include "../ai/models/diverse.h"
#include "../ai/models/partial.h"
#include "../ai/models/race.h"
#include "../ai/models/graph.h"
#include "../ai/models/selector.h"
#include "../ai/models/timed.h"
#include "../ai/models/scaled.h"
#include "../ai/models/reuse.h"
#include "../ai/models/online.h"
#include "../ai/models/horizon.h"
#include "../ai/models/heap.h"
#include "../ai/models/stall.h"
#include <math.h>
#include <stdlib.h>
#include <string.h>

static void dense(unsigned n, unsigned m, const float *x, const float *w,
                  const float *b, float *y, bool squash) {
    for (unsigned j = 0; j < m; ++j) {
        float sum = b[j];
        for (unsigned i = 0; i < n; ++i) sum += *w++ * x[i];
        y[j] = squash ? tanhf(sum) : sum;
    }
}

/* Same action order as diverse.MODES. Selection only affects search options. */
Profile ai_diverse(const Solver *s, const float *x, bool rules, float scores[4]) {
    const Profile actions[] = {PROFILE_DEFAULT, PROFILE_ROUTER_RULES, RANDOM_CNF, ASSIGNMENT};
    if (!s->num_vars || !s->input_clauses || s->num_vars > 65536 || s->input_size > 12000000)
        return PROFILE_DEFAULT;
    if (rules) {
        bool large_triples = x[5] == 1 && s->num_vars > 250;
        bool mostly_binary = x[4] > .9 && x[3] > 0;
        return large_triples || mostly_binary ? PROFILE_ROUTER_RULES : RANDOM_CNF;
    }
    float hidden[16];
    dense(FEATURE_COUNT, 16, x, ai_diverse_0_weight, ai_diverse_0_bias, hidden, false);
    for (unsigned i = 0; i < 16; ++i) hidden[i] = fmaxf(hidden[i], 0);
    dense(16, 4, hidden, ai_diverse_2_weight, ai_diverse_2_bias, scores, false);
    unsigned best = 0;
    for (unsigned i = 1; i < 4; ++i)
        if (scores[i] > scores[best]) best = i;
    return actions[best];
}

Profile ai_select(Profile policy, const float *x, float scores[PROFILE_COUNT]) {
    float h[12];
    if (policy == RACE) {
        dense(FEATURE_COUNT, 12, x, ai_race_0_weight, ai_race_0_bias, h, true);
        dense(12, PROFILE_COUNT, h, ai_race_2_weight, ai_race_2_bias, scores, false);
    } else if (policy == SCALED) {
        dense(FEATURE_COUNT, 12, x, ai_scaled_0_weight, ai_scaled_0_bias, h, true);
        dense(12, PROFILE_COUNT, h, ai_scaled_2_weight, ai_scaled_2_bias, scores, false);
    } else if (policy == TIMED) {
        dense(FEATURE_COUNT, 12, x, ai_timed_0_weight, ai_timed_0_bias, h, true);
        dense(12, PROFILE_COUNT, h, ai_timed_2_weight, ai_timed_2_bias, scores, false);
    } else {
        dense(FEATURE_COUNT, 12, x, ai_policy_0_weight, ai_policy_0_bias, h, true);
        dense(12, PROFILE_COUNT, h, ai_policy_2_weight, ai_policy_2_bias, scores, false);
    }
    unsigned best = 0;
    for (unsigned i = 0; i < PROFILE_COUNT; ++i) {
        if (!isfinite(scores[i])) return PROFILE_DEFAULT;
        if (scores[i] > scores[best]) best = i;
    }
    return (Profile)best;
}

float ai_rank(unsigned width, unsigned lbd, float activity) {
    float x[] = {log1pf(width), log1pf(lbd), log1pf(activity)}, score;
    dense(3, 1, x, ai_rank_weight, ai_rank_bias, &score, false);
    return isfinite(score) ? score : activity;
}

float ai_reuse(unsigned width, unsigned lbd, float activity, unsigned used) {
    float x[] = {log1pf(width), log1pf(lbd), log1pf(activity), used}, score;
    dense(4, 1, x, ai_reuse_weight, ai_reuse_bias, &score, false);
    return isfinite(score) ? score : activity;
}

typedef struct {
    float x[10];
    unsigned occurrences, positive;
    Var next;
} Node;

/* One learned clause-to-variable pass. Separate positive/negative channels,
   normalized by total degree. Commit hints only after the pass succeeds. */
/* Signed literal -> clause -> literal messages, twice. Each literal has
   its own state. Subtracting the opposite logit makes phase flips equivariant. */
typedef struct {
    float features[9];
    uint32_t count;
} BackboneNode;

static float backbone_logit(const float *weights, const BackboneNode *node) {
    float hidden[8];
    dense(9, 8, node->features, weights+32, weights+104, hidden, true);
    float y = 0;
    for (unsigned i = 0; i < 8; ++i) y += hidden[i]*weights[112+i];
    return y;
}

void backbone_guide(Solver *s) {
    unsigned mode = s->opts.backbone;
    if (!mode || mode > 4 || !s->opts.phase_saving || !s->input_size ||
        s->input_size > 8000000 || s->num_vars > 500000) return;
    double start = solver_cpu_time();
    const float *weights = backbone_weights[mode == 4 ? 0 : mode-1];
    uint32_t length = 2*(s->num_vars+1);
    BackboneNode *nodes = calloc(length, sizeof *nodes);
    if (!nodes) return;
    for (unsigned pass = 0; pass < 2; ++pass) {
        size_t begin = 0;
        unsigned offset = 1+4*pass;
        float x[5] = {0};
        for (size_t i = 0; i < s->input_size; ++i) {
            if (!(i & 4095) && solver_budget_exhausted(s)) goto done;
            Lit l = s->input[i];
            if (l) {
                if (l >= length) goto done;
                if (!pass) ++nodes[l].count;
                else for (unsigned k = 1; k <= 4; ++k)
                    x[k] += nodes[l].features[k]-nodes[neg(l)].features[k];
                continue;
            }
            if (i == begin) goto done;
            float msg[4];
            x[0] = 1.0f/(float)(i-begin);
            if (pass) {
                for (unsigned k = 1; k <= 4; ++k) x[k] *= x[0];
                dense(5, 4, x, weights+8, weights+28, msg, true);
                memset(x, 0, sizeof x);
            } else dense(1, 4, x, weights, weights+4, msg, true);
            for (size_t j = begin; j < i; ++j) {
                if (!(j & 4095) && solver_budget_exhausted(s)) goto done;
                float *dst = nodes[s->input[j]].features+offset;
                for (unsigned k = 0; k < 4; ++k) dst[k] += msg[k];
            }
            begin = i+1;
        }
        for (Lit l = 2; l < length; ++l) {
            if (!(l & 4095) && solver_budget_exhausted(s)) goto done;
            if (!nodes[l].count) continue;
            float scale = 1.0f/sqrtf((float)nodes[l].count);
            for (unsigned k = offset; k < offset+4; ++k) nodes[l].features[k] *= scale;
            if (pass) nodes[l].features[0] = log1pf((float)nodes[l].count);
        }
    }
    /* The random control uses the pooled mask and an independent RNG.
       Never consume search randomness or assert an inferred literal. */
    uint32_t epoch = s->opts.restart_advice ? (uint32_t)s->stats.restarts : 0;
    uint32_t salt = epoch * 0x9e3779b9u;
    uint32_t rng = s->opts.seed ^ 0x957af025u ^ salt;
    uint32_t mask = s->opts.seed ^ 0xab70419bu ^ salt;
    unsigned scored = 0, selected = 0, changed = 0;
    for (Var v = 1; v <= s->num_vars; ++v) {
        if (!(v & 1023) && solver_budget_exhausted(s)) goto done;
        Lit p = mkLit(v, false);
        if ((!nodes[p].count && !nodes[neg(p)].count) || s->values[v] != UNDEF ||
            (s->elim && s->elim->eliminated[v])) continue;
        float y = backbone_logit(weights, nodes+p)-backbone_logit(weights, nodes+neg(p));
        if (!isfinite(y)) continue;
        if (s->opts.training_trace) printf("c backbone-logit %u %.9g\n", v, y);
        ++scored;
        if (fabsf(y) <= 2.197224577f) continue; /* log(0.9 / 0.1) */
        /* Diversify the restart without overwriting every saved phase.
           The independent mask stream is identical in the random control. */
        if (epoch && (bsat_random(&mask) & 1u)) continue;
        bool phase = mode == 4 ? (bsat_random(&rng) & 1u) != 0 : y > 0;
        ++selected;
        changed += s->vars[v].polarity != phase;
        s->vars[v].polarity = phase;
        /* In stable mode a target from an earlier walk takes precedence.
           Keep the best saved trail intact for subsequent rephasing. */
        if (s->opts.backbone_target && s->rephase.target_phase)
            s->rephase.target_phase[v] = phase ? TRUE : FALSE;
    }
    if (s->opts.stats && !s->opts.quiet) {
        if (epoch) printf("c restart-advice %u %u %u\n", epoch, selected, changed);
        printf("c backbone-event %u %u %u %.9f\n", scored, selected, changed,
               solver_cpu_time()-start);
        fflush(stdout);
    }
done:
    free(nodes);
}

void ai_guide(Solver *s) {
    if (!s->input_size || s->input_size > 4000000 || s->num_vars > 1000000) return;
    Node *nodes = calloc((size_t)s->num_vars + 1, sizeof *nodes);
    if (!nodes) return;
    size_t begin = 0, pos = 0;
    for (size_t i = 0; i < s->input_size; ++i) {
        if (!(i & 4095) && solver_budget_exhausted(s)) goto done;
        Lit l = s->input[i];
        if (l) {
            if (var(l) > s->num_vars) goto done;
            pos += !sign(l);
            continue;
        }
        float size = i - begin;
        if (size) {
            float x[] = {1/size, pos/size, log1pf(size)/3}, message[4];
            dense(3, 4, x, ai_message_0_weight, ai_message_0_bias, message, true);
            for (size_t j = begin; j < i; ++j) {
                Lit p = s->input[j];
                Node *node = &nodes[var(p)];
                ++node->occurrences;
                node->positive += !sign(p);
                for (unsigned k = 0; k < 4; ++k)
                    node->x[2 + 4*sign(p) + k] += message[k];
            }
        }
        begin = i+1;
        pos = 0;
    }
    Var buckets[64] = {0};
    for (Var v = 1; v <= s->num_vars; ++v) {
        if (!(v & 1023) && solver_budget_exhausted(s)) goto done;
        Node *node = &nodes[v];
        if (!node->occurrences || s->values[v] != UNDEF ||
            (s->elim && s->elim->eliminated[v])) continue;
        float *x = node->x, h[12], y[2];
        x[0] = log1pf(node->occurrences)/3;
        x[1] = (float)node->positive/node->occurrences;
        for (unsigned k = 2; k < 10; ++k) x[k] /= node->occurrences;
        dense(10, 12, x, ai_heads_0_weight, ai_heads_0_bias, h, true);
        dense(12, 2, h, ai_heads_2_weight, ai_heads_2_bias, y, false);
        if (!isfinite(y[0]) || !isfinite(y[1])) continue;
        if (s->opts.training_trace) printf("c hint %u %.9g %.9g\n", v, y[0], y[1]);
        if (s->opts.ai_phase && s->opts.phase_saving) s->vars[v].polarity = y[0] > 0;
        if (s->opts.ai_order) {
            x[0] = 1/(1+expf(-y[1]));
            unsigned bucket = (unsigned)(63*x[0]);
            node->next = buckets[bucket];
            buckets[bucket] = v;
        }
        ++s->stats.guided;
    }
    for (unsigned i = 0; i < 64; ++i)
        for (Var v = buckets[i]; v; v = nodes[v].next) {
            if (s->error || s->interrupted) goto done;
            solver_seed_priority(s, v, nodes[v].x[0]);
        }
done:
    free(nodes);
}

/* UCB1 over focused restart windows. Reward glue discoveries per unit
   of solver work, bounded to keep exploration on the same scale. */
bool ai_burst(Solver *s) {
    BurstPolicy *p = &s->policy;
    if (p->active) {
        double work = s->work - p->work;
        double glue = s->stats.glue_clauses - p->glue;
        p->reward[p->arm] += glue / (glue + 1 + work/1000);
        ++p->count[p->arm];
    }
    p->active = true;
    p->work = s->work;
    p->glue = s->stats.glue_clauses;
    if (!p->count[0]) p->arm = 0;
    else if (!p->count[1]) p->arm = 1;
    else {
        double bonus = 2 * log((double)p->count[0] + p->count[1]);
        double score[2];
        for (unsigned i = 0; i < 2; ++i)
            score[i] = p->reward[i]/p->count[i] + sqrt(bonus/p->count[i]);
        p->arm = score[1] > score[0];
    }
    return p->arm != 0;
}

static const char *continuations[] = {
    "off", "keep", "vsids", "lrb", "bursts", "reuse", "learned", "guarded"
};

const char *continuation_name(Continuation action) {
    return continuations[action];
}

Continuation continuation_find(const char *name) {
    for (int a = CONTINUE_KEEP; a <= CONTINUE_GUARDED; ++a)
        if (!strcmp(name, continuations[a])) return (Continuation)a;
    return CONTINUE_OFF;
}

Continuation ai_choose_continuation(const float x[PREFIX_FEATURES], unsigned excluded,
                                    float scores[ACTIONS]) {
    float h[12];
    for (unsigned i = 0; i < PREFIX_FEATURES; ++i)
        if (!isfinite(x[i])) return CONTINUE_KEEP;
    dense(PREFIX_FEATURES, 12, x, ai_online_0_weight, ai_online_0_bias, h, true);
    dense(12, ACTIONS, h, ai_online_2_weight, ai_online_2_bias, scores, false);
    unsigned best = 0; /* KEEP is always eligible. */
    for (unsigned i = 0; i < ACTIONS; ++i) {
        if (!isfinite(scores[i])) return CONTINUE_KEEP;
        if (!(excluded & (1u << (i+1))) && scores[i] > scores[best]) best = i;
    }
    return (Continuation)(best+1);
}

bool ai_in_range(const float x[PREFIX_FEATURES]) {
    for (unsigned i = 0; i < PREFIX_FEATURES; ++i)
        if (!(x[i] >= ai_online_min[i] && x[i] <= ai_online_max[i])) return false;
    return true;
}

/* Read existing counters once. No extra CNF scan, solver or proof stream. */
void ai_continue(Solver *s) {
    const double learned = s->stats.learned_clauses;
    const double vars = s->num_vars ? s->num_vars : 1;
    float x[PREFIX_FEATURES] = {
        log1p(vars)/10, log1p(s->num_clauses)/10,
        log1p(s->stats.decisions/learned)/5,
        log1p(s->stats.propagations/learned)/10,
        log1p(s->stats.learned_literals/learned)/5,
        log1p(s->restart.slow_ma)/5,
        s->stats.glue_clauses/learned,
        s->stats.restarts/learned,
        s->restart.trail_ma/vars,
        s->rephase.best_trail_size/vars,
        log1p(s->work/learned)/12,
        log1p(s->stats.minimized_literals/learned)/5
    };
    Continuation action = s->opts.continuation;
    if (action == CONTINUE_GUARDED) {
        action = ai_in_range(x) ? CONTINUE_LEARNED : CONTINUE_KEEP;
        if (action == CONTINUE_KEEP && s->opts.stats && !s->opts.quiet)
            puts("c prefix-outside-training-range");
    }
    if (action == CONTINUE_LEARNED) {
        float scores[ACTIONS];
        action = ai_choose_continuation(x, s->opts.excluded_actions, scores);
    }
    if (s->opts.stats && !s->opts.quiet) {
        printf("c prefix");
        for (int i = 0; i < PREFIX_FEATURES; ++i) printf(" %.9g", x[i]);
        puts("");
    }
    if (action == CONTINUE_LRB) {
        /* The ordinary LRB path allocates this array during DIMACS loading.
           Delay that cost until needed and start with no recency history. */
        uint64_t *last = calloc((size_t)s->var_capacity + 1, sizeof *last);
        if (last) {
            free(s->lrb_last_conflict);
            s->lrb_last_conflict = last;
            s->opts.lrb = true;
        } else action = CONTINUE_KEEP;
    } else if (action == CONTINUE_VSIDS) {
        s->opts.alternating = false;
        s->stable_mode = false;
        s->restart.burst_left = 0;
    } else if (action == CONTINUE_BURSTS) {
        s->opts.random_bursts = true;
    } else if (action == CONTINUE_REUSE) {
        s->opts.ai_reuse = true;
    }
    s->stats.chosen = action;
    if (s->opts.stats && !s->opts.quiet) {
        printf("c continuation %s\n", continuation_name(action));
        fflush(stdout); /* Preserve the choice even on an external timeout. */
    }
}

/* Features at the first continuation point. Read only the partial trail,
 * saved polarities and live watches. The final model is a training label. */
static float phase_value(uint8_t phase) {
    return phase == UNDEF ? 0.f : phase == TRUE ? 1.f : -1.f;
}

static void partial_features(const Solver *s, Var v, float x[8]) {
    Lit p = mkLit(v, false);
    double pos = s->watches->lists[p].size;
    double negs = s->watches->lists[neg(p)].size;
    x[0] = s->vars[v].polarity ? 1.f : -1.f;
    x[1] = s->rephase.best_phase ? phase_value(s->rephase.best_phase[v]) : 0.f;
    x[2] = s->rephase.target_phase ? phase_value(s->rephase.target_phase[v]) : 0.f;
    x[3] = (pos-negs)/(pos+negs+1);
    x[4] = log1p(pos+negs)/8;
    x[5] = log1p(fabs(s->vars[v].activity))/10;
    x[6] = (float)s->trail_size / s->num_vars;
    x[7] = (float)s->stats.glue_clauses / s->stats.learned_clauses;
}

float ai_partial_score(const float x[8]) {
    float h[8], logit;
    dense(8, 8, x, ai_partial_0_weight, ai_partial_0_bias, h, true);
    dense(8, 1, h, ai_partial_2_weight, ai_partial_2_bias, &logit, false);
    return logit;
}

void ai_partial(Solver *s) {
    const bool apply = s->opts.ai_partial && s->opts.phase_saving && !s->opts.random_phase;
    const unsigned stride = 1 + s->num_vars/1024;
    if (!apply && !s->opts.training_trace) return;
    /* Keep one-shot inference bounded even on very large formulas. */
    const unsigned step = apply ? 1 + s->num_vars/16384 : stride;
    for (Var v = 1; v <= s->num_vars; v += step) {
        if (solver_budget_exhausted(s)) return;
        if (s->values[v] != UNDEF || (s->elim && s->elim->eliminated[v])) continue;
        float x[8];
        partial_features(s, v, x);
        if (s->opts.training_trace) {
            printf("c partial %u", v);
            for (int j = 0; j < 8; ++j) printf(" %.9g", x[j]);
            putchar('\n');
        }
        if (!apply) continue;
        float score = ai_partial_score(x);
        ++s->stats.partial_scored;
        if (!isfinite(score) || fabsf(score) <= 1.4f) continue;
        if (s->vars[v].polarity != (score > 0)) {
            s->vars[v].polarity = score > 0;
            ++s->stats.partial_changes;
        }
    }
}

typedef struct {
    const float *low, *high, *mean, *scale, *weight0, *bias0, *weight2, *bias2;
    float margin;
    HorizonAction baseline, alternatives[3];
} WindowModel;

/* Each ensemble estimates gain relative to its own baseline. Output order
 * matches the non-baseline actions in horizon_train.py. */
static HorizonAction choose_horizon(const float x[HORIZON_FEATURES], float scores[3],
                                    bool heap) {
    const WindowModel ordinary = {
        horizon_low, horizon_high, horizon_mean, horizon_scale,
        horizon_weight0, horizon_bias0, horizon_weight2, horizon_bias2,
        horizon_margin, HORIZON_KEEP, {HORIZON_HEAP, HORIZON_QUEUE, HORIZON_BURST}
    };
    const WindowModel delayed = {
        heap_low, heap_high, heap_mean, heap_scale,
        heap_weight0, heap_bias0, heap_weight2, heap_bias2,
        heap_margin, HORIZON_HEAP, {HORIZON_KEEP, HORIZON_QUEUE, HORIZON_BURST}
    };
    const WindowModel *m = heap ? &delayed : &ordinary;
    float z[HORIZON_FEATURES];
    for (unsigned i = 0; i < HORIZON_FEATURES; ++i) {
        if (!isfinite(x[i])) return m->baseline;
        if (i < 2 && (x[i] < m->low[i]-.02f || x[i] > m->high[i]+.02f))
            return m->baseline;
        z[i] = fminf(4, fmaxf(-4, (x[i]-m->mean[i])*m->scale[i]));
    }
    unsigned votes[3] = {0};
    for (unsigned k = 0; k < 3; ++k) {
        float h[12], y[3];
        dense(HORIZON_FEATURES, 12, z, m->weight0+k*12*HORIZON_FEATURES,
              m->bias0+k*12, h, true);
        dense(12, 3, h, m->weight2+k*36, m->bias2+k*3, y, false);
        unsigned best = 0;
        for (unsigned i = 0; i < 3; ++i) {
            if (!isfinite(y[i])) return m->baseline;
            scores[i] += y[i]/3;
            if (y[i] > y[best]) best = i;
        }
        ++votes[best];
    }
    unsigned best = 0;
    for (unsigned i = 1; i < 3; ++i)
        if (scores[i] > scores[best]) best = i;
    return votes[best] >= 2 && scores[best] >= m->margin ?
        m->alternatives[best] : m->baseline;
}

/* The first output is the logit of missing the next two windows.
 * The other outputs estimate gain over staying on heap. */
bool ai_stall_scores(const float features[26], float scores[4]) {
    float z[26], hidden[16];
    for (unsigned i = 0; i < 26; ++i) {
        float v = features[i];
        if (!isfinite(v) || (i < 2 && (v < stall_low[i] || v > stall_high[i])))
            return false;
        z[i] = fminf(4, fmaxf(-4, (v-stall_mean[i])*stall_scale[i]));
    }
    dense(26, 16, z, stall_weight0, stall_bias0, hidden, true);
    dense(16, 4, hidden, stall_weight2, stall_bias2, scores, false);
    for (unsigned i = 0; i < 4; ++i)
        if (!isfinite(scores[i])) return false;
    return true;
}

static HorizonAction stall_window(Solver *s, const float *x, uint64_t window, float *scores) {
    HorizonState *p = &s->stats.horizon;
    /* No prediction on the initial switch, outside the sampled horizon,
     * or following an intervention. This also enforces recovery. */
    if (window > 7 || p->counts[HORIZON_HEAP] != window) return HORIZON_HEAP;
    float features[26];
    memcpy(features, x, 15*sizeof(float));
    for (unsigned i = 0; i < 11; ++i) {
        features[15+i] = x[3+i]-p->previous[i];
        p->previous[i] = x[3+i];
    }
    if (!window) return HORIZON_HEAP;
    float y[4] = {0};
    bool valid = ai_stall_scores(features, y);
    HorizonAction action = HORIZON_HEAP;
    if (valid) {
        const HorizonAction choices[3] = {HORIZON_KEEP, HORIZON_QUEUE, HORIZON_BURST};
        unsigned best = 0;
        for (unsigned i = 0; i < 3; ++i) {
            scores[i] = y[i+1];
            if (scores[i] > scores[best]) best = i;
        }
        if (y[0] >= 0 && scores[best] >= stall_margin) action = choices[best];
        if (action == HORIZON_BURST && s->opts.horizon_no_bursts) action = HORIZON_HEAP;
    }
    if ((s->opts.stats && !s->opts.quiet) || s->opts.training_trace) {
        printf("c stall %llu %u %d %.9g %.9g %.9g %.9g\n",
               (unsigned long long)s->stats.learned_clauses, (unsigned)action, valid,
               y[0], scores[0], scores[1], scores[2]);
        fflush(stdout);
    }
    return action;
}

/* Windows use only observations available before the next decision. The
 * training build replays a fixed sequence of actions on the same prefix. */
void ai_horizon(Solver *s) {
    double start = solver_cpu_time();
    HorizonState *p = &s->stats.horizon;
    uint64_t count = s->stats.learned_clauses;
    if (s->opts.horizon_heap) {
        p->action = HORIZON_HEAP;
        ++p->counts[HORIZON_HEAP];
        if (s->opts.training_trace)
            printf("c horizon %llu %u 0 0 0\n", (unsigned long long)count, (unsigned)HORIZON_HEAP);
        p->seconds += solver_cpu_time()-start;
        return;
    }
    uint64_t window = (count-HORIZON_FIRST)/HORIZON_SPAN;
    double span = window ? HORIZON_SPAN : HORIZON_FIRST;
    double vars = s->num_vars ? s->num_vars : 1;
    float x[HORIZON_FEATURES] = {
        log1p(vars)/10, log1p(s->num_clauses)/10, log1p(count)/12,
        log1p((s->stats.decisions-p->decisions)/span)/5,
        log1p((s->stats.propagations-p->propagations)/span)/10,
        log1p((s->stats.learned_literals-p->width)/span)/5,
        (s->stats.glue_clauses-p->glue)/span, (s->stats.restarts-p->restarts)/span,
        log1p((s->work-p->work)/span)/12,
        log1p(s->restart.fast_ma)/5, log1p(s->restart.slow_ma)/5,
        s->restart.trail_ma/vars, s->rephase.best_trail_size/vars,
        s->trail_size/vars, s->stable_mode,
        p->action == HORIZON_HEAP, p->action == HORIZON_QUEUE, p->action == HORIZON_BURST
    };
    p->decisions = s->stats.decisions;
    p->propagations = s->stats.propagations;
    p->width = s->stats.learned_literals;
    p->glue = s->stats.glue_clauses;
    p->restarts = s->stats.restarts;
    p->work = s->work;
    float scores[3] = {0};
    /* Training covers four possible checkpoints with an all-heap history.
       Any departure lasts exactly one window. Later windows revert to heap. */
    bool heap = s->opts.heap_policy;
    HorizonAction baseline = heap ? HORIZON_HEAP : HORIZON_KEEP;
    HorizonAction action = baseline;
    if (s->opts.stall_policy)
        action = stall_window(s, x, window, scores);
    else if (!heap || (window < 4 && p->counts[HORIZON_HEAP] == window))
        action = choose_horizon(x, scores, heap);
    if (action == HORIZON_BURST && s->opts.horizon_no_bursts) action = baseline;
#ifdef BSAT_TRAIN_HORIZON
    const char *plan = getenv("BSAT_WINDOWS");
    if (plan && window < strlen(plan) && plan[window] >= '0' && plan[window] <= '3')
        action = (HorizonAction)(plan[window]-'0');
    unsigned long long trail = 0;
    for (unsigned i = 0; i < s->trail_size; ++i)
        trail = trail*1000003 + s->trail[i].lit;
    printf("c window %llu %llu %llu %llu %llu %llu", (unsigned long long)count,
           (unsigned long long)p->work, (unsigned long long)p->decisions,
           (unsigned long long)p->propagations, (unsigned long long)p->restarts, trail);
    for (unsigned j = 0; j < HORIZON_FEATURES; ++j) printf(" %.9g", x[j]);
    puts("");
#endif
    if (s->opts.training_trace)
        printf("c horizon %llu %u %.9g %.9g %.9g\n", (unsigned long long)count,
               (unsigned)action, scores[0], scores[1], scores[2]);
    if (p->action == HORIZON_BURST && action != HORIZON_BURST)
        s->restart.burst_left = 0;
    p->action = action;
    ++p->counts[action];
    p->seconds += solver_cpu_time()-start;
}
