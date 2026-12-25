# 56. How do we fill a watch list?

A watched literal gives the solver a shortcut. When a variable gets
a value, we only need to revisit clauses watching a literal that just
became false. [Lesson 51](51-watch-storage.md) counted the watches
first so that each literal could have a slice of one allocation.
This lesson follows the second pass that fills those slices.

## Follow one literal

Consider three clauses in the following order. The leftmost two
literals start as the watches in each clause.

| Clause | Literals | Watch added for a |
|---|---|---|
| A | a OR b | binary, blocker b |
| B | a OR NOT b OR c | reference to B, blocker NOT b |
| C | a OR c | binary, blocker c |

The first pass counts three entries for a, one for b, one for NOT b
and one for c. There are six entries. For each clause, each watch
uses its partner as the *blocker*. If that partner is already true,
the clause is satisfied and the solver can skip reading the clause.

Now set a false. Clause A forces b true. When the solver visits B,
NOT b is false too, so c must be true. If the solver processed C
first, it could record C as the reason for c instead. Keeping the
order stable helps reproduce propagation and conflict analysis.

An original binary clause needs only the other literal in this
path. A special reference value, `INVALID_CLAUSE`, identifies that
case. Longer clauses need their arena references. Learned binaries
and native LRAT proof reasons have separate handling.

## Use the counts

[Clause normalization](55-clause-import.md) eliminates duplicate
literals and moves possible watches into the first two positions.
[Replay](../../competition/c/src/solver.c) visits the clauses in
order. It skips units and empty clauses and checks that **both**
lists have room. The endpoints are distinct, so writing one entry
cannot advance the other list's size. Each successful pair adds
two to the update counter.

The [lean DIMACS reader](../../competition/c/src/dimacs.c) can
continue after a failed attempt to reserve space for an individual
list. If either endpoint lacks space, replay uses ordinary growing
insertion for both. If that also fails, the solver reports an error
and cannot search a partially indexed formula.

[Tests](../../competition/c/tests/test_watch_replay.c) compare every
reference and blocker against ordinary insertion, including after
propagation and a checkpoint. They simulate missing reservations
on either side or both. An interruption at the second poll stops
after 1,024 clauses and 2,048 entries. The [checkpoint tests](../../competition/c/tests/test_service_limits.c)
exercise retry after cancellation. [Fault injection](../../competition/c/tests/fail_alloc_driver.c)
checks that the exact pool needs no allocation during replay and
that failure on either fallback insertion prevents search.

## Measure the write cost

The [private study](../benchmarks/replay_study.py) tested three
versions on 20 Calysto queries in a lesson 55 build. It compared
ordinary insertion, direct writes to both lists and direct writes
after zeroing the whole pool. Zeroing pays for touching fresh memory
earlier and adds an extra write pass. Its timing includes both costs.

Values are mean per-input medians over three rounds, in CPU milliseconds.
Pool allocation, zeroing and filling have separate timers. Verification
runs afterwards. Walking the clauses backwards and consuming entries
from the tail of each list checks both directions of every pair without
another copy. One pass over the inputs checked 29,559,514 endpoints,
including 9,913,280 for binary clauses.

| Host and mode | Allocate | Zero | Fill | Sum |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/replay-1-study-ai01.json) ordinary | 1.36 | — | 6.59 | 7.95 |
| ai01 direct | 1.28 | — | 5.52 | 6.80 |
| ai01 zero first | 1.41 | 3.48 | 3.34 | 8.22 |
| [ai02](../benchmark_results/replay-1-study-ai02.json) ordinary | 1.22 | — | 10.14 | 11.35 |
| ai02 direct | 1.23 | — | 8.15 | 9.38 |
| ai02 zero first | 1.20 | 4.42 | 3.64 | 9.26 |

Totals use unrounded values. Direct filling improved on ordinary
insertion on every input on both hosts. Zeroing first gave a small
additional benefit on ai02 and a larger loss on ai01. We kept
direct filling without the extra pass.

## Time the whole query

All 252 trials per solver per host matched across six rounds on the
42 retired development inputs. The one-second limit includes printing
models, which Z3 checked separately. All 20 UNSAT proofs per host
passed drat-trim with unchanged hashes. On all 20 Calysto inputs the
[CLI comparison](../benchmarks/submission_replay.py) found identical
output and search counts within each of macOS, ai01 and ai02.

| Host | Lesson 55 ms | Lesson 56 ms | Bitwuzla ms | Lesson 56 peak MiB |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/replay-1-pair-ai01.json) | 48.20 | 48.15 | 55.46 | 141.8 |
| [ai02](../benchmark_results/replay-1-pair-ai02.json) | 59.63 | 58.73 | 54.57 | 141.7 |

The whole-query means were nearly tied on ai01. The isolated fill
savings are only part of the total. A forced checkpoint fills the
lists twice during the solve, rebuild and solve sequence. All 120
trials per build per host matched. Median checkpoint CPU time fell
on 19 of 20 queries on each host.

| Host | Sum of checkpoint medians, seconds | Mean complete cycle, ms | Peak MiB |
|---|---:|---:|---:|
| [ai01](../benchmark_results/replay-1-retry-ai01.json) | 0.878 → 0.855 | 179.7 → 177.6 | 250.4 → 250.5 |
| [ai02](../benchmark_results/replay-1-retry-ai02.json) | 1.042 → 1.005 | 211.9 → 207.7 | 250.3 → 250.3 |

## Keep the slower cases visible

All 130 tracked cases passed on both hosts. In the separate
1,024-input runs BSAT fell from 641 to 640 on
[ai01](../benchmark_results/replay-1-wide-ai01.json) and from 650 to
648 on [ai02](../benchmark_results/replay-1-wide-ai02.json). Bitwuzla
matched 500 and 522. The three timeouts had previously finished
in 0.923 seconds (row 890), 0.955 seconds (316) and 0.981 seconds
(869). Repeating each build in both orders per core gave these counts.

| Row | [ai01](../benchmark_results/replay-1-cutoff-ai01.json) out of 12, 55 → 56 | [ai02](../benchmark_results/replay-1-cutoff-ai02.json) out of 12, 55 → 56 |
|---|---:|---:|
| 217 | 12 → 12 | 12 → 12 |
| 228 | 1 → 1 | 12 → 12 |
| 316 | 0 → 0 | 11 → 8 |
| 869 | 0 → 0 | 4 → 4 |
| 890 | 12 → 12 | 12 → 12 |
| 1020 | 0 → 0 | 0 → 0 |

Row 316 on ai02 needs continued observation. The repeat counts
do not establish the cause of the loss. We kept the change for
the measured replay and checkpoint improvements.

## Reproduce

Use the Linux caches from [lesson 51](51-watch-storage.md).
With later sources, reconstruct lesson 56 first using
`scan_control.py --units` and copy the benchmark scripts and link
the cache as shown below. From the lesson 56 tree run these commands.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --replay "$d/base"
cp -R logic/benchmarks "$d/base/logic/"
ln -s "$PWD/logic/build/bench" "$d/base/logic/build/bench"
python3 -B "$d/base/logic/benchmarks/replay_study.py" "$d/study.json"
python3 -B logic/benchmarks/calysto_pair.py "$d/base" "$d/pair.json" --replay
python3 -B logic/benchmarks/checkpoint_pair.py "$d/base" "$d/pair.json" "$d/retry.json"
python3 -B logic/benchmarks/submission_replay.py "$d/base" --replay
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/pair.json" "$d/cutoff.json" 217 228 316 869 890 1020
```

## Try it

Replace B with a OR a OR c. How many entries does a get?

**Answer.** Three. Normalization turns B into a binary clause.
B and C are two separate submissions, so both contribute a watch
with blocker c. The first entry still has blocker b.

[Previous](55-clause-import.md) · [Contents](README.md) · [Next](57-unit-scans.md)
