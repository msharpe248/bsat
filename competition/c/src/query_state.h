#ifndef BSAT_QUERY_STATE_H
#define BSAT_QUERY_STATE_H

#include "solver.h"

/* Internal transitions shared by input mutation, CDCL and portfolio solves. */
/* Allocate a fresh core's variable storage without introducing variables. */
bool solver_reserve_variables(Solver *s, Var largest);
/* Fresh identity namespace, validated right padding and IDs, exact input
   storage, deferred watches, no native LRAT. False means import failure. */
bool solver_import_checked_rows(Solver *s, const int (*rows)[3], size_t count);
bool solver_prepare_next(Solver *s, double start);
bool solver_rebuild_timed(Solver *s, double start, double max_time);
bool solver_begin_query(Solver *s, double start, bool parallel);

static inline bool solver_has_certificate(const Solver *s) {
    return s->proof_file || s->lrat || s->proof_journal;
}

#endif
