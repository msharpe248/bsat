/* A sufficient pigeonhole test. Pick disjoint positive clauses (rows)
   and partition their choices into pairwise incompatible columns. Each
   row needs a distinct column. Failure to find a partition proves nothing. */
#include "../include/solver.h"
#include <string.h>

enum { ROWS = 256, OPTIONS = 1024 };
typedef struct {
    unsigned rows, cols;
    Lit cell[ROWS][ROWS];
} Table;

typedef struct {
    Table table;
    int row[65537];
    unsigned seen[2*65537];
    Lit queue[2*65537];
    unsigned count, visits;
    Var option[OPTIONS];
} Matching;

static bool collect(Solver *s, Matching *m) {
    for (unsigned i = 0; i < s->num_clauses; i++) {
        if (!(i & 255) && solver_budget_exhausted_now(s)) return false;
        CRef cr = s->clauses[i];
        if (cr == INVALID_CLAUSE || clause_deleted(s->arena, cr)) return false;
        unsigned size = CLAUSE_SIZE(s->arena, cr);
        if (size < 2 || size > 64) continue;
        const Lit *l = CLAUSE_LITS(s->arena, cr);
        unsigned j = 0;
        while (j < size && !sign(l[j]) && !m->row[var(l[j])]) j++;
        if (j != size) continue;
        if (m->table.rows == ROWS || m->count + size > OPTIONS) return false;
        ++m->table.rows;
        for (j = 0; j < size; j++) m->row[var(l[j])] = m->table.rows;
        m->count += size;
    }
    if (m->table.rows < 2) return false;
    unsigned k = 0;
    for (Var v = 1; v <= s->num_vars; v++)
        if (m->row[v]) m->option[k++] = v;
    return true;
}

/* A path from x to !y through binary implications certifies (!x or !y)
   by unit propagation. Try direct edges first to avoid merging cliques
   through incidental implications. */
static bool partition(Solver *s, Matching *m, bool transitive) {
    Table *t = &m->table;
    memset(t->cell, 0, sizeof t->cell);
    t->cols = 0;
    unsigned col[OPTIONS];
    for (unsigned i = 0; i < m->count; i++) {
        if (!(i & 31) && solver_budget_exhausted_now(s)) return false;
        unsigned stamp = i + 1 + (transitive ? OPTIONS : 0);
        Var v = m->option[i];
        unsigned tail = 1;
        m->queue[0] = mkLit(v, false);
        m->seen[m->queue[0]] = stamp;
        for (unsigned head = 0; head < tail; head++) {
            WatchList *ws = watch_list(s->watches, neg(m->queue[head]));
            for (unsigned j = 0; j < ws->size; j++) {
                if (++m->visits > 1000000) return false;
                Watch w = ws->watches[j];
                if (!is_binary_watch(w) && !is_arena_binary_watch(w)) continue;
                if (m->seen[w.blocker] == stamp) continue;
                m->seen[w.blocker] = stamp;
                if (transitive) m->queue[tail++] = w.blocker;
            }
        }
        unsigned r = m->row[v]-1;
        bool blocked[ROWS] = {false};
        for (unsigned j = 0; j < i; j++) {
            Var u = m->option[j];
            if (m->seen[mkLit(u,true)] != stamp) blocked[col[j]] = true;
        }
        unsigned h = 0;
        while (h < t->cols && (blocked[h] || t->cell[r][h])) h++;
        if (h == t->cols && ++t->cols >= t->rows) return false;
        t->cell[r][h] = mkLit(v, false);
        col[i] = h;
    }
    return true;
}

static void exclude(Solver *s, Lit a, Lit b) {
    Lit pair[] = {neg(a), neg(b)};
    proof_add_clause(s, pair, 2);
}

/* RAT extension y <-> a OR (b AND p). Zero denotes a missing edge. */
static Lit redirect(Solver *s, Lit a, Lit b, Lit p) {
    Lit y = mkLit(s->proof_aux_next++, false);
    Lit left[] = {neg(y), b, a}, right[] = {neg(y), p, a};
    Lit forward[] = {y, neg(b), neg(p)};
    proof_add_clause(s, left, a ? 3 : 2);
    proof_add_clause(s, right, a ? 3 : 2);
    if (a) {
        Lit keep[] = {y, neg(a)};
        proof_add_clause(s, keep, 2);
    }
    proof_add_clause(s, forward, 3);
    return y;
}

/* Remove a row r and column h together. If another row used h, it can
   inherit r's chosen column. Derive each replacement exclusion immediately,
   while the other rows still contain either original or redirected literals.
   The row clauses and exclusions are RUP after each extension. */
static bool refute(Solver *s, Table *t) {
    for (unsigned j = 0; j < t->cols; j++)
        for (unsigned i = 0; i < t->rows; i++) {
            Lit v = t->cell[i][j];
            if (!v) continue;
            for (unsigned k = 0; k < i; k++)
                if (t->cell[k][j]) exclude(s, v, t->cell[k][j]);
        }
    bool removed[ROWS] = {false};
    for (;;) {
        if (solver_budget_exhausted_now(s)) return false;
        unsigned rd[ROWS] = {0}, cd[ROWS] = {0};
        for (unsigned i = 0; i < t->rows; i++) {
            if (removed[i]) continue;
            for (unsigned j = 0; j < t->cols; j++)
                if (t->cell[i][j]) { rd[i]++; cd[j]++; }
            if (!rd[i]) return true;
        }
        /* Minimize the number of fresh variables introduced this step. */
        unsigned cost = UINT_MAX, r = 0, h = 0;
        for (unsigned i = 0; i < t->rows; i++)
            for (unsigned j = 0; j < t->cols; j++) {
                if (!t->cell[i][j]) continue;
                unsigned n = (rd[i]-1)*(cd[j]-1);
                if (n < cost) { cost = n; r = i; h = j; }
            }
        removed[r] = true;
        for (unsigned i = 0; i < t->rows; i++) {
            Lit b = t->cell[i][h];
            if (removed[i] || !b) continue;
            if (solver_budget_exhausted_now(s)) return false;
            t->cell[i][h] = 0;
            Lit clause[ROWS];
            unsigned size = 0;
            for (unsigned j = 0; j < t->cols; j++) {
                if (j == h) continue;
                Lit p = t->cell[r][j];
                if (p) {
                    Lit y = redirect(s, t->cell[i][j], b, p);
                    for (unsigned k = 0; k < t->rows; k++)
                        if (!removed[k] && i != k && t->cell[k][j])
                            exclude(s, y, t->cell[k][j]);
                    t->cell[i][j] = y;
                }
                if (t->cell[i][j]) clause[size++] = t->cell[i][j];
            }
            if (!size) return true; /* solve_at emits the final empty clause */
            proof_add_clause(s, clause, size);
        }
        memset(t->cell[r], 0, sizeof t->cell[r]);
    }
}

bool solver_matching_conflict(Solver *s) {
    if (s->num_vars > 65536 || s->num_clauses > 32000 || s->num_clauses < 64 ||
        s->has_solved || s->proof_aux_next || s->num_learnts) return false;
    Matching *m = calloc(1, sizeof *m);
    if (!m) { s->error = true; return false; }
    bool found = collect(s, m) && (partition(s, m, false) ||
        (!s->interrupted && !s->error && partition(s, m, true)));
    if (found && s->proof_file) {
        /* Terminal proof only. Even ROWS cubed fresh variables fit. */
        s->proof_aux_next = s->num_vars + 1;
        found = refute(s, &m->table);
    }
    free(m);
    return found;
}
