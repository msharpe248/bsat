# 45. When does a small count rule out a pair?

Suppose three switches each add one to a two-bit counter when on.
If the final count is below two, can the first and third switches
both be on? What if there are four switches?

Run [the example](../examples/counter-pairs.smt2) from the repository root.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/counter-pairs.smt2
```

The first answer is `unsat`. Two switches already contribute two,
and the third can bring the sum only to three. The second answer is
`sat`. Four increments fit in a two-bit register by wrapping back to
zero. This is why the width matters even when the comparison is
against a tiny constant.

## From conditional equations to clauses

A **guard** is a Boolean expression that selects when a rule applies.
As in [lesson 41](41-control-bits.md), two implications can describe
one increment. With guard g true, `(= (bvsub y x) #b01)` says that
the new value y minus the previous x is one modulo four. With g
false, `(= y x)` copies the old value. The first position uses a
similar pair assigning one or zero. See the [SMT-LIB definitions of
bit-vector operations](https://smt-lib.org/theories-FixedSizeBitVectors.shtml).

By induction, the value at position j equals the sum of the first
j guards modulo 2^w, where w is the counter width. A chain of
n positions with n < 2^w cannot wrap. Every prefix is then at most
the final count. This gives three useful consequences.

| If the comparison is true | What must follow |
|---|---|
| Unsigned count below one | Every guard is false. |
| Unsigned count below two | In every prefix, all bits above bit zero are clear. |
| Unsigned count below two | No two positions both contribute one. |

Let t denote `(bvult z #b10)`, an unsigned comparison. For the first
and third switches a and c, the last consequence gives the clause
`¬t ∨ ¬a ∨ ¬c`. If t and a are true, propagation immediately fixes c
false. Keeping ¬t in the clause matters. If the count is two and the
comparison is false, a and c may both be true.

[The implementation](../src/lower.c) requires both implications to
be mandatory conjuncts and checks the guard and operands. It follows
at most 32 positions back to a proved zero-or-one start. A missing
link, a cycle or possible wraparound prevents the extra clauses.
A comparison against two costs at most n(w−1) binary clauses and
n(n−1)/2 clauses of length three. A comparison against one costs n.
The pass stops before exceeding 65,536 extra clauses.

The simplified solver tries this encoding for 4,096–8,191 potential
carry positions with at least 128 unsigned comparisons against two.
This range keeps the ordinary SAT preprocessing policy. Larger
batches retain the [earlier policy](41-control-bits.md). A retained
incremental handle skips these substitutions because a later pop
can remove a required implication. The [tests](../tests/test_counter_pairs.py)
exercise all 16 switch settings with the optimization enabled, then
remove or change premises and compare the results with Z3.

## A second limit on overlapping windows

The Bruttomesso case had a different cause. Its long ANDs join bits
of overlapping windows inside each alternative. If every alternative
contradicts a required mismatch, the query is impossible. The proof
is the one in [lesson 39](39-word-choices.md).

The parser builds an AND of many terms as a left-associated tree.
Walking the left side in a loop lets a list of 160 operands fit
within the 128-frame recursion limit. Each visit still consumes work.
The temporary equality table is cleared between alternatives. The
budget now charges a unit per block of 16 integers cleared together
and one per expression slot scanned. The limits are 65,536 slots,
262,144 SAT variables and 4,194,304 work units. A skipped or incomplete
check falls back to SAT.

A folded contradiction can give a very short SAT proof. That proof
relies on the logic that produced the contradiction. To test it
independently, [the source checker](../benchmarks/check_windows.py)
asked Bitwuzla to decide all five changed window formulas. All five
were UNSAT. Changing the first required mismatch to equality admits
a model in every case. Z3 accepted all five assignments from BSAT.

## Measurements

The [previous lesson](44-search-policies.md) identified one shared
ASP timeout and one Bruttomesso timeout on ai01. Instrumented runs
gave the same operation counts on both hosts.

| Input | Clauses before → after | Decisions before → after | Propagations before → after |
|---|---:|---:|---:|
| ASP blocked queens | 226,938 → 127,140 | 29,693 → 2,088 | 4,395,965 → 1,596,118 |
| Bruttomesso windows | 123,595 → 123,595 | 764,646 → 0 | 7,534,243 → 0 |

The window translation changes the final query literal and keeps
the gate definitions. In two alternating trials per host its wall
time fell from 749–761 ms to 11–14 ms. The ASP case fell from
827–892 ms to 209–245 ms including complete model output.

Across 158 neighbors, matches increased from 143 to 155 out of 316
trials on ai01 and from 150 to 163 on ai02. Four more blocked queens
inputs and two more window inputs went from zero to two matches per
host. No neighbor lost a match overall. Each host verified 47
neighboring UNSAT proofs and the focus window proof with drat-trim.
The [translation comparison](../benchmarks/word_compare.py) changed
13 ASP and five window inputs and left all 41 earlier release inputs
unchanged. The ten mask witnesses passed.

The highest recorded resident memory among the changed window inputs
fell from 136.8 to 25.2 MiB on ai01 and from 136.6 to 25.3 MiB on ai02.
For the changed ASP inputs it fell from 82.0 to 48.5 MiB and from 81.9
to 48.2 MiB respectively. These maxima cover both rounds, including
timeouts. They describe the complete solver process. They do not
isolate the temporary table allocation.

The full comparison used the same 1,024 development inputs, six
workers, one second of wall time and 1 GiB per process. Matching SAT
answers require a complete assignment replayed separately in Z3.
PAR-2 averages elapsed time with two seconds charged per miss.

| Host | Prior BSAT | Simplified BSAT | Bitwuzla | BSAT / Bitwuzla PAR-2 (s) | ASP / windows (s) |
|---|---:|---:|---:|---:|---:|
| ai01 | 634 | 641 | 500 | 0.829 / 1.097 | 0.313 / 0.014 |
| ai02 | 642 | 650 | 522 | 0.808 / 1.062 | 0.263 / 0.015 |

Both hosts retained every previous match, including the 128 earlier
targets, and solved both focus cases. Bitwuzla alone solved four
cases on ai01 and six on ai02, with no overlap between those sets.
Eight changed ASP inputs still timed out on ai01 and seven on ai02.
One additional ai02 match came on an unrelated input at 0.999 s.
The development sample has guided tuning. A release decision still
needs fresh project groups.

The separate 512-input suite again produced 188 checked models and
322 checked proofs per host. Two inputs failed sort checking.

## Reproduce the study

Use the caches and build instructions in [lesson 44](44-search-policies.md).
Run on each Linux host from the repository root.

```sh
make -C logic smt
d="$PWD/logic/build/lesson45"
mkdir "$d"
python3 logic/benchmarks/scan_control.py --border "$d/before"
python3 logic/benchmarks/word_study.py "$d/after.json" --border --candidate-profile
python3 logic/benchmarks/word_study.py "$d/focus.json" --border --control "$d/before"
python3 logic/benchmarks/word_study.py "$d/neighbors.json" --border --control "$d/before" --group neighbors
python3 logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 logic/benchmarks/external_run.py "$d/dev.json" --run candidate --cpu 2
python3 logic/benchmarks/external_models.py "$d/dev.json" "$d/models.json" --cpu 2
python3 logic/benchmarks/external_proofs.py "$d/dev.json" logic/build/bench/drat-trim "$d/proofs.json"
```

On macOS build the same control and use the [pinned solvers](35-timed-models.md).
The window checker selects its inputs from the archived comparison.
The [offline tests](../benchmarks/test_border.py) read the
[border-1 reports](../benchmark_results/).

```sh
python3 logic/benchmarks/word_compare.py --border "$d/before" "$d/dimacs.json"
python3 logic/benchmarks/check_windows.py "$d/source.json"
python3 logic/benchmarks/mask_witnesses.py
python3 logic/benchmarks/test_report.py
```

## Try it

If the first and third positions share the same guard a, does the
pair clause still hold?

**Answer.** Yes. One true guard contributes at two positions. The clause
reduces to ¬t ∨ ¬a. With a nonwrapping sum below two, a must be false.

[Previous](44-search-policies.md) · [Contents](README.md) · [Next](46-shift-obligations.md)
