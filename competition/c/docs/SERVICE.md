# Service operation

Keep the accepted permanent input outside the solver. A cancelled query
can often be retried on the same handle. A persistent error or a dead worker
requires replaying that input into a fresh instance. Never promote temporary
assumptions to the replay log.

## Limits and cancellation

| Control | Scope | On exhaustion |
|---|---|---|
| `bsat_set_query_limits` | Thread CPU seconds, conflicts and decisions per subsequent solve | UNKNOWN. Adjust the budget before retrying. |
| `bsat_set_terminate` | Callback on the solving thread, including before returning a result | UNKNOWN. Clear the application request before retrying. |
| `bsat_set_service_limits` | Monotonic wall time and estimated owned core capacity | Inspect `bsat_service_limit_hit`. Query exhaustion permits retry. Input exhaustion can leave partial state and poisons the handle. |
| `bsat_set_journal_limit` | Accepted bytes in the certificate journal | Persistent error. Discard and rebuild. |

Zero disables each numeric limit. In the [parallel portfolio](SEARCH.md#parallel-search)
the time limit bounds wall time and each worker has its own conflict and
decision allowance. The public snapshot sums worker search counts. Its CPU
time and capacity cover the calling thread and master core.

Callbacks can read an application-owned atomic flag. Serialize all calls on
a handle and keep the callback state alive. An explicit cancellation must
stop any sequential portfolio retry. Account for CPU spent inside the final
callback, even when the answer is cached.

Wall and capacity checks are cooperative. Poll a fresh deadline inside
long loops that advance the normal propagation work counter slowly. Allocation,
I/O and reconstruction can still overshoot. Owned capacity excludes temporary
buffers, allocator overhead and overlapping solver copies. Use an isolated
worker and OS limits for hard bounds. Supervise exports and checkers separately.

## Journal limits and checkpoints

Read `bsat_get_journal_bytes` between queries. Each addition is sized before
writing any part of it. Lowering the quota below current usage fails without
changing it. The limit excludes CNF files, exported prefixes, the query-local
UNSAT suffix and filesystem overhead.

Consume or export the answer **before** calling `bsat_checkpoint`. Starting a
checkpoint invalidates the result and statistics. The solver rebuilds from
permanent input, discards learned clauses and only then resets the journal.
Resetting it earlier would leave retained clauses without their derivations.
Limits and callbacks survive. Check `bsat_error` after failure. A cancelled
checkpoint can be retried, and a late deadline can be observed after a rebuild.

```sh
make checkpoint-example
bin/checkpoint_service_release 1024
BSAT_EXAMPLE_QUOTA=65536 bin/checkpoint_service_release 1024 f
```

The [example policy](../examples/checkpoint_policy.h) reserves headroom based
on the largest observed growth per query and tracks rebuild CPU cost. The
`f` argument selects a fixed watermark. An observed peak cannot bound the
next burst. Frequent checkpoints also cost learning, so measure the entire
session, including retries and proof checking.

## Worker recovery

```sh
make recovery-example contained-worker-example recovery-fault-test
workdir=$(mktemp -d)
bin/contained_worker_release "$workdir"
```

- [recoverable_service.h](../examples/recoverable_service.h) records a clause
  before forwarding it. A successful log append means accepted even if the
  worker fails. Do not submit that clause twice. Install a replacement only
  after replay completes. Discard a partially populated worker.
- [recovery_supervisor.c](../examples/recovery_supervisor.c) keeps the log in
  a parent process and replaces a child killed during replay. Surviving a
  parent crash additionally requires durable storage.
- [contained_worker.c](../examples/contained_worker.c) demonstrates a synced,
  CRC-framed write-ahead log, torn-tail recovery, POSIX limits and certified
  export after worker death. Use a disposable directory because this example
  truncates `clauses.wal`.

For isolated benchmarking, [benchmark.py](../tests/benchmark.py) supports a
Linux address-space limit and a per-file size limit on the solver child.
Virtual address space differs from resident memory, and many small files
can exceed a total storage budget. The [Linux acceptance harness](../tests/linux_acceptance.py)
exercises cgroups, temporary storage limits and checked replay. Set the
[release criteria](../PRODUCTION_READINESS.md#release-gates) for the actual
deployment host and workload.
