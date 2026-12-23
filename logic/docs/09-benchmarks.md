# 9. Measuring a solver

A hardware designer replaces a word-level adder with a network of gates.
How could we find a wiring mistake? Give both circuits the same inputs and
ask whether any output bit differs. SAT supplies a counterexample. UNSAT
means the two circuits agree on every allowed input, provided the encoding
and solver are sound. A timeout leaves the question open.

## First count the clauses

Try this offline from the repository root.

```sh
make -C logic -j4 smt
logic/build/release/bsat-smt logic/examples/metadata.smt2
logic/build/release/bsat-smt --cnf-stats logic/examples/metadata.smt2
```

The first invocation finds a counterexample to the claim that adding one
always gives a larger four-bit unsigned value. The second prints
`variables 25 clauses 81`. It follows the same [translation](../src/lower.c)
through the clause asserting the root, then releases the formula before
search. Each `check-sat` prints counts for its active assertions. This mode
produces no model, so a subsequent `get-model` will fail.

The [script](../examples/metadata.smt2) begins with information about its
origin and expected answer. Taking `:status sat` as a constraint would be a
mistake. Change that label to `unsat` and the four-bit value 15 still wraps
to zero. The [frontend tests](../tests/test_smt.py) deliberately give
misleading labels in both directions.

## What makes the formula grow?

```sh
logic/build/release/bsat-smt --cnf-stats logic/examples/growth.smt2
```

Each scope in [growth.smt2](../examples/growth.smt2) asserts one equality
over inputs x and y. The second scope repeats the product in an equality
chain. The fourth asks for both outputs of one unsigned division. To see
how growth depends on width, change the two declarations together.

| Width | Product | Repeated product | Quotient | Quotient and remainder | Variable left shift |
|---:|---:|---:|---:|---:|---:|
| 4 | 106 | 134 | 286 | 314 | 81 |
| 8 | 440 | 496 | 1,082 | 1,138 | 198 |
| 16 | 1,828 | 1,940 | 4,210 | 4,322 | 467 |
| 32 | 7,484 | 7,708 | 16,610 | 16,834 | 1,072 |
| 64 | 30,316 | 30,764 | 65,986 | 66,434 | 2,413 |

These are clause counts for this implementation. At width 64 the fourth
query costs 448 more clauses than the third. The [divider](08-division.md)
already computed both results. Only the extra comparison and conjunction
need gates. The multiplier and divider grow roughly quadratically. A
variable shift uses a sequence of conditional shifts by powers of two.
Search time can differ dramatically even between formulas of similar size.

## Two sets of verification questions

The [development manifest](../benchmarks/qfbv-dev-1.json) freezes 27
unmodified scripts from a [snapshot of SMT-LIB benchmark submissions](https://github.com/SMT-LIB/benchmark-submission/tree/0a11c0ffd3e235b638bccbc715acbc6db3404211/non-incremental/QF_BV).
Each file carries a [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
notice. The manifest records authors, source paths, revision, sizes,
SHA-256 checksums, families, expected answers and command counts.

* Samuel Coward's 18 CIRCT scripts compare arithmetic expressions with
  gate-level implementations at widths 4, 8 and 12.
* Langston Barrett's nine tristate-number scripts check addition and
  multiplication on partially known words. For example, the pattern
  `10?1` stands for both 9 and 11. An abstract sum must include every
  possible concrete sum. A script asks for a concrete result the abstract
  operation missed.

All 27 authors' labels say UNSAT. A solver that always returned UNSAT
would get a perfect count here. The runner first requires a SAT answer
on the separate four-bit example and excludes that control from the
score. The [generated tests](04-validation.md) cover both outcomes more
broadly. All these families are development data. Reserve other sources
for a future evaluation.

## Reproduce the run

Inspect the [recorded results](../benchmark_results/qfbv-dev-1.json)
offline with Python 3.9 or later. The [checker](../benchmarks/check.py)
checks coverage, labels, output, order and scores. It cannot establish
the mathematical correctness of an UNSAT answer.

```sh
python3 logic/benchmarks/check.py logic/benchmark_results/qfbv-dev-1.json
```

For a fresh comparison use Linux x86-64 with GNU Make, a C11 compiler,
Python 3.9 or later and curl. Choose an allowed logical CPU. Omitting
`--cpu` selects the lowest available number.

```sh
make -C logic -j4 test
python3 logic/benchmarks/fetch.py --download --references
python3 logic/benchmarks/run.py --cpu 2 logic/build/bench/local.json
python3 logic/benchmarks/check.py logic/build/bench/local.json
```

Only the second command downloads anything. [fetch.py](../benchmarks/fetch.py)
checks the input bytes and [pinned archives and executables](../benchmarks/linux-x86_64.json).
It extracts just the native CLIs under `logic/build/bench/bin`. Z3 comes
from its Linux wheel. No Python packages are installed. Omit
`--references` to fetch only the public inputs on macOS or Linux.
An existing file with a bad checksum stops the run.

The [runner](../benchmarks/run.py) uses one fresh process per file and
solver, in manifest order. The first solver moves to the end after each
file. Each tool gets its default settings, one logical CPU, one second
of wall time and 1 GiB of virtual address space. The [Linux helper](../benchmarks/measure.c)
times fork through exit, including loading, parsing and answering. It
collects user plus system CPU time and peak resident memory with
`wait4`. The small launcher keeps the Python driver's memory out of the
child's peak. Translation counts come from a separate invocation.
The scripts request one answer each, without models or proofs.

## Reading the first results

The recorded run used a Core i7-11700KF, Linux x86-64, GCC 15.2,
Logic at `-O2` and the BSAT backend at `2cd7eda` with `-O3 -DNDEBUG`.
Each cell counts answers matching the label in one run of the manifest.

| Family | Files | BSAT Logic | Bitwuzla 0.11.1 | cvc5 1.5.0 | Z3 5.5.0 |
|---|---:|---:|---:|---:|---:|
| add_three | 3 | 3 | 3 | 3 | 3 |
| blend | 3 | 1 | 1 | 1 | 1 |
| dot_product | 3 | 1 | 1 | 0 | 0 |
| fma | 3 | 1 | 1 | 1 | 1 |
| fma_share | 3 | 1 | 1 | 1 | 1 |
| fmaa | 3 | 1 | 1 | 1 | 1 |
| tnum_correct_add | 5 | 5 | 5 | 5 | 5 |
| tnum_correct_mul | 4 | 1 | 1 | 1 | 1 |
| **Total** | **27** | **14** | **14** | **13** | **13** |

Before the header change every file stopped at its first `set-info`.
All 27 now translate. The largest translation, 32-bit tristate
multiplication, produced 16,870 variables and 62,106 clauses.
All four tools timed out on the same 13 files. Two also timed out on
the four-bit dot product. No solver returned a conflicting answer.
The sample is small, highly related and one-sided. It cannot establish
a speed ranking or predict a competition result.

**PAR-2** charges elapsed seconds for a matching answer and twice the
deadline for a timeout. Here UNKNOWN, unsupported syntax, input errors,
resource failures, crashes and malformed output also cost twice the
deadline. A disagreement disqualifies the run. The report preserves
the individual outcomes. For example, an answer in 0.2 seconds and a
timeout cost (0.2 + 2) / 2 = 1.1 seconds on average.

## Try it

One tool returns three matching answers in 0.1, 0.3 and 0.5 seconds.
Another takes 0.01 seconds twice and returns UNKNOWN immediately on the
third file. Which has lower mean PAR-2 with this deadline?

**Answer.** The first averages 0.3 seconds. The second averages about
0.673 seconds because the unanswered query costs two seconds. Averaging
only the successful calls would reward skipping difficult cases.

[Previous](08-division.md) · [Contents](README.md) · [Evaluation plan](../PLAN.md#how-we-will-judge-competitiveness)
