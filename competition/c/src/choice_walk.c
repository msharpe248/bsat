/* Model search for disjoint positive rows with forbidden tuples.
 * Select one option per row. A move changes just that row's selection.
 * The walk never derives clauses or claims UNSAT. */
#include "../include/solver.h"
#include "../include/local_search.h"

enum { WIDTH = 8, MAX_MOVES = 2000000, MAX_WORK = 400000000 };

typedef struct {
    Var option[WIDTH], selected;
    unsigned size;
    bool locked;
} Row;

typedef struct {
    Var option[WIDTH];
    unsigned size, selected, weight, position;
    Var missing;  /* XOR of unselected options. Identifies the last one. */
} Tuple;

typedef struct {
    unsigned row, start, end, tabu;
    int64_t cost;  /* At most 50,000 tuples of weight MAX_MOVES + 1. */
} Option;

typedef struct {
    Row *rows;
    Tuple *tuples;
    Option *options;
    unsigned *incident, *bad;
    unsigned count, violations, row_count;
    uint32_t random;
    uint64_t work;
} Walk;

static bool chosen(const Walk *w, Var x) {
    return w->rows[w->options[x].row].selected == x;
}

/* Cost of choosing x given all other rows. A tuple contributes its weight
 * to x exactly when all of its other options are selected. */
static void charge(Walk *w, const Tuple *t, int64_t delta) {
    if (t->selected == t->size) {
        for (unsigned i = 0; i < t->size; ++i)
            w->options[t->option[i]].cost += delta;
    } else if (t->selected + 1 == t->size) {
        w->options[t->missing].cost += delta;
    }
}

static void violate(Walk *w, Tuple *t) {
    t->position = w->violations;
    w->bad[w->violations++] = (unsigned)(t - w->tuples);
}

static bool extract(Solver *s, Walk *w) {
    unsigned rows = 0;
    /* Use the immutable CNF. Root propagation may have shortened a row. */
    for (size_t i = 0; i < s->input_size; ) {
        size_t first = i;
        bool negative = sign(s->input[i]);
        while (s->input[i]) ++i;
        unsigned size = (unsigned)(i++ - first);
        if (size == 1) continue;
        if (negative) {
            Tuple *t = &w->tuples[w->count++];
            t->size = size;
            t->weight = 1;
            for (unsigned j = 0; j < size; ++j)
                t->option[j] = var(s->input[first + j]);
        } else {
            if (rows >= s->num_vars / 3) return false;
            Row *r = &w->rows[++rows];
            Var fixed = 0;
            for (unsigned j = 0; j < size; ++j) {
                Var x = var(s->input[first + j]);
                if (w->options[x].row) return false;
                w->options[x].row = rows;
                if (s->values[x] == TRUE) {
                    if (fixed) return false;
                    fixed = x;
                }
                if (s->values[x] != FALSE) r->option[r->size++] = x;
            }
            if (!r->size) return false;
            r->selected = r->option[bsat_random(&w->random) % r->size];
            r->locked = fixed || r->size == 1;
            if (fixed) r->selected = fixed;
        }
    }
    if (!rows || !w->count) return false;
    w->row_count = rows;

    /* A tuple must touch distinct rows. Thus the two incidence lists in
     * a move are disjoint, and their cost changes can be applied once. */
    for (unsigned i = 0; i < w->count; ++i) {
        Tuple *t = &w->tuples[i];
        for (unsigned j = 0; j < t->size; ++j) {
            Option *o = &w->options[t->option[j]];
            if (!o->row) return false;
            for (unsigned k = 0; k < j; ++k)
                if (o->row == w->options[t->option[k]].row) return false;
            ++o->end;
            if (chosen(w, t->option[j])) ++t->selected;
            else t->missing ^= t->option[j];
        }
        if (t->selected == t->size) violate(w, t);
        charge(w, t, 1);
    }
    unsigned offset = 0;
    for (Var x = 1; x <= s->num_vars; ++x) {
        Option *o = &w->options[x];
        o->start = offset;
        offset += o->end;
        o->end = o->start;
    }
    for (unsigned i = 0; i < w->count; ++i) {
        const Tuple *t = &w->tuples[i];
        for (unsigned j = 0; j < t->size; ++j)
            w->incident[w->options[t->option[j]].end++] = i;
    }
    return true;
}

static void move(Walk *w, Var x, unsigned step) {
    Option *in = &w->options[x];
    Row *r = &w->rows[in->row];
    Option *out = &w->options[r->selected];
    out->tabu = step + 2 + bsat_random(&w->random) % 2;
    for (unsigned i = out->start; i < out->end; ++i) {
        Tuple *t = &w->tuples[w->incident[i]];
        charge(w, t, -(int64_t)t->weight);
        t->missing ^= r->selected;
        if (t->selected-- == t->size) {
            unsigned last = w->bad[--w->violations];
            w->bad[t->position] = last;
            w->tuples[last].position = t->position;
        }
        charge(w, t, t->weight);
    }
    for (unsigned i = in->start; i < in->end; ++i) {
        Tuple *t = &w->tuples[w->incident[i]];
        charge(w, t, -(int64_t)t->weight);
        t->missing ^= x;
        if (++t->selected == t->size) violate(w, t);
        charge(w, t, t->weight);
    }
    r->selected = x;
    /* Count both cost updates per tuple against the same work limit. */
    w->work += 2 * ((out->end - out->start) + (in->end - in->start));
}

/* Raise the cost of current violations at a local minimum. Occasionally
 * relax old penalties instead, so early conflicts do not dominate forever. */
static void reweight(Walk *w) {
    if (bsat_random(&w->random) % 1000 < 20) {
        w->work += w->count;
        for (unsigned i = 0; i < w->count; ++i) {
            Tuple *t = &w->tuples[i];
            if (t->weight > 1 && t->selected < t->size) {
                --t->weight;
                charge(w, t, -1);
            }
        }
    } else {
        w->work += w->violations;
        for (unsigned i = 0; i < w->violations; ++i) {
            Tuple *t = &w->tuples[w->bad[i]];
            ++t->weight;
            charge(w, t, 1);
        }
    }
}

static Var choose(Walk *w, unsigned step) {
    bool noise = bsat_random(&w->random) % 1000 < 10;
    unsigned count = noise ? 1 : w->violations;
    w->work += count;
    Var best = 0;
    int64_t gain = INT64_MIN;
    unsigned ties = 0;
    bool best_tabu = false;
    for (unsigned i = 0; i < count; ++i) {
        unsigned j = noise ? bsat_random(&w->random) % w->violations : i;
        const Tuple *t = &w->tuples[w->bad[j]];
        for (unsigned k = 0; k < t->size; ++k) {
            const Option *old = &w->options[t->option[k]];
            const Row *r = &w->rows[old->row];
            if (r->locked) continue;
            for (unsigned l = 0; l < r->size; ++l) {
                Var x = r->option[l];
                if (x == r->selected) continue;
                int64_t score = noise ? 0 : old->cost - w->options[x].cost;
                bool tabu = !noise && w->options[x].tabu > step;
                if (best && (tabu != best_tabu ? tabu : score < gain)) continue;
                if (!best || tabu != best_tabu || score > gain) {
                    best_tabu = tabu;
                    gain = score;
                    ties = 0;
                }
                ++ties;
                if (!(bsat_random(&w->random) % ties)) best = x;
            }
        }
    }
    if (best && (best_tabu || gain <= 0)) reweight(w);
    return best;
}

bool solver_choice_walk(Solver *s) {
    if (!s->num_vars || s->num_vars > 4096 || !s->input_size ||
        s->input_size > 200000 || solver_budget_exhausted_now(s)) return false;
    /* Reject mixed or binary clauses before allocating the incidence index. */
    unsigned tuples = 0;
    for (size_t i = 0; i < s->input_size; ) {
        size_t first = i;
        bool negative = sign(s->input[i]);
        while (s->input[i]) {
            if (sign(s->input[i]) != negative || i - first >= WIDTH) return false;
            ++i;
        }
        size_t size = i++ - first;
        if (!size || size == 2) return false;
        if (size > 1 && negative) ++tuples;
    }
    if (!tuples) return false;
    Walk w = {.random = s->opts.seed};
    w.rows = calloc(s->num_vars / 3 + 1, sizeof *w.rows);
    w.tuples = calloc(tuples, sizeof *w.tuples);
    w.options = calloc(s->num_vars + 1, sizeof *w.options);
    w.incident = malloc(s->input_size * sizeof *w.incident);
    w.bad = malloc(tuples * sizeof *w.bad);
    bool *model = calloc(s->num_vars + 1, sizeof *model);
    bool found = false;
    if (!w.rows || !w.tuples || !w.options || !w.incident || !w.bad || !model) {
        s->error = true;
        goto done;
    }
    if (!extract(s, &w)) goto done;
    /* On dense inputs a move touches many tuples. Count improvements
       in the unweighted objective so reweighting cannot reset patience.
       Keep the full budget when just one violation remains. */
    bool adaptive = s->opts.adaptive_choice_walk && w.count >= 32u * w.row_count;
    unsigned best = w.violations, improved = 0;
    uint64_t next_poll = 0;
    for (unsigned step = 1; w.violations && step <= MAX_MOVES && w.work < MAX_WORK; ++step) {
        if (w.work >= next_poll) {
            if (solver_budget_exhausted_now(s)) goto done;
            next_poll = w.work + 16384;
        }
        Var x = choose(&w, step);
        if (!x) break;
        move(&w, x, step);
        s->stats.choice_moves = step;
        if (adaptive) {
            if (w.violations < best) {
                best = w.violations;
                improved = step;
            } else if (best > 1 && step - improved >= 16384) {
                s->stats.choice_stalled = true;
                break;
            }
        }
    }
    if (w.violations || solver_budget_exhausted_now(s)) goto done;
    for (Var x = 1; x <= s->num_vars; ++x)
        model[x] = w.options[x].row ? chosen(&w, x) : s->values[x] == TRUE;
    found = solver_try_model(s, model);
done:
    free(model);
    free(w.bad);
    free(w.incident);
    free(w.options);
    free(w.tuples);
    free(w.rows);
    return found;
}
