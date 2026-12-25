# 28. Can two maxima have different witnesses?

**Goal.** Prove a bound on XOR using two different pairs of inputs
and test the assumptions behind a shortcut for shift loops.

## Try three bits

Take two unsigned words x and y, each ranging from 0 to 4. A set bit
in x XOR y points in one of two directions. Either x has the one and
y has the zero, or the other way around. Write these parts as
p = x AND ~y and q = ~x AND y. The tilde flips every bit. Their OR
is x XOR y.

| x | y | p | q | XOR |
| --- | --- | --- | --- | --- |
| 100 | 011 | 100 | 011 | 111 |
| 011 | 100 | 011 | 100 | 111 |

The largest p is 4. So is the largest q. No row reaches both maxima.
Simply taking 4 OR 4 gives 4, even though 7 is attainable. Run the
[example](../examples/directional.smt2) to see the impossible pair
and the two witnesses.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/directional.smt2
logic/build/release/bsat-smt --simplify logic/examples/shift-loop.smt2
```

## Why independent bounds work here

Let X = [a,b] and Y = [c,d] be nonempty unsigned intervals of the
same width. Let P and Q be the respective maxima of p and q over
X and Y. The following equality allows the two witnesses to differ.

```text
max XOR(X,Y) = max OR([0,P], [0,Q])
```

The right side is an upper bound because each actual pair p,q belongs
to those intervals. To prove that this upper bound is attainable,
consider the high bit and induct on the remaining width. With no bits
left both maxima are zero.

* If each interval has a fixed high bit, the high bits of p and q
  are fixed and cannot both be one. The best OR uses the one when
  available. Its lower problem is exactly the same construction on
  the two suffix intervals. An operand whose upper bound has high bit
  one must keep it to reach that best prefix.
* If both intervals cross the high-bit boundary H, each contains H−1
  and H. These two numbers have XOR equal to all ones. Both P and Q
  reach at least H, so H and H−1 are also available to the outer OR.
* Suppose only X crosses H and Y starts with zero throughout. An
  optimal XOR must take x from the high half. That restriction also
  maximizes the leading bit of p. The suffix of x can now be zero,
  so the maximum of q is still d, attained with x = H and y = d.
  The outer OR must likewise use the leading one of P. The suffix
  problem again satisfies the induction hypothesis.
* If Y starts with one throughout, x must instead come from the low
  half. That restriction also maximizes the leading bit of q. The
  suffix of x can be all ones at H−1, so p still attains ~c. Exchange
  x and y for the remaining case.

This proof uses complete intervals. For the disconnected set {0,4}
on both sides, P and Q are still 4, but attainable XOR values are
only 0 and 4. Filling in the missing values would invent a witness.

## Recognizing the program

[Lesson 26](26-extrema.md) derives the greedy maximum AND and its
dual minimum OR. Apply the same AND calculation to [a,b] with [~d,~c]
to obtain P, and to [~b,~a] with [c,d] to obtain Q. Complement reverses
the endpoints. The [translator](../src/lower.c) checks the ordering
and both zero lower bounds of the outer OR. It guards the equality
with a ≤ b and c ≤ d. For a comparison against a particular pair
x,y it checks all four membership bounds.

The direct maximum XOR program starts from the two upper endpoints.
At a bit with two ones, it tries to lower the first endpoint, then
the second if the first trial failed. A trial clears that bit and
sets every lower bit. The trial succeeds exactly when this largest
possible word with the cleared bit is still in range.

Why can we take the first success? A single feasible change maximizes
the current XOR bit. If both changes are feasible, either ordering
can still reach opposite suffixes by choosing the adjacent values
on either side of the boundary. If neither is feasible the two bits
are forced. With unequal bits, keeping them already gives one.
With two zeros, neither endpoint can rise. Each step therefore leaves
an optimal suffix available for the next iteration.

Maximum OR can stop at the first feasible change at two ones. One
operand keeps that bit and the other supplies every lower one. The
translator checks the enable signal before **each** operand update,
including the link from the second update to the next iteration.
It accepts subtraction of a single-bit mask in place of clearing
the bit only when that bit is known to be one on the chosen branch.

The [tests](../tests/test_extrema.py) enumerate the two sides of the
identity independently on 298,685 pairs of intervals through width
five. The generated SMT queries also check three-bit OR and XOR
against direct enumeration. Altering the subtraction, fill, priority,
first enable, later enables or interval endpoints exposes counterexamples.
These tests complement the SAT proof checks. The checks still trust
the translator to have identified the exact recurrence.

## How much of a shift loop is predictable?

The [four-bit loop](../examples/shift-loop.smt2) copies a bit from the
top of a data word to the bottom of an accumulator at every active
step. Once it has executed w − k steps it stops. After j active steps
the data is x shifted left by j and the accumulator contains the top
j bits of x, in order. This follows by shifting both words left once
and appending the old high bit to the accumulator. At j = w − k the
accumulator is x shifted right by k.

The bound matters. At w = 4 and k = 5 the unsigned subtraction wraps
to 15. None of the four iterations sees the stop value. The loop
copies x while a [logical shift](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
returns zero. The second query asks for just this counterexample.
The [small tests](../tests/test_shift_loop.py) leave the data symbolic
and try every representable count at widths 2, 3, 4, 5 and 8.

For w greater than 31 and 0 ≤ k ≤ 31, at least w − 31 steps must
execute. Initialize the two words after that many steps with constant
shifts and run only the last 31 steps. In the original programs the
register values can come from different conditional reads. The
[experiment](../benchmarks/loop_study.py) isolates the loop with
shared inputs and an explicit count bound. A general rewrite would
also have to establish those premises for the full program.

## Results on the two Linux hosts

We froze the four-solver comparison in [lesson 27](27-comparison.md)
and ran the [new version separately](../benchmarks/interval_study.py)
on all 1,024 inputs under the same limits. The last two columns give
the number of matches before and after the change.

| Run | ai01 | ai02 |
| --- | ---: | ---: |
| Complete retired sample | [523 → 528](../benchmark_results/rematch-1-candidate-ai01.json) | [535 → 541](../benchmark_results/rematch-1-candidate-ai02.json) |
| Targeted 98 within it | 92 → 93 | 92 → 93 |
| Remaining 926 | 431 → 435 | 443 → 448 |
| Separate profiles of 17 interval cases | 7 → 12 | 7 → 12 |
| External development | [510 of 512](../benchmark_results/rematch-1-dev-ai01.json) | [510 of 512](../benchmark_results/rematch-1-dev-ai02.json) |

Five cases changed from timeout to UNSAT on both hosts and needed no
SAT decisions in the new profiles. They cover the two 64-bit maxima,
the 128-bit AND and OR duality check, and the combined XOR identity
at 128 and 256 bits. Only the last belongs to the targeted set.

[Comparing the complete CNF](../benchmark_results/rematch-1-changed.json)
for all 16 cases whose status changed on either host found different
formulas only for those five gains. On the other eleven, results moved
both ways near the deadline. Both hosts lost three previous matches,
including the same Sudoku case. The new run gained three additional
matches on ai01 and four on ai02. Keep these timing changes in the
reported totals. [All 149 earlier comparisons](../benchmark_results/rematch-1-dimacs.json)
retained the lesson 26 encodings.

The candidate reports include checks for each successful decision.
On ai01 Z3 checked 267 models, DRAT-trim checked 259 new proofs and
two CNFs matched archived independent proofs. The corresponding counts
on ai02 were 275, 263 and three. The two external input errors remain.
Simplification stays opt-in.

In the isolated shift experiment the table gives clauses and SAT CPU
seconds, with a three-second search budget. Each arrow compares a
complete unrolling with the same computation starting after the
guaranteed steps. A dash denotes an exhausted budget.

| Width | Clauses | [ai01](../benchmark_results/rematch-1-loops-ai01.json) | [ai02](../benchmark_results/rematch-1-loops-ai02.json) |
| --- | ---: | ---: | ---: |
| 64 | 28,376 → 13,229 | 0.202 → 0.187 | 0.200 → 0.180 |
| 128 | 106,511 → 24,874 | 0.418 → 0.395 | 0.403 → 0.379 |
| 256 | 410,758 → 48,679 | 1.449 → 0.853 | 1.452 → 0.815 |
| 512 | 1,610,109 → 97,316 | — → 2.353 | — → 2.327 |

All seven successful shift proofs per host passed DRAT-trim. The
four full SRL and SRLI programs remain open. The separate Wienand
8-by-8 Booth multiplier exhausted three seconds on each host despite
having just 17,190 clauses. Its circuit splits the multiplier into
overlapping groups of bits, forms signed partial products and adds
them by columns. It needs a different approach from the shift loops.

## Reproduce

Use the saved executable, scores and source from the [comparison](27-comparison.md#reproduce).
Before rebuilding, save the corresponding `logic/src/lower.c` as
`logic/build/control.c`. Then build the new candidate on each Linux machine.

```sh
make -C logic test
make -C logic sanitize
PATH="$PWD/logic/build/bench/bin:$PATH" python3 logic/tests/test_rewrites.py logic/build/release/bsat-smt --z3
python3 logic/benchmarks/interval_study.py logic/build/scores.json logic/build/control logic/build/candidate.json
python3 logic/benchmarks/loop_study.py logic/build/loops.json
python3 logic/benchmarks/ripple_compare.py logic/build/dimacs.json
python3 logic/benchmarks/changed_queries.py logic/build/control.c logic/build/changed.json
```

The last command reads the archived score pairs for both hosts to
select cases. It links each version of the translator with the same
remaining objects. The [offline checks](../benchmarks/test_report.py)
reconstruct the selection, scores, generated loop hashes and coverage
of the evidence.

## Try it

Suppose the word width is eight and the count may be any value from
zero through three. What values should initialize the shortened loop
on x = 10110110? What does the loop return for k = 2?

**Answer.** Five iterations must execute. Data starts at 11000000
and the accumulator at 00010110. One more iteration appends a one,
giving 00101101. The remaining two iterations hold this value, which
is x shifted right by two.

[Previous](27-comparison.md) · [Contents](README.md) · [Next](29-guarded-shifts.md)
