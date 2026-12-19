/* Bounded hyper-resolution on a binary clause (x | y). If both
   (~x | C) and (~y | C) occur, falsifying C propagates ~x and ~y.
   Only insert C after the solver independently checks that RUP step. */
#include "../include/solver.h"
#include <stdlib.h>

typedef struct {
    Lit lit[4];
    uint32_t next[4], size;
} Row;

typedef struct {
    Solver *s;
    Row *rows;
    uint32_t *head;
    uint32_t size, capacity, remaining;
} Index;

/* Handles are 1-based offsets into the four slots of each row. The
   scratch copies survive arena growth and temporary watch movements. */
static void insert(Index *idx, const Lit *lits, uint32_t n) {
    Row *r = idx->rows + idx->size;
    r->size = n;
    for (uint32_t j = 0; j < n; ++j) {
        Lit l = r->lit[j] = lits[j];
        r->next[j] = idx->head[l];
        idx->head[l] = 4 * idx->size + j + 1;
    }
    ++idx->size;
}

static uint32_t next(const Index *idx, uint32_t h) {
    return idx->rows[(h-1)/4].next[(h-1)%4];
}

static bool tick(Index *idx) {
    if (!idx->remaining) return false;
    if (!(--idx->remaining & 255) && solver_budget_exhausted_now(idx->s))
        idx->remaining = 0;
    return idx->remaining != 0;
}

/* The input clauses are normalized, but their watch order can differ. */
static bool contains(Index *idx, Lit pivot, const Lit *tail, uint32_t n) {
    for (uint32_t h = idx->head[pivot]; h; h = next(idx, h)) {
        if (!tick(idx)) return false;
        const Row *r = idx->rows + (h-1)/4;
        if (r->size != n+1) continue;
        uint32_t matched = 0;
        for (uint32_t i = 0; i < r->size; ++i)
            for (uint32_t j = 0; j < n; ++j)
                matched += r->lit[i] == tail[j];
        if (matched == n) return true;
    }
    return false;
}

static bool derive(Index *idx, const Row *r, uint32_t omit, Lit other) {
    Lit tail[3];
    uint32_t n = 0;
    for (uint32_t i = 0; i < r->size; ++i) {
        if (i == omit) continue;
        if (var(r->lit[i]) == var(other)) return true;
        tail[n++] = r->lit[i];
    }
    if (!contains(idx, other, tail, n) || contains(idx, tail[0], tail+1, n-1))
        return idx->remaining && !idx->s->interrupted;
    if (!idx->remaining || idx->size == idx->capacity ||
        !solver_add_rup_clause(idx->s, tail, n)) return false;
    ++idx->s->stats.pair_resolvents;
    insert(idx, tail, n);
    return idx->s->result != FALSE;
}

void solver_pair_resolution(Solver *s) {
    if (!s->num_clauses || s->num_clauses > 400000 || s->num_vars > 1000000) return;
    Index idx = {.s = s, .capacity = 3*s->num_clauses, .remaining = 24000000};
    idx.rows = malloc(idx.capacity * sizeof(Row));
    idx.head = calloc(2*((size_t)s->num_vars+1), sizeof(uint32_t));
    if (!idx.rows || !idx.head) goto done;
    for (uint32_t i = 0; i < s->num_clauses; ++i) {
        if (!tick(&idx)) goto done;
        CRef cr = s->clauses[i];
        if (cr == INVALID_CLAUSE || clause_deleted(s->arena, cr)) continue;
        uint32_t n = CLAUSE_SIZE(s->arena, cr);
        if (n >= 2 && n <= 4) insert(&idx, CLAUSE_LITS(s->arena, cr), n);
    }
    /* A new binary can activate any indexed row. A new ternary can
       also complete a pair for a binary already taken off the queue. */
    uint32_t initial = idx.size;
    for (uint32_t i = 0; i < idx.size; ++i) {
        if (!tick(&idx)) break;
        const Row *r = idx.rows + i;
        if (r->size == 2) {
            for (uint32_t h = idx.head[neg(r->lit[0])]; h; h = next(&idx, h)) {
                if (!tick(&idx)) goto done;
                const Row *a = idx.rows + (h-1)/4;
                if (a->size > 2 && !derive(&idx, a, (h-1)%4, neg(r->lit[1]))) goto done;
            }
        } else if (i >= initial) {
            for (uint32_t j = 0; j < r->size; ++j)
                for (uint32_t h = idx.head[neg(r->lit[j])]; h; h = next(&idx, h)) {
                    if (!tick(&idx)) goto done;
                    const Row *b = idx.rows + (h-1)/4;
                    if (b->size == 2 && !derive(&idx, r, j, neg(b->lit[1-(h-1)%4]))) goto done;
                }
        }
    }
done:
    free(idx.head);
    free(idx.rows);
}
