/* Bounded search over positive supports and binary exclusions.
 *
 * A clause (!g | a | b | ...) requires a choice when g is true.
 * With (g | x), the weaker row (x | a | b | ...) is unconditional.
 * With (!x | g), choosing x activates the row. Ignoring other constraints
 * is sound for refutation only. Validate surviving choices on the input.
 */
#include "../include/solver.h"
#include "../include/local_search.h"

enum { LIMIT = 512, WORDS = LIMIT/64, DEPTH = 64 };
typedef struct { uint64_t w[WORDS]; } Bits;
typedef struct {
    Bits available, required, covered;
} State;
typedef struct {
    Solver *s;
    bool emit;
    unsigned cols, rows;
    Var variable[LIMIT];
    unsigned index[2*LIMIT+1], row[2*LIMIT+1];
    Bits choices[LIMIT], covers[LIMIT], activates[LIMIT], bans[LIMIT];
    Lit path[DEPTH+1];
    Var selected[LIMIT];
    bool model;
} Supports;

static void insert(Bits *b, unsigned i) {
    b->w[i/64] |= UINT64_C(1) << (i%64);
}

static void select_option(Supports *p, State *st, unsigned v) {
    for (unsigned j = 0; j < WORDS; ++j) {
        st->available.w[j] &= ~p->bans[v].w[j];
        st->covered.w[j] |= p->covers[v].w[j];
        st->required.w[j] = (st->required.w[j] | p->activates[v].w[j]) & ~st->covered.w[j];
    }
}

/* Use one support clause per guard. Primary variables and guards must
   be disjoint. A missing definition is harmless: no row is inferred. */
static bool extract(Supports *p, State *st) {
    Solver *s = p->s;
    for (unsigned i = 0; i < s->num_clauses; ++i) {
        if (!(i & 1023) && solver_budget_exhausted_now(s)) return false;
        CRef cr = s->clauses[i];
        if (cr == INVALID_CLAUSE || clause_deleted(s->arena, cr)) return false;
        unsigned n = CLAUSE_SIZE(s->arena, cr);
        if (n < 3) continue;
        if (n > LIMIT+1) return false;
        const Lit *l = CLAUSE_LITS(s->arena, cr);
        unsigned negatives = 0;
        for (unsigned j = 0; j < n; j++) {
            if (sign(l[j])) negatives++;
            else p->index[var(l[j])] = 1;
        }
        if (negatives != 1) return false;
    }
    for (Var v = 1; v <= s->num_vars; v++) {
        if (!p->index[v]) continue;
        if (p->cols == LIMIT) return false;
        p->variable[p->cols] = v;
        insert(&p->bans[p->cols], p->cols);
        if (s->values[v] == UNDEF) insert(&st->available, p->cols);
        p->index[v] = ++p->cols;
    }
    if (!p->cols) return false;
    for (unsigned i = 0; i < s->num_clauses; ++i) {
        CRef cr = s->clauses[i];
        unsigned n = CLAUSE_SIZE(s->arena, cr);
        if (n < 2) continue;
        const Lit *l = CLAUSE_LITS(s->arena, cr);
        Var g = 0;
        for (unsigned j = 0; j < n; ++j)
            if (sign(l[j]) && !p->index[var(l[j])]) g = var(l[j]);
        if (!g || p->row[g]) continue;
        if (n == 2 && (sign(l[0]) == sign(l[1]) || (!p->index[var(l[0])] && !p->index[var(l[1])]))) continue;
        if (p->rows == LIMIT) return false;
        unsigned r = p->rows++;
        p->row[g] = r+1;
        if (s->values[g] == TRUE) insert(&st->required, r);
        for (unsigned j = 0; j < n; ++j) if (!sign(l[j])) {
            unsigned v = p->index[var(l[j])]-1;
            insert(&p->choices[r], v);
            insert(&p->covers[v], r);
        }
    }
    if (!p->rows) return false;
    unsigned exclusions = 0;
    for (unsigned i = 0; i < s->num_clauses; ++i) {
        CRef cr = s->clauses[i];
        if (CLAUSE_SIZE(s->arena, cr) != 2) continue;
        const Lit *l = CLAUSE_LITS(s->arena, cr);
        for (unsigned k = 0; k < 2; k++) {
            Lit x = l[k], y = l[1-k];
            if (!p->index[var(x)]) continue;
            unsigned v = p->index[var(x)]-1;
            if (sign(x) && sign(y) && p->index[var(y)]) {
                insert(&p->bans[v], p->index[var(y)]-1);
                exclusions++;
            }
            if (sign(y) || !p->row[var(y)]) continue;
            unsigned r = p->row[var(y)]-1;
            if (sign(x)) insert(&p->activates[v], r);
            else {
                insert(&st->required, r);
                insert(&p->choices[r], v);
                insert(&p->covers[v], r);
            }
        }
    }
    if (exclusions < 4*p->cols) return false;
    for (unsigned v = 0; v < p->cols; v++)
        if (s->values[p->variable[v]] == TRUE) select_option(p, st, v);
    return true;
}

/* Construct a candidate on the first complete branch of the projection.
 * Include forced choices as well as decisions. Guards default to false
 * unless a binary clause requires them. Any omitted constraint can still
 * reject the candidate, in which case CDCL receives the untouched query. */
static bool try_support_model(Supports *p, unsigned count) {
    Solver *s = p->s;
    bool model[2 * LIMIT + 1] = {false};
    for (Var v = 1; v <= s->num_vars; ++v) model[v] = s->values[v] == TRUE;
    for (unsigned i = 0; i < count; ++i) model[p->selected[i]] = true;
    for (unsigned i = 0; i < s->num_clauses; ++i) {
        if (!(i & 1023) && solver_budget_exhausted_now(s)) return false;
        CRef cr = s->clauses[i];
        if (CLAUSE_SIZE(s->arena, cr) != 2) continue;
        const Lit *l = CLAUSE_LITS(s->arena, cr);
        for (unsigned k = 0; k < 2; ++k) {
            Lit x = l[k], g = l[1 - k];
            if (p->index[var(x)] && !sign(g) && p->row[var(g)] &&
                model[var(x)] == sign(x)) model[var(g)] = true;
        }
    }
    return solver_try_model(s, model);
}

static bool search(Supports *p, State st, unsigned depth, unsigned count) {
    Bits children = {0};
    Solver *s = p->s;
    for (;;) {
        if (s->stats.support_nodes >= s->opts.support_budget) return false;
        if (!(s->stats.support_nodes++ & 1023) && solver_budget_exhausted_now(s)) return false;
        unsigned best = LIMIT+1, pivot = 0;
        for (unsigned k = 0; k < WORDS; k++) {
            for (uint64_t todo = st.required.w[k]; todo; todo &= todo-1) {
                unsigned r = 64*k + __builtin_ctzll(todo);
                unsigned size = 0;
                for (unsigned j = 0; j < WORDS; ++j)
                    size += __builtin_popcountll(st.available.w[j] & p->choices[r].w[j]);
                if (!size) goto conflict;
                if (size < best) { best = size; pivot = r; }
            }
        }
        if (best == LIMIT+1) {
            if (!p->emit) p->model = try_support_model(p, count);
            return false;
        }
        if (depth >= DEPTH || count >= LIMIT) return false;
        /* A forced choice follows by propagation. Only branching choices
           need to be included in the blocking clause for this prefix. */
        for (unsigned j = 0; j < WORDS; j++) {
            uint64_t todo = st.available.w[j] & p->choices[pivot].w[j];
            for (; todo; todo &= todo-1) {
                unsigned v = 64*j + __builtin_ctzll(todo);
                st.available.w[j] &= ~(UINT64_C(1) << (v%64));
                p->selected[count] = p->variable[v];
                if (--best == 0) {
                    ++count;
                    select_option(p, &st, v);
                    break;
                }
                State child = st;
                select_option(p, &child, v);
                p->path[depth] = mkLit(p->variable[v], true);
                if (!search(p, child, depth+1, count+1)) return false;
                if (p->emit) insert(&children, v);
            }
            if (!best) break; /* The last alternative is now forced. */
        }
    }
conflict:
    if (p->emit && depth) {
        /* Prior siblings are excluded under this prefix. Once the parent
           clause is available its child clauses can be dropped. */
        proof_add_clause(s, p->path, depth);
        for (unsigned j = 0; j < WORDS; j++)
            for (uint64_t todo = children.w[j]; todo; todo &= todo-1) {
                unsigned v = 64*j + __builtin_ctzll(todo);
                p->path[depth] = mkLit(p->variable[v], true);
                proof_delete_clause(s, p->path, depth+1);
            }
    }
    return !s->error;
}

/* Disjoint signed rows need no guards. A model must satisfy at least one
 * literal in each row, and no two selected literals can violate a binary
 * clause. Ignore binaries outside this projection, including within a row. */
enum { ROWS = 64, WIDTH = 64, OPTIONS = ROWS * WIDTH };
typedef struct {
    Solver *s;
    bool emit;
    unsigned count, degree[ROWS];
    unsigned row[2 * OPTIONS + 2], index[2 * OPTIONS + 2];
    Lit choices[ROWS][WIDTH], path[ROWS], selected[ROWS];
    bool complete;
    uint64_t compatible[OPTIONS + 1][ROWS];
} Rows;

static bool extract_rows(Rows *p, uint64_t *available) {
    Solver *s = p->s;
    unsigned total = 0;
    for (size_t i = 0; i < s->input_size; ) {
        if (!(i & 1023) && solver_budget_exhausted_now(s)) return false;
        size_t first = i;
        while (s->input[i]) ++i;
        size_t width = i++ - first;
        if (width == 2) continue;
        if (width < 3 || width > WIDTH || p->count == ROWS) return false;
        unsigned row = p->count++;
        available[row] = UINT64_MAX >> (WIDTH - width);
        for (unsigned k = 0; k < width; ++k) {
            Lit x = s->input[first + k];
            if (p->row[x] || p->row[neg(x)]) return false;
            p->row[x] = row + 1;
            p->index[x] = k;
            p->choices[row][k] = x;
            ++total;
        }
    }
    if (p->count < 2) return false;
    for (unsigned i = 0; i < p->count; ++i)
        for (uint64_t m = available[i]; m; m &= m - 1) {
            Var v = var(p->choices[i][__builtin_ctzll(m)]);
            memset(p->compatible[v], 255, p->count * sizeof(uint64_t));
        }
    unsigned edges = 0;
    for (size_t i = 0; i < s->input_size; ) {
        if (!(i & 1023) && solver_budget_exhausted_now(s)) return false;
        size_t first = i;
        while (s->input[i]) ++i;
        if (i++ - first != 2) continue;
        Lit x = neg(s->input[first]), y = neg(s->input[first + 1]);
        if (!p->row[x] || !p->row[y] || p->row[x] == p->row[y]) continue;
        unsigned a = p->row[x] - 1, b = p->row[y] - 1;
        uint64_t bit = UINT64_C(1) << p->index[y];
        if (!(p->compatible[var(x)][b] & bit)) continue;
        p->compatible[var(x)][b] &= ~bit;
        p->compatible[var(y)][a] &= ~(UINT64_C(1) << p->index[x]);
        ++p->degree[a];
        ++p->degree[b];
        ++edges;
    }
    return edges >= total;
}

/* Zero denotes an already satisfied row. Reject a choice immediately if
 * intersecting its compatibility masks empties any outstanding row. */
static bool search_rows(Rows *p, const uint64_t *available, unsigned depth) {
    Solver *s = p->s;
    if (s->stats.support_nodes >= s->opts.support_budget) return false;
    if (!(s->stats.support_nodes++ & 1023) && solver_budget_exhausted_now(s)) return false;
    unsigned pivot = ROWS, best = WIDTH + 1;
    for (unsigned i = 0; i < p->count; ++i) {
        if (!available[i]) continue;
        unsigned size = (unsigned)__builtin_popcountll(available[i]);
        if (size < best || (size == best && p->degree[i] > p->degree[pivot])) {
            best = size;
            pivot = i;
        }
    }
    if (pivot == ROWS) {
        p->complete = s->opts.support_model && !p->emit;
        return false;
    }
    uint64_t children = 0;
    bool derived = false;
    for (uint64_t todo = available[pivot]; todo; todo &= todo - 1) {
        unsigned k = (unsigned)__builtin_ctzll(todo);
        Lit x = p->choices[pivot][k];
        const uint64_t *mask = p->compatible[var(x)];
        uint64_t next[ROWS];
        unsigned i = 0;
        for (; i < p->count; ++i) {
            next[i] = available[i] & mask[i];
            if (available[i] && !next[i]) break;
        }
        /* Each previous sibling is excluded by a blocking clause under
         * this prefix, so the final alternative follows by propagation.
         * Keep its ancestors until the entire prefix has been refuted. */
        bool branch = (todo & (todo - 1)) != 0;
        if (branch) p->path[depth] = neg(x);
        if (i == p->count) {
            next[pivot] = 0;
            if (!search_rows(p, next, depth + branch)) {
                /* Forced last siblings are absent from the proof path.
                 * Recover all choices while unwinding a complete leaf. */
                if (p->complete) p->selected[pivot] = x;
                return false;
            }
            derived = !branch;  /* The last child proves this same prefix. */
        } else if (branch && p->emit) {
            proof_add_clause(s, p->path, depth + 1);
            if (s->error) return false;
        }
        if (p->emit && branch) children |= UINT64_C(1) << k;
    }
    if (p->emit && depth) {
        if (!derived) proof_add_clause(s, p->path, depth);
        while (children) {
            unsigned k = (unsigned)__builtin_ctzll(children);
            p->path[depth] = neg(p->choices[pivot][k]);
            proof_delete_clause(s, p->path, depth + 1);
            children &= children - 1;
        }
    }
    return !s->error;
}

/* Before enumerating disjoint supports, look for a direct pigeonhole
 * contradiction in their existing compatibility masks. The first row
 * names the columns. Each subsequent row must map injectively, and
 * every entry in a column must exclude all its predecessors. */
static bool row_shortage(Rows *p, const uint64_t *available) {
    Solver *s = p->s;
    unsigned width = (unsigned)__builtin_popcountll(available[0]);
    if (width >= p->count || (s->proof_file && s->input_clauses < 64)) return false;
    Lit cells[WIDTH][ROWS] = {{0}};
    const Lit *columns[WIDTH];
    for (unsigned j = 0; j < width; ++j) {
        cells[j][0] = p->choices[0][j];
        columns[j] = cells[j];
    }
    for (unsigned i = 1; i <= width; ++i) {
        if (solver_budget_exhausted_now(s)) return false;
        uint64_t remaining = available[i];
        for (unsigned j = 0; j < width && remaining; ++j) {
            uint64_t options = remaining & ~p->compatible[var(cells[j][0])][i];
            for (unsigned k = 1; options && k < i; ++k) {
                Lit prior = cells[j][k];
                if (prior) options &= ~p->compatible[var(prior)][i];
            }
            if (!options) continue;
            unsigned bit = (unsigned)__builtin_ctzll(options);
            cells[j][i] = p->choices[i][bit];
            remaining &= ~(UINT64_C(1) << bit);
        }
        if (remaining) return false;
    }
    if (s->proof_file) {
        if (!s->proof_aux_next) s->proof_aux_next = s->num_vars + 1;
        if (!solver_emit_matching_proof(s, width, columns)) return false;
    }
    s->stats.color_core = width;
    return true;
}

/* Exactly one true literal per disjoint row is a candidate only.
 * Other binaries and variables outside the projection still matter. */
static bool try_row_model(Rows *p, const uint64_t *available) {
    bool model[OPTIONS + 1] = {false};
    for (unsigned i = 0; i < p->count; ++i)
        for (uint64_t m = available[i]; m; m &= m - 1) {
            Lit x = p->choices[i][__builtin_ctzll(m)];
            model[var(x)] = (x == p->selected[i]) != sign(x);
        }
    return solver_try_model(p->s, model);
}

static lbool disjoint_rows(Solver *s) {
    if (s->num_vars > OPTIONS || s->input_size > 400000 || s->input_clauses < 4)
        return UNDEF;
    Rows *p = calloc(1, sizeof *p);
    if (!p) { s->error = true; return UNDEF; }
    p->s = s;
    uint64_t available[ROWS];
    uint64_t start = s->stats.support_nodes;
    bool extracted = extract_rows(p, available);
    if (extracted && s->opts.auto_symmetry && s->opts.sym && s->opts.inprocess &&
        !s->opts.factor && !s->opts.local_search && row_shortage(p, available)) {
        free(p);
        return FALSE;
    }
    bool conflict = extracted && !s->error && !s->interrupted && search_rows(p, available, 0);
    bool found = p->complete && !s->error && !s->interrupted && try_row_model(p, available);
    if (found) s->stats.support_model_found = true;
    /* A partial tree can leave blocking clauses in the checker that are
     * absent from CDCL. In particular a later RAT step can then fail.
     * Replay only a complete refutation, charging the node limit once. */
    if (conflict && s->proof_file) {
        p->emit = true;
        s->stats.support_nodes = start;
        conflict = search_rows(p, available, 0);
        if (!conflict && !s->interrupted) s->error = true;
    }
    free(p);
    return found ? TRUE : conflict ? FALSE : UNDEF;
}

lbool solver_support_search(Solver *s) {
    if (s->has_solved || s->num_learnts) return UNDEF;
    if (!s->trail_size) return disjoint_rows(s);
    if (s->num_vars > 2*LIMIT || s->num_clauses > 65536 ||
        s->num_clauses < 64) return UNDEF;
    Supports *p = calloc(1, sizeof *p);
    if (!p) { s->error = true; return UNDEF; }
    p->s = s;
    State st = {0};
    uint64_t start = s->stats.support_nodes;
    bool conflict = extract(p, &st) && search(p, st, 0, 0);
    if (conflict && s->proof_file) {
        p->emit = true;
        s->stats.support_nodes = start;
        conflict = search(p, st, 0, 0);
        if (!conflict && !s->interrupted) s->error = true;
    }
    bool found = p->model;
    free(p);
    return conflict ? FALSE : found ? TRUE : UNDEF;
}
