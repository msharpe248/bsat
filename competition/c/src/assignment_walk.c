/* Min-conflicts search for disjoint positive choice clauses coupled by
 * binary implications. An option can exclude another through auxiliary
 * variables (e.g. a sequential at-most-one encoding). Only a complete,
 * independently checked witness can end the solve. */
#include "../include/solver.h"
#include <limits.h>

enum { MAX_ROWS = 8192, MAX_PEERS = 4000000, WORK_LIMIT = 32000000 };

typedef struct {
    Lit to;
    unsigned next;
} Arc;

typedef struct {
    unsigned start, end;
    Var selected;
} Choice;

typedef struct {
    unsigned row, first, end, cost, tabu;
} Candidate;

typedef struct {
    Solver *s;
    unsigned *head, *seen;
    Arc *edges;
    Lit *queue;
    Choice *rows;
    Candidate *options;
    Var *peers;
    unsigned count, capacity, used, work, poll;
    uint32_t rng;
} Assignment;

static bool exhausted(Assignment *a) {
    if (a->work >= WORK_LIMIT) return true;
    if (a->work < a->poll) return false;
    a->poll = a->work + 16384;
    return solver_budget_exhausted_now(a->s);
}

static bool index_input(Assignment *a) {
    Solver *s = a->s;
    unsigned arcs = 0;
    bool implications = false;
    for (unsigned i = 0; i < s->input_size; ) {
        if (exhausted(a)) return false;
        unsigned start = i;
        bool positive = true;
        while (s->input[i]) {
            if (sign(s->input[i])) positive = false;
            if (++i - start > 128) return false;
        }
        unsigned width = i - start;
        a->work += width + 1;
        if (width < 2) return false;
        if (positive) {
            if (a->count == MAX_ROWS) return false;
            a->rows[++a->count] = (Choice){start, i, 0};
            for (unsigned j = start; j < i; ++j) {
                Candidate *option = &a->options[var(s->input[j])];
                if (option->row) return false;
                option->row = a->count;
            }
        } else {
            if (width != 2) return false;
            if (sign(s->input[start]) != sign(s->input[start+1])) implications = true;
            for (unsigned k = 0; k < 2; ++k) {
                Lit from = neg(s->input[start+k]), to = s->input[start+1-k];
                a->edges[++arcs] = (Arc){to, a->head[from]};
                a->head[from] = arcs;
            }
        }
        ++i;
    }
    /* Avoid a dense pairwise graph on direct conflict encodings. */
    return a->count && implications;
}

static bool append_peer(Assignment *a, Var v) {
    if (a->used == a->capacity) {
        if (a->used == MAX_PEERS) return false;
        unsigned size = a->capacity ? MIN(2*a->capacity, MAX_PEERS) : 1024;
        Var *peers = realloc(a->peers, size * sizeof *peers);
        if (!peers) return false;
        a->capacity = size;
        a->peers = peers;
    }
    a->peers[a->used++] = v;
    return true;
}

/* Binary implications come in contrapositive pairs, so the exclusion
 * relation is symmetric. Ignore alternatives in the same row. */
static bool exclusions(Assignment *a) {
    for (Var x = 1; x <= a->s->num_vars; ++x) {
        Candidate *c = &a->options[x];
        if (!c->row) continue;
        c->first = a->used;
        a->queue[0] = mkLit(x, false);
        a->seen[a->queue[0]] = x;
        unsigned tail = 1;
        for (unsigned i = 0; i < tail; ++i) {
            for (unsigned e = a->head[a->queue[i]]; e; e = a->edges[e].next) {
                ++a->work;
                if (exhausted(a)) return false;
                Lit to = a->edges[e].to;
                if (a->seen[to] == x) continue;
                a->seen[to] = x;
                a->queue[tail++] = to;
                Var y = var(to);
                unsigned row = a->options[y].row;
                if (!row) continue;
                if (!sign(to) || y == x) return false;
                if (row != c->row && !append_peer(a, y)) return false;
            }
        }
        c->end = a->used;
    }
    return true;
}

static void charge(Assignment *a, Var x, bool add) {
    const Candidate *c = &a->options[x];
    a->work += c->end - c->first;
    for (unsigned i = c->first; i < c->end; ++i) {
        Candidate *other = &a->options[a->peers[i]];
        if (add) ++other->cost;
        else --other->cost;
    }
}

static void choose_option(Assignment *a, Choice *row, unsigned step) {
    Var best = 0;
    unsigned low = UINT_MAX, ties = 0;
    bool noise = step && bsat_random(&a->rng) % 100 < 3;
    for (unsigned i = row->start; i < row->end; ++i) {
        Var x = var(a->s->input[i]);
        if (x == row->selected) continue;
        Candidate *c = &a->options[x];
        unsigned cost = noise ? 0 : c->cost + (c->tabu > step ? 1 : 0);
        if (cost > low) continue;
        if (cost < low) { low = cost; ties = 0; }
        ++ties;
        if (!(bsat_random(&a->rng) % ties)) best = x;
    }
    a->work += row->end - row->start;
    if (row->selected) {
        charge(a, row->selected, false);
        a->options[row->selected].tabu = step + 5;
    }
    row->selected = best;
    charge(a, best, true);
}

static bool complete(Assignment *a) {
    bool *model = calloc(a->s->num_vars + 1, sizeof *model);
    if (!model) return false;
    unsigned tail = 0;
    for (unsigned r = 1; r <= a->count; ++r) {
        Var x = a->rows[r].selected;
        model[x] = true;
        a->queue[tail++] = mkLit(x, false);
    }
    /* Assign the positive closure of the choices. Unneeded auxiliaries
       stay false. The original CNF is the final authority. */
    bool found = false;
    for (unsigned i = 0; i < tail; ++i) {
        for (unsigned e = a->head[a->queue[i]]; e; e = a->edges[e].next) {
            ++a->work;
            if (exhausted(a)) goto done;
            Lit to = a->edges[e].to;
            if (sign(to) || model[var(to)]) continue;
            model[var(to)] = true;
            a->queue[tail++] = to;
        }
    }
    found = solver_try_model(a->s, model);
done:
    free(model);
    return found;
}

bool solver_assignment_walk(Solver *s) {
    if (s->trail_size || !s->num_vars || s->num_vars > 350000 ||
        !s->input_size || s->input_size > 3500000 || solver_budget_exhausted_now(s))
        return false;
    Assignment a = {.s = s, .rng = s->opts.seed};
    unsigned literals = 2*(s->num_vars+1);
    a.head = calloc(literals, sizeof *a.head);
    a.seen = calloc(literals, sizeof *a.seen);
    a.queue = malloc(literals * sizeof *a.queue);
    a.edges = malloc((s->input_size+1) * sizeof *a.edges);
    a.options = calloc(s->num_vars+1, sizeof *a.options);
    a.rows = calloc(MAX_ROWS+1, sizeof *a.rows);
    bool found = false;
    if (!a.head || !a.seen || !a.queue || !a.edges || !a.options || !a.rows ||
        !index_input(&a) || !exclusions(&a)) goto done;
    for (unsigned r = 1; r <= a.count; ++r) {
        if (exhausted(&a)) goto done;
        choose_option(&a, &a.rows[r], 0);
    }
    for (unsigned step = 1; step <= 50000 && !exhausted(&a); ++step) {
        unsigned r = 1 + bsat_random(&a.rng) % a.count;
        unsigned scanned = 0;
        while (!a.options[a.rows[r].selected].cost && scanned < a.count) {
            if (++r > a.count) r = 1;
            ++scanned;
        }
        a.work += scanned;
        if (scanned == a.count) {
            found = complete(&a);
            break;
        }
        choose_option(&a, &a.rows[r], step);
        s->stats.assignment_moves = step;
    }
done:
    free(a.head); free(a.seen); free(a.queue); free(a.edges);
    free(a.options); free(a.rows); free(a.peers);
    return found;
}
