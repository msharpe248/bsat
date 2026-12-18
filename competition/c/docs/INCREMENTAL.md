# Incremental solving and IPASIR

Use the [public C header](../include/bsat.h) and [API contract](../API_CONTRACT.md)
for signatures, ownership and threading rules. Build with `make shared embedding-test`. The [external client](../tests/embedding_client.c) exercises
the same interface available to applications.

## A query on a persistent handle

1. Create the handle with `bsat_create(BSAT_ABI_VERSION, flags)`. Check for
   NULL. Choose thread count and any one-shot proof output before first input.
2. Add permanent clauses with `bsat_add_clause`. Pass the length explicitly
   and omit the zero terminator. An accepted empty clause makes the base UNSAT.
3. Pass temporary assumptions to `bsat_solve`. Each must refer to an existing
   variable. Repetitions and contradictions are allowed.
4. After `BSAT_SAT` read `bsat_value`. After `BSAT_UNSAT` use `bsat_failed`
   to identify a sufficient subset of assumptions. It can be nonminimal.
   Read results and export certificates before adding input, starting a new
   solve or checkpointing.
5. After `BSAT_UNKNOWN` check `bsat_error` and [resource limits](SERVICE.md).
   Discard a failed handle. Clear a cancellation request before retrying.
   Destroy the handle once when finished.

For example, the permanent clause `(1 ∨ 2)` with assumptions `[-1, -2]` is
UNSAT. The next query with just `[-1]` is SAT and forces `2`. Saving the
first result as a permanent contradiction would lose this model.

## What survives a query

By default [query preparation](../src/query_state.c) rebuilds from the
original input. `BSAT_REUSE_LEARNTS` permits reuse after SAT, conditional
UNSAT and compatible conflict or decision limits. The solver returns to
level zero, replays root assignments against current watches and clears the
old failed core. Learned clauses remain valid because assumptions are
decisions and new permanent clauses only strengthen the formula.

Variable activities and the reduction schedule follow the retained database.
Per-query counters and restart state reset. Carrying the reduction schedule
across short queries prevents a long session from postponing every reduction.
`bsat_get_stats` returns a snapshot. Its `reused_preparations` is cumulative.

A parallel model, ordinary proof stream, LRAT, reconstruction state, live
Gaussian state, standalone elimination, BCE, local search or interrupted
propagation forces a rebuild. Entailed additions can survive, while an
actual substitution that needs reconstruction cannot. Rebuilding charges
the new query and must preserve callbacks and frozen variables. The new
core borrows the original input during replay. Transfer ownership only once
the rebuild commits so an interrupted replay leaves the original intact.

## Certified queries

`BSAT_CERTIFICATES` enables [query export](PROOFS.md#retained-queries).
It combines with `BSAT_REUSE_LEARNTS`. Restarts can retain established
assumption levels up to the smaller of the current level and the assumption
count. Conflict backjumps can still cross that boundary.

The certified policy excludes fixed assumption levels from LBD scoring,
including implications at those levels. Keep every required literal in the
learned clause. Reset the scoring boundary after each call, even on interruption.

Certified handles disable destructive simplification. `BSAT_CERTIFIED_PROBING`
requires certificates and enables bounded failed-literal probing before
assumptions. Only units implied by permanent input enter the journal. Reused
state can skip repeat probing until input changes. Measure the added work
and journal growth on actual query sequences.

## IPASIR 1.0

The [adapter](../src/ipasir.c) ships in the same library with
[ipasir.h](../include/ipasir.h). It enables conservative reuse and disables
probing. Terminate each clause with `ipasir_add(s, 0)`. `ipasir_assume` can
introduce a variable. Assumptions clear after every solve, including UNKNOWN.
Adding or assuming immediately invalidates prior model and core reads.

An unfinished clause at solve, invalid literal or allocation failure leaves
the adapter returning UNKNOWN. Release it and recreate the session. Termination
and learn callbacks run synchronously. Copy borrowed, zero-terminated learned
clauses inside the callback if needed. A NULL callback disables delivery.
Serialize calls to each handle and never reenter it from a callback.
