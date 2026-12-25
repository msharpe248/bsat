# 54. How many variables should we allocate?

Suppose an SMT front end has finished assigning integer IDs to Boolean
wires. The SAT solver usually receives clauses one at a time and grows
its arrays when it sees a larger ID. What changes if the whole batch
is available before the first clause arrives?

## Find the largest ID

Here are four clauses. A positive number denotes a variable, a negative
number its negation, and trailing zeros pad a short row.

| Row | Clause |
|---|---|
| `1 2 0` | a OR b |
| `-2 -3 -257` | NOT b OR NOT c OR NOT x |
| `3 0 0` | c |
| `-1 0 0` | NOT a |

These clauses force b and c true, so x must be false. The solver
indexes its arrays by positive variable ID. Four distinct variables
appear but it needs room through ID 257. Taking the largest *signed*
number would give 3. Counting just the distinct IDs would give 4.
Both would miss x. Zero is reserved, so an array indexed from 0
through 257 needs 258 entries.

The [loader](../../competition/c/src/bsat.c) already scans the
[transferred rows](53-clause-lifetime.md) to size the permanent input.
It checks all three columns during that scan. Unsigned subtraction
lets it compute the magnitude of even the most negative signed
integer without signed overflow. It rejects IDs above the supported
limit. It also counts IDs in tautologies, such as x OR NOT x, since
the public interface allows later assumptions on those variables.

## Reserve storage without changing search

For each variable, BSAT tracks its assigned value, reason, decision
level, saved phases and other state. It also has a separate list of
[watched clauses](51-watch-storage.md) for each polarity. One growth
step can require resizing many allocations.

Ordinary growth starts with capacity 128, then doubles to 256 and
512 for our example. The new [reservation](../../competition/c/src/solver.c)
allocates for 257 in one step. It keeps the existing minimum of 128
for small nonempty batches. The solver still introduces each variable
in the original order. The operation that introduces a variable sets
its initial phase, initializes both literal values and inserts it
into the decision heap. Merely reserving storage creates no variables
and makes no decisions.

The change applies to fresh transferred batches with no preexisting
variable storage. Borrowed arrays, native LRAT input and explicitly
capacity-limited imports keep their existing load paths. Later
additions can grow the arrays normally. A [pooled rebuild](../../competition/c/src/query_state.c)
already knows the number of permanent variables and reserves for that
count after polling for cancellation. The solver also checks the
actual capacity of its decision-level array for assumption queries.
Repeated assumptions can require extra levels even when they mention
the same variable. Once allocated, those levels can be reused.

This example uses the [public C interface](../../competition/c/API_CONTRACT.md).
The additional clause x OR y forces y true since x is false. Putting
y at ID 258 exercises growth just beyond the reservation.

```c
#include "bsat.h"
#include <assert.h>
#include <stdlib.h>
#include <string.h>

int main(void) {
    const int input[][3] = {{1, 2}, {-2, -3, -257}, {3}, {-1}};
    int (*rows)[3] = malloc(sizeof input);
    assert(rows);
    memcpy(rows, input, sizeof input);
    bsat *s = bsat_create(BSAT_ABI_VERSION, BSAT_REUSE_LEARNTS);
    assert(s && bsat_take_clauses3(s, &rows, 4) && !rows);
    assert(bsat_solve(s, NULL, 0) == BSAT_SAT && bsat_value(s, 257) == -257);
    int extra[] = {257, 258}, no_y = -258;
    assert(bsat_add_clause(s, extra, 2) && bsat_checkpoint(s));
    assert(bsat_solve(s, &no_y, 1) == BSAT_UNSAT);
    assert(bsat_solve(s, NULL, 0) == BSAT_SAT && bsat_value(s, 258) == 258);
    bsat_destroy(s);
}
```

## Separate resizing from unused space

The [private experiment](../benchmarks/variable_study.py) rotates
four policies through four passes over the 20 retired Calysto inputs.
The rounded policy reserves the same power of two that doubling
eventually reaches. The last policy uses zero-filled allocation for
the initial watch table so the operating system can defer touching
some pages. Growth counts sum one pass. Import CPU times sum
per-input medians. Peak RSS is the highest resident memory of any
one solver process.

| Policy | Array growth steps | [ai01](../benchmark_results/vars-1-study-ai01.json) import s | [ai02](../benchmark_results/vars-1-study-ai02.json) import s | Peak MiB, ai01 / ai02 |
|---|---:|---:|---:|---:|
| Double as needed | 237 | 1.303 | 1.379 | 159.7 / 159.6 |
| Reserve rounded capacity | 20 | 1.204 | 1.257 | 142.3 / 142.3 |
| Reserve exact capacity | 20 | 1.178 | 1.225 | 142.0 / 142.0 |
| Exact with zero-filled watch table | 20 | 1.179 | 1.223 | 141.9 / 141.9 |

Rounded reservation captures most of the peak reduction at the same
final capacity as doubling. The timing and memory readings cannot
identify exactly which pages the allocator moved or reused. Exact
sizing also reduces unused space across the smaller cases. The last
variant changed peak RSS by about 0.1 MiB, so the production build
keeps ordinary watch initialization.

On these Linux builds each spare variable slot at import costs 63
bytes across the variable arrays, 32 bytes for two watch lists and
two ownership bytes. On the query with 334,193 variables the rounded
capacity of 524,288 therefore costs an extra 190,095 × 97 bytes,
about 17.6 MiB. On the largest query, 516,700 variables leave only
7,588 spare slots. The largest difference in owned capacity and the
largest process peak can occur on different queries.

Across all 640 instrumented runs, answers matched. The measured
conflicts, decisions, propagations and SAT assignments agreed for
every input. The [C tests](../../competition/c/tests/test_variable_reserve.c)
check each initial heap position, both literal values, phase and
reason initialization, frozen variables, assumption levels and
checkpoint growth. [Allocation failure tests](../../competition/c/tests/fail_alloc_driver.c)
cover a high ID that appears only in a tautology.

## Compare the production builds

All three solvers matched all 252 trials per host over six rounds
on the 42 retired inputs. The one-second budget includes model
output. Z3 replayed SAT assignments separately. Both BSAT builds
returned identical assignments. Separate drat-trim checks verified
all 20 distinct UNSAT results per host with unchanged CNF and proof
hashes. The SMT proof path still submits individual clauses.

| Host | Solver | Mean wall ms | Peak RSS MiB |
|---|---|---:|---:|
| [ai01](../benchmark_results/vars-1-pair-ai01.json) | Lesson 53 | 61.3 | 159.5 |
| ai01 | Lesson 54 | 58.5 | 141.9 |
| ai01 | Bitwuzla | 55.5 | 146.1 |
| [ai02](../benchmark_results/vars-1-pair-ai02.json) | Lesson 53 | 68.4 | 159.4 |
| ai02 | Lesson 54 | 63.5 | 141.7 |
| ai02 | Bitwuzla | 55.3 | 146.1 |

Median peak memory fell on all 20 Calysto inputs per host. On those
inputs alone, BSAT averaged 121.8 and 132.2 ms against Bitwuzla's
113.7 and 112.6 ms. The memory advantage here is specific to this
sample. Bitwuzla still led on time.

The [checkpoint comparison](../benchmarks/checkpoint_pair.py) uses
the same SAT libraries. Each trial solves the query, forces a
checkpoint and solves it again. The driver checks for status changes
and outputs the second answer for validation. The CPU column sums
the median checkpoint time per input across six passes.

| Host | Checkpoint CPU s, 53 → 54 | Peak MiB, 53 → 54 | Mean wall ms, 53 → 54 |
|---|---:|---:|---:|
| [ai01](../benchmark_results/vars-1-retry-ai01.json) | 0.995 → 0.861 | 280.1 → 250.5 | 213.3 → 199.4 |
| [ai02](../benchmark_results/vars-1-retry-ai02.json) | 1.196 → 1.039 | 280.0 → 250.3 | 238.7 → 221.5 |

## Keep the timeouts in the score

On the 1,024 older development cases, every one of the 130 tracked
inputs still passed. Each host lost one previous match.

| Host | Lesson 53 | Lesson 54 | Bitwuzla |
|---|---:|---:|---:|
| [ai01](../benchmark_results/vars-1-wide-ai01.json) | 641 | 640 | 501 |
| [ai02](../benchmark_results/vars-1-wide-ai02.json) | 650 | 649 | 524 |

The two new timeouts were row 217 (`e3_2.c.smt2`) on ai01 and row
1020 (`SRAI-SAFE-128-128.smt2`) on ai02. The previous build finished
them in 0.915 and 0.981 seconds respectively. We ran each build twice
per core on six cores, alternating the order. We also repeated rows
228 and 869 from [lesson 52](52-watch-growth.md).

| Row | [ai01](../benchmark_results/vars-1-cutoff-ai01.json) matches out of 12, 53 → 54 | [ai02](../benchmark_results/vars-1-cutoff-ai02.json) matches out of 12, 53 → 54 |
|---|---:|---:|
| 217 | 12 → 12 | 12 → 12 |
| 228 | 1 → 1 | 12 → 12 |
| 869 | 0 → 0 | 3 → 4 |
| 1020 | 0 → 0 | 0 → 0 |

The repeats showed no consistent loss relative to the control.
They do not recover either point in the original run. The samples
have all been used for development. A release decision still needs
a fresh comparison.

## Reproduce

Run the [evidence checks](../benchmarks/test_variable_study.py)
and solver tests from the repository root with no remote access.

```sh
python3 -B logic/benchmarks/test_report.py
make -C competition/c -j6 MODE=vars OPTFLAGS=-O2 test fault-test
make -C logic -j4 test
make -C logic -j4 sanitize
```

To rerun on Linux, use the caches from [lesson 51](51-watch-storage.md).
The [control builder](../benchmarks/scan_control.py) reconstructs
lesson 53 and verifies its source digest. Run the private study
from that build and the production comparisons from the current
source tree. Use fresh output paths on each host.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --variables "$d/base"
cp -R logic/benchmarks "$d/base/logic/"
ln -s "$PWD/logic/build/bench" "$d/base/logic/build/bench"
python3 -B "$d/base/logic/benchmarks/variable_study.py" "$d/study.json"
python3 -B logic/benchmarks/calysto_pair.py "$d/base" "$d/pair.json" --variables
python3 -B logic/benchmarks/checkpoint_pair.py "$d/base" "$d/pair.json" "$d/retry.json"
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/pair.json" "$d/cutoff.json" 217 228 869 1020
```

## Try it

Add the tautology `{300, -300, 0}` to the initial batch. What is
the new variable capacity? Does appending the clause (257 OR 258)
still grow the arrays?

**Answer.** The initial capacity is 300. Even though the solver
drops the tautology from its normalized clauses, ID 300 is visible
to callers. Variable 258 already exists, so the arrays stay at 300.

[Previous](53-clause-lifetime.md) · [Contents](README.md) · [Next](55-clause-import.md) · [Roadmap](../PLAN.md)
