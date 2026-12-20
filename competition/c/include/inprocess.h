/*********************************************************************
 * BSAT Competition Solver - Modern Inprocessing Engine
 *
 * Tick-budgeted inprocessing pipeline (Kissat / CaDiCaL style):
 *  1. Root clause cleanup (remove satisfied clauses, strip level-0 false lits)
 *  2. Binary transitive reduction + failed-literal discovery
 *  3. In-place Tarjan SCC equivalence substitution (original + learned clauses)
 *  4. Forward subsumption & self-subsuming resolution (SSR) with 64-bit signatures
 *  5. Gate-aware bounded variable elimination (BVE: Equiv, AND, ITE, XOR gates)
 *  6. O(n) prefix-sharing clause vivification (irredundant + Tier-1/Tier-2)
 *  7. Root-prioritized failed-literal probing with hyper-binary resolution (HBR)
 *********************************************************************/

#ifndef BSAT_INPROCESS_H
#define BSAT_INPROCESS_H

#include "types.h"
#include <stdbool.h>
#include <stdint.h>

struct Solver;

/* Scheduling predicate for periodic simplification at a root fixpoint. */
bool solver_inprocess_due(const struct Solver *s);

/* Base for the individual passes, in work ticks. */
uint64_t solver_inprocess_budget(const struct Solver *s, bool preprocessing);

/* Run a full tick-budgeted preprocessing or inprocessing round at level 0.
 * Returns false if root UNSAT is derived (sets s->base_unsat / s->result = FALSE). */
bool solver_inprocess(struct Solver *s, bool preprocessing);

/* Extract large edge-disjoint AMO binary cliques (size >= 7) and re-encode
 * them via linear Sinz sequential counters (3k-4 binaries, k-1 aux vars).
 * Guarded on non-proof, non-assumption, non-reuse mode. Returns false on error. */
bool solver_amo_cliques(struct Solver *s);

/* Rebuild all watch lists cleanly from active clauses in s->clauses and s->learnts. */
void solver_rebuild_watches(struct Solver *s);

/* Bounded ProbSAT phase-seeding walk for Kissat-style rephasing. */
bool solver_walk_rephase(struct Solver *s, uint32_t max_flips, uint64_t tick_budget);

#endif // BSAT_INPROCESS_H
