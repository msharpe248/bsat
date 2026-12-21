#ifndef BSAT_ASSIGNMENT_H
#define BSAT_ASSIGNMENT_H

/* Private state shared by the two bounded assignment trials. */
#include "solver.h"

enum { DIRECT_WALK_LIMIT = 4200000 };

enum { MAX_ROWS = 8192, MAX_PEERS = 4000000, WORK_LIMIT = 32000000 };

typedef struct {
    Lit to;
    unsigned next;
} Arc;

typedef struct {
    unsigned start, end;
    Var selected;
} Choice;

typedef struct {
    unsigned row, first, end, cost, tabu;
} Candidate;

typedef struct {
    Solver *s;
    unsigned *head, *seen;
    Arc *edges;
    Lit *queue;
    Var *choices;
    bool wider;
    Choice *rows;
    Candidate *options;
    Var *peers;
    unsigned count, capacity, used, work, poll, limit;
    uint32_t rng;
} Assignment;

static inline bool assignment_exhausted(Assignment *a) {
    if (a->work >= a->limit) return true;
    if (a->work < a->poll) return false;
    a->poll = a->work + 16384;
    if (!solver_budget_exhausted_now(a->s)) return false;
    a->work = a->limit;
    return true;
}

bool assignment_cover(Assignment *a);

#endif
