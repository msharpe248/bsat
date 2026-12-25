# 52. What survives a checkpoint?

A solver receives permanent clauses, answers a question under a
temporary assumption, then discards what it learned. What should
the next question see? Can we also discard the memory used to find
the first answer?

## Trace the two questions

Use the same Boolean variables and [watched literals](51-watch-storage.md)
as in lesson 51. Start with four clauses.

```text
(a ∨ b)  ∧  (a ∨ c)  ∧  (a ∨ d)  ∧  (a ∨ e)
```

Here ∨ means OR and ∧ means AND. The solver watches a in four clauses.
Append (a ∨ f). Under the temporary assumption ¬a, all five other
variables must be true. After a checkpoint, try ¬f instead. The new
clause forces a true and all five clauses are satisfied.

Two mistakes give the wrong answer. Keeping ¬a permanently would turn
the second query into a contradiction. Forgetting the appended clause
would accept a = f = false. A checkpoint removes learned state and
clears the previous answer. Every permanent addition survives.

Here is the example with the [public C interface](../../competition/c/API_CONTRACT.md).
Run the assertions with a current BSAT shared library and assertions
enabled.

```c
#include "bsat.h"
#include <assert.h>
int main(void) {
    const int rows[][3] = {{1, 2}, {1, 3}, {1, 4}, {1, 5}};
    int extra[] = {1, 6}, no_a = -1, no_f = -6;
    bsat *s = bsat_create(BSAT_ABI_VERSION, BSAT_REUSE_LEARNTS);
    assert(s && bsat_load_clauses3(s, rows, 4));
    assert(bsat_add_clause(s, extra, 2));
    assert(bsat_solve(s, &no_a, 1) == BSAT_SAT && bsat_value(s, 6) == 6);
    assert(bsat_checkpoint(s) && !bsat_value(s, 6));
    assert(bsat_solve(s, &no_f, 1) == BSAT_SAT && bsat_value(s, 1) == 1);
    bsat_destroy(s);
}
```

## Count the storage

A watch list has a size (live entries) and capacity (allocated slots).
The initial block gives the list for a four slots. It cannot expand in place
because another literal can own the next slot. When a fifth entry
arrives, [the manager](../../competition/c/src/watch.c) copies the four
entries into a new private list. The original slice stays in the block.

| Policy for a | Private capacity at size 5 | Old slots still owned | Total slots for a |
|---|---:|---:|---:|
| Double | 8 | 4 | 12 |
| Add half | 6 | 4 | 10 |
| Add one quarter | 5 | 4 | 9 |
| Recount on checkpoint | 0 | 0 | 5 in a fresh block |

The last line describes the state after the checkpoint completes. During
a rebuild, the new and old lists coexist. There is only one permanent
input buffer. The [rebuild code](../../competition/c/src/query_state.c)
borrows it until the fresh solver has all its variables, normalized
clauses, root assignments and watches. Then it transfers ownership and
frees the old core. A cancelled rebuild can discard its partial lists
without losing the input. Allocation failure puts the handle in a
persistent error state.

The fresh solver counts watches from the actual clauses again. Counting
the old lists would include watches moved by propagation and possibly
watches for learned clauses. Duplicates and tautologies can also make
the number of input rows misleading. Counting and replaying the
endpoints costs linear work in the number of clauses and allocated
literal lists after normalization. Rebuilding never needs to search
for a satisfying assignment.

## How much room to leave

A small increase can be expensive if the list soon grows again. In
the example, a sixth watch forces another allocation with the quarter
step. Doubling thereafter produces ten slots. The half step still
fits in six. The [growth study](../benchmarks/growth_study.py) compares
these policies over the 20 retired Calysto cases. We varied the first
step on detachment separately from the existing compact policy. Compact
starts new private lists at two entries, adds half on every growth
(rounding up) and uses the existing bulk copy for a remaining list
tail after a conflict.

| Policy | Growth allocations | Sum of final capacity savings, MiB | [ai01](../benchmark_results/growth-1-modes-ai01.json) growth ms | [ai02](../benchmark_results/growth-1-modes-ai02.json) growth ms |
|---|---:|---:|---:|---:|
| Double | 863,324 | 0 | 41.18 | 47.89 |
| Half on detachment, then double | 936,349 | 7.90 | 43.58 | 48.73 |
| Quarter on detachment, then double | 1,097,168 | 6.07 | 50.81 | 56.47 |
| Compact throughout | 992,143 | 11.68 | 43.70 | 48.67 |

Each row sums one observation per case for deterministic counts and
the per-case median of four passes for time. Savings compare owned
SAT capacity against doubling. Summed capacity is useful for comparing
strategies across inputs. It does not describe the memory peak of a
single process. The probe times growth, including copying the moved
entries, with a monotonic clock. These short measurements include
timer overhead. Ordinary watch moves into a list with spare capacity
are outside the timer.

Of 9,472,676 nonempty initial lists, 697,806 detached. Their old slices
accounted for 3,152,203 of 29,559,514 initial entries. On the two wget
inputs from lesson 51, roughly two thirds of the original entries
belonged to detached lists. Compact reduced final owned capacity on
all 20 inputs. It saved 1,751,984 and 1,754,776 bytes on
`src_wget_vc18196` and `src_wget_vc18197`. The two cases now use less
capacity than the original individual lists. The policy applies only
to managers with a shared block.

## Measure the rebuild separately

The diagnostic runs compare a single solve with a solve, checkpoint
and retry. On [ai01 before](../benchmark_results/growth-1-before-ai01.json)
and [ai02 before](../benchmark_results/growth-1-before-ai02.json), the
rebuild grew lists individually, with 10,808,188 growth calls across
the 20 inputs. On [ai01 after](../benchmark_results/growth-1-after-ai01.json)
and [ai02 after](../benchmark_results/growth-1-after-ai02.json), the
rebuilt pool matched the initial capacities on every case. The second
solve reproduced the final capacities and allocation counts. The same
assignments and search counters appeared across the four growth rules
and both checkpoint configurations.

An allocation timer charges the old rebuild for millions of clock calls.
For the comparison below, [a separate driver](../benchmarks/checkpoint_pair.py)
links the ordinary SAT libraries and times only the public checkpoint
call with a CPU clock. Each build runs six times per input, with the
order alternating on each core. The driver checks that both solves
agree and emits the second answer. Z3 checks the emitted SAT model.
The CPU column sums the median per input. Wall time covers the whole
solver process including both solves and model output.

| Host | Build | Checkpoint CPU, ms | Mean wall time, ms | Peak RSS, MiB |
|---|---|---:|---:|---:|
| [ai01](../benchmark_results/growth-1-retry-ai01.json) | Lesson 51 | 1,172 | 238.0 | 302.0 |
| ai01 | Compact and pooled rebuild | 1,053 | 224.1 | 285.8 |
| [ai02](../benchmark_results/growth-1-retry-ai02.json) | Lesson 51 | 1,393 | 271.6 | 301.9 |
| ai02 | Compact and pooled rebuild | 1,270 | 253.6 | 285.6 |

These are deliberately forced checkpoints. An ordinary one-shot SMT
query never requests one. The [C tests](../../competition/c/tests/test_accounting.c)
also append clauses and extend the variable range. Separate tests
[interrupt a rebuild at each poll](../../competition/c/tests/test_service_limits.c),
[check exported clauses across a checkpoint](../../competition/c/tests/test_query_export.c)
and [inject allocation failures](../../competition/c/tests/fail_alloc_driver.c).

## Check ordinary queries

The [six-round comparison](../benchmarks/calysto_pair.py) on the
42 retired cases used one second per query. Every solver matched all
252 trials per host. On [ai01](../benchmark_results/growth-1-pair-ai01.json)
BSAT went from 62.7 to 63.4 ms on average. On
[ai02](../benchmark_results/growth-1-pair-ai02.json) it went from
70.5 to 70.7 ms. Bitwuzla averaged 55.5 and 55.8 ms. The two wget
cases used about 1.8 MiB less median peak RSS. The largest BSAT process
still reached 183 MiB against 146 MiB for Bitwuzla. Keep this change
for memory and checkpoint costs. The one-shot comparison shows no
speedup.

Each SAT assignment matched the control and passed Z3 replay. All 20
distinct UNSAT cases on each host passed separate drat-trim checks
with unchanged CNF and proof hashes. The SMT proof path still uses
individual additions. A proof checks the exported clauses, so we
also test the translation and the public batch API separately.

The broader one-second pass on 1,024 retired inputs gave these scores.

| Host | Previous BSAT | Current BSAT | Bitwuzla | Tracked BSAT cases |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/growth-1-wide-ai01.json) | 641 | 641 | 501 | 130/130 |
| [ai02](../benchmark_results/growth-1-wide-ai02.json) | 650 | 648 | 520 | 130/130 |

The two ai02 losses were `ex7_prime.smt2` and
`rand_100_400_1159666138_1.lp.smt2`. Both previously finished within
43 ms of the cutoff. We repeated them with both solver orders on
each of six cores. On [ai02](../benchmark_results/growth-1-cutoff-ai02.json)
both builds solved the first 12/12 times. On the second, the control
solved 4/12 and the candidate 3/12. On
[ai01](../benchmark_results/growth-1-cutoff-ai01.json) the control
timed out on all trials and the candidate solved the first case once.
The repeats leave both original losses in the score. These development
results cannot establish general performance on unseen projects.

## Reproduce

Run these checks from the repository root. The
[report tests](../benchmarks/test_growth_study.py) use saved evidence.

```sh
python3 -B logic/benchmarks/test_report.py
make -C competition/c -j6 MODE=growth OPTFLAGS=-O2 test fault-test
make -C logic -j4 test
make -C logic -j4 sanitize
```

On each Linux host use the same caches as [lesson 51](51-watch-storage.md).
Build the control in a fresh directory. Run the four growth rules
and the original checkpoint experiment there. Keep the control's
SAT library available for the paired runs.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --growth "$d/base"
cp -R logic/benchmarks "$d/base/logic/"
ln -s "$PWD/logic/build/bench" "$d/base/logic/build/bench"
python3 -B "$d/base/logic/benchmarks/growth_study.py" "$d/modes.json"
python3 -B "$d/base/logic/benchmarks/growth_study.py" "$d/before.json" --checkpoint
python3 -B logic/benchmarks/growth_study.py "$d/after.json" --checkpoint
python3 -B logic/benchmarks/calysto_pair.py "$d/base" "$d/pair.json" --growth
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/checkpoint_pair.py "$d/base" "$d/pair.json" "$d/retry.json"
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/pair.json" "$d/cutoff.json" 228 869
```

## Try it

Add (a ∨ g) before the checkpoint in the example. How many slots does
the compact manager own for a immediately before the rebuild, during
the overlap and after it finishes?

**Answer.** It owns ten slots before the rebuild, including the four
abandoned slots and six private slots. The new pool needs six, so the
two managers briefly own sixteen. Only six remain after the old
manager is freed.

[Previous](51-watch-storage.md) · [Contents](README.md) · [Next](53-clause-lifetime.md)
