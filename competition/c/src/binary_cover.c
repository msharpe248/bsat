/* Hyper-binary resolution. Each unassigned option in a clause implies
   itself and the consequents of its outgoing binary implications. If
   two consequences together cover all options, their disjunction is
   RUP. Never trust the index in place of checking the candidate. */
#include "../include/solver.h"
#include <stdlib.h>

enum { MAX_TARGETS = 1024, MAX_ADDED = 2048, MAX_VISITS = 4000000 };

typedef struct {
    Solver *s;
    uint64_t *mask;
    Lit targets[MAX_TARGETS];
    unsigned count, visits;
} CoverIndex;

static bool visit(CoverIndex *c) {
    return ++c->visits <= MAX_VISITS &&
           ((c->visits & 255) || !solver_budget_exhausted_now(c->s));
}

static bool mark(CoverIndex *c, Lit to, uint64_t bit) {
    if (!c->mask[to]) {
        if (c->count == MAX_TARGETS) return false;
        c->targets[c->count++] = to;
    }
    c->mask[to] |= bit;
    return true;
}

static bool learn(CoverIndex *c, Lit a, Lit b) {
    Solver *s = c->s;
    if (s->values[var(a)] != UNDEF || s->values[var(b)] != UNDEF || a == neg(b))
        return true;
    if (a != b) {
        WatchList *list = watch_list(s->watches, a);
        for (uint32_t j = 0; j < list->size; ++j) {
            if (!visit(c)) return false;
            Watch w = list->watches[j];
            if (w.blocker == b && (is_binary_watch(w) || is_arena_binary_watch(w))) return true;
        }
    }
    Lit pair[] = {a, b};
    if (!solver_add_rup_clause(s, pair, a == b ? 1 : 2)) return false;
    return ++s->stats.binary_covers < MAX_ADDED && s->result != FALSE;
}

static bool scan(CoverIndex *c, CRef cr, uint32_t n) {
    Solver *s = c->s;
    const Lit *lits = CLAUSE_LITS(s->arena, cr);
    uint64_t all = 0;
    for (uint32_t i = 0; i < n; ++i) {
        Lit l = lits[i];
        if (s->values[var(l)] != UNDEF) {
            if (lxor(s->values[var(l)], sign(l)) == TRUE) return true;
            continue;
        }
        uint64_t bit = UINT64_C(1) << i;
        all |= bit;
        if (!mark(c, l, bit)) return true;
        WatchList *list = watch_list(s->watches, neg(l));
        for (uint32_t j = 0; j < list->size; ++j) {
            if (!visit(c)) return false;
            Watch w = list->watches[j];
            if ((is_binary_watch(w) || is_arena_binary_watch(w)) &&
                s->values[var(w.blocker)] == UNDEF && !mark(c, w.blocker, bit)) return true;
        }
    }
    /* Adding clauses can move the arena and the watch lists. From here
       on the only data we reuse are copied literals and coverage masks. */
    if (__builtin_popcountll(all) < 3) return true;
    for (unsigned i = 0; i < c->count; ++i) {
        Lit a = c->targets[i];
        uint64_t mask = c->mask[a];
        if (!(mask & (mask-1))) continue;
        if (mask == all) return learn(c, a, a);
        for (unsigned j = 0; j < c->count; ++j) {
            if (!visit(c)) return false;
            Lit b = c->targets[j];
            uint64_t other = c->mask[b];
            if (j <= i && (other & (other-1))) continue;
            if ((mask | other) == all && !learn(c, a, b)) return false;
        }
    }
    return true;
}

void solver_binary_cover(Solver *s) {
    if (s->num_vars > 300000 || !s->num_clauses) return;
    CoverIndex c = {.s = s};
    c.mask = calloc(2*((size_t)s->num_vars+1), sizeof *c.mask);
    if (!c.mask) return;
    uint32_t original = s->num_clauses;
    for (uint32_t k = 0; k < original && visit(&c); ++k) {
        CRef cr = s->clauses[k];
        if (cr == INVALID_CLAUSE || clause_deleted(s->arena, cr)) continue;
        uint32_t n = CLAUSE_SIZE(s->arena, cr);
        if (n < 3 || n > 64) continue;
        if (!scan(&c, cr, n)) break;
        while (c.count) c.mask[c.targets[--c.count]] = 0;
    }
    free(c.mask);
}
