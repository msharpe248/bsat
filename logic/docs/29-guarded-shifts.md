# 29. When is a shortcut safe?

Suppose two programs read the same register number. All corresponding
registers agree except one. Can the solver replace one read with the
other? Now suppose we want a circuit that multiplies an input by 15.
Can the solver try an especially simple circuit first?

The first question concerns **every** possible execution. The second
asks for **one** working example. This difference determines what we
have to prove before accepting a result.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/guarded-read.smt2
logic/build/release/bsat-smt --simplify logic/examples/shift-chain.smt2
```

Both examples use [fixed-size bit-vectors](https://smt-lib.org/theories-FixedSizeBitVectors.shtml).
A word of width w holds an unsigned value from 0 through 2^w − 1.
Arithmetic wraps modulo 2^w. A signed comparison interprets the upper
half as negative. For example, four-bit 1001 means 9 unsigned and −7 signed.

## Which conditions are forced?

The [register example](../examples/guarded-read.smt2) asserts a choice.
One arm requires p and x = y. The other excludes p and excludes x ≠ y.
Every allowed execution therefore has x = y. The read returns y on the
ordinary path and y − 1 on the special path. It must have its top bit
clear. The question is whether the read can disagree with x.

With the special path excluded, the answer is UNSAT. Remove just that
temporary assumption and x = y = 1 gives a read of 0, so the answer is
SAT. Carrying the exclusion across queries would lose this model.

The [translator](../src/lower.c) collects facts from the asserted Boolean
expression. A required conjunction needs both children. A disjunction
known to be false needs both children false. Negation reverses the
required truth value. For a choice, intersect the facts of its alternatives.
If an earlier fact rules out one alternative, keep the other. An equality
in just one possible branch gives no license to merge registers.

This pass runs only in the optional word simplifier for circuits with
a top-bit test. It makes two passes, examines at most 64 unresolved
choices and limits each side to 128 facts and 256 visits. Visits count
because a shared subexpression can have exponentially many paths to it.
Incompleteness costs opportunities to simplify. It never authorizes
guessing a premise.

The translator encodes a mandatory equality between word variables
**before** later reads can reuse its input wires. It also preserves the
comparisons that justify a count bound. In term order, each substitution
agrees with its original expression whenever the preceding mandatory
comparisons hold. The asserted Boolean structure still requires those
comparisons. No fact becomes a permanent assumption when the query ends.

## When can a loop stop?

In [lesson 28](28-interval-scans.md) a loop copies the top w − k bits of
a word. At iteration i it tests w − k = i. If 0 ≤ k ≤ 31, then every
test with i < w − 31 is false. At width 512 the first 481 tests cannot
stop the loop. The simplifier replaces these tests with false and lets
ordinary gate simplification remove the resulting choices. It does not
replace the whole loop with a shift.

The implementation records up to 16 bounded words. It requires both
signed bounds and identical count wires. With only k ≤ 3 signed, the
four-bit value k = 1001 is allowed, and 12 − k = 3 holds. Treating the
upper bound as unsigned would wrongly rule out that stop. The
[regression tests](../tests/test_guarded.py) remove each bound, change
the polarity of a branch and vary the stop across the signed boundary.

### Probing the original programs

The [study](../benchmarks/scan_study.py) keeps the input assertions
and asks whether each of three claims can fail. The two register reads
must agree, the masked count must equal the loop count, and the loop
count must be at most 31. The first real top-bit test stays reachable
via a tautology, so the same simplifier runs without fixing the bit.
The fourth query removes the third program assertion, which includes
the register precondition, and asks for differing reads again.

On both hosts BSAT and Bitwuzla agreed on twelve UNSAT results and
four SAT counterexamples. Z3 checked the four assignments and DRAT-trim
checked all twelve SAT-level proofs per host. These are separate
questions from proving equivalence of the complete programs.

| Program | Clauses before → after | Peak resident MiB on ai01, rounded down |
| --- | ---: | ---: |
| Register shift, 256 bits | 1,732,138 → 1,235,366 | 228 → 159 |
| Immediate shift, 256 bits | 1,552,098 → 1,103,778 | 190 → 145 |
| Register shift, 512 bits | 4,255,256 → 2,463,471 | 534 → 318 |
| Immediate shift, 512 bits | 3,895,248 → 2,200,299 | 496 → 291 |

All four complete programs still exhausted two seconds of SAT CPU time.
The solved set among 29 search cases stayed at seven on
[ai01](../benchmark_results/scan-1-study-ai01.json) and eight on
[ai02](../benchmark_results/scan-1-study-ai02.json). All six former
memory failures stayed within 1 GiB. Some smaller cases used more memory
despite fewer clauses, including the 28-bit register shift on ai01.

## Finding one circuit for 15

Multiple constant multiplication (MCM) asks how to share operations
when multiplying a variable by fixed constants. A left shift by j
multiplies a coefficient by 2^j, modulo the word size. In the
[five-bit example](../examples/shift-chain.smt2) choose a = 1, b = 0,
c = 2 and d = 0. The intermediate coefficient m is 2 + 1 = 3 and the
output is 12 + 3 = 15. Adding a = b makes m even, so the output cannot
be odd. Popping that assertion restores the original solution.

The [model search](../src/solve.c) makes a table indexed by possible
intermediate coefficients. It stores shift amounts for one way to make
each value, then looks for one or two outputs that can share that row.
For two interchangeable outputs it tries both assignments of the
targets. Addition, subtraction and bitwise OR are candidates.
A table entry can come from an inactive branch, or two operations
may disagree on a shared shift amount. **Every proposal is evaluated
against the entire original expression graph.** Only a true root yields
SAT. A miss continues through normal SAT solving.

The table has at most 4,096 rows for widths through 12. The search
bounds the graph at 65,536 slots, allows eight million enumeration
steps and replays up to 16 rows per assignment of targets. It skips
some legal wrapping computations to keep the search small. Explicit
wire or variable limits, cancellation callbacks and proof requests
bypass the shortcut. SAT CPU time excludes this work, so the main
comparison measures wall time from process launch.

## What changed on the retired sample?

The one-second limit includes reading and deciding the formula.
Certificates and printed models were checked separately. Only BSAT
was rerun here. Reference scores come from the [earlier four-way
comparison](27-comparison.md).

| Matches | [ai01](../benchmark_results/scan-1-candidate-ai01.json) | [ai02](../benchmark_results/scan-1-candidate-ai02.json) |
| --- | ---: | ---: |
| Simplified BSAT, 1,024 cases | 528 → 540 | 541 → 552 |
| Targeted 98 | 93 → 93 | 93 → 93 |
| Other 926 | 435 → 447 | 448 → 459 |
| Bitwuzla, other 926 | 469 | 484 |
| External development | [510 / 512](../benchmark_results/scan-1-dev-ai01.json) | [510 / 512](../benchmark_results/scan-1-dev-ai02.json) |

Both machines gained the same 11 MCM cases. The nine selected in
advance all finished in under 29 milliseconds in the main runs, with
zero SAT decisions in the profiles. All nine selected float cases
still missed one second. With two seconds of SAT CPU time, six float
cases finished on ai01 and seven on ai02. These are floating-point
programs already encoded as bit-vectors, outside native floating-point
theory support.

The main runs gained 13 and 12 cases respectively. Each lost one,
`gryzzles.6.lp` on ai01 and `newton.8.1.i` on ai02.
[All 16 changed scores](../benchmark_results/scan-1-changed.json)
had byte-identical exported SAT formulas before and after. Model
search can avoid building those formulas. The [149 earlier circuit
comparisons](../benchmark_results/scan-1-dimacs.json) also kept their
lesson 28 fingerprints.

Z3 checked 279 and 286 assignments. DRAT-trim checked 259 and 263
proofs. The remaining two and three UNSAT formulas matched previously
[certified CNFs](../benchmark_results/holdout-1-independent.json)
by digest. A proof covers the translated CNF, so correct translation
remains part of the trust boundary. The external suite retains two
input errors. All scores are development measurements.

## Reproduce

Use the [pinned Linux setup](17-holdout.md#reproduce-the-study) with
the cached inputs. Run from the repository root, setting host to the
appropriate archived machine. The control builder checks the earlier
source digest before compiling in a fresh directory.

```sh
make -C logic test
make -C logic sanitize
PATH="$PWD/logic/build/bench/bin:$PATH" python3 logic/tests/test_rewrites.py logic/build/release/bsat-smt --z3
host=ai01
base=logic/build/lesson28
python3 logic/benchmarks/scan_control.py "$base"
old="$base/logic/build/release/bsat-smt"
python3 logic/benchmarks/interval_study.py "logic/benchmark_results/rematch-1-candidate-$host.json" "$old" logic/build/scan.json --control-source "$(cat "$base/source")"
python3 logic/benchmarks/scan_study.py "$old" logic/build/scan.json logic/build/study.json
python3 logic/benchmarks/ripple_compare.py logic/build/scan-dimacs.json
python3 logic/benchmarks/changed_queries.py --scan "$base/logic/src/lower.c" logic/build/scan-changed.json
```

The last command selects changes from the two archived pairs. The
[offline tests](../benchmarks/test_report.py) check the pairings,
case sets, limits, outcome counts and evidence coverage.

## Try it

For a six-bit word, a loop tests 6 − k = i and the path requires
0 ≤ k ≤ 2. Which test is the first one that might succeed? What
changes if the upper bound holds on only one possible path?

**Answer.** Test 4 can succeed with k = 2. Without the upper bound
on the other path, even test 0 could succeed with k = 6.

[Previous](28-interval-scans.md) · [Contents](README.md) · [Next](30-booth.md)
