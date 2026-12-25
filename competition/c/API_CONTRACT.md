# C embedding contract

The supported C and C++ interface is the opaque ABI-v1
[bsat.h](include/bsat.h) on C11/POSIX Linux and macOS. Run
`make shared embedding-test` to build the library and a client using only
the public header. See [installation](INSTALLING.md) for packaging,
[incremental solving](docs/INCREMENTAL.md) for query examples and
[IPASIR](docs/INCREMENTAL.md#ipasir-10) for the separate adapter.

## Public handle

Pass `BSAT_ABI_VERSION` and supported flags to `bsat_create`. Construction
returns NULL on an unknown version, invalid flags or resource failure.
Combine flags with bitwise OR. Start with a mask of 0, 1, 2, 3, 6 or 7.
Either or both search flags (8 and 16) may be added independently.
Existing masks keep their defaults. Older libraries reject the new bits
even though the ABI version is unchanged.

| Flag | Contract |
|---|---|
| `BSAT_REUSE_LEARNTS` | Retain learned state on [compatible queries](docs/INCREMENTAL.md#what-survives-a-query). |
| `BSAT_CERTIFICATES` | Record a journal for [exact query export](docs/PROOFS.md#retained-queries). |
| `BSAT_CERTIFIED_PROBING` | Enable bounded RUP failed-literal probing. Requires `BSAT_CERTIFICATES`. |
| `BSAT_NO_SHRINK` | Skip block shrinking of learned clauses. Ordinary minimization remains enabled. |
| `BSAT_VSIDS` | Use activity-based branching without alternating with move-to-front. |

Check every operation's return value. `bsat_error` reports persistent
failure, including on a NULL handle. Discard a failed instance. Call
`bsat_destroy` exactly once per handle. Destroying NULL is valid.

### Configuration

- Set `bsat_set_limits` before input or the first solve. Use
  `bsat_set_query_limits` between queries. Limits are CPU seconds, conflicts
  and decisions. Zero means unlimited. Changing query or service limits
  preserves the latest answer.
- Set `bsat_set_threads` to 1–64 before input or solving. Multiple threads
  require a handle without a proof or journal. Calls with assumptions use
  the single-threaded path. Parallel queries start from permanent input even
  after conditional UNSAT.
- Configure `bsat_set_proof` or `bsat_set_lrat` before input or solving.
  Use one thread and omit `BSAT_CERTIFICATES`. The public setters copy
  the path and open the output immediately. Choose a path that can safely
  be truncated. Save a completed proof before the next solve.

### Input and numbering

Pass signed DIMACS literals in counted arrays without a zero terminator.
Arrays are consumed synchronously. The caller owns them except when
explicitly transferring a buffer with `bsat_take_clauses3`. Permanent additions
grow the variable range automatically. `bsat_add_clause` returns 1 for
accepted input, including a contradictory or empty clause. Assumptions
must reference existing variables.

`bsat_load_clauses3(s, rows, count)` accepts an initial batch before
any permanent input or solve. Each row contains three signed integers,
with trailing zeros for shorter clauses. For example, `{1, -2, 0}`
is a binary clause and `{0, 0, 0}` is a contradiction. Zero rows
is a no-op on a fresh handle and permits a null array. The function
consumes rows synchronously and returns 1 for accepted input, including
contradictions. Continue with ordinary additions after a successful load.
A late batch returns 0 and leaves the handle unchanged. Malformed rows
(including interior zeros), invalid literals, allocation failure or
exceeding an input capacity limit set a permanent error. Destroy the
handle after such an error. Native LRAT and explicit capacity limits use
the ordinary per-clause path to retain reason IDs and limit checks.

`bsat_take_clauses3(s, &rows, count)` accepts the same rows and transfers
ownership. Pass the address of an `int (*rows)[3]` variable. Its value
must be NULL or the start of a single allocation compatible with C
`free`. The call clears the pointer and releases the allocation on
every return, including rejected input, a zero count and allocation
failure. All aliases become invalid. A null pointer **to the variable**
is rejected without modifying the solver. A null buffer with a nonzero
count is malformed input on a fresh handle. Use `bsat_load_clauses3`
for stack storage, array slices, C++ containers and buffers you want
to keep. Clients that use the new entry point need a library exporting
it even though the ABI version stays at 1.

Fresh transferred batches can reserve variable storage from the largest
absolute literal ID, including IDs in rows that simplify away. The solver
can introduce the complete range in order before normalizing the first
row. The input log keeps every submitted clause in order, including
duplicates, tautologies and rows after a contradiction. Later additions
can extend the range. Preexisting variable storage, explicit
capacity ceilings and native LRAT input keep their ordinary growth path.
Extra decision levels for assumptions can be reused on later queries.

Owned capacity includes both literal values per variable and all allocated
watch storage. When a list outgrows its slice of the initial shared block,
the estimate includes its new allocation as well as the whole block until
the block is freed. Near a service limit the corrected accounting can
therefore reach the configured ceiling earlier than older builds.

For pooled input, a checkpoint builds a new shared block from the
permanent clauses, including any appended after the initial load.
Old and new watch lists coexist during this operation. The input
buffer itself transfers to the new core only after a successful
rebuild. If cancellation interrupts replay, the temporary core is
discarded and the original input remains available for retry.
Check `bsat_error` before retrying. An allocation failure is permanent.

`bsat_add_xor`, `bsat_add_atmost` and `bsat_add_pb_le` can introduce private
variables. Public literals, assumptions, failed cores, model values, freeze
operations and backbones retain caller numbering. Further additions need no
reserved IDs. Exported CNFs and proofs use encoder numbering. A comment
`c bsat-map <public-id> <encoded-id>` records each remapped variable.
Unchanged IDs map to themselves.

Use `bsat_freeze`, `bsat_melt` and `bsat_is_frozen` to protect interface
variables from elimination, substitution, blocked clause elimination and
symmetry breaking. Freezing a new variable extends input and invalidates
the previous result.

### Results and lifetimes

`bsat_solve` consumes assumptions for one query. Repeated or contradictory
assumptions are valid.

| Result | Available evidence |
|---|---|
| `BSAT_SAT` (10) | `bsat_value(s, lit)` returns the true signed literal, or 0 if unavailable. |
| `BSAT_UNSAT` (20) | `bsat_failed(s, assumption)` tests membership in a sufficient, possibly nonminimal assumption core. |
| `BSAT_UNKNOWN` (0) | No model, core or certificate. Check for error, cancellation or exhausted budgets. |

A new solve, input addition or checkpoint invalidates the latest answer.
`bsat_get_stats` takes a buffer of at least `sizeof(bsat_stats_v1)` and
reports a snapshot of the latest solve. Checkpointing invalidates statistics.
See [service operation](docs/SERVICE.md) for accounting, retries, journal
limits and recovery.

`bsat_backbone` writes signed literals and `bsat_mus` writes zero-based
clause indices of the encoded CNF. Both accept a capacity and report the
total count, which can exceed the number written.

## Threads and cancellation

Serialize calls on each handle. Distinct instances may solve concurrently.
The core leaves signal handling to the application. CPU deadlines use
`CLOCK_THREAD_CPUTIME_ID` so unrelated threads do not spend this budget.

`bsat_set_terminate` borrows its state pointer. The callback runs on the
solving thread, including during rebuilds and before accepting results.
In parallel search the calling thread polls while workers run. A nonzero
return requests UNKNOWN without poisoning the handle. Clear the request
before retrying. The callback may inspect an application-owned atomic flag.
Never reenter the handle from the callback, another thread or a signal handler.
Polling is cooperative and can be delayed by I/O, allocation or reconstruction.

## Internal development interface

[solver.h](include/solver.h) exposes layouts that can change. Its return
values and ownership differ from the public wrapper.

- Construct with `solver_new` or `solver_new_with_opts` starting from
  `default_opts()`. NULL indicates invalid options, allocation failure or
  failure to open proof output. Numeric settings are copied. Keep borrowed
  proof path strings valid and unchanged until `solver_free`. The solver owns
  the stream and may reopen it. Only the CLI can check for input path aliases.
  `solver_free(NULL)` is valid.
- Allocate variables from 1 using `solver_new_var`. Zero signals failure.
  Use `mkLit(variable, sign)` with true for negation. `solver_add_clause`
  copies the array. `(NULL, 0)` adds an empty clause. A nonempty NULL array,
  zero literal or out-of-range variable is an error.
- A false clause-add return without error indicates a detected contradiction.
  Call solve to finalize UNSAT and any proof. Check `s->error` and
  `s->watches->failed`. Free and rebuild failed instances.
- Solve returns `TRUE`, `FALSE` or `UNDEF`. Read `solver_model_value` only
  after TRUE. `solver_conflict` borrows storage containing negated failed
  assumptions. Copy it before any solve, mutation or free. Base UNSAT gives
  an empty failed-assumption clause. Collection can move clause references.
- Ordinary proof streams with assumptions return `UNDEF`. Use certified
  export or a [fresh augmented input](docs/PROOFS.md#fresh-queries-with-assumptions).
  Proof output must flush before a conclusive result. The caller handles
  durable storage.
