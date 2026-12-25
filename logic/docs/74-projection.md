# 74. Which inputs survive translation?

Suppose an SMT solver is given a Boolean input `a` and the assertion
`a`. A faulty translator emits clauses that require `a` to be false.
The original formula has a solution. So do the clauses. A test that
only compares the two SAT answers passes.

Fix `a` to true **after** translation. Now the original accepts that
input and the clauses reject it. Fixing `a` to false reveals the
opposite error. These two tests ask a stronger question. Which inputs
actually work?

## Read the exported problem

Run the [example](../examples/projection.smt2) from the repository root.

```sh
make -C logic -j5 smt translation
logic/build/release/bsat-smt --strict-order --simplify logic/examples/projection.smt2
logic/build/release/test_translation --strict-order --simplify logic/examples/projection.smt2
```

The ordinary CLI returns `sat`. The second program is a
[test driver](../tests/test_translation.c). It uses the same command
reader, compiler and lowering code. At each check it calls the C
library's `bl_dimacs` and skips SAT search. The line `unknown` following
each exported problem separates consecutive exports in the test
stream. It is outside the DIMACS file. The export starts like this.

```text
c bits 2 2 @2
c bits 4 2 @3
c bits 6 1 @4
p cnf 10 17
1 0
```

The problem contains ten Boolean variables and seventeen clauses.
Variable 1 is fixed to true. Each comment starting with `c bits` gives
a starting variable number, a width and an input name. The language
frontend creates internal names in declaration order. We intentionally
declare an unused Boolean first. It takes the name `@1` and needs no
SAT variable.

| Source input | Internal name | Low bit | High bit |
|---|---|---:|---:|
| Two-bit word x | `@2` | 2 | 3 |
| Two-bit word y | `@3` | 4 | 5 |
| Boolean p | `@4` | 6 | — |

The example asserts that x and y are equal. It chooses x when p is
true and y otherwise. Call the chosen value v. Shifting v left by one
and then logically right by one clears its high bit. Subtracting the
result from v gives zero precisely when that bit was already clear.

| x | y | p | Assertion |
|---:|---:|---|---|
| 0 | 0 | either | true |
| 1 | 1 | either | true |
| 2 or 3 | same as x | either | false |
| any | different from x | either | false |

Only four of the 32 input assignments work. Take x = 1, y = 1 and
p = false. The low bits must be true, both high bits false, and the
selector false. A **unit clause** contains a single literal. Append
these five unit clauses and increase the clause count by five if you
write out the new problem.

```text
2 0
-3 0
4 0
-5 0
-6 0
```

There is still a solution. Changing the third unit to `-4 0` fixes
y to zero instead, which makes the equality impossible.

## What the test establishes

The **projection** of a set of solutions keeps only the coordinates
we care about. Here those are the original input bits. The extra
variables introduced for gates may take any values that satisfy the
clauses. For a source formula F and its clauses C we check the following
equivalence for every assignment x to the source inputs.

```text
F(x) is true  ⇔  there exists a setting of the gate variables g
                  for which C(x, g) is true.
```

The forward direction catches a translation that has lost a valid
input. The reverse direction catches an extra solution. A translation
may leave some gate values unconstrained. The test requires at least
one extension of each valid input, with no uniqueness requirement.

Why keep the input pins out of the original formula? A simplifier
could spot a known constant in the source and replace the very
circuit under test. The [checker](../tests/test_translation.py)
exports each symbolic formula once per configuration, then repeatedly
uses the same clauses with different input pins.

1. Check that each expected input has one disjoint, correctly sized
   range inside the DIMACS header. Skip the deliberately unreachable
   declaration. A reachable input can become irrelevant to the answer
   and still needs a valid mapping.
2. Evaluate the formula on the source values using Python Booleans and
   integers. For two's complement, subtract 2 to the power of the word
   width from a value whose top bit is set before signed operations.
3. Assign the input literals and propagate units. When all but one
   literal of a clause are false, the remaining one must be true.
   A completely false clause rules out the current partial assignment.
4. If unresolved clauses remain, choose a free literal and try both
   polarities as needed. This small independent SAT algorithm is known
   as DPLL. It succeeds when every clause has a true literal. Compare
   its answer with the source evaluation.

The Python checks include deliberately overlapping ranges, swapped
inputs, an extra contradictory clause and a missing constraint. Each
corruption has to be caught. An optional Z3 run checks the original
SMT-LIB formulas under the same input assignments, independently of the
Python predictions.

## A mapping bug this check exposed

When an asserted equality forces x and y to agree, later operations
can reuse x's wires for y. The [simplifier](../src/lower.c) first
emits the equality over the original ranges. It can then overwrite
the working wires for y. The old exporter read those working wires
after simplification and printed this pair of comments.

```text
c bits 2 2 @2
c bits 2 2 @3
```

The clauses still related variables 2–3 to 4–5. The comments had
lost the independent location of y. In particular, reading an equal
pair from a successful SAT model could hide the problem. The overlap
check detects it directly.

During export the first such substitution now allocates a table with
one integer per term through the root. Before redirecting an input
for the first time the writer saves its original starting ID. Further
substitutions leave that saved ID alone. The table is released after
writing the map or on failure. Ordinary search and exports without
this substitution need no extra table.

Comparing the previous and updated builds on all 1,098 exports found
six corrected maps. The three affected examples involved equality,
repeated substitution and equality together with a mask constraint.
Each changed in both simplified configurations. Every problem line and
clause section was byte-for-byte identical between the two builds.

## Scope and cost

Each configuration checks 366 formulas and 30,786 assignments. This
includes the [43 word operator families](operators.md) at input widths
one through four. We inspect each result bit with a separate predicate.
The examples also exercise shared Boolean terms, conditional choices,
folded inputs, required zero slices and aliases. All 92,358 comparisons
passed across ordinary, simplified and simplified incremental lowering.
Z3 confirmed all 30,786 source predictions.

This is bounded testing. There are 2ⁿ assignments to n independent
input bits, and a general Boolean search can branch exponentially.
This pass exercises the incremental encoding policy through fresh
exports. [Lesson 75](75-wide-assumptions.md) adds a separate check
with a retained SAT solver. The
[release assessment](coverage.md) still requires evidence for larger
circuits, other theories, rewrites and the exact queries sent to SAT.
A [Boolean proof](10-assurance.md) checks a separate part of that chain.

## Competition regressions

The [paired study](../benchmarks/translation_pair.py) used the
[previous build](73-command-order.md#competition-regressions) and
the updated one. Both used simplification, with legacy let expansion
on the fifth sample. Times are mean milliseconds over six rounds.

| Sample and size | Host | Previous BSAT | Updated BSAT | Bitwuzla |
|---|---|---:|---:|---:|
| Fifth, 29 | [ai01](../benchmark_results/translation-1-fifth-ai01.json) | 1.94 | 1.93 | 4.00 |
| Fifth, 29 | [ai02](../benchmark_results/translation-1-fifth-ai02.json) | 2.30 | 2.25 | 4.45 |
| Third, 42 | [ai01](../benchmark_results/translation-1-third-ai01.json) | 35.67 | 35.86 | 54.75 |
| Third, 42 | [ai02](../benchmark_results/translation-1-third-ai02.json) | 41.61 | 41.94 | 54.76 |
| Fourth, 59 | [ai01](../benchmark_results/translation-1-fourth-ai01.json) | 1.92 | 1.92 | 4.08 |
| Fourth, 59 | [ai02](../benchmark_results/translation-1-fourth-ai02.json) | 2.20 | 2.19 | 4.65 |

All three matched all 780 trials per host. Z3 checked SAT assignments
and the BSAT builds agreed on their hashes. The 62 distinct UNSAT
exports per host passed drat-trim and matched the previous clause and
proof hashes. Both BSAT builds passed 240 Calysto repeats per host.
Mean times changed from 73.73 to 74.27 ms on
[ai01](../benchmark_results/translation-1-recheck-ai01.json) and
from 86.50 to 86.48 ms on [ai02](../benchmark_results/translation-1-recheck-ai02.json).

The wider run gave each solver one second per input on 1,024 retired
bit-vector problems. The two BSAT builds solved exactly the same rows
on each host. The last column gives the highest observed resident
memory for the updated BSAT process across these inputs.

| Host | Previous BSAT | Updated BSAT | Bitwuzla | BSAT peak MiB |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/translation-1-wide-ai01.json) | 642 | 642 | 501 | 345.3 |
| [ai02](../benchmark_results/translation-1-wide-ai02.json) | 650 | 650 | 520 | 335.1 |

A single pass can hide how often a problem finishes near the time
limit. These ten rows from earlier studies had twelve paired attempts
per build on each host. Each cell counts successful attempts.

| Row | [ai01](../benchmark_results/translation-1-cutoff-ai01.json) before → after | [ai02](../benchmark_results/translation-1-cutoff-ai02.json) before → after |
|---:|---:|---:|
| 85 | [11 → 11](../benchmark_results/translation-1-added-ai01.json) | [4 → 4](../benchmark_results/translation-1-added-ai02.json) |
| 217 | 12 → 12 | 12 → 12 |
| 228 | 1 → 0 | 12 → 12 |
| 316 | 0 → 0 | 6 → 6 |
| 495 | [12 → 12](../benchmark_results/translation-1-extra-ai01.json) | [12 → 12](../benchmark_results/translation-1-extra-ai02.json) |
| 617 | 12 → 12 | 12 → 12 |
| 730 | [1 → 0](../benchmark_results/translation-1-changed-ai01.json) | [12 → 12](../benchmark_results/translation-1-changed-ai02.json) |
| 869 | 0 → 0 | 4 → 5 |
| 890 | 12 → 12 | 12 → 12 |
| 1020 | 0 → 0 | 0 → 0 |

All changes in the repeated counts were a single attempt. These
measurements give no clear evidence of a speed change. They describe
one sample, two machines and a short time limit. A competition ranking
would require a representative field and competition conditions.

## Reproduce

Run the local checks from the repository root with Z3 on the search
path. The rollback test intentionally issues nine invalid commands.
The [report tests](../benchmarks/test_translation_study.py) read the saved
data offline.

```sh
make -C logic -j5 test
make -C logic -j5 sanitize
make -C logic -f tests/rollback.mk rollback
UBSAN_OPTIONS=halt_on_error=1 make -C logic -f tests/rollback.mk MODE=sanitize rollback
python3 -B logic/tests/test_translation.py logic/build/release/test_translation --z3
python3 -B logic/tests/test_theories.py logic/build/release/bsat-smt --cases 256 --z3
python3 -B logic/tests/test_models.py logic/build/release/bsat-smt --cases 256 --z3
python3 -B logic/benchmarks/test_report.py
```

On each Linux host prepare the [reference binaries and benchmark inputs](64-forced-shifts.md#reproduce).
The control builder checks the reconstructed lesson 73 source digest.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --translation "$d/base"
for group in fifth third fourth recheck
do
    python3 -B logic/benchmarks/translation_pair.py "$d/base" "$group" "$d/$group.json"
done
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/cutoff.json" 217 228 316 617 869 890 1020
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/extra.json" 495
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/changed.json" 730
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/added.json" 85
```

## Try it

Fix x = 2, y = 2 and p = true in the example. Can the gates be
assigned values that satisfy every clause?

The equality holds, but shifting clears the high bit of 2 and leaves
zero. The difference is 2, so the second condition fails. There is
no extension of those input bits to a satisfying assignment.

[Previous](73-command-order.md) · [Contents](README.md) · [Next, wide arithmetic and assumptions](75-wide-assumptions.md)
