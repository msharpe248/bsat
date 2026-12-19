/* Bounded belief propagation for exact covers with overlapping rows.
 * All inference and branching is private. Only a validated model can
 * leave the trial, even if the inferred cover has no solution. */
#include "../include/solver.h"
#include "../include/local_search.h"
#include <math.h>

enum { ROWS = 768, WIDTH = 12, VARIABLES = 1536, BASE_ROUNDS = 10,
       RESTARTS = 256, EXTRA = 256, NODE_LIMIT = 2048 };
enum { OPEN, REMOVED, SELECTED };

typedef struct {
    unsigned mask, size;
    Var item[WIDTH];
    unsigned neighbor[2], degree;
} Row;

typedef struct {
    unsigned count, row[4], bit[4];
    unsigned degree, state;
    Var peers[4*WIDTH];
} Option;

typedef struct {
    Var v;
    unsigned a, b;
    double left, right, weight;
} Link;

typedef struct {
    Solver *s;
    uint32_t rng;
    unsigned rounds, rows, variables, assigned, chosen, remaining, guided;
    Row row[ROWS];
    Option option[VARIABLES+1];
    Lit selector[VARIABLES+1];
    Var trail[VARIABLES], queue[ROWS];
    /* The two ends of option x are indexed by 2*x and 2*x+1. */
    unsigned group[2*(VARIABLES+1)];
    double prior[VARIABLES+1];
    Link live[VARIABLES];
    double sum[ROWS];
    bool stop, reinforce;
} Cover;

/* Wide clauses supply the choices. Binary exclusions are checked again
 * on the original input, so even an incomplete encoding is safe. */
static bool index_rows(Cover *c) {
    Solver *s = c->s;
    for (unsigned i = 0; i < s->input_size; ) {
        unsigned begin = i;
        while (s->input[i]) ++i;
        unsigned size = i++ - begin;
        if (size == 2) continue;
        if (size < 4 || size > WIDTH || c->rows == ROWS) return false;
        Row *r = &c->row[c->rows];
        r->size = size;
        r->mask = (1u << size)-1;
        for (unsigned j = 0; j < size; ++j) {
            Lit lit = s->input[begin+j];
            Var v = var(lit);
            Option *o = &c->option[v];
            if (c->selector[v] && c->selector[v] != lit) return false;
            if (o->count == 4 || (o->count && o->row[o->count-1] == c->rows))
                return false;
            c->selector[v] = lit;
            r->item[j] = v;
            o->row[o->count] = c->rows;
            o->bit[o->count++] = 1u << j;
        }
        ++c->rows;
    }
    if (!c->rows || c->rows % 4) return false;
    unsigned last[VARIABLES+1] = {0};
    for (Var v = 1; v <= c->variables; ++v) {
        Option *o = &c->option[v];
        if (o->count != 4) return false;
        for (unsigned i = 0; i < 4; ++i) {
            Row *r = &c->row[o->row[i]];
            for (unsigned j = 0; j < r->size; ++j) {
                Var y = r->item[j];
                if (y == v || last[y] == v) continue;
                last[y] = v;
                o->peers[o->degree++] = y;
            }
        }
    }
    return true;
}

static bool contains(const Row *r, Var v) {
    for (unsigned i = 0; i < r->size; ++i)
        if (r->item[i] == v) return true;
    return false;
}

static unsigned across(const Row *r, unsigned from) {
    return r->neighbor[r->neighbor[0] == from];
}

/* Look for four rows of the form A+B, B+C, C+D, D+A. A choice
 * from A requires one from C and rules out both B and D. Group
 * opposite intersections together so g^1 is the partner of g. */
static bool group_rows(Cover *c) {
    bool seen[ROWS] = {false};
    for (unsigned i = 0; i < c->rows; ++i) {
        Row *r = &c->row[i];
        unsigned overlap[ROWS] = {0};
        for (unsigned j = 0; j < r->size; ++j) {
            const Option *o = &c->option[r->item[j]];
            for (unsigned k = 0; k < 4; ++k) {
                unsigned id = o->row[k];
                if (id == i || ++overlap[id] != 2) continue;
                if (r->degree == 2) return false;
                r->neighbor[r->degree++] = id;
            }
        }
        if (r->degree != 2 || solver_budget_exhausted(c->s)) return false;
    }
    unsigned base = 0, count[VARIABLES+1] = {0};
    for (unsigned i = 0; i < c->rows; ++i) {
        if (seen[i]) continue;
        unsigned a = c->row[i].neighbor[0], b = c->row[i].neighbor[1];
        unsigned d = across(&c->row[a], i);
        if (d != across(&c->row[b], i)) return false;
        unsigned ids[] = {i,a,b,d}, x[] = {i,d,i,d}, y[] = {a,b,b,a};
        for (unsigned j = 0; j < 4; ++j) {
            unsigned id = ids[j];
            if (seen[id]) return false;
            seen[id] = true;
            const Row *r = &c->row[id];
            for (unsigned k = 0; k < r->size; ++k) {
                Var v = r->item[k];
                if (contains(&c->row[r->neighbor[0]], v) ==
                    contains(&c->row[r->neighbor[1]], v)) return false;
            }
            const Row *left = &c->row[x[j]];
            for (unsigned k = 0; k < left->size; ++k) {
                Var v = left->item[k];
                if (!contains(&c->row[y[j]], v)) continue;
                if (count[v] == 2) return false;
                c->group[2*v+count[v]++] = base+j;
            }
        }
        base += 4;
    }
    for (Var v = 1; v <= c->variables; ++v)
        if (count[v] != 2) return false;
    return true;
}

/* A message is the relative weight of selecting this option as seen
 * from one end. Its numerator is the partner group's incoming weight.
 * The alternative either uses another option in this group or takes
 * both opposite groups. Dampen updates with a geometric mean. */
static inline double update(const Cover *c, unsigned g, double old,
                            double incoming, double prior) {
    double other = c->sum[g] - incoming;
    double odds = c->sum[g^2]*c->sum[g^3] / (1e-9+c->sum[g^1]);
    double updated = sqrt(old * prior / (1e-9+other+odds));
    return MIN(100.0, updated);
}

static Var guide(Cover *c) {
    /* Removed options have zero weight throughout this decision.
     * Compact the rest once, keeping both directions adjacent. */
    unsigned count = 0;
    for (Var v = 1; v <= c->variables; ++v) {
        if (c->option[v].state == REMOVED) continue;
        c->live[count++] = (Link){v, c->group[2*v], c->group[2*v+1], 1, 1, c->prior[v]};
    }
    for (unsigned round = 0; round < c->rounds; ++round) {
        memset(c->sum, 0, c->rows * sizeof *c->sum);
        for (unsigned i = 0; i < count; ++i) {
            const Link *l = &c->live[i];
            c->sum[l->a] += l->right;
            c->sum[l->b] += l->left;
        }
        /* Each outgoing message needs only the frozen group sums
         * and its own incoming message from the previous round. */
        for (unsigned i = 0; i < count; ++i) {
            Link *l = &c->live[i];
            double scale = 1;
            if (c->reinforce && round >= 6) {
                /* Favor choices above the typical one-in-five rate.
                 * This affects both messages on the next round. */
                double odds = l->left*l->right / l->weight;
                scale += 0.25*(odds/(1+odds)-0.2);
            }
            double left = update(c, l->a, l->left, l->right, l->weight);
            l->right = scale * update(c, l->b, l->right, l->left, l->weight);
            l->left = scale * left;
        }
    }
    double jitter = c->rounds == BASE_ROUNDS ? 0.4 : 0.1;
    double best = -1;
    Var pick = 0;
    for (unsigned i = 0; i < count; ++i) {
        const Link *l = &c->live[i];
        if (c->option[l->v].state != OPEN) continue;
        double noise = (double)bsat_random(&c->rng) / UINT32_MAX;
        double score = l->left*l->right*(1+jitter*noise) / l->weight;
        if (score > best) { best = score; pick = l->v; }
    }
    return pick;
}

/* A row can become a singleton only once between backtracks. When
 * two rows force the same choice the second queue entry is redundant. */
static bool propagate(Cover *c, Var v) {
    unsigned tail = 0;
    for (;;) {
        if (!c->remaining) return false;
        --c->remaining;
        if (!(++c->s->stats.cover_bp_nodes & 2047) && solver_budget_exhausted_now(c->s)) {
            c->stop = true;
            return false;
        }
        Option *o = &c->option[v];
        c->trail[c->assigned++] = v;
        o->state = SELECTED;
        ++c->chosen;
        for (unsigned i = 0; i < o->degree; ++i) {
            Var y = o->peers[i];
            Option *p = &c->option[y];
            if (p->state != OPEN) continue;
            p->state = REMOVED;
            c->trail[c->assigned++] = y;
            bool empty = false;
            for (unsigned j = 0; j < 4; ++j) {
                Row *r = &c->row[p->row[j]];
                r->mask ^= p->bit[j];
                if (!r->mask) empty = true;
                else if (!(r->mask & (r->mask-1)))
                    c->queue[tail++] = r->item[__builtin_ctz(r->mask)];
            }
            if (empty) return false;
        }
        do {
            if (!tail) return true;
            v = c->queue[--tail];
        } while (c->option[v].state == SELECTED);
    }
}

static void undo(Cover *c, unsigned base) {
    while (c->assigned > base) {
        Option *p = &c->option[c->trail[--c->assigned]];
        if (p->state == SELECTED) --c->chosen;
        else for (unsigned j = 0; j < 4; ++j)
            c->row[p->row[j]].mask |= p->bit[j];
        p->state = OPEN;
    }
}

/* Pay for beliefs only near the root. Finish each attempt by branching
 * on the smallest uncovered row. Each level consumes at least four rows. */
static bool search(Cover *c) {
    if (c->chosen * 4 == c->rows) return true;
    if (!c->remaining || c->stop) return false;
    unsigned base = c->assigned, best = WIDTH+1;
    Row *row = NULL;
    Var pick = 0;
    if (c->guided) {
        --c->guided;
        ++c->s->stats.cover_bp_decisions;
        if (solver_budget_exhausted_now(c->s)) {
            c->stop = true;
            return false;
        }
        pick = guide(c);
        if (!pick) return false;
        if (propagate(c, pick) && search(c)) return true;
        undo(c, base);
    }
    for (unsigned i = 0; i < (pick ? 4 : c->rows); ++i) {
        Row *r = &c->row[pick ? c->option[pick].row[i] : i];
        unsigned size = __builtin_popcount(r->mask);
        if (size > 1 && size < best) {
            row = r;
            best = size;
            if (size == 2) break;
        }
    }
    if (!row) return false;
    for (unsigned m = row->mask; m && c->remaining && !c->stop; m &= m-1) {
        Var x = row->item[__builtin_ctz(m)];
        if (x == pick) continue;
        if (propagate(c, x) && search(c)) return true;
        undo(c, base);
    }
    return false;
}

bool solver_cover_bp(Solver *s) {
    if (s->trail_size || !s->num_vars || s->num_vars > VARIABLES ||
        !s->input_size || s->input_size > 300000 || solver_budget_exhausted_now(s))
        return false;
    Cover *c = calloc(1, sizeof *c);
    if (!c) return false;
    c->s = s;
    c->variables = s->num_vars;
    c->rng = s->opts.seed;
    bool found = false;
    if (index_rows(c) && group_rows(c)) {
        unsigned attempts = RESTARTS;
        if (s->opts.cover_bp == COVER_BP_DEEP) attempts += EXTRA;
        for (unsigned i = 0; i < attempts && !c->stop; ++i) {
            double spread;
            if (i < RESTARTS) {
                c->rounds = BASE_ROUNDS;
                c->remaining = NODE_LIMIT;
                spread = i < RESTARTS/2 ? 0 : 0.25*(1+i%3);
            } else {
                /* Keep the standard prefix identical. Spend more on
                 * message passing and less on each backtracking tail. */
                c->reinforce = i < RESTARTS + EXTRA/4;
                c->rounds = c->reinforce ? 24 : 64;
                c->remaining = 700;
                spread = 0.13;
            }
            for (Var v = 1; v <= c->variables; ++v) {
                c->prior[v] = 1;
                if (spread)
                    c->prior[v] += spread*(2.0*bsat_random(&c->rng)/UINT32_MAX - 1);
            }
            c->guided = c->rows / 15;
            if (search(c)) {
                bool model[VARIABLES+1] = {false};
                for (Var x = 1; x <= c->variables; ++x)
                    model[x] = (c->option[x].state == SELECTED) != sign(c->selector[x]);
                found = solver_try_model(s, model);
                break;
            }
            if (c->remaining) break;
        }
    }
    free(c);
    return found;
}
