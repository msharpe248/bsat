# Supported C embedding contract

For the overall capability matrix, evidence limits and release gates, see
[PRODUCTION_READINESS.md](PRODUCTION_READINESS.md). This document defines API behavior.

The supported public embedding interface is the opaque ABI-v1 `include/bsat.h`.
`make shared embedding-test` builds the shared library and an external client.
The internal `solver.h` remains available for development, but its exposed
structures are not ABI-stable. Linux and macOS C11/POSIX are supported targets.

Public callers pass `BSAT_ABI_VERSION` and supported flags to `bsat_create`;
unknown versions/flags fail construction. Signed DIMACS arrays are copied during
calls, variables grow automatically, and zero is invalid inside a literal array.
Empty clauses are accepted input. Assumptions must reference existing variables.
Use `bsat_set_limits` before input, or `bsat_set_query_limits` between queries.
`bsat_get_stats` returns a stable latest-query snapshot; see [IPASIR.md](docs/IPASIR.md). Only the
latest SAT result permits model reads; additions, checkpoints and new solves
invalidate that lifetime. Changing query/service limits preserves the latest answer.
Errors poison a handle. Destroy it exactly once; destroying NULL is valid.
`BSAT_CERTIFICATES` enables query-scoped exports over retained learning; see
[RETAINED_CERTIFICATES.md](docs/RETAINED_CERTIFICATES.md). Other internal options remain private.

`BSAT_CERTIFIED_PROBING` enables bounded RUP failed-literal probing and requires
`BSAT_CERTIFICATES`; passing it alone or with only `BSAT_REUSE_LEARNTS` fails
construction. Valid combinations are 0, 1, 2, 3, 6 and 7. Existing flags retain
their defaults. This additive ABI-v1 option preserves original variables and
future assumptions; it can increase work or journal growth on some workloads.

Additive ABI-v1 functions declared at the end of `bsat.h`: `bsat_freeze` /
`bsat_melt` / `bsat_is_frozen`; `bsat_set_threads` (1..64, before the first
input or solve; the portfolio is used only for calls without assumptions on
handles without a certificate journal or proof); `bsat_set_proof` /
`bsat_set_lrat` (before the first input or solve; rejected on
`BSAT_CERTIFICATES` handles and with more than one thread); `bsat_add_xor`,
`bsat_add_atmost`, `bsat_add_pb_le`; `bsat_backbone` and `bsat_mus`.

Native XOR, cardinality and weighted constraints may introduce private variables.
Public literals, assumptions, failed cores, model values, freeze operations and
backbones retain the caller's numbering. No reservation is needed before adding
more variables. Exported CNFs and their proofs use the encoder's numbering.
For each remapped public variable the CNF contains a DIMACS comment
`c bsat-map <public-id> <encoded-id>`. Unchanged public IDs map to themselves.
MUS indices refer to clauses of the encoded CNF.

A parallel query starts from permanent input even after conditional UNSAT.
The calling thread polls the termination callback while workers run. The query
snapshot sums worker conflicts, decisions and propagations. CPU time is caller
thread time, and owned capacity covers the master core. The portfolio uses
the time limit as a wall-clock bound on workers. Conflict and decision limits
apply separately to each worker.

The following details additionally describe the internal C interface.

## Ownership and construction

Create with `solver_new()` or `solver_new_with_opts(&opts)` and release exactly
once with `solver_free(s)`. `solver_free(NULL)` is valid. A NULL constructor
result means invalid options, allocation failure or failure opening the proof.
Use `default_opts()` as the starting options. Numeric options are copied.
`proof_path` is borrowed: its string must remain valid and unchanged until the
solver is freed, because later solves may reopen the path. The solver owns its
proof stream. Construction truncates the configured proof file; the caller must
ensure that it does not alias an input or any other file that must be preserved.
The CLI performs an input/proof inode check; the C constructor has no input path.

Allocate variables before adding clauses. Variables are numbered from 1;
`solver_new_var` returns 0 on failure. Build literals with `mkLit(variable, sign)`;
`sign=true` means negation. The clause array is copied before return and stays
caller-owned. `(NULL, 0)` adds the empty clause. A NULL array with nonzero size,
zero literal, or out-of-range variable is an API error.

## Results and errors

| Operation/result | Meaning |
| --- | --- |
| `solver_add_clause` returns true | Clause accepted without a detected contradiction |
| `solver_add_clause` returns false, no error | A contradiction was detected; call solve for UNSAT/proof finalization |
| `solver_add_clause` returns false, error | Input operation failed; discard the solver |
| Solve returns `TRUE` | SAT; model checked internally against original input and assumptions |
| Solve returns `FALSE` | UNSAT under the current call's assumptions |
| Solve returns `UNDEF` | No answer: budget exhaustion, unsupported conditional proof, or error |
| `s->error` | Persistent failure; later solves and input mutations cannot recover this instance |

Check every input-operation return value. Watch allocation failures are also
recorded in `s->watches->failed` and promoted to `s->error` by solve. A failed
instance must be freed and rebuilt by the caller. Do not clear error flags or
edit solver internals to retry. Time/decision/conflict limits are unfinished
search, not UNSAT. No numeric accuracy percentage applies to UNKNOWN results.

Read `solver_model_value(s,v)` only after the latest solve returned TRUE, before
the next solve or mutation. Invalid indices or a NULL solver return UNDEF.
Other model reads outside that lifetime are not answer evidence. The failed
assumption clause returned by `solver_conflict` is borrowed, nonminimal, and
contains negated assumptions; copy it before any solve/mutation or free. Base
UNSAT has an empty failed-assumption clause. Internal pointers, reasons and
clause references may move or become invalid during solving and garbage collection.

## Repeated solves and assumptions

Assumptions are caller-owned and consumed synchronously for one call; they do
not become permanent input. Repeated and contradictory assumptions are allowed.
By default, a subsequent solve or added input rebuilds from the original formula,
restoring clauses removed by preprocessing. Set `opts.reuse_learnts=true` before
construction to retain learned clauses, root consequences and activities after
compatible SAT, conditional UNSAT or conflict/decision-limited calls. Temporary
assumptions are removed and root assignments replayed; permanent root
inconsistency is tracked separately. Congruence's entailed additions are
compatible. Proofs, reconstruction state, destructive preprocessing, local
search, inprocessing and interrupted propagation use the rebuild path. See
[INCREMENTAL_REUSE.md](docs/INCREMENTAL_REUSE.md) for the exact boundary and evidence.
Repeated-solve preparation is charged to the new call's CPU limit. Do not mutate
options or internal storage after construction.

Assumptions plus an ordinary internal proof stream return UNDEF. Public
certified handles use a separate journal and support retained conditional proofs. For an independently checkable certificate, create a
separate solver/input with those assumptions explicitly added as unit clauses.
Repeated proof-producing solves reset the proof file; copy a completed proof
before starting the next call. Successful flushing is checked before a conclusive
solve return; durable storage across power loss is the application's responsibility.

## Threads, signals and cancellation

Calls on one handle must be serialized. Distinct instances may solve on different
threads; diagnostics and search state belong to the instance. Environment-based
diagnostic defaults and SIGUSR1 handling belong only to the executable. The core
never installs or changes signal handlers. CPU deadlines and phase accounting use
`CLOCK_THREAD_CPUTIME_ID`, so another solving thread does not spend this call's
CPU budget. Wall limits still require an application deadline/cancellation policy.

`bsat_set_terminate` (internal: `solver_set_terminate`) installs a borrowed state
pointer and callback. Polls run synchronously at existing bounded-work checks and
before accepting a result. Nonzero produces UNKNOWN without poisoning the handle.
The callback survives rebuilding/equivalence replacement. Explicit cancellation
never authorizes a second portfolio attempt, and final callback CPU is charged
to the deadline. See [CANCELLATION_BOUNDARIES.md](docs/CANCELLATION_BOUNDARIES.md) for regressions. Disable/reset the
request before retrying. It may inspect an application-owned atomic flag updated
by another thread; never reenter/mutate the handle from a callback, other thread
or signal handler. Polling is cooperative: allocation, I/O, model reconstruction
and other operations between polls are not hard real-time cancellation points.

The CLI retains normal POSIX SIGINT/SIGTERM termination. A killed process may
leave a partial proof and no status line; consumers must never treat that as a
certificate. Use exit codes 10/20 plus independent model/proof validation for
accepted results (`.wcnf`/`.opb` optimization exits 30 on `s OPTIMUM FOUND`). Exit 0 means UNKNOWN, exit 1 an error, and signal termination
means interrupted execution. External supervision can enforce memory/wall limits.

## Executable coverage and remaining scope

`test_api_contract.c` exercises option/clause ownership, repeated assumption and
base solves, failed-core lifetime, added variables/clauses, invalid arguments,
empty clauses and poisoned-instance behavior. `test_regressions.c` additionally
checks API sequences against a small independent truth-table oracle.
`make fault-test` injects allocation failures in isolated core objects;
`check_process_failures.py` checks actual process termination and exhausted proof
files. These tests run in release and sanitizer CI builds.

`embedding_client.c` dynamically links using only the public header, exercises
independent concurrent instances, application-owned signals and cancellation/retry.
`test_cancellation.c` covers callback preservation through rebuild and equivalence
replacement, plus cancellation of cached UNSAT. Ordinary proof-stream calls on the
internal assumptions API remain unsupported; use the public certified handle or
an explicitly augmented input.

`tests/certify_query.py` now supplies an independently checked augmented-input
workflow for conditional certificates, with exact base/query/assumption bindings;
see [CONDITIONAL_CERTIFICATES.md](docs/CONDITIONAL_CERTIFICATES.md).
