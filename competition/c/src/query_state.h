#ifndef BSAT_QUERY_STATE_H
#define BSAT_QUERY_STATE_H

#include "solver.h"

/* Internal transitions shared by input mutation, CDCL and portfolio solves. */
bool solver_prepare_next(Solver *s, double start);
bool solver_rebuild_timed(Solver *s, double start, double max_time);
bool solver_begin_query(Solver *s, double start, bool parallel);

static inline bool solver_has_certificate(const Solver *s) {
    return s->proof_file || s->lrat || s->proof_journal;
}

#endif
