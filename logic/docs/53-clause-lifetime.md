# 53. When can we free the clause rows?

Suppose a front end produces a million short clauses. It passes them
to the SAT solver, which copies the input and builds its search data.
When can the front end release its copy? Does asking the allocator for
fewer bytes always lower the peak memory of the process?

## Follow the copies

Take the formula (a ∨ b) ∧ (¬a ∨ c ∨ c) ∧ ¬b. Here ∨ is OR,
∧ is AND and ¬ means negation. Since b is false, a must be true.
The second clause then forces c true. The repeated c is redundant.

| Representation | Contents | Bytes in this build |
|---|---|---:|
| SMT rows of three signed integers | `{1,2,0}`, `{-1,3,3}`, `{-2,0,0}` | 36 |
| Retained SAT input, shown in signed notation | `1 2 0 -1 3 3 0 -2 0` | 36 |
| Normalized clause arena | Three headers and five literals | 68 |
| References into the arena | Three offsets | 12 |

These are used bytes, excluding the arena's reserved first word,
unused capacity and allocator overhead. The [arena](../../competition/c/include/arena.h)
is a contiguous array of 32-bit words. In the ordinary build a header
uses four words. It records information such as the clause length and
the position to try when moving a watch. A reference is an offset,
so it stays valid when the entire array moves to a new address.

The input buffer preserves both occurrences of c for later replay.
The arena keeps just one. Reconstructing the input from the arena
would lose the original clause. That matters for exact export, even
though the shorter clause has the same truth table.

For N rows containing L nonzero literals, the initial arena needs at
most 1 + N × H + L words, where H is the header length in words.
In this example that bound is 19 words. The actual size is 18.
The [batch loader](../../competition/c/src/bsat.c) computes the bound
from the input count it already collects. It uses the compiled header
size because diagnostic builds have more fields. If the bound exceeds
the arena limit, ordinary growth still gives normalization a chance
to discard redundant rows. [Reservation](../../competition/c/src/arena.c)
uses the same geometric capacity steps as ordinary growth.

## Transfer the rows once

[The SMT caller](../src/solve.c) transfers its temporary buffer for
fresh direct-equation batches. Once the original input and normalized
clauses are complete, the loader releases the rows before allocating
the [watch block](51-watch-storage.md). A checkpoint can still rebuild
the solver using its permanent input. Incremental queries, SMT proof
exports and queries with cancellation callbacks keep their existing
submission paths.

Here is a runnable version of the example. Use the updated
[header and shared library](../../competition/c/API_CONTRACT.md#input-and-numbering)
and enable assertions.

```c
#include "bsat.h"
#include <assert.h>
#include <stdlib.h>
#include <string.h>

int main(void) {
    const int example[][3] = {{1, 2}, {-1, 3, 3}, {-2}};
    int (*rows)[3] = malloc(sizeof example);
    assert(rows);
    memcpy(rows, example, sizeof example);
    bsat *s = bsat_create(BSAT_ABI_VERSION, BSAT_REUSE_LEARNTS);
    assert(s);
    int accepted = bsat_take_clauses3(s, &rows, 3);
    assert(accepted && !rows);
    assert(bsat_solve(s, NULL, 0) == BSAT_SAT && bsat_value(s, 3) == 3);
    int no_c = -3;
    assert(bsat_checkpoint(s));
    assert(bsat_solve(s, &no_c, 1) == BSAT_UNSAT);
    bsat_destroy(s);
}
```

The pointer is cleared even if the loader rejects the batch. Passing
the local array `example` itself as an owned allocation would be wrong.
Stack storage cannot be released with `free`. The borrowing call
`bsat_load_clauses3(s, example, 3)` is appropriate when the caller
owns the storage throughout.

## Measure three choices together

The [private study](../benchmarks/arena_study.py) tests all eight
combinations of arena reservation, reference reservation and early
release on the 20 retired Calysto queries. Each mode occupies every
position once over eight passes. The table shows maximum resident
memory (RSS) for one solver process and the sum of per-case median
import CPU times. The clock includes the early release when enabled.
The ordinary late release happens outside this interval.

| Reserve arena | Reserve references | Release early | [ai01](../benchmark_results/arena-1-study-ai01.json) MiB | [ai02](../benchmark_results/arena-1-study-ai02.json) MiB | Import seconds on ai01 / ai02 |
|---|---|---|---:|---:|---:|
| No | No | No | 183.1 | 183.1 | 1.356 / 1.478 |
| Yes | No | No | 177.3 | 177.3 | 1.276 / 1.375 |
| No | Yes | No | 202.8 | 202.8 | 1.357 / 1.474 |
| No | No | Yes | 182.9 | 182.9 | 1.358 / 1.485 |
| Yes | Yes | No | 183.3 | 183.3 | 1.284 / 1.395 |
| **Yes** | **No** | **Yes** | **159.7** | **159.6** | **1.288 / 1.389** |
| No | Yes | Yes | 179.1 | 179.0 | 1.351 / 1.461 |
| Yes | Yes | Yes | 165.6 | 165.6 | 1.295 / 1.403 |

On `bin_eventlogadm_vc354406.smt2`, the SMT rows occupied 18,544,824
bytes in a 25,165,824-byte allocation. The arena used 41,044,408
bytes of 46,041,008. Its initial growth count fell from 23 to zero
with reservation. The reference array used 6,181,572 of 8,388,608
bytes. Reserving one reference per row reduced that allocation to
6,181,608 bytes but increased the measured peak.

The Linux high-water mark helps explain the timing. With ordinary
growth the process had already reached about 183 MiB before the
watch block was allocated. Freeing the rows then could never undo that
peak. Reserving the arena lowered the earlier peak to about 154 MiB.
Freeing the rows now prevented a later peak during watch construction.
The measurements establish which allocations overlap. They cannot
tell us exactly how the allocator moved or reused individual pages.

The chosen combination eliminated 416 arena growth steps across one
pass over the 20 queries. It preserved the same arena capacity,
normalized sizes, watch counts, conflicts, decisions, propagations
and SAT assignments. All 2,560 instrumented trials matched.

## Check search, proofs and retries

The one-second [paired comparison](../benchmarks/calysto_pair.py) rotates
three production builds across six rounds on all 42 retired cases.
All three matched 252/252 on each host. SAT model output is timed
and Z3 replays each model separately. All BSAT SAT assignments matched
the control. A separate run verified all 20 distinct UNSAT proofs on
each host with drat-trim. The CNF and proof hashes matched lesson 52.
Proof queries still use borrowed individual clauses, so these checks
alone would miss an ownership bug in the new API.

| Host | Mean ms, lesson 52 → 53 | Peak MiB, lesson 52 → 53 | Bitwuzla mean ms | Bitwuzla peak MiB |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/arena-1-final-ai01.json) | 62.8 → 61.8 | 182.9 → 159.6 | 55.6 | 146.0 |
| [ai02](../benchmark_results/arena-1-final-ai02.json) | 70.4 → 68.1 | 182.9 → 159.5 | 55.8 | 146.0 |

Within the 20 Calysto queries, median peak RSS fell on 17 per host.
On the remaining three it rose by at most 172 KiB. The mean time on
these 20 alone fell from 131.0 to 128.7 ms on ai01 and from 146.5
to 141.7 ms on ai02. Bitwuzla averaged about 114 ms on each.

The first implementation reserved space only during import.
The initial [ai01](../benchmark_results/arena-1-pair-ai01.json) and
[ai02](../benchmark_results/arena-1-pair-ai02.json) one-shot runs
already showed the memory saving. The forced retries on
[ai01](../benchmark_results/arena-1-retry-ai01.json) and
[ai02](../benchmark_results/arena-1-retry-ai02.json) exposed a cost
that those runs missed. Median peak RSS rose by about 9 and 10 MiB
on two eventlogadm queries ending in 354404 and 354403. The old
and fresh solver coexist while [rebuilding](52-watch-growth.md).

A [private experiment](../benchmarks/arena_retry.py) changed only
the rebuild. It reserved arena space before replaying the input.
The two regressions disappeared on [ai01](../benchmark_results/arena-1-probe-ai01.json)
and [ai02](../benchmark_results/arena-1-probe-ai02.json).
The final [rebuild](../../competition/c/src/query_state.c) shares
the import calculation, polls for cancellation before reservation
and skips the estimate if it exceeds the previous arena capacity.
This avoids committing to a large estimate when many rows were
tautologies or duplicates. The fresh arena can still grow as needed.

The [checkpoint driver](../benchmarks/checkpoint_pair.py) runs
solve, checkpoint and solve again with the same SAT libraries as
the one-shot comparison. Each build gets six trials per Calysto
query. It checks for status changes and emits the second answer for
model replay. The CPU column sums the per-case median checkpoint
time. Peak RSS covers the whole process.

| Host | Checkpoint CPU seconds, lesson 52 → 53 | Peak MiB, lesson 52 → 53 | Mean wall ms, lesson 52 → 53 |
|---|---:|---:|---:|
| [ai01](../benchmark_results/arena-1-rebuild-ai01.json) | 1.048 → 1.002 | 285.8 → 280.1 | 222.5 → 216.5 |
| [ai02](../benchmark_results/arena-1-rebuild-ai02.json) | 1.275 → 1.220 | 285.6 → 280.0 | 254.1 → 245.9 |

## Check the wider sample

On the 1,024 retired inputs, the final build kept all 130 tracked
answers and every lesson 52 match. The single-pass results include
full SAT output under the same one-second limit.

| Host | Lesson 52 | Lesson 53 | Bitwuzla |
|---|---:|---:|---:|
| [ai01](../benchmark_results/arena-1-full-ai01.json) | 641 | 641 | 501 |
| [ai02](../benchmark_results/arena-1-full-ai02.json) | 648 | 650 | 521 |

The intermediate runs on [ai01](../benchmark_results/arena-1-wide-ai01.json)
and [ai02](../benchmark_results/arena-1-wide-ai02.json) had the same
BSAT totals. On ai02 both versions recovered row 228. The intermediate
build also solved row 869, while the final build timed out there and
solved row 1020 in 0.981 s. These are timing-sensitive results. The
batch optimization targets the Calysto inputs in the third sample.
We cannot attribute the two extra answers on the older sample to
the import change. All samples here are development data.

## Reproduce

Run the [saved evidence tests](../benchmarks/test_arena_study.py)
and solver tests from the repository root. The
[ownership test](../../competition/c/tests/test_take_clauses.c)
checks rejection, limits and 4,096 truth-table queries, including a
four-literal addition before a checkpoint. The [allocation test](../../competition/c/tests/fail_alloc_driver.c)
injects failures before and after ownership transfer. Further tests
check [exact export](../../competition/c/tests/test_query_export.c),
[native LRAT](../../competition/c/tests/test_public_extensions.c)
and [front-end cleanup](../tests/test_backend.c).

```sh
python3 -B logic/benchmarks/test_report.py
make -C competition/c -j6 MODE=arena OPTFLAGS=-O2 test fault-test
make -C logic -j4 test
make -C logic -j4 sanitize
```

For Linux use the caches from [lesson 51](51-watch-storage.md).
Build the previous and intermediate versions in clean directories
with the [control builder](../benchmarks/scan_control.py). It checks
their source digests. Use new paths on each host.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --arena "$d/base"
python3 -B logic/benchmarks/scan_control.py --import-only "$d/initial"
for build in base initial; do
  cp -R logic/benchmarks "$d/$build/logic/"
  ln -s "$PWD/logic/build/bench" "$d/$build/logic/build/bench"
done
python3 -B "$d/base/logic/benchmarks/arena_study.py" "$d/study.json"
b="$d/initial/logic/benchmarks"
python3 -B "$b/calysto_pair.py" "$d/base" "$d/pair.json" --arena
python3 -B "$b/checkpoint_pair.py" "$d/base" "$d/pair.json" "$d/retry.json"
python3 -B "$b/timed_pair.py" "$d/wide.json" --run
python3 -B "$b/arena_retry.py" "$d/probe.json"
python3 -B logic/benchmarks/calysto_pair.py "$d/base" "$d/final.json" --arena
python3 -B logic/benchmarks/checkpoint_pair.py "$d/base" "$d/final.json" "$d/rebuild.json"
python3 -B logic/benchmarks/timed_pair.py "$d/full.json" --run
```

## Try it

Add the row `{1, -1, 0}` to the opening example. How much do the
retained input, the reservation bound and the used arena size grow?

**Answer.** The retained input gains three words including the zero
terminator. The bound grows by six words, four for the header and
two for the literals. The row is always true, so normalization drops
it and the used arena size is unchanged.

[Previous](52-watch-growth.md) · [Contents](README.md) · [Next](54-variable-capacity.md)
