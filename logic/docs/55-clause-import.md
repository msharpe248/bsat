# 55. When can we check a clause just once?

A bit-vector solver eventually has to send its Boolean constraints to
a SAT solver. In our 20 Calysto examples, one pass sends 14,798,691
clauses. Saving a few instructions on each row can matter even when
the SAT solver makes exactly the same decisions.

## Keep two versions of the clause

Consider these rows from a front end that represents a gate with at
most three signed literals per clause. Let 1 stand for a and 2 for b.

| Submitted row | Meaning | What the solver can use |
|---|---|---|
| `2 1 1` | b OR a OR a | a OR b |
| `-1 1 0` | NOT a OR a | Always true, so skip it |
| `-2 0 0` | NOT b | Assign b false |

The first clause now forces a true. Assuming NOT a gives a
contradiction. If we export that query for an independent checker,
the checker should see the original three clauses and the assumption.

```text
p cnf 2 4
2 1 1 0
-1 1 0
-2 0
-1 0
```

In the submitted array, zeros fill unused slots. In the permanent
input log, exactly one zero ends each clause. The log uses 9 words
for these three rows, before the assumption. The SAT solver keeps a
second copy in its [clause arena](53-clause-lifetime.md) where it can
move literals, remove duplicates and skip tautologies. Sorting the
log itself would silently change the exported query. Dropping a
tautology there could also lose the only mention of a variable.

Try the example through the public API. The checkpoint rebuilds
the permanent formula without the temporary assumption.

```c
#include "bsat.h"
#include <assert.h>
#include <stdlib.h>
#include <string.h>

int main(void) {
    const int input[][3] = {{2, 1, 1}, {-1, 1}, {-2}};
    int (*rows)[3] = malloc(sizeof input);
    assert(rows);
    memcpy(rows, input, sizeof input);
    bsat *s = bsat_create(BSAT_ABI_VERSION, BSAT_REUSE_LEARNTS);
    assert(s && bsat_take_clauses3(s, &rows, 3) && !rows);
    int assumption = -1;
    assert(bsat_solve(s, &assumption, 1) == BSAT_UNSAT);
    assert(bsat_checkpoint(s));
    assert(bsat_solve(s, NULL, 0) == BSAT_SAT);
    assert(bsat_value(s, 1) == 1 && bsat_value(s, 2) == -2);
    bsat_destroy(s);
}
```

## What does the first pass guarantee?

The [loader](../../competition/c/src/bsat.c) checks for interior
zeros and invalid IDs before converting any literals. It counts
each nonzero entry and one terminator per row. On a fresh solver
with a transferred array, no capacity limit and no native LRAT,
it can also [reserve space](54-variable-capacity.md) and introduce
every variable up to the largest ID in order. There are no private
variables between public IDs. Literal 2 still names variable 2.

The [import loop](../../competition/c/src/solver.c) can now write
each encoded literal directly into the log while making a small
scratch copy. For three literals it compares positions 1 and 2,
then 2 and 3, then 1 and 2 again. After the second comparison the
largest is last. The third comparison puts the other two in order.
Both the general and short paths use the same code to remove repeats,
spot complementary literals, record root implications and select
[watch endpoints](51-watch-storage.md).

An empty clause or two conflicting units make the permanent formula
unsatisfiable. The importer still logs the remaining rows. A
[regression test](../../competition/c/tests/test_query_export.c)
checks the exact export on both sides of a checkpoint, including an
ID first seen after a contradiction. The [truth table tests](../../competition/c/tests/test_take_clauses.c)
cover all 259 ordered clauses of up to three literals over three
variables and all eight assignments. Borrowed batches and solvers
with existing variable storage retain general translation. Native
LRAT and capacity limits still use individual clause submissions.

## Measure each part

The [private experiment](../benchmarks/submission_study.py) starts
from lesson 54. Each input runs three times per mode, rotating the
order. Here each cell is the mean of the 20 per-input medians in
milliseconds of CPU time. Timing starts at the row scan, after any
front-end renumbering. The pool column includes releasing the rows.

| Host and mode | Scan | Reserve | Convert separately | Submit | Pool | Replay watches |
|---|---:|---:|---:|---:|---:|---:|
| [ai01](../benchmark_results/submit-1-study-ai01.json) ordinary | 1.37 | 2.18 | — | 35.43 | 1.64 | 6.48 |
| ai01 prechecked | 1.36 | 5.64 | — | 29.24 | 1.68 | 6.58 |
| ai01 split | 1.36 | 5.65 | 1.09 | 28.69 | 1.63 | 6.53 |
| [ai02](../benchmark_results/submit-1-study-ai02.json) ordinary | 1.28 | 3.70 | — | 41.71 | 1.95 | 10.23 |
| ai02 prechecked | 1.28 | 9.25 | — | 33.44 | 1.91 | 10.27 |
| ai02 split | 1.28 | 9.19 | 1.57 | 32.95 | 1.88 | 10.22 |

Ordinary submission includes introducing variables as needed and
translating each row. Prechecking moves variable introduction into
reservation and uses the identity mapping. Split mode also converts
the literals in place in a separate pass over the owned array.
That extra pass changes memory traffic, so its timing is an estimate
of conversion cost. The remaining submission time includes the general
clause checks, copying, normalization, arena allocation, root assignments
and counting watches. The largest cost was in this group. That led to
the combined production loop above. All 360 instrumented runs matched,
with identical search counters across modes on each input and host.

## Compare uninstrumented builds

The one-second limit includes writing the model. Across six rounds on
42 retired inputs, each solver matched all 252 trials per host. Z3
checked the SAT assignments. Separate drat-trim runs verified all 20
UNSAT results on each host with unchanged CNF and proof hashes. The
SMT proof path continues to submit individual clauses.

| Host | Solver | Mean wall ms | Calysto mean ms | Peak RSS MiB |
|---|---|---:|---:|---:|
| [ai01](../benchmark_results/submit-1-pair-ai01.json) | Lesson 54 | 57.8 | 120.5 | 141.9 |
| ai01 | Lesson 55 | 48.6 | 101.2 | 141.9 |
| ai01 | Bitwuzla | 55.6 | 113.9 | 146.2 |
| [ai02](../benchmark_results/submit-1-pair-ai02.json) | Lesson 54 | 63.8 | 132.7 | 141.7 |
| ai02 | Lesson 55 | 59.7 | 124.2 | 141.8 |
| ai02 | Bitwuzla | 54.8 | 111.6 | 146.2 |

On each host the median improved for 19 of 20 Calysto inputs. BSAT
led on mean time on ai01 and Bitwuzla led on ai02. The two machines
give different rankings even on identical queries.

A [second comparison](../benchmarks/checkpoint_pair.py) solved each
Calysto query, forced a checkpoint and solved again. All 120 trials
per build per host matched. The checkpoint column sums per-input
medians across six rounds. The complete cycle improved on both hosts,
although the checkpoint itself took slightly longer.

| Host | Checkpoint CPU s, 54 → 55 | Peak MiB, 54 → 55 | Mean wall ms, 54 → 55 |
|---|---:|---:|---:|
| [ai01](../benchmark_results/submit-1-retry-ai01.json) | 0.861 → 0.880 | 250.5 → 250.5 | 198.8 → 178.6 |
| [ai02](../benchmark_results/submit-1-retry-ai02.json) | 1.042 → 1.047 | 250.3 → 250.3 | 222.8 → 215.4 |

## Do the gains extend to other inputs?

On the retired 1,024-input sample, all 130 tracked cases passed on
both hosts. Each build column below comes from a separate wide run.
Each timeout counts as two seconds for the penalized mean (PAR-2).

| Host | Lesson 54 matches | Lesson 55 matches | Bitwuzla matches | PAR-2 seconds, lesson 55 / Bitwuzla |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/submit-1-wide-ai01.json) | 640 | 641 | 500 | 0.828 / 1.097 |
| [ai02](../benchmark_results/submit-1-wide-ai02.json) | 649 | 650 | 523 | 0.808 / 1.060 |

The only changes for BSAT were row 217 on ai01 (0.959 seconds)
and row 869 on ai02 (0.981 seconds). Both had previously timed out.
We repeated four borderline cases with both orders of the two BSAT
builds on each of six cores.

| Row | [ai01](../benchmark_results/submit-1-cutoff-ai01.json) matches out of 12, 54 → 55 | [ai02](../benchmark_results/submit-1-cutoff-ai02.json) matches out of 12, 54 → 55 |
|---|---:|---:|
| 217 | 12 → 12 | 12 → 12 |
| 228 | 1 → 0 | 12 → 12 |
| 869 | 0 → 0 | 4 → 4 |
| 1020 | 0 → 0 | 0 → 0 |

Both builds matched equally often on the two rows gained in the wide
run. Row 228 lost one repeat on ai01. The differences near the cutoff
give little evidence for a repeatable change in solve count. The
timing improvement on Calysto is the reason to keep this change.
All these samples are development data. Simplification remains opt-in.

## Reproduce

Run the tests and [offline report checks](../benchmarks/test_submission_study.py)
from the repository root.

```sh
make -C competition/c -j6 MODE=submit OPTFLAGS=-O2 test fault-test
make -C logic -j5 test
make -C logic -j5 sanitize
python3 -B logic/benchmarks/test_report.py
```

For Linux measurements use the caches from [lesson 51](51-watch-storage.md).
The [control builder](../benchmarks/scan_control.py) verifies the lesson
54 source digest. The study runs in a private copy of that control.
The [search comparison](../benchmarks/submission_replay.py) checks
the actual CLI output and search counters within one host. All 20
inputs agreed on each Linux host and in a local macOS build. One
input had different search counts between macOS and Linux in both
versions, so compare builds on the same machine.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --submission "$d/base"
cp -R logic/benchmarks "$d/base/logic/"
ln -s "$PWD/logic/build/bench" "$d/base/logic/build/bench"
python3 -B "$d/base/logic/benchmarks/submission_study.py" "$d/study.json"
python3 -B logic/benchmarks/calysto_pair.py "$d/base" "$d/pair.json" --submission
python3 -B logic/benchmarks/checkpoint_pair.py "$d/base" "$d/pair.json" "$d/retry.json"
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/pair.json" "$d/cutoff.json" 217 228 869 1020
python3 -B logic/benchmarks/submission_replay.py "$d/base"
```

## Try it

Replace the middle row of the example with `{0, 0, 0}`. Can the
importer stop at that row? How many words should it log?

**Answer.** The empty clause proves UNSAT immediately. The solver
can skip subsequent arena insertions, but it must log every row.
The first row uses four words, the empty row one and the final
unit two, for seven words total. A malformed final row would make
the whole batch invalid even though the empty clause came first.

[Previous](54-variable-capacity.md) · [Contents](README.md) · [Next](56-watch-replay.md) · [Roadmap](../PLAN.md)
