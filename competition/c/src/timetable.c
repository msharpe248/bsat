/* Construct a model for timetables with disjoint positive choice clauses.
   A connection (-slot -room -teacher occupancy) suggests a placement.
   Only negative binaries guide the repairs. The original CNF must still
   validate the final assignment, including every other constraint. */
#include "../include/solver.h"
#include <string.h>

enum { MAX_ROWS = 2048, MAX_WORK = 150000000 };

typedef struct {
    Var slot, room, teacher, occupancy;
    unsigned next;
} Option;

typedef struct {
    unsigned head, selected;
    const Lit *choices;
    unsigned count;
} Row;

typedef struct {
    Solver *s;
    Row rows[MAX_ROWS+1];
    unsigned size, parts, part[MAX_ROWS];
    uint32_t seed;
    uint64_t work;
    Option *option;
    unsigned *row, *refs, *cost;
    bool *model;
} Schedule;

static bool recognize(Schedule *t) {
    Solver *s = t->s;
    unsigned count = 0;
    for (size_t i = 0; i < s->input_size;) {
        if (solver_budget_exhausted(s)) return false;
        const Lit *c = s->input+i;
        unsigned n = 0;
        while (s->input[i++]) if (++n > 256) return false;
        if (!n) return false;
        if (!sign(c[0])) {
            if (t->size == MAX_ROWS) return false;
            t->rows[++t->size] = (Row){.choices=c, .count=n};
            for (unsigned j = 0; j < n; ++j) {
                if (sign(c[j]) || t->row[var(c[j])]) return false;
                t->row[var(c[j])] = t->size;
            }
        } else if (n == 4 && sign(c[1]) && sign(c[2]) && !sign(c[3])) {
            unsigned r = t->row[var(c[0])];
            if (!r || !t->row[var(c[2])]) return false;
            Row *row = t->rows+r;
            if (!row->head) t->part[t->parts++] = r;
            t->option[++count] = (Option){var(c[0]), var(c[1]), var(c[2]),
                                         var(c[3]), row->head};
            row->head = count;
        }
    }
    return t->parts && t->parts < t->size;
}

/* A double period may share its classroom and teacher occupancy. Keep a
   reference count so moving one part doesn't free the other's resources. */
static void change(Schedule *t, Var v, bool add) {
    if (add ? t->refs[v]++ != 0 : --t->refs[v] != 0) return;
    t->model[v] = add;
    WatchList *list = watch_list(t->s->watches, mkLit(v, true));
    t->work += list->size;
    for (unsigned i = 0; i < list->size; ++i) {
        Watch w = list->watches[i];
        if (!is_binary_watch(w) || !sign(w.blocker)) continue;
        if (add) ++t->cost[var(w.blocker)];
        else --t->cost[var(w.blocker)];
    }
}

static void move(Schedule *t, Row *row, unsigned index) {
    if (row->selected) {
        Option o = t->option[row->selected];
        change(t, o.slot, false);
        change(t, o.room, false);
        change(t, o.occupancy, false);
    }
    row->selected = index;
    if (index) {
        Option o = t->option[index];
        change(t, o.slot, true);
        change(t, o.room, true);
        change(t, o.occupancy, true);
    }
}

static unsigned cost(Schedule *t, Option o) {
    return t->cost[o.slot] + t->cost[o.room] + t->cost[o.occupancy];
}

static bool assign(Schedule *t, Row *r, bool noise) {
    unsigned best = 0, score = UINT32_MAX, ties = 0;
    move(t, r, 0);
    for (unsigned i = r->head; i; i = t->option[i].next) {
        if (++t->work >= MAX_WORK) return false;
        Option o = t->option[i];
        if (!t->model[o.teacher]) continue;
        unsigned conflicts = noise ? 0 : cost(t, o);
        if (conflicts < score) { score = conflicts; ties = 0; }
        if (conflicts == score && !(bsat_random(&t->seed) % ++ties)) best = i;
    }
    if (best) move(t, r, best);
    return best != 0;
}

static bool repair(Schedule *t) {
    Solver *s = t->s;
    for (unsigned attempt = 0; attempt < 32 && t->work < MAX_WORK; ++attempt) {
        for (unsigned i = 1; i <= t->size; ++i) {
            Row *r = t->rows+i;
            if (r->head) move(t, r, 0);
            else {
                unsigned k = bsat_random(&t->seed) % r->count;
                for (unsigned j = 0; j < r->count; ++j)
                    t->model[var(r->choices[j])] = j == k;
            }
        }
        for (unsigned i = 0; i < t->parts; ++i) {
            unsigned j = i + bsat_random(&t->seed) % (t->parts-i);
            unsigned tmp = t->part[j]; t->part[j] = t->part[i]; t->part[i] = tmp;
            if (solver_budget_exhausted(s) || !assign(t, t->rows+tmp, false)) return false;
        }
        for (unsigned step = 0; step < 20*t->parts && t->work < MAX_WORK; ++step) {
            if (!(step & 63) && solver_budget_exhausted_now(s)) return false;
            unsigned bad = 0;
            Row *target = NULL;
            t->work += t->parts;
            for (unsigned i = 0; i < t->parts; ++i) {
                Row *r = t->rows + t->part[i];
                if (cost(t, t->option[r->selected]) && !(bsat_random(&t->seed) % ++bad))
                    target = r;
            }
            if (!target) return solver_try_model(s, t->model);
            ++s->stats.timetable_moves;
            if (!assign(t, target, bsat_random(&t->seed) % 100 < 3)) return false;
        }
    }
    return false;
}

bool solver_timetable(Solver *s) {
    if (!s->num_vars || s->num_vars > 250000 || s->input_size > 12000000 ||
        !s->input_size || solver_budget_exhausted_now(s)) return false;
    Schedule *t = calloc(1, sizeof *t);
    if (!t) return false;
    t->s = s;
    t->seed = s->random_state;
    unsigned n = s->num_vars+1;
    t->row = calloc(n, sizeof(unsigned));
    t->refs = calloc(n, sizeof(unsigned));
    t->cost = calloc(n, sizeof(unsigned));
    t->model = calloc(n, sizeof(bool));
    t->option = calloc(1+s->input_size/5, sizeof(Option));
    bool found = t->row && t->refs && t->cost && t->model && t->option &&
                 recognize(t) && repair(t);
    free(t->option);
    free(t->model);
    free(t->cost);
    free(t->refs);
    free(t->row);
    free(t);
    return found;
}
