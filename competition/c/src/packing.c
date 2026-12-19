/* Model-only packing search. Positive clauses are board cells. An implication
   joins two parts of a placement. Cross-cell exclusions identify resources
   that can be spent at most once. Both contractions may overconstrain an
   arbitrary CNF, so only a checked solution can leave this heuristic. */
#include "../include/solver.h"

#if defined(__SIZEOF_INT128__)
typedef __uint128_t Mask;
#else
typedef uint64_t Mask;
#endif

enum { SIDE = sizeof(Mask)*8, OPTIONS = SIDE*SIDE, CACHE = 1<<19, VISITS = 100000000 };

typedef struct {
    Mask cells, resources;
    unsigned size;
    bool invalid, selected;
} Placement;

typedef struct {
    struct { Mask todo, used; } failed[CACHE];
    Solver *solver;
    unsigned rows, visits, limit;
    unsigned width[SIDE], row[OPTIONS+1], column[OPTIONS+1];
    Var parts[OPTIONS+1], resources[OPTIONS+1];
    Placement placement[OPTIONS+1];
    Var choices[SIDE][SIDE];
    bool model[OPTIONS+1];
} Packing;

static Var find_root(Var *parent, Var x) {
    while (x != parent[x]) {
        parent[x] = parent[parent[x]];
        x = parent[x];
    }
    return x;
}

static void merge(Var *parent, Var a, Var b) {
    a = find_root(parent, a);
    b = find_root(parent, b);
    if (a != b) parent[MAX(a, b)] = MIN(a, b);
}

static bool recognize(Packing *p) {
    Solver *s = p->solver;
    for (Var v = 1; v <= s->num_vars; ++v)
        p->parts[v] = p->resources[v] = v;
    size_t check = 0;
    unsigned joins = 0;
    for (size_t i = 0; i < s->input_size;) {
        size_t begin = i;
        if (i >= check) {
            if (solver_budget_exhausted_now(s)) return false;
            check = i+4096;
        }
        while (s->input[i]) if (++i-begin > SIDE) return false;
        size_t width = i++-begin;
        if (!width) return false;
        Lit a = s->input[begin], b = s->input[begin+1];
        if (width == 1) continue;
        if (width == 2 && sign(a) != sign(b)) {
            merge(p->parts, var(a), var(b));
            ++joins;
        } else if (!sign(a)) {
            if (p->rows == SIDE) return false;
            ++p->rows;
            for (size_t j = begin; j < begin+width; ++j) {
                Lit l = s->input[j];
                if (sign(l) || p->row[var(l)]) return false;
                p->row[var(l)] = p->rows;
            }
        } else if (width != 2 || !sign(b)) return false;
    }
    if (!joins || !p->rows) return false;
    for (Var v = 1; v <= s->num_vars; ++v)
        if (!p->row[v]) return false;
    check = 0;
    for (size_t i = 0; i < s->input_size;) {
        if (i >= check) {
            if (solver_budget_exhausted_now(s)) return false;
            check = i+4096;
        }
        Lit a = s->input[i++], b = s->input[i];
        if (sign(a) && b && sign(b) && p->row[var(a)] != p->row[var(b)])
            merge(p->resources, var(a), var(b));
        while (s->input[i++]) {}
    }
    unsigned columns = 0;
    for (Var v = 1; v <= s->num_vars; ++v) {
        Var root = find_root(p->parts, v), key = find_root(p->resources, v);
        if (!p->column[key]) {
            if (columns == SIDE) return false;
            p->column[key] = ++columns;
        }
        Placement *t = p->placement+root;
        Mask row = (Mask)1 << (p->row[v]-1), col = (Mask)1 << (p->column[key]-1);
        if ((t->cells & row) || (t->resources & col) || s->values[v] == FALSE)
            t->invalid = true;
        t->cells |= row;
        t->resources |= col;
        ++t->size;
    }
    for (Var v = 1; v <= s->num_vars; ++v) {
        Var x = find_root(p->parts, v);
        if (p->placement[x].invalid) continue;
        unsigned row = p->row[v]-1;
        /* The first uncovered cell can only start a new placement. */
        if (p->placement[x].cells & (((Mask)1 << row)-1)) continue;
        unsigned j = p->width[row]++;
        /* Large pieces first. Keep equivalent footprints together so we
           can skip permutations of interchangeable pieces and filler. */
        while (j) {
            Var y = p->choices[row][j-1];
            Placement a = p->placement[x], b = p->placement[y];
            if (b.size > a.size || (b.size == a.size && b.cells <= a.cells)) break;
            p->choices[row][j--] = y;
        }
        p->choices[row][j] = x;
    }
    return true;
}

static bool place(Packing *p, Mask todo, Mask used) {
    if (!todo) return true;
    ++p->solver->stats.packing_nodes;
    if (p->visits >= p->limit || solver_budget_exhausted(p->solver)) return false;
    Mask key = (todo ^ (used * 0x9e3779b97f4a7c15ULL));
    uint64_t bits = key ^ (key >> (SIDE/2));
    unsigned slot = (bits * 0x9e3779b97f4a7c15ULL) >> 45;
    if (p->failed[slot].todo == todo && p->failed[slot].used == used) return false;
    unsigned row = 0;
    while (!((todo >> row) & 1)) ++row;
    Mask last = 0;
    for (unsigned j = 0; j < p->width[row]; ++j) {
        if (++p->visits >= p->limit) return false;
        Placement *t = p->placement+p->choices[row][j];
        if ((t->cells & todo) != t->cells || (t->resources & used) || last == t->cells)
            continue;
        last = t->cells;
        if (place(p, todo ^ t->cells, used | t->resources)) {
            t->selected = true;
            return true;
        }
        if (p->visits >= p->limit || p->solver->interrupted || p->solver->error) return false;
    }
    p->failed[slot].todo = todo;
    p->failed[slot].used = used;
    return false;
}

static void reverse_footprints(Packing *p) {
    /* Keep larger pieces first. Reverse only the order of footprints
       within a size class, preserving the order of equal footprints. */
    for (unsigned row = 0; row < p->rows; ++row) {
        Var *a = p->choices[row];
        for (unsigned j = 1; j < p->width[row]; ++j) {
            Var x = a[j];
            Placement *t = p->placement+x;
            unsigned k = j;
            while (k) {
                Placement *prev = p->placement+a[k-1];
                if (prev->size != t->size || prev->cells >= t->cells) break;
                a[k] = a[k-1];
                --k;
            }
            a[k] = x;
        }
    }
}

/* Restart with a different traversal. Only cache completely explored
   subtrees, so a cutoff cannot block a later visit. */
static bool search(Packing *p) {
    uint32_t seed = p->solver->random_state;
    for (unsigned pass = 0; p->limit < VISITS; ++pass) {
        bool reverse = p->solver->opts.packing_sweep && pass == 1;
        p->limit += (!pass || reverse ? 2u : 1u) * (VISITS/5);
        if (reverse) reverse_footprints(p);
        if (place(p, ~(Mask)0 >> (SIDE-p->rows), 0)) return true;
        if (p->visits < p->limit || solver_budget_exhausted_now(p->solver)) break;
        if (p->limit == VISITS) break;
        if (!pass && p->solver->opts.packing_sweep) continue;
        for (unsigned row = 0; row < p->rows; ++row) {
            Var *a = p->choices[row];
            for (unsigned j = p->width[row]; j > 1; --j) {
                unsigned k = bsat_random(&seed) % j;
                Var v = a[k]; a[k] = a[j-1]; a[j-1] = v;
            }
        }
    }
    return false;
}

bool solver_packing(Solver *s) {
    if (!s->num_vars || s->num_vars > OPTIONS || !s->input_size ||
        s->input_size > 10000000 || solver_budget_exhausted_now(s)) return false;
    Packing *p = calloc(1, sizeof *p);
    if (!p) return false;
    p->solver = s;
    bool found = false;
    if (recognize(p) && search(p)) {
        for (Var v = 1; v <= s->num_vars; ++v)
            p->model[v] = p->placement[find_root(p->parts, v)].selected;
        found = solver_try_model(s, p->model);
    }
    free(p);
    return found;
}
