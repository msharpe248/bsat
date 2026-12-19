/* Model search for positive cover clauses with mutually exclusive choices.
 * Each column in the positive clauses suggests one group. Grouping is only
 * a heuristic. Every assignment must satisfy the full original formula. */
#include "../include/solver.h"
#include "../include/local_search.h"
#include <string.h>

enum { VARIABLES = 4096, GROUPS = 96, COVERS = 2048, DEGREE = 64 };

typedef struct {
    unsigned width, rows, count[COVERS], weight[COVERS];
    Var choice[COVERS][GROUPS], pick[GROUPS];
    unsigned group[VARIABLES+1], degree[VARIABLES+1];
    uint16_t incident[VARIABLES+1][DEGREE];
    bool model[VARIABLES+1];
} Cover;

static bool extract(Solver *s, Cover *c) {
    unsigned exclusions = 0;
    for (size_t i = 0; i < s->input_size;) {
        if (solver_budget_exhausted(s)) return false;
        const Lit *lits = s->input+i;
        unsigned n = 0;
        while (s->input[i++]) if (++n > GROUPS) return false;
        if (n == 2 && sign(lits[0]) && sign(lits[1])) {
            exclusions++;
            continue;
        }
        if (n < 4 || c->rows == COVERS || (c->width && c->width != n)) return false;
        c->width = n;
        for (unsigned j = 0; j < n; ++j) {
            Var v = var(lits[j]);
            if (sign(lits[j]) || c->degree[v] == DEGREE ||
                (c->degree[v] && c->group[v] != j)) return false;
            c->group[v] = j;
            c->incident[v][c->degree[v]++] = c->rows;
            c->choice[c->rows][j] = v;
        }
        ++c->rows;
    }
    return c->rows && exclusions;
}

static void replace(Cover *c, unsigned j, Var v) {
    Var old = c->pick[j];
    for (unsigned i = 0; i < c->degree[old]; ++i) --c->count[c->incident[old][i]];
    for (unsigned i = 0; i < c->degree[v]; ++i) ++c->count[c->incident[v][i]];
    c->pick[j] = v;
}

static int cost(const Cover *c, Var v, unsigned target) {
    int sum = 0;
    for (unsigned i = 0; i < c->degree[v]; ++i) {
        unsigned row = c->incident[v][i];
        if (c->count[row] == target) sum += c->weight[row];
    }
    return sum;
}

static bool repair(Solver *s, Cover *c) {
    uint32_t seed = s->random_state;
    for (unsigned trial = 0; trial < 4; ++trial) {
        unsigned tabu[GROUPS] = {0};
        for (unsigned i = 0; i < c->rows; ++i) c->weight[i] = 1;
        for (unsigned j = 0; j < c->width; ++j)
            replace(c, j, c->choice[bsat_random(&seed) % c->rows][j]);
        for (unsigned step = 1; step <= 2048; ++step) {
            if (!(step & 15) && solver_budget_exhausted_now(s)) return false;
            unsigned bad = 0, row = 0;
            for (unsigned i = 0; i < c->rows; ++i) {
                if (c->count[i]) continue;
                if (!(bsat_random(&seed) % ++bad)) row = i;
                if (!(step % 5)) ++c->weight[i];
            }
            if (!bad) {
                memset(c->model, 0, sizeof c->model);
                for (unsigned j = 0; j < c->width; ++j) c->model[c->pick[j]] = true;
                if (solver_try_model(s, c->model)) return true;
                break;
            }
            unsigned best = 0, ties = 0;
            int low = INT32_MAX;
            bool random = !(bsat_random(&seed) % 100);
            for (unsigned j = 0; j < c->width; ++j) {
                if (tabu[j] > step) continue;
                int delta = random ? 0 : cost(c, c->pick[j], 1) - cost(c, c->choice[row][j], 0);
                if (delta < low) { low = delta; ties = 0; }
                if (delta == low && !(bsat_random(&seed) % ++ties)) best = j;
            }
            replace(c, best, c->choice[row][best]);
            tabu[best] = step + 3;
            ++s->stats.group_moves;
        }
    }
    return false;
}

bool solver_group_cover(Solver *s) {
    if (!s->num_vars || s->num_vars > VARIABLES || s->input_size > 1000000 ||
        solver_budget_exhausted_now(s)) return false;
    Cover *c = calloc(1, sizeof *c);
    if (!c) return false;
    bool found = extract(s, c) && repair(s, c);
    free(c);
    return found;
}
