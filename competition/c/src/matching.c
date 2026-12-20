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
                if (!(m->visits & 4095) && solver_budget_exhausted_now(s)) return false;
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
static bool refute(Solver *s, Table *t, Lit guard) {
    for (unsigned j = 0; j < t->cols; j++) {
        if (solver_budget_exhausted_now(s)) return false;
        for (unsigned i = 0; i < t->rows; i++) {
            Lit v = t->cell[i][j];
            if (!v) continue;
            for (unsigned k = 0; k < i; k++)
                if (t->cell[k][j]) exclude(s, v, t->cell[k][j]);
        }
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
            if (guard) clause[size++] = guard;
            proof_add_clause(s, clause, size);
        }
        memset(t->cell[r], 0, sizeof t->cell[r]);
    }
}

bool solver_emit_matching_proof(Solver *s, unsigned cols, const Lit *const *columns) {
    if (!s->proof_file || !s->proof_aux_next || !cols || cols >= ROWS) return false;
    Table *t = calloc(1, sizeof *t);
    if (!t) { s->error = true; return false; }
    t->cols = cols;
    t->rows = cols + 1;
    for (unsigned j = 0; j < cols; ++j)
        for (unsigned i = 0; i <= cols; ++i)
            t->cell[i][j] = columns[j][i];
    bool ok = refute(s, t, 0);
    free(t);
    return ok && !s->error && !s->interrupted;
}

/* A square of n disjoint positive rows with n exclusive columns must
   use every column exactly once. Let y[i,j] be the first true entry
   in row i, and missing[j] mean that no row chose column j. If any
   column is missing, a dummy row can choose one, giving n+1 rows.
   Refute that conditional matching once for the whole square. */
static bool prove_square(Solver *s, Table *t) {
    unsigned n = t->cols;
    Lit clause[ROWS];
    for (unsigned i = 0; i < n; ++i) {
        Lit *row = t->cell[i];
        /* Work backwards so the earlier entries are still originals. */
        for (unsigned j = n-1; j; --j) {
            Lit y = mkLit(s->proof_aux_next++, false);
            Lit take[] = {neg(y), row[j]};
            proof_add_clause(s, take, 2);
            for (unsigned k = 0; k < j; ++k) exclude(s, y, row[k]);
            clause[0] = y;
            clause[1] = neg(row[j]);
            memcpy(clause+2, row, j*sizeof(Lit));
            proof_add_clause(s, clause, j+2);
            row[j] = y;
        }
        proof_add_clause(s, row, n);
    }
    Lit *missing = t->cell[n];
    for (unsigned j = 0; j < n; ++j) {
        missing[j] = mkLit(s->proof_aux_next++, false);
        clause[0] = missing[j];
        for (unsigned i = 0; i < n; ++i) {
            clause[i+1] = t->cell[i][j];
            exclude(s, missing[j], clause[i+1]);
        }
        proof_add_clause(s, clause, n+1);
    }
    Lit any = mkLit(s->proof_aux_next++, false);
    clause[0] = neg(any);
    memcpy(clause+1, missing, n*sizeof(Lit));
    proof_add_clause(s, clause, n+1);
    for (unsigned j = 0; j < n; ++j) {
        Lit link[] = {any, neg(missing[j])};
        proof_add_clause(s, link, 2);
    }
    t->rows = n+1;
    Lit guard = neg(any);
    if (!refute(s, t, guard) || s->error) return false;
    proof_add_clause(s, &guard, 1);
    return !s->error;
}

enum { SIDE_LIMIT = 16, CELL_LIMIT = SIDE_LIMIT*SIDE_LIMIT };
typedef struct {
    bool excludes[CELL_LIMIT+1][CELL_LIMIT+1];
    Lit row[CELL_LIMIT][SIDE_LIMIT];
    unsigned count, width;
} Squares;

/* Use the first row only to propose column names. Check every column
   exclusion and every row before inferring anything. */
static bool collect_squares(Solver *s, Squares *c) {
    for (unsigned i = 0; i < s->num_clauses; ++i) {
        CRef cr = s->clauses[i];
        if (cr == INVALID_CLAUSE || clause_deleted(s->arena, cr)) return false;
        const Lit *ls = CLAUSE_LITS(s->arena, cr);
        unsigned n = CLAUSE_SIZE(s->arena, cr);
        if (n == 2 && sign(ls[0]) && sign(ls[1])) {
            Var a = var(ls[0]), b = var(ls[1]);
            c->excludes[a][b] = c->excludes[b][a] = true;
            continue;
        }
        if (n < 4 || n > SIDE_LIMIT || n*n != s->num_vars || c->count == CELL_LIMIT)
            return false;
        for (unsigned j = 0; j < n; ++j)
            if (sign(ls[j])) return false;
        c->width = n;
        memcpy(c->row[c->count++], ls, n*sizeof(Lit));
    }
    unsigned n = c->width;
    if (!n || c->count < n) return false;
    unsigned col[CELL_LIMIT+1];
    for (Var v = 1; v <= s->num_vars; ++v) {
        unsigned j = 0;
        while (j < n && v != var(c->row[0][j]) && !c->excludes[v][var(c->row[0][j])]) ++j;
        if (j == n) return false;
        col[v] = j;
        for (Var w = 1; w < v; ++w)
            if (col[w] == j && !c->excludes[v][w]) return false;
    }
    for (unsigned i = 0; i < c->count; ++i) {
        Lit sorted[SIDE_LIMIT] = {0};
        for (unsigned k = 0; k < n; ++k) {
            Lit l = c->row[i][k];
            unsigned j = col[var(l)];
            if (sorted[j]) return false;
            sorted[j] = l;
        }
        memcpy(c->row[i], sorted, n*sizeof(Lit));
    }
    return true;
}

/* Every disjoint set of n rows needs n entries from n mutually exclusive
   columns. Choosing two entries in any row would require n+1 entries. */
static void strengthen_squares(Solver *s, const Squares *c, Table *t) {
    bool used[CELL_LIMIT] = {false};
    unsigned n = c->width;
    uint64_t cost = (uint64_t)n*n*n*n;
    for (unsigned start = 0; start < c->count; ++start) {
        if (used[start]) continue;
        if (cost > s->opts.preprocess_budget || solver_budget_exhausted_now(s)) return;
        bool seen[CELL_LIMIT+1] = {false};
        unsigned chosen[SIDE_LIMIT], count = 0;
        for (unsigned i = start; i < c->count && count < n; ++i) {
            if (used[i]) continue;
            const Lit *row = c->row[i];
            unsigned j = 0;
            while (j < n && !seen[var(row[j])]) ++j;
            if (j < n) continue;
            for (j = 0; j < n; ++j) seen[var(row[j])] = true;
            chosen[count++] = i;
        }
        if (count != n) continue;
        s->work += (uint64_t)n*n*n*n;
        cost += (uint64_t)n*n*n*n;
        if (s->proof_file) {
            if (!s->proof_aux_next) s->proof_aux_next = s->proof_aux_base = s->num_vars+32768u;
            memset(t, 0, sizeof *t);
            t->cols = n;
            for (unsigned i = 0; i < n; ++i)
                memcpy(t->cell[i], c->row[chosen[i]], n*sizeof(Lit));
            if (!prove_square(s, t)) return;
        }
        for (unsigned i = 0; i < n; ++i) {
            used[chosen[i]] = true;
            const Lit *row = c->row[chosen[i]];
            for (unsigned j = 1; j < n; ++j)
                for (unsigned k = 0; k < j; ++k) {
                    Lit pair[] = {neg(row[j]), neg(row[k])};
                    proof_add_clause(s, pair, 2);
                    if (s->error || !solver_add_clause(s, pair, 2)) return;
                    ++s->stats.cover_exclusions;
                }
        }
    }
}

void solver_cover_squares(Solver *s) {
    if (s->num_vars > CELL_LIMIT || s->num_clauses < 64 || s->num_clauses > 4096 ||
        s->trail_size || s->has_solved || s->num_learnts || s->proof_aux_next ||
        s->lrat || s->proof_journal || solver_budget_exhausted_now(s)) return;
    Squares *c = calloc(1, sizeof *c);
    if (c && collect_squares(s, c)) {
        Table *t = s->proof_file ? malloc(sizeof *t) : NULL;
        bool internal = s->internal_add;
        s->internal_add = true;
        if (!s->proof_file || t) strengthen_squares(s, c, t);
        s->internal_add = internal;
        free(t);
    }
    free(c);
}

/* Two-stage choices. A primary row chooses a position a. This activates
   the secondary row at a, which must choose a slot h. Candidate alignment
   follows clause order, but every guard and every exclusion is checked.
   Each pair of primary rows must be unable to take the same slot, for
   every pair of first choices (including equal positions). */
enum { WIDTH = 192, GROUPS = 20, LAYER_LIMIT = 3072 };
typedef struct {
    unsigned rows, width, slots;
    Lit first[GROUPS][WIDTH], second[WIDTH][GROUPS], guard[WIDTH];
    Lit both[GROUPS][WIDTH][GROUPS];
    Lit choice[LAYER_LIMIT];
    unsigned visits;
    bool shared_slots;
} Layers;

/* Recognize a rectangular family of unconditional rows and one family
   of shorter clauses with at most one negative activation literal each. */
static bool shape(Solver *s, Layers *p) {
    for (unsigned i = 0; i < s->num_clauses; ++i) {
        CRef cr = s->clauses[i];
        if (cr == INVALID_CLAUSE || clause_deleted(s->arena, cr)) return false;
        unsigned n = CLAUSE_SIZE(s->arena, cr);
        if (n <= 2) continue;
        if (n > 64) return false;
        const Lit *l = CLAUSE_LITS(s->arena, cr);
        unsigned pos = 0;
        for (unsigned j = 0; j < n; ++j) pos += !sign(l[j]);
        if (pos == n && n > p->width) p->width = n;
    }
    if (!p->width) return false;
    unsigned count = 0;
    for (unsigned i = 0; i < s->num_clauses; ++i) {
        CRef cr = s->clauses[i];
        unsigned n = CLAUSE_SIZE(s->arena, cr);
        if (n <= 2) continue;
        const Lit *l = CLAUSE_LITS(s->arena, cr);
        Lit choices[WIDTH], guard = 0;
        unsigned pos = 0;
        for (unsigned j = 0; j < n; ++j) {
            if (sign(l[j])) guard = neg(l[j]);
            else choices[pos++] = l[j];
        }
        if (pos == p->width && pos == n) {
            if (p->rows == GROUPS) return false;
            memcpy(p->first[p->rows++], choices, n * sizeof(Lit));
        } else if (pos >= 2 && n-pos <= 1) {
            if (count == p->width || pos >= GROUPS || (count && pos != p->slots)) return false;
            p->slots = pos;
            p->guard[count] = guard;
            memcpy(p->second[count++], choices, pos * sizeof(Lit));
        }
    }
    return count == p->width && p->slots < p->rows;
}

static bool implies(Solver *s, Layers *p, Lit x, Lit y) {
    WatchList *ws = watch_list(s->watches, neg(x));
    if (s->opts.wide_matching) {
        if (ws->size > 16000000u - p->visits) return false;
        p->visits += ws->size;
    }
    for (unsigned i = 0; i < ws->size; ++i) {
        Watch w = ws->watches[i];
        if ((is_binary_watch(w) || is_arena_binary_watch(w)) && w.blocker == y) return true;
    }
    return false;
}

/* For signed, permuted rows, use implications from the first primary
   clause to identify each secondary guard and align the remaining rows.
   This only proposes a layout. The same witness checks still apply. */
static bool align_guards(Solver *s, Layers *p) {
    unsigned width = 0, count = 0;
    const Lit *shorter[WIDTH];
    for (unsigned i = 0; i < s->num_clauses; i++) {
        CRef cr = s->clauses[i];
        if (cr == INVALID_CLAUSE || clause_deleted(s->arena, cr)) return false;
        unsigned size = CLAUSE_SIZE(s->arena, cr);
        if (size > width) width = size;
    }
    if (width <= 5 || width > (s->opts.wide_matching ? WIDTH : 64)) return false;
    p->width = width;
    for (unsigned i = 0; i < s->num_clauses; i++) {
        CRef cr = s->clauses[i];
        unsigned size = CLAUSE_SIZE(s->arena, cr);
        if (size <= 4) continue;
        const Lit *l = CLAUSE_LITS(s->arena, cr);
        if (size == width) {
            if (p->rows == GROUPS) return false;
            memcpy(p->first[p->rows++], l, size * sizeof(Lit));
        } else {
            if (size > GROUPS || count == width || (count && size != p->slots+1)) return false;
            p->slots = size-1;
            shorter[count++] = l;
        }
    }
    /* A guard and three choices have the same length as the clauses
       forbidding shared slots. A ban contains two implied guards, a
       support row only one. Treat this as a filter, then verify every
       implication and every required pair in compatible_layers. */
    if (!count && p->rows > 3 && s->opts.wide_matching) {
        bool implied[2*LAYER_LIMIT] = {false};
        for (unsigned k = 0; k < width; ++k) {
            WatchList *ws = watch_list(s->watches, neg(p->first[0][k]));
            for (unsigned j = 0; j < ws->size; ++j) {
                Watch w = ws->watches[j];
                if (is_binary_watch(w) || is_arena_binary_watch(w)) implied[w.blocker] = true;
            }
        }
        for (unsigned i = 0; i < s->num_clauses; ++i) {
            if (!(i & 1023) && solver_budget_exhausted_now(s)) return false;
            CRef cr = s->clauses[i];
            if (CLAUSE_SIZE(s->arena, cr) != 4) continue;
            const Lit *l = CLAUSE_LITS(s->arena, cr);
            unsigned hits = 0;
            for (unsigned j = 0; j < 4; ++j) hits += implied[neg(l[j])];
            if (hits != 1) continue;
            if (count == width) return false;
            shorter[count++] = l;
        }
        p->slots = 3;
    }
    if (count != width || p->slots >= p->rows) return false;
    for (unsigned a = 0; a < width; a++) {
        if (solver_budget_exhausted_now(s)) return false;
        for (unsigned j = 0; j <= p->slots; j++) {
            Lit guard = neg(shorter[a][j]);
            unsigned k = a;
            while (k < width && !implies(s, p, p->first[0][k], guard)) k++;
            if (k == width) continue;
            p->guard[a] = guard;
            for (unsigned h = 0; h < p->slots; h++)
                p->second[a][h] = shorter[a][h + (h >= j)];
            break;
        }
        if (!p->guard[a]) return false;
        for (unsigned i = 0; i < p->rows; i++) {
            unsigned k = a;
            while (k < width && !implies(s, p, p->first[i][k], p->guard[a])) k++;
            if (k == width) return false;
            Lit tmp = p->first[i][a];
            p->first[i][a] = p->first[i][k];
            p->first[i][k] = tmp;
        }
    }
    return true;
}

/* Index a sufficient subset of the input implications. A pair can
   conflict directly, or force a literal whose opposite follows from the
   other pair. The index stores only one witness per pair. */
static bool compatible_layers(Solver *s, Layers *p) {
    unsigned n = s->num_vars + 1;
    if (n > LAYER_LIMIT) return false;
    if (!shape(s, p)) {
        memset(p, 0, sizeof *p);
        if (!align_guards(s, p)) return false;
    }
    for (unsigned i = 0; i < p->rows; i++)
        for (unsigned a = 0; a < p->width; a++) {
            Lit x = p->first[i][a];
            if (p->choice[var(x)]) return false;
            p->choice[var(x)] = x;
        }
    unsigned secondary[LAYER_LIMIT] = {0};
    for (unsigned a = 0; a < p->width; a++) {
        if (p->guard[a])
            for (unsigned i = 0; i < p->rows; i++)
                if (!implies(s, p, p->first[i][a], p->guard[a])) return false;
        for (unsigned h = 0; h < p->slots; h++) {
            Var v = var(p->second[a][h]);
            if (p->choice[v]) return false;
            p->choice[v] = p->second[a][h];
            secondary[v] = a+1;
        }
    }
    Lit *pair = calloc((size_t)n*n, sizeof *pair);
    if (!pair) { s->error = true; return false; }
    /* Pair entries are implied literals, zero for unknown, or a sentinel
       for a direct exclusion or one conditional on both row guards. */
    const Lit conflict = 1, guarded = UINT32_MAX;
    bool ok = false;
    for (unsigned i = 0; i < s->num_clauses; i++) {
        if (!(i & 1023) && solver_budget_exhausted_now(s)) goto done;
        CRef cr = s->clauses[i];
        unsigned size = CLAUSE_SIZE(s->arena, cr);
        if (size < 2 || size > 4) continue;
        const Lit *l = CLAUSE_LITS(s->arena, cr);
        for (unsigned a = 0; a < size; a++) for (unsigned b = a+1; b < size; b++) {
            Var x = var(l[a]), y = var(l[b]);
            if (p->choice[x] != neg(l[a]) || p->choice[y] != neg(l[b])) continue;
            Lit result = conflict;
            if (size == 3) result = l[3-a-b];
            if (size == 4) {
                /* The remaining two literals must be the negative guards
                   for these specific secondary choices. */
                if (!secondary[x] || !secondary[y]) continue;
                Lit g = p->guard[secondary[x]-1], f = p->guard[secondary[y]-1];
                if (!g || !f) continue;
                Lit other[2];
                unsigned k = 0;
                for (unsigned j = 0; j < 4; j++)
                    if (j != a && j != b) other[k++] = neg(l[j]);
                if (!((g == other[0] && f == other[1]) ||
                      (f == other[0] && g == other[1]))) continue;
                /* Conditional exclusions must never certify a primary pair. */
                result = guarded;
            }
            if (pair[x*n+y] != conflict) pair[x*n+y] = pair[y*n+x] = result;
        }
    }
    /* Align guarded columns to the first row using explicit exclusions. */
    for (unsigned a = 1; a < p->width; a++) if (p->guard[a]) {
        for (unsigned h = 0; h < p->slots; h++) {
            Var v = var(p->second[0][h]);
            for (unsigned k = h; k < p->slots; k++) {
                Var w = var(p->second[a][k]);
                if (pair[v*n+w] != guarded) continue;
                Lit tmp = p->second[a][h];
                p->second[a][h] = p->second[a][k];
                p->second[a][k] = tmp;
                break;
            }
        }
    }
    /* If slot exclusions are independent of the primary row, their
       proofs can be shared across all row pairs. */
    p->shared_slots = true;
    for (unsigned a = 0; a < p->width; a++) {
        if (!p->guard[a]) p->shared_slots = false;
        for (unsigned b = 0; b < a; b++)
            for (unsigned h = 0; h < p->slots; h++) {
                Var v = var(p->second[a][h]), w = var(p->second[b][h]);
                Lit z = pair[v*n+w];
                if (z != conflict && z != guarded) p->shared_slots = false;
            }
    }
    /* Avoid quadratic proof expansion for wide, unshared slots. */
    if (p->width > 64 && !p->shared_slots) goto done;
    for (unsigned i = 0; i < p->rows; i++) for (unsigned j = 0; j < i; j++) {
        if (solver_budget_exhausted_now(s)) goto done;
        for (unsigned a = 0; a < p->width; a++) for (unsigned b = 0; b < p->width; b++) {
            Var x = var(p->first[i][a]), y = var(p->first[j][b]);
            Lit u = pair[x*n+y];
            if (u == conflict) continue;
            for (unsigned h = 0; h < p->slots; h++) {
                Var v = var(p->second[a][h]), w = var(p->second[b][h]);
                Lit z = pair[v*n+w];
                if (z != conflict && z != guarded && (!z || u != neg(z))) goto done;
            }
        }
    }
    ok = true;
done:
    free(pair);
    return ok;
}

/* Introduce both[i,a,h] <-> first[i,a] AND second[a,h], then cell[i,h]
   as the disjunction over a. Only the definitions require RAT steps. */
static bool project(Solver *s, Layers *p, Table *t) {
    t->rows = p->rows;
    t->cols = p->slots;
    memset(t->cell, 0, sizeof t->cell);
    Lit active[WIDTH][GROUPS];
    if (p->shared_slots) {
        for (unsigned a = 0; a < p->width; a++) {
            if (solver_budget_exhausted_now(s)) return false;
            for (unsigned h = 0; h < p->slots; h++) {
                active[a][h] = redirect(s, 0, p->guard[a], p->second[a][h]);
                for (unsigned b = 0; b < a; b++)
                    exclude(s, active[a][h], active[b][h]);
            }
        }
    }
    for (unsigned i = 0; i < p->rows; i++) {
        if (solver_budget_exhausted_now(s)) return false;
        for (unsigned h = 0; h < p->slots; h++) {
            Lit group[WIDTH+1];
            Lit y = t->cell[i][h] = mkLit(s->proof_aux_next++, false);
            group[0] = neg(y);
            for (unsigned a = 0; a < p->width; a++) {
                Lit v = redirect(s, 0, p->first[i][a], p->second[a][h]);
                group[a+1] = p->both[i][a][h] = v;
                if (p->shared_slots) {
                    Lit link[] = {neg(v), active[a][h]};
                    proof_add_clause(s, link, 2);
                }
                Lit forward[] = {y, neg(v)};
                proof_add_clause(s, forward, 2);
            }
            proof_add_clause(s, group, p->width+1);
        }
        for (unsigned a = 0; a < p->width; a++) {
            Lit row[GROUPS+1];
            memcpy(row, t->cell[i], p->slots * sizeof(Lit));
            row[p->slots] = neg(p->first[i][a]);
            proof_add_clause(s, row, p->slots+1);
        }
        proof_add_clause(s, t->cell[i], p->slots);
        for (unsigned j = 0; j < i; j++) {
            for (unsigned h = 0; h < p->slots; h++) {
                if (solver_budget_exhausted_now(s)) return false;
                for (unsigned a = 0; a < p->width; a++) {
                    Lit v = p->both[i][a][h];
                    if (!p->shared_slots)
                        for (unsigned b = 0; b < p->width; b++)
                            exclude(s, v, p->both[j][b][h]);
                    exclude(s, v, t->cell[j][h]);
                }
                exclude(s, t->cell[i][h], t->cell[j][h]);
            }
        }
    }
    return true;
}

bool solver_matching_conflict(Solver *s) {
    bool wide = s->opts.wide_matching && s->num_vars < LAYER_LIMIT;
    if (s->num_vars > 65536 || s->num_clauses > (wide ? 100000u : 32000u) || s->num_clauses < 64 ||
        s->has_solved || s->proof_aux_next || s->num_learnts) return false;
    Matching *m = calloc(1, sizeof *m);
    if (!m) { s->error = true; return false; }
    bool found = s->num_clauses <= 32000 && collect(s, m) && (partition(s, m, false) ||
        (!s->interrupted && !s->error && partition(s, m, true)));
    Layers *layers = NULL;
    if (!found && !s->error && !s->interrupted && (wide || s->num_vars < 1024)) {
        layers = calloc(1, sizeof *layers);
        if (!layers) s->error = true;
    }
    bool layered = layers && compatible_layers(s, layers);
    found |= layered;
    if (layered) s->stats.matching_width = layers->width;
    if (found && s->proof_file) {
        /* Terminal proof only. Even ROWS cubed fresh variables fit. */
        s->proof_aux_next = s->num_vars + 1;
        found = (!layered || project(s, layers, &m->table)) && refute(s, &m->table, 0);
    }
    free(layers);
    free(m);
    return found;
}
