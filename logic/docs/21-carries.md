# 21. Carry, borrow and the order of a choice

**Goal.** Write a SAT encoding for a full adder and reuse it for
comparison. Learn how to measure a change that helps some inputs and
hurts others.

## Three inputs and one carry

Add the bits a and b with the incoming carry c. The sum bit is the
parity of the three inputs. The outgoing carry is one when at least two
inputs are one. This is the **majority** function.

| Number of one bits | Sum bit | Carry out |
| ---: | ---: | ---: |
| 0 | 0 | 0 |
| 1 | 1 | 0 |
| 2 | 0 | 1 |
| 3 | 1 | 1 |

Call the outgoing carry z. Every pair that agrees determines z. For
a and b this gives two clauses. Repeat for a and c, then b and c.

```text
(¬a ∨ ¬b ∨ z)       (a ∨ b ∨ ¬z)
```

These clauses propagate information in both directions. Suppose z is
one and a is zero. The second clause forces b to one. Its counterpart
for a and c forces c to one. SAT has found two input bits without
guessing either of them.

Run [the full adder example](../examples/majority.smt2) from the repository root.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify --incremental logic/examples/majority.smt2
```

The first query asks for a disagreement between majority and the upper
bit of the two-bit sum. It is UNSAT. The next query sets a to zero
and the carry out to one. The model gives b = c = 1 and sum = 10 in
binary. Temporarily forcing c to zero is impossible. After popping the
constraints, c can be zero with a = b = 1.

## Comparing two words

Imagine subtracting b from a, starting with no borrow. A bit position
needs to borrow when b plus the incoming borrow exceeds a. If a is zero
either one suffices. If a is one both are required. This is precisely
`majority(¬a, b, borrow)`. The final borrow says that the unsigned
left operand is smaller. For signed words, flip both sign bits before
comparing. At width three this moves the bit pattern 100 (−4) to 000,
and 011 (+3) to 111. Order within each sign group is unchanged.

The [translator](../src/lower.c) uses majority for the carry of addition
and for subtraction implemented as a + ¬b + 1. It uses the borrow rule
for eligible comparisons. With two equal inputs the majority is that
input. With two opposite inputs the third one decides. A constant zero
reduces majority to AND and a constant one reduces it to OR.

There are two exceptions. If every ordering test compares against a
constant, the translator keeps the original selectors. A comparison
against a constant often folds to a simpler expression already. Also,
the sum bit still needs the parity of its inputs. Reusing that parity
for a carry costs four selector clauses, while a full majority costs six.
If the query could have more than 65,536 carry positions across its
additions and subtractions, the translator keeps the original encoding.
This limit is a heuristic. The number of potential carry positions for
a word of width w is w − 1 because the last carry is discarded.
The explicit slice comparator has its own encoding.

## Two changes that leave the truth table alone

For a conditional, `ite(c, x, y)` equals `ite(¬c, y, x)`. The
second form emits the clauses for the false branch first. A solver can
visit different assignments even when the clause count stays the same.

In simplified mode the translator tries this order and probes up to 128
gate-cache entries when an explicit conditional or an eligible carry
chain occurs and the variable estimate fits in the ordinary 65,536-entry
cache.
The separate [slice encoding](19-slices.md) retains its original gate
orientation. Restricting the extra probes preserves the existing clauses
for the two slow equality-only proof cases. An early experiment applied
probing more widely and changed a previously checked DIMACS hash. The
verifier caught it and we discarded that build.

For signed comparisons between slices, the translator now spells out
two ways to be smaller. Either only the first word is negative, or the
signs agree and the unsigned comparison holds. This lets it share the
gates in an explicit sign test. When the resulting query is a constant
false, the [solver bridge](../src/solve.c) can return UNSAT immediately.
The first clause fixes wire 1 to true and the final unit requires −1.
Incremental queries and proof exports still submit the full encoding.

## How the experiment caught a regression

The [paired runs](../benchmarks/retired_study.py) repeat the 98 cases
used in lesson 19. The [family study](../benchmarks/encoding_study.py)
then takes every ASP, RWS and Rubik problem in the retired sample.
The latter set has 148 problems and overlaps the first set. Do not
add the counts. Both runs use a one-second wall limit per process and
1 GiB of address space. The family study enables search statistics.

First we applied the carry and borrow change without the two guards.
That recovered the three target cases. But on ai01 four other ASP
problems went from a match to a timeout. On ai02 three did. Every
loss used fixed bounds throughout. Both hosts lost a graph colouring
problem and a blocked queens problem. The [pilot on ai01](../benchmark_results/encoding-1-pilot-neighbors-ai01.json)
and [pilot on ai02](../benchmark_results/encoding-1-pilot-neighbors-ai02.json)
show the cost of deciding from the three targets alone.

The pilot also increased the clause count of the largest OISC formulas.
A [temporary build](../benchmarks/operator_study.py) measured the
increase in the number of clauses and variables when each expression
was translated. If two expressions share a gate, only the first pays
for it. A separate count includes the true wire and query overhead.
The script checks that the totals match the uninstrumented binary.
The [pilot counts on ai01](../benchmark_results/encoding-1-pilot-operators-ai01.json)
and [ai02](../benchmark_results/encoding-1-pilot-operators-ai02.json)
motivated the cap on carry positions. All of these inputs are now
development data. The rules need a fresh test before any default changes.

## Results with the guards

On both hosts the new build matched 72 of the 98 expected answers. It
kept every one of the 69 matches recorded in lesson 19. In a fresh run
the control got 69 on ai01 and 68 on ai02. The 16,888-bit signed
comparison exceeded one second on ai02 this time. The new encoding
finished that case in 106 ms and 122 ms respectively. Its peak resident
size dropped from about 478 MiB to 84 MiB because a decision no longer
needs to import the contradictory circuit into SAT.

| Target | Previous ai01 / ai02 | New ai01 / ai02 |
| --- | ---: | ---: |
| ASP Hamiltonian path | timeout / timeout | 738 / 554 ms |
| RWS workforce scheduling | timeout / timeout | 419 / 354 ms |
| Rubik bounded model check | timeout / timeout | 694 / 513 ms |

Each host regenerated all 72 answers. Z3 accepted 19 models and
DRAT-trim verified 53 proofs. The three separate slow native exports
still exceeded five seconds. Their ordinary DIMACS hashes matched
the inputs with independent proofs. In the 512-script development
suite the simplified solver retained 510 matches, including 188 checked
models and 322 checked proofs. The other two inputs had sort errors.

| Host | 98 cases | 512 development scripts | Family and memory experiments |
| --- | --- | --- | --- |
| ai01 | [Before](../benchmark_results/encoding-1-before-ai01.json) · [After](../benchmark_results/encoding-1-after-ai01.json) · [Checks](../benchmark_results/encoding-1-evidence-ai01.json) | [Run](../benchmark_results/encoding-1-dev-ai01.json) · [Models](../benchmark_results/encoding-1-dev-models-ai01.json) · [Proofs](../benchmark_results/encoding-1-dev-proofs-ai01.json) | [Families](../benchmark_results/encoding-1-neighbors-ai01.json) · [Operators](../benchmark_results/encoding-1-operators-ai01.json) |
| ai02 | [Before](../benchmark_results/encoding-1-before-ai02.json) · [After](../benchmark_results/encoding-1-after-ai02.json) · [Checks](../benchmark_results/encoding-1-evidence-ai02.json) | [Run](../benchmark_results/encoding-1-dev-ai02.json) · [Models](../benchmark_results/encoding-1-dev-models-ai02.json) · [Proofs](../benchmark_results/encoding-1-dev-proofs-ai02.json) | [Families](../benchmark_results/encoding-1-neighbors-ai02.json) · [Operators](../benchmark_results/encoding-1-operators-ai02.json) |

## Did the gains transfer?

We ran both simplified builds on all 148 family cases, alternating
which build ran first. Whenever the first outcomes differed, and on
the three original targets, we ran two additional pairs and used the
majority outcome for each build. Other inputs have one run per build.

| Family | Cases | ai01 before → after | ai02 before → after |
| --- | ---: | ---: | ---: |
| ASP | 121 | 31 → 36 | 35 → 39 |
| RWS | 20 | 13 → 15 | 13 → 15 |
| Rubik | 7 | 3 → 4 | 3 → 4 |
| Total | 148 | 47 → 55 | 51 → 58 |

Neither host lost a match under this rule. Timing still matters. On
ai01 the candidate missed Sudoku once and then finished in 977 and
981 ms. The control also missed once. On ai02 the control recovered
a dominating-set case on the two repeats. On first attempts alone the
score was 47 → 54 on ai01 and 50 → 58 on ai02.

We verified every candidate match, including any case that finished
only on a repeat. Z3 checked 43 and 46 models respectively. On each
host DRAT-trim checked 12 proofs. The blocked-queens proof exceeded
the five-second export limit, so we kept the failed attempts and
[retried](../benchmarks/encoding_retry.py) with the existing 90-second
limit. Export took [17.1 seconds on ai01](../benchmark_results/encoding-1-retry-ai01.json)
and [14.9 seconds on ai02](../benchmark_results/encoding-1-retry-ai02.json).
The proof checker took another 8.7 and 8.9 seconds, respectively.
Evidence production is separate from decision timing.

## What caused the improvement?

For each target we also ran three five-second profiles per build and
per temporary variant. These are the median wall times in milliseconds.
The first number is ai01 and the second is ai02. Each variant restores
one piece of the earlier implementation.

| Variant | ASP | RWS | Rubik |
| --- | ---: | ---: | ---: |
| Previous build | 1722 / 1548 | 1482 / 1519 | 2600 / 2546 |
| Candidate | 580 / 512 | 364 / 349 | 540 / 503 |
| Earlier carry | 987 / 879 | 1452 / 1423 | 486 / 495 |
| Earlier borrow | 897 / 789 | 357 / 344 | 527 / 498 |
| Earlier conditional order | 585 / 502 | 368 / 338 | 2643 / 2693 |
| Earlier cache probing | 587 / 502 | 782 / 726 | 523 / 496 |

| Target | Clauses before → after | Conflicts before → after | Propagations before → after |
| --- | ---: | ---: | ---: |
| ASP | 171,658 → 174,718 | 54,306 → 19,408 | 6,174,874 → 2,687,524 |
| RWS | 92,059 → 89,195 | 45,822 → 4,133 | 10,881,806 → 2,716,658 |
| Rubik | 25,314 → 25,314 | 98,464 → 18,090 | 9,302,772 → 2,242,743 |

On ASP the solver benefits from more clauses. On RWS both the carry
and the extra probes matter. On Rubik changing only the branch order
restores the old conflict count even though the clause count never
changes. There is no general rule that one branch order wins.
The solver keeps simplification opt-in.

## Which operations dominate the large formulas?

The [six memory cases](20-memory.md) still exceed the memory budget
on the five-second diagnostics. Avoiding extra carry clauses reduced
the largest two OISC circuits from 14,458,077 and 14,868,537 clauses
in the pilot to 13,947,074 and 14,354,616. That restores their previous
size. The following counts agree across the two hosts.

| Input | Largest contributor | Share of clauses |
| --- | --- | ---: |
| OISC SRLI-SAFE-512-512 | Conditional | 30.4% |
| OISC SRL-SAFE-512-512 | Conditional | 31.2% |
| OISC SRLI-SAFE-256-256 | Conditional | 31.4% |
| OISC SRL-SAFE-256-256 | Conditional | 32.9% |
| Brummayer maxxormaxorand256 | Conditional | 53.9% |
| Brummayer smulov4bw1024 | Multiplication | 99.6% |

A clause count measures translation volume. To identify the most
expensive SAT data structures we still need allocation measurements
inside the backend.

## Reproduce

Read and check the archived results offline from the repository root.

```sh
python3 logic/benchmarks/test_report.py RetiredStudyTests
```

For Linux measurements follow the [input setup](17-holdout.md#reproduce-the-study).
Use the same working directory and SAT library for both builds. Save the
previous binary and its scores **before** rebuilding. The archived control
used source digest prefix `9d898930` and the candidate used `9de821c0`.
Use fresh output paths. The family driver checks that the saved binary
matches its scores and that both builds use the same backend.

```sh
make -C logic smt
cp logic/build/release/bsat-smt logic/build/control
python3 logic/benchmarks/retired_study.py logic/build/control.json
```

After applying the candidate changes, run the following commands. Follow
[lesson 18](18-regressions.md#reproduce) for the separate 512-script checks.

```sh
make -C logic test
make -C logic sanitize
PATH="$PWD/logic/build/bench/bin:$PATH" python3 logic/tests/test_rewrites.py logic/build/release/bsat-smt --z3
python3 logic/benchmarks/retired_study.py logic/build/candidate.json
python3 logic/benchmarks/retired_verify.py logic/build/candidate.json logic/build/checked.json
python3 logic/benchmarks/encoding_study.py logic/build/control logic/build/control.json logic/build/families.json
python3 logic/benchmarks/operator_study.py logic/build/operators.json
```

The family driver saves its report and exits with an error if any
answer is unchecked. For a timed-out UNSAT export, retain the original
report and run the retry separately.

```sh
python3 logic/benchmarks/encoding_retry.py logic/build/families.json logic/build/retry.json
```

The [C tests](../tests/test_logic.c) check the variable count for both
comparison encodings and conservative query budgets. The [backend test](../tests/test_backend.c)
checks that a folded contradiction clears the old model and still needs
the backend for proof production. The [rewrite suite](../tests/test_rewrites.py)
checks equal, complementary and constant operands with an integer
oracle. Z3 agreed on all 3,206 queries.

## Try it

A two-bit comparator starts with a borrow of zero. What happens for
a = 01 and b = 10, first as unsigned words and then as signed words?

**Answer.** The low bit needs no borrow. The high bit subtracts one
from zero, so the unsigned comparison reports 1 < 2. Flipping the two
sign bits gives 11 and 00. There is no final borrow. The signed
comparison correctly rejects 1 < −2.

[Previous](20-memory.md) · [Contents](README.md) · [Next](22-memory.md)
