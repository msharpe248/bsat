/* A bounded clause-weighting walk for sparse short clauses. The temporary
   assignment never reaches CDCL unless it satisfies every input clause. */
#include "../include/solver.h"
#include "../include/local_search.h"
#include "../include/advice.h"
#include "../ai/models/walk.h"
#include "../ai/walk_table.h"
#include <stdlib.h>
#include <math.h>

typedef struct {
    uint32_t *items, *position, size;  /* positions are one-based, zero means absent */
} IndexSet;

typedef struct {
    LocalSearchState *ls;
    IndexSet improving, unsat, heavy;
    uint64_t work;
    int64_t *gain;
    uint32_t *age;
    int64_t *weight;
} Walk;

static void membership(IndexSet *set, uint32_t id, bool present) {
    uint32_t pos = set->position[id];
    if (present && !pos) {
        set->items[set->size++] = id;
        set->position[id] = set->size;
    } else if (!present && pos) {
        uint32_t last = set->items[--set->size];
        set->items[pos-1] = last;
        set->position[last] = pos;
        set->position[id] = 0;
    }
}

static void adjust(Walk *w, Var v, int64_t delta) {
    w->gain[v] += delta;
    membership(&w->improving, v, w->gain[v] > 0);
}

/* An unsatisfied clause rewards each flip. A single true literal penalizes
   just its variable. With two or more true literals no flip can break it. */
static void contribute(Walk *w, uint32_t c, int64_t delta) {
    LocalSearchState *ls = w->ls;
    uint32_t count = ls->num_true_lits[c];
    if (count > 1) return;
    for (uint32_t i = 0; i < ls->clause_sizes[c]; ++i) {
        Lit l = ls->clause_lits[c][i];
        Var v = var(l);
        if (!count) adjust(w, v, delta);
        else if (ls->assignment[v] != sign(l)) {
            adjust(w, v, -delta);
            break;
        }
    }
}

static void flip(Walk *w, Var v) {
    LocalSearchState *ls = w->ls;
    for (unsigned pass = 0; pass < 2; ++pass) {
        if (pass) ls->assignment[v] = !ls->assignment[v];
        for (unsigned neg = 0; neg < 2; ++neg) {
            uint32_t n = neg ? ls->neg_occ_count[v] : ls->pos_occ_count[v];
            uint32_t *occ = neg ? ls->neg_occs[v] : ls->pos_occs[v];
            for (uint32_t j = 0; j < n; ++j) {
                uint32_t c = occ[j];
                if (!pass) contribute(w, c, -w->weight[c]);
                else {
                    if (ls->assignment[v] != neg) ++ls->num_true_lits[c];
                    else --ls->num_true_lits[c];
                    membership(&w->unsat, c, !ls->num_true_lits[c]);
                    contribute(w, c, w->weight[c]);
                }
            }
        }
    }
}

static bool better(Walk *w, Var candidate, Var best) {
    return !best || w->gain[candidate] > w->gain[best] ||
           (w->gain[candidate] == w->gain[best] && w->age[candidate] < w->age[best]);
}

static Var choose(Walk *w, unsigned smooth) {
    Var best = 0;
    w->work += w->improving.size;
    for (uint32_t i = 0; i < w->improving.size; ++i) {
        Var v = w->improving.items[i];
        if (better(w, v, best)) best = v;
    }
    if (best) return best;

    /* At a local minimum, raise penalties on violated clauses or decay
       penalties on satisfied clauses. Only visit weights above one on decay. */
    LocalSearchState *ls = w->ls;
    if (bsat_random(&ls->random_state) % 100 < smooth) {
        w->work += w->heavy.size;
        for (uint32_t i = w->heavy.size; i; --i) {
            uint32_t c = w->heavy.items[i-1];
            if (!ls->num_true_lits[c]) continue;
            contribute(w, c, -1);
            membership(&w->heavy, c, --w->weight[c] > 1);
        }
    } else {
        w->work += w->unsat.size;
        for (uint32_t i = 0; i < w->unsat.size; ++i) {
            uint32_t c = w->unsat.items[i];
            ++w->weight[c];
            membership(&w->heavy, c, true);
            contribute(w, c, 1);
        }
    }
    uint32_t c = w->unsat.items[bsat_random(&ls->random_state) % w->unsat.size];
    Lit *lits = ls->clause_lits[c];
    uint32_t size = ls->clause_sizes[c];
    if (bsat_random(&ls->random_state) & 1)
        return var(lits[bsat_random(&ls->random_state) % size]);
    for (uint32_t i = 0; i < size; ++i)
        if (better(w, var(lits[i]), best)) best = var(lits[i]);
    return best;
}

bool solver_weighted_walk(Solver *s) {
    uint32_t n = s->num_vars, m = s->num_clauses;
    if (s->trail_size || !m || n > 16384 || m > 3*n) return false;
    if (s->opts.auto_weighted_walk && m < 1024) return false;
    bool monotone = true;
    for (uint32_t c = 0; c < m; ++c) {
        if (!(c & 255) && solver_budget_exhausted_now(s)) return false;
        CRef cr = s->clauses[c];
        if (cr == INVALID_CLAUSE || clause_deleted(s->arena, cr)) return false;
        uint32_t size = CLAUSE_SIZE(s->arena, cr);
        if (size != 3 && size != 4) return false;
        Lit *lits = CLAUSE_LITS(s->arena, cr);
        for (uint32_t i = 1; i < size; ++i)
            if (sign(lits[i]) != sign(lits[0])) monotone = false;
    }

    LocalSearchState *ls = local_search_init(s);
    /* Bounds above keep all scratch sizes small and the sum of all clause
       weights below 49152 * (UINT32_MAX + 1), including at the flip limit. */
    uint32_t *buf = calloc(3*(n+1) + 4*m, sizeof *buf);
    int64_t *scores = calloc(n+1+m, sizeof *scores);
    bool found = false;
    if (!ls || !buf || !scores) { s->error = true; goto done; }
    uint32_t *sets = buf + 3*(n+1);
    Walk w = {.ls = ls, .gain = scores, .weight = scores+n+1, .age = buf,
              .improving = {buf+n+1, buf+2*(n+1), 0},
              .unsat = {sets, sets+m, 0}, .heavy = {sets+2*m, sets+3*m, 0}};
    /* local_search_init starts with all variables false. */
    for (uint32_t c = 0; c < m; ++c) {
        for (uint32_t i = 0; i < ls->clause_sizes[c]; ++i)
            ls->num_true_lits[c] += sign(ls->clause_lits[c][i]);
        membership(&w.unsat, c, !ls->num_true_lits[c]);
        w.weight[c] = 1;
        contribute(&w, c, 1);
    }
    /* Cap scans as well as flips: a high-degree hub or a persistent
       contradiction can otherwise make a single walk disproportionately costly. */
    while (w.unsat.size && ls->flips < s->opts.weighted_walk && w.work < 200000000) {
        if (!(ls->flips & 255) && solver_budget_exhausted_now(s)) goto done;
        Var v = choose(&w, monotone ? 30 : 10);
        w.age[v] = (uint32_t)++ls->flips;
        w.work += 2 * (ls->pos_occ_count[v] + ls->neg_occ_count[v]);
        flip(&w, v);
    }
    found = !w.unsat.size;
    if (found) local_search_copy_solution(s, ls);
done:
    if (ls) s->local_search.weighted_flips = ls->flips;
    free(scores);
    free(buf);
    local_search_free(ls);
    return found;
}

/* The network uses the same occurrence features as ai/walk_data.py.
   The first layer is row-major, with a single linear output. */
typedef struct { const float *w, *b, *out, *bias; } WalkNet;
#define WALK_NET(name) {ai_##name##_0_weight, ai_##name##_0_bias, \
                        ai_##name##_2_weight, ai_##name##_2_bias}

float ai_walk_score(WalkPolicy policy, const float x[6]) {
    /* ai/walk_evolve.py selected saved minus exposed clauses, clipped
       to eight in either direction. No learned parameters at runtime. */
    if (policy == WALK_EVOLVED) return fminf(8, fmaxf(-8, 8*(x[3]-x[2])));
    static const WalkNet sign_model = WALK_NET(flip);
    static const WalkNet progress_model = WALK_NET(progress);
    static const WalkNet future_model = WALK_NET(future);
    const WalkNet *net = policy == WALK_SIGN ? &sign_model :
                         policy == WALK_FUTURE ? &future_model :
                         policy == WALK_PROGRESS ? &progress_model : NULL;
    if (!net) return 0;
    float y = *net->bias;
    for (unsigned i = 0; i < 12; ++i) {
        float z = net->b[i];
        for (unsigned j = 0; j < 6; ++j) z += net->w[6*i+j]*x[j];
        if (z > 0) y += net->out[i]*z;
    }
    return y;
}

/* Transpose once per solve. Independent hidden units can share SIMD
   instructions. Keep both reductions in training order. */
typedef struct { float w[6][12]; } WalkMatrix;

static inline float vector_score(const WalkMatrix *matrix, const float x[6]) {
    float h[12];
    for (unsigned i = 0; i < 12; ++i) h[i] = ai_future_0_bias[i];
    for (unsigned j = 0; j < 6; ++j)
        for (unsigned i = 0; i < 12; ++i) h[i] += x[j]*matrix->w[j][i];
    float y = ai_future_2_bias[0];
    for (unsigned i = 0; i < 12; ++i)
        if (h[i] > 0) y += ai_future_2_weight[i]*h[i];
    return y;
}

/* The 3-CNF walk never mutates clauses. Reuse arena triples directly
   and keep occurrences in one contiguous span for each signed literal. */
typedef struct {
    uint32_t *start, *occ;
    uint8_t *count;
    bool *bits;
} Triples;

static inline uint32_t degree(Triples w, Lit l) {
    return w.start[l+1]-w.start[l];
}

static float candidate_score(Triples w, WalkPolicy policy, const WalkMatrix *matrix,
                             Lit l, unsigned broken, unsigned exposed, uint64_t *work) {
    uint32_t *gain = w.occ + w.start[l];
    uint32_t count = degree(w, l), lose = degree(w, neg(l));
    unsigned made = 0, saved = 0;
    for (uint32_t i = 0; i < count; ++i) {
        unsigned k = w.count[gain[i]];
        made += k == 0;
        saved += k == 1;
    }
    *work += count;
    float x[] = {broken*.25f, made*.25f, exposed*.125f, saved*.125f,
                 lose*.0625f, count*.0625f};
    return policy == WALK_VECTOR ? vector_score(matrix, x) : ai_walk_score(policy, x);
}

/* Focus on an unsatisfied clause and sample a flip with probability
   proportional to (1 + break)^-2.3. Only currently true occurrences
   can break. Recompute their counts lazily for the three candidates. */
bool solver_witness(Solver *s) {
    uint32_t n = s->num_vars, m = s->num_clauses;
    if (!m || !s->input_size || s->trail_size || n > 65536 || m > 8*n) return false;
    for (uint32_t i = 0; i < m; ++i) {
        if (!(i & 4095) && solver_budget_exhausted_now(s)) return false;
        CRef cr = s->clauses[i];
        if (cr == INVALID_CLAUSE || clause_deleted(s->arena, cr) ||
            CLAUSE_SIZE(s->arena, cr) != 3) return false;
    }
    uint32_t rng = s->opts.seed ^ 0xa511e9b3u;
    uint32_t *items = calloc(5*m, sizeof *items);
    Triples w = {.start = calloc(2*n+3, sizeof(uint32_t)), .count = malloc(m),
                 .bits = calloc(n+1, sizeof(bool))};
    bool found = false;
    if (!items || !w.start || !w.bits || !w.count) goto done;
    IndexSet unsat = {items, items+m, 0};
    w.occ = items+2*m;
    for (uint32_t i = 0; i < m; ++i) {
        if (!(i & 4095) && solver_budget_exhausted_now(s)) goto done;
        const Lit *c = CLAUSE_LITS(s->arena, s->clauses[i]);
        for (unsigned j = 0; j < 3; ++j) ++w.start[c[j]];
    }
    for (Lit l = 2; l <= 2*n+2; ++l) w.start[l] += w.start[l-1];
    /* Fill backwards to preserve clause order and seeded trajectories. */
    for (uint32_t i = m; i-- > 0;) {
        if (!(i & 4095) && solver_budget_exhausted_now(s)) goto done;
        const Lit *c = CLAUSE_LITS(s->arena, s->clauses[i]);
        for (unsigned j = 0; j < 3; ++j) w.occ[--w.start[c[j]]] = i;
    }
    for (Var v = 1; v <= n; ++v)
        w.bits[v] = degree(w, mkLit(v, false)) >= degree(w, mkLit(v, true));
    for (uint32_t i = 0; i < m; ++i) {
        if (!(i & 4095) && solver_budget_exhausted_now(s)) goto done;
        const Lit *c = CLAUSE_LITS(s->arena, s->clauses[i]);
        uint32_t count = 0;
        for (unsigned j = 0; j < 3; ++j) {
            Lit l = c[j];
            count += w.bits[var(l)] != sign(l);
        }
        w.count[i] = count;
        membership(&unsat, i, !count);
    }
    uint32_t weight[256];
    for (unsigned i = 0; i < 256; ++i)
        weight[i] = 1 + (uint32_t)(10000000.0 / pow(1.0+i, 2.3));
    uint64_t work = 0;
    WalkPolicy policy = s->opts.walk_policy;
    WalkMatrix matrix;
    if (policy == WALK_VECTOR)
        for (unsigned i = 0; i < 12; ++i)
            for (unsigned j = 0; j < 6; ++j) matrix.w[j][i] = ai_future_0_weight[6*i+j];
    bool score = policy == WALK_VECTOR || policy == WALK_SIGN || policy == WALK_FUTURE || policy == WALK_EVOLVED;
    bool monitor = policy == WALK_PROGRESS || policy == WALK_PATIENCE;
    unsigned best = unsat.size, before = best, prev = best, stale = 0;
    unsigned limit = (policy == WALK_SHORT ? 8 : 250)*n;
    for (uint32_t step = 0; unsat.size && step < limit && work < 80000000; ++step) {
        if (!(step & 255) && solver_budget_exhausted_now(s)) goto done;
        if (monitor && !(step % 128)) {
            if (step) stale = best < before ? 0 : stale+1;
            before = best;
            float x[] = {(float)unsat.size/n, (float)best/n,
                         ((float)unsat.size-prev)/n, MIN(stale, 16u)/16.f,
                         fminf(1, (float)step/n/32), MIN(unsat.size, 32u)/32.f};
            ++s->stats.walk_windows;
            prev = unsat.size;
            /* Always allow eight flips per variable. The neural trigger
               needs four flat windows and P(improvement) below 10%. */
            if (step >= 8*n && (policy == WALK_PATIENCE ? stale >= 16 :
                stale >= 4 && ai_walk_score(policy, x) < -2.1972246f)) {
                s->stats.walk_cut = true;
                break;
            }
        }
        uint32_t id = items[bsat_random(&rng) % unsat.size];
        const Lit *lits = CLAUSE_LITS(s->arena, s->clauses[id]);
        uint32_t sums[3], total = 0;
        float scores[3];
        for (unsigned j = 0; j < 3; ++j) {
            Lit l = lits[j];
            uint32_t *list = w.occ + w.start[neg(l)];
            uint32_t len = degree(w, neg(l));
            unsigned broken = 0, exposed = 0;
            for (uint32_t i = 0; i < len; ++i) {
                unsigned count = w.count[list[i]];
                broken += count == 1;
                exposed += count == 2;
            }
            work += len;
            sums[j] = weight[MIN(255u, broken)];
            if (policy == WALK_TABLE) {
                /* Read only the degree of the opposite list. No second
                   scan, floating-point network or per-move exponential. */
                uint32_t gain = degree(w, l);
                int delta = (int)gain-(int)len;
                unsigned key = 128*MIN(7u, broken) + 16*MIN(7u, exposed) +
                               (unsigned)MAX(0, MIN(15, 8+delta));
                sums[j] = MAX(1u, (uint32_t)(((uint64_t)sums[j]*walk_multiplier[key]) >> 12));
            } else if (score)
                scores[j] = candidate_score(w, policy, &matrix, l, broken, exposed, &work);
        }
        /* A bounded residual preserves exploration and keeps the sum
           inside uint32_t even when every candidate breaks zero clauses. */
        for (unsigned j = 0; j < 3; ++j) {
            if (policy == WALK_EVOLVED) {
                sums[j] = 1 + (uint32_t)(sums[j]*exp2f(scores[j]*.25f));
            } else if (score) {
                float diff = scores[j] - (scores[0]+scores[1]+scores[2])/3;
                diff = fminf(2, fmaxf(-2, diff));
                sums[j] = 1 + (uint32_t)(sums[j]*expf(.5f*diff));
            }
            sums[j] = total += sums[j];
        }
        uint32_t pick = bsat_random(&rng) % total;
        Var v = var(lits[pick < sums[0] ? 0 : pick < sums[1] ? 1 : 2]);
        w.bits[v] = !w.bits[v];
        ++s->stats.witness_moves;
        for (unsigned pos = 0; pos < 2; ++pos) {
            Lit l = mkLit(v, !pos);
            uint32_t *list = w.occ + w.start[l];
            uint32_t len = degree(w, l);
            work += len;
            for (uint32_t i = 0; i < len; ++i) {
                uint32_t c = list[i];
                if (w.bits[v] == pos) ++w.count[c];
                else --w.count[c];
                membership(&unsat, c, !w.count[c]);
            }
        }
        if (monitor && unsat.size < best) best = unsat.size;
    }
    if (!unsat.size) found = solver_try_model(s, w.bits);
done:
    free(items);
    free(w.start);
    free(w.count);
    free(w.bits);
    return found;
}
