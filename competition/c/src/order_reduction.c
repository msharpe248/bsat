/* Shorten predecessor clauses in finite order encodings. A vertex b
 * can be removed if each other vertex still has a predecessor among
 * the survivors. In a strict order, a predecessor of b also precedes
 * every successor of b. Never assume transitivity or even that the
 * encoding is complete: check every proposed clause by propagation. */
#include "../include/solver.h"
#include <stdlib.h>

enum { LIMIT = 96 };
typedef struct {
    unsigned owner[LIMIT * LIMIT + 1];
    Lit incoming[LIMIT][LIMIT];
    bool removed[LIMIT];
} OrderRows;

static bool index_rows(Solver *s, unsigned n, OrderRows *p) {
    unsigned rows = 0;
    for (unsigned i = 0; i < s->num_clauses; ++i) {
        if (!(i & 1023) && solver_budget_exhausted_now(s)) return false;
        CRef cr = s->clauses[i];
        if (cr == INVALID_CLAUSE || clause_deleted(s->arena, cr)) return false;
        unsigned size = CLAUSE_SIZE(s->arena, cr);
        if (size <= 3) continue;
        if (size != n-1 || rows == n) return false;
        const Lit *l = CLAUSE_LITS(s->arena, cr);
        ++rows;
        for (unsigned j = 0; j < size; ++j) {
            Var x = var(l[j]);
            if (p->owner[x]) return false;
            p->owner[x] = rows;
        }
    }
    if (rows != n) return false;
    /* Each binary suggests the two orientations of one pair. The
       complement of its literal is the proposed predecessor choice. */
    unsigned pairs = 0;
    for (unsigned i = 0; i < s->num_clauses; ++i) {
        if (!(i & 1023) && solver_budget_exhausted_now(s)) return false;
        CRef cr = s->clauses[i];
        if (CLAUSE_SIZE(s->arena, cr) != 2) continue;
        const Lit *l = CLAUSE_LITS(s->arena, cr);
        unsigned a = p->owner[var(l[0])], b = p->owner[var(l[1])];
        if (!a || !b || a == b || p->incoming[a-1][b-1]) return false;
        p->incoming[a-1][b-1] = neg(l[0]);
        p->incoming[b-1][a-1] = neg(l[1]);
        ++pairs;
    }
    return 2*pairs == n*(n-1);
}

void solver_reduce_order(Solver *s) {
    /* Some encodings reserve a variable for each unused diagonal.
       The header only bounds the candidate size. Check the actual rows. */
    unsigned n = 5;
    while (n <= LIMIT && n*n < s->num_vars) ++n;
    if (n > LIMIT || n*(n-1) > s->num_vars || s->num_clauses > 1000000 ||
        s->has_solved || s->trail_size) return;
    OrderRows *p = calloc(1, sizeof *p);
    if (!p) return;
    if (!index_rows(s, n, p)) goto done;
    uint64_t start = s->work;
    /* A missing implication can disqualify one pivot. Keep already
       certified clauses and try the next pivot with the full row set. */
    for (unsigned b = 0; b < n; ++b) {
        bool complete = true;
        for (unsigned a = 0; a < n; ++a) {
            if (a == b || p->removed[a]) continue;
            if (s->result == FALSE || s->work - start >= 24000000 ||
                solver_budget_exhausted_now(s)) goto done;
            Lit row[LIMIT];
            unsigned len = 0;
            for (unsigned c = 0; c < n; ++c)
                if (c != a && c != b && !p->removed[c])
                    row[len++] = p->incoming[a][c];
            if (!len || !solver_add_rup_clause(s, row, len)) {
                complete = false;
                break;
            }
            ++s->stats.order_reductions;
        }
        p->removed[b] = complete;
    }
done:
    free(p);
}
