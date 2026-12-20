/* Min-conflicts search for disjoint positive choice clauses coupled by
 * binary implications. An option can exclude another through auxiliary
 * variables (e.g. a sequential at-most-one encoding). Only a complete,
 * independently checked witness can end the solve. */
#include "../include/assignment.h"
#include <limits.h>

static bool index_input(Assignment *a) {
    Solver *s = a->s;
    unsigned arcs = 0, used = 0;
    bool implications = false;
    for (unsigned i = 0; i < s->input_size; ) {
        Lit row[128];
        unsigned width = 0, positives = 0;
        bool satisfied = false;
        while (s->input[i]) {
            ++a->work;
            if (assignment_exhausted(a)) return false;
            Lit l = s->input[i++];
            lbool value = s->values[var(l)];
            if (value != UNDEF) {
                if ((value == TRUE) != sign(l)) satisfied = true;
                continue;
            }
            if (width == 128) return false;
            row[width++] = l;
            positives += !sign(l);
        }
        ++i;
        if (satisfied) continue;
        if (width < 2) return false;
        if (positives == width) {
            if (a->count == MAX_ROWS) return false;
            a->rows[++a->count] = (Choice){used, used+width, 0};
            for (unsigned j = 0; j < width; ++j) {
                Var x = var(row[j]);
                if (a->options[x].row) return false;
                a->options[x].row = a->count;
                a->choices[used++] = x;
            }
        } else if (width == 2) {
            if (positives) implications = true;
            for (unsigned k = 0; k < 2; ++k) {
                Lit from = neg(row[k]), to = row[1-k];
                a->edges[++arcs] = (Arc){to, a->head[from]};
                a->head[from] = arcs;
            }
        } else {
            /* Defer wider Horn constraints to reconstruction. */
            if (positives > 1) return false;
            a->wider = true;
        }
    }
    return a->count && (implications || s->opts.assignment_cover || s->opts.direct_walk);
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
                if (assignment_exhausted(a)) return false;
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
        Var x = a->choices[i];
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

/* A wider Horn clause can force an auxiliary only once every premise
 * is true. Iterate to a fixed point within the shared budget. A conflict
 * here only rejects this candidate. */
static bool extend_horn(Assignment *a, bool *model) {
    Solver *s = a->s;
    bool changed;
    do {
        changed = false;
        for (unsigned i = 0; i < s->input_size; ++i) {
            bool satisfied = false;
            Var head = 0;
            while (s->input[i]) {
                ++a->work;
                if (assignment_exhausted(a)) return false;
                Lit l = s->input[i++];
                Var x = var(l);
                if (model[x] != sign(l)) satisfied = true;
                else if (!sign(l) && s->values[x] == UNDEF) head = x;
            }
            if (satisfied) continue;
            if (!head || a->options[head].row) return false;
            model[head] = changed = true;
        }
    } while (changed);
    return true;
}

static bool complete(Assignment *a) {
    bool *model = calloc(a->s->num_vars + 1, sizeof *model);
    if (!model) return false;
    for (Var v = 1; v <= a->s->num_vars; ++v)
        model[v] = a->s->values[v] == TRUE;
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
            if (assignment_exhausted(a)) goto done;
            Lit to = a->edges[e].to;
            if (sign(to) || model[var(to)]) continue;
            model[var(to)] = true;
            a->queue[tail++] = to;
        }
    }
    if (!a->wider || extend_horn(a, model))
        found = solver_try_model(a->s, model);
done:
    free(model);
    return found;
}

bool solver_assignment_walk(Solver *s) {
    if (s->decision_level || !s->num_vars || s->num_vars > 350000 ||
        !s->input_size || s->input_size > (s->opts.direct_walk ? DIRECT_WALK_LIMIT : 3500000) ||
        solver_budget_exhausted_now(s))
        return false;
    Assignment a = {.s = s, .rng = s->opts.seed};
    unsigned literals = 2*(s->num_vars+1);
    a.head = calloc(literals, sizeof *a.head);
    a.seen = calloc(literals, sizeof *a.seen);
    a.choices = malloc((s->num_vars+1) * sizeof *a.choices);
    a.queue = malloc(literals * sizeof *a.queue);
    a.edges = malloc((s->input_size+1) * sizeof *a.edges);
    a.options = calloc(s->num_vars+1, sizeof *a.options);
    a.rows = calloc(MAX_ROWS+1, sizeof *a.rows);
    bool found = false;
    if (!a.choices || !a.head || !a.seen || !a.queue || !a.edges || !a.options || !a.rows ||
        !index_input(&a) || !exclusions(&a)) goto done;
    if (s->opts.assignment_cover) {
        if (assignment_cover(&a) && complete(&a)) {
            s->stats.assignment_cover_found = found = true;
            goto done;
        }
        if (!s->opts.assignment_walk || assignment_exhausted(&a)) goto done;
        for (unsigned r = 1; r <= a.count; ++r) a.rows[r].selected = 0;
    }
    for (unsigned r = 1; r <= a.count; ++r) {
        if (assignment_exhausted(&a)) goto done;
        choose_option(&a, &a.rows[r], 0);
    }
    for (unsigned step = 1; step <= 50000 && !assignment_exhausted(&a); ++step) {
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
    free(a.choices); free(a.head); free(a.seen); free(a.queue); free(a.edges);
    free(a.options); free(a.rows); free(a.peers);
    return found;
}
