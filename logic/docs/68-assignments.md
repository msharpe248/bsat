# 68. Which labels are true?

A four-bit counter is at its maximum. Will it wrap on the next step?
You want to track this condition, the starting point and the limit
through several checks. You can name the conditions once and ask the
solver for their current truth values with `get-assignment`.

## Run the example

From the repository root, run [assignments.smt2](../examples/assignments.smt2).

```sh
make -C logic -j5 smt
logic/build/release/bsat-smt --incremental logic/examples/assignments.smt2
```

```text
sat
((atZero false) (atLimit true))
(((! (bvadd x #x1) :named next) #b0000) ((! (= next #x0) :named wraps) true))
((atZero false) (atLimit true) (wraps true))
sat
((atZero true) (atLimit false) (wraps false))
sat
((atZero true))
```

Four bits represent the unsigned values 0 through 15. The first
check assumes that x is 15. Adding one gives zero because the
counter wraps modulo 16. The next check assumes that x is zero,
so the sum is one. The name `wraps` changes from true to false.

| Name | Introduced by | Why it appears or is omitted |
|---|---|---|
| `x` | Declaration | A four-bit input |
| `zero` | Ordinary definition | A Boolean abbreviation with no label of its own |
| `atZero` | Annotation in the definition | A Boolean label at the base level |
| `atLimit` | Annotation in an assumption | Remains visible until pop, even after the assumption expires |
| `next` | Annotation in a value request | A four-bit sum. Ask for it with `get-value` |
| `wraps` | Annotation in the same request | A Boolean label available immediately after the request |

A tempting implementation would print every Boolean declaration and
definition. It would incorrectly include `zero`. Another shortcut
would report only labels on top-level assertions. That would miss
every label in this example.

## Choosing a query

The [SMT-LIB model inspection rules](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=74)
describe three different requests. BSAT requires a current SAT answer
for all three. Each request uses the existing model.

| Command | Enable during setup | What comes back |
|---|---|---|
| `get-assignment` | `(set-option :produce-assignments true)` | Active Boolean labels and their truth values, or `()` if there are none |
| `get-value` | `(set-option :produce-models true)` | The values of the expressions you list |
| `get-model` | `(set-option :produce-models true)` | Interpretations for declared constants and functions |

The two options default to false and can be read with `get-option`.
A full reset restores both defaults. Resetting the assertion stack
preserves the options and drops the labels. A new check, assertion
or scope change ends access to the old model. No assignment is
available after UNSAT or UNKNOWN.

[The compiler](../src/smt/compile.c) marks the binding created by a
Boolean annotation. Two names can share one expression node, so the
flag belongs to each binding. [The model interpreter](../src/smt/model.c)
collects marked terms, completes them in one batch and prints each
name using its original quoting. A one-bit word remains a word.
BSAT prints names in definition order. Consumers should compare the
pairs by name because the order can vary across solvers.

## Reduce memory between checks

As [lesson 67](67-model-labels.md) showed, the value of a function
call can lose the original argument. Keeping the syntax of each
label makes it possible to evaluate the call in a later model.

The former implementation kept a full array of parser tokens for
each pending annotation. A token includes traversal fields and a
pointer to a compiled expression. These fields can be reconstructed.
The updated implementation keeps a byte for each token kind and
the spelling of each atom or quoted symbol. It stores the outer
annotation's source location for replay diagnostics. Initial errors
still point to the original offending token.

When model inspection ends, [the replay code](../src/smt/model.c)
allocates one temporary token array sized to the largest pending
annotation. It rebuilds matching parentheses and argument counts
iteratively and reuses the array for the next annotation. Nested
annotations are saved once as part of their outer annotation.
Each saved expression is released after compilation. Reset or exit
can discard the pending copies without recompiling them.

The cost of retained syntax is linear in the encoded bytes. Scratch
space depends on the longest annotation. A single very deep term can
still require a large array even if its compact representation is small.

## Correctness checks

The [assignment tests](../tests/test_assignments.py) cover missing
options, errors, shared subexpressions, quoted names, temporary
assumptions, resets, function calls and array reads. A stress case
chains 1,124 labels across six requests of different depths. All
the names follow the change from true to false in the second model.

A Boolean input and a unary Boolean function have eight possible
joint states. The test enumerates all 64 ordered pairs of states.
Python predicts the results of three assignment requests per pair,
including a new label introduced between requests. BSAT and Z3 agreed
on all 192 sets of pairs. The earlier [theory tests](../tests/test_theories.py)
also passed 916 answers across 582 scripts and 320 model transitions.

There is a separate interoperability difference. Z3 5.5.0 included
the ordinary definition `zero` in the worked example. BSAT follows
the [label criterion for get-assignment](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=74)
and includes only `atZero` for that condition. The generated function
tests use explicit labels and avoid ordinary Boolean definitions.

## Memory measurements

The [runner](../benchmarks/assignment_memory.py) checks every reply
from both builds. Each workload uses 8,192 names. The first two are
the same [explicit and labelled scripts](67-model-labels.md#measure-the-cost)
as in lesson 67. The other two group labels at depths of 64 or 8,192.
The table gives maximum resident memory and median elapsed time over
four incremental runs per build, alternating the order.

| Host | Workload | Previous KiB | Updated KiB | Previous ms | Updated ms |
|---|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/assignment-1-lifetime-ai01.json) | Explicit definitions | 3,816 | 3,800 | 16.19 | 16.06 |
| ai01 | Separate labels | 9,304 | 4,364 | 26.71 | 25.40 |
| ai01 | Groups of 64 | 6,916 | 5,668 | 11.97 | 11.79 |
| ai01 | Single nest of 8,192 | 9,748 | 9,828 | 13.07 | 13.04 |
| [ai02](../benchmark_results/assignment-1-lifetime-ai02.json) | Explicit definitions | 3,636 | 3,732 | 23.82 | 23.41 |
| ai02 | Separate labels | 9,296 | 4,500 | 36.84 | 34.35 |
| ai02 | Groups of 64 | 6,996 | 5,560 | 14.71 | 14.58 |
| ai02 | Single nest of 8,192 | 9,624 | 9,648 | 15.73 | 15.68 |

With separate labels, peak memory fell by 53% on ai01 and 52% on
ai02. The difference from the updated explicit-definition control
was 564 and 768 KiB respectively. Groups of 64 also improved.
For a single deep expression the temporary array still holds the
entire nest. Peak memory rose slightly on both hosts. These are
process peaks, including the parser and result printing.

## Competition regressions

The [paired comparison](../benchmarks/assignment_pair.py) uses the
[lesson 67 protocol](67-model-labels.md#recheck-retired-inputs).
Both BSAT builds used simplification and enabled legacy let expansion
on the fifth sample. Times are mean milliseconds across six rounds.

| Sample | Host | Previous BSAT | Updated BSAT | Bitwuzla |
|---|---|---:|---:|---:|
| Fifth, 29 | [ai01](../benchmark_results/assignment-1-fifth-ai01.json) | 1.93 | 1.91 | 3.98 |
| Fifth, 29 | [ai02](../benchmark_results/assignment-1-fifth-ai02.json) | 2.29 | 2.26 | 4.44 |
| Third, 42 | [ai01](../benchmark_results/assignment-1-third-ai01.json) | 35.57 | 35.93 | 54.64 |
| Third, 42 | [ai02](../benchmark_results/assignment-1-third-ai02.json) | 41.71 | 41.97 | 54.52 |
| Fourth, 59 | [ai01](../benchmark_results/assignment-1-fourth-ai01.json) | 1.92 | 1.91 | 4.10 |
| Fourth, 59 | [ai02](../benchmark_results/assignment-1-fourth-ai02.json) | 2.21 | 2.20 | 4.63 |

Each solver matched all 780 trials per host. Z3 verified the SAT
assignments. BSAT model hashes matched across both builds. All 62
distinct UNSAT exports per host passed drat-trim with unchanged CNF
and proof hashes. This checks the Boolean certificates. It leaves
the translation from SMT to Boolean formulas as a separate obligation.

Both builds matched all 240 Calysto repeats per host. Mean time went
from 73.85 to 74.12 ms on [ai01](../benchmark_results/assignment-1-recheck-ai01.json)
and from 87.09 to 87.27 ms on [ai02](../benchmark_results/assignment-1-recheck-ai02.json).

The larger run allowed one second per solver per case on 1,024
retired bit-vector inputs. All 130 tracked cases still passed.
The previous BSAT column comes from lesson 67.

| Host | Previous BSAT | Updated BSAT | Bitwuzla | Updated BSAT peak MiB |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/assignment-1-wide-ai01.json) | 639 | 641 | 500 | 344.9 |
| [ai02](../benchmark_results/assignment-1-wide-ai02.json) | 650 | 651 | 521 | 335.0 |

The table below counts matches in twelve paired retries, running
both solver orders on each core. Row numbers start at zero.

| Row | [ai01](../benchmark_results/assignment-1-cutoff-ai01.json) before → after | [ai02](../benchmark_results/assignment-1-cutoff-ai02.json) before → after |
|---|---:|---:|
| 217 | 12 → 12 | 12 → 12 |
| 228 | 1 → 1 | 12 → 12 |
| 316 | 0 → 0 | 11 → 9 |
| 495 | [12 → 12](../benchmark_results/assignment-1-extra-ai01.json) | [12 → 12](../benchmark_results/assignment-1-extra-ai02.json) |
| 617 | 12 → 12 | 12 → 12 |
| 869 | 0 → 0 | 4 → 4 |
| 890 | 12 → 12 | 12 → 12 |
| 1020 | 0 → 0 | 0 → 0 |

The three additional solves in the large run were rows 217 and 495
on ai01 and 1020 on ai02. Both builds solved the first two every
time on retry. Neither solved 1020 on retry. The one-pass counts
give no evidence of a reproducible gain from this frontend change.
See the [coverage assessment](coverage.md) for release requirements.

## Reproduce

The standalone rollback test emits nine expected diagnostics. Use Z3
on PATH for differential checking. The [report tests](../benchmarks/test_assignment_study.py)
verify the saved measurements offline.

```sh
make -C logic -j5 test
make -C logic -j5 sanitize
make -C logic -f tests/rollback.mk rollback
UBSAN_OPTIONS=halt_on_error=1 make -C logic -f tests/rollback.mk MODE=sanitize rollback
python3 -B logic/tests/test_theories.py logic/build/release/bsat-smt --z3
python3 -B logic/tests/test_models.py logic/build/release/bsat-smt --z3
python3 -B logic/benchmarks/test_report.py
```

On each Linux host use the [reference tools and input caches](64-forced-shifts.md#reproduce).
The control builder verifies the reconstructed lesson 67 source digest.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --assignments "$d/base"
for group in fifth third fourth recheck
do
    python3 -B logic/benchmarks/assignment_pair.py "$d/base" "$group" "$d/$group.json"
done
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/cutoff.json" 217 228 316 617 869 890 1020
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/extra.json" 495
python3 -B logic/benchmarks/assignment_memory.py "$d/base" "$d/lifetime.json"
```

## Try it

Remove the pop from the example. Which labels appear in the final
reply, and which ones are true?

**Answer.** The last check again assumes zero. All three Boolean
labels remain active. Only atZero is true. The word next has value
one and can be read with `get-value`.

[Next, which constraints conflict?](69-assertions.md)
