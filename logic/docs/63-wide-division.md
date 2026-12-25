# 63. How many bits does the next subtraction need?

Suppose a circuit takes a three-bit sensor reading, pads it with
117 leading zeros and divides it by a 120-bit word. How much of a
120-bit divider does the solver need to build?

Try the [example](../examples/wide-division.smt2) from the repository root.

```sh
make -C logic -j6 smt
logic/build/release/bsat-smt --simplify logic/examples/wide-division.smt2
```

The reading is 5. The first query divides by 3 and returns SAT with
quotient 1 and remainder 2. The next query asks whether dividing by
2¹⁰⁰ could give any result other than quotient 0 and remainder 5.
It returns UNSAT. The final query divides by zero and returns SAT
with 120 ones for the quotient and 5 for the remainder.

## Follow the dividend from left to right

In [restoring division](08-division.md), each step brings down the next
bit and tries to subtract the divisor. If the subtraction would borrow,
we keep the value from before the subtraction. Otherwise we keep the
difference and write a one in the quotient.

Here is 101₂ divided by 011₂, after skipping the leading zero padding.

| Bits read | Shifted remainder with new bit | Divisor fits in this many bits? | Subtract? | Quotient bit | New remainder |
|---|---:|---|---|---:|---:|
| 1 | 1 | No | No | 0 | 1 |
| 10 | 2 | Yes | No | 0 | 2 |
| 101 | 5 | Yes | Yes | 1 | 2 |

After reading k bits the current prefix is at most 2ᵏ − 1.
The remainder of the previous prefix cannot exceed that prefix.
Shifting it left and inserting one more bit therefore fits in k bits.
A successful subtraction can only decrease it. This argument also
works when the divisor is zero, since subtracting zero changes nothing.

**Truncating the divisor alone is unsound.** If we keep only three bits
of 2¹⁰⁰, it looks like zero. That gives the wrong answer in the second
query. Before accepting a k-bit subtraction we require both of these facts.

* Every divisor bit at position k or above is zero, counting from position zero.
* Subtracting the low k bits produces no borrow.

The [translator](../src/lower.c) builds the first test once per width.
Starting at the top, each test adds one more zero bit to the previous
test. It stores the resulting Boolean wire in the quotient position
that will consume it. A skipped leading zero in the dividend contributes
a one to the quotient exactly when **the entire divisor is zero**.
That handles a zero dividend too, even if there are no remaining steps.

## What changes in the solver?

With `--simplify`, the translator first trims common leading zeros.
For widths of at least 64, it uses the growing prefix when the divisor
contains symbolic bits, can occupy more than half the word and the
existing scaled circuit has not already narrowed the divisor. A
symbolic bit is one whose value can depend on the inputs. Repeating a
symbolic sign bit does not make it a known zero.

For an n-bit word with m remaining dividend bits, the new circuit needs
at most m(m + 1)/2 one-bit subtraction steps and a linear scan of n
divisor bits. For the example that means six steps, down from 14,400.
A full-width dividend still needs quadratic work. The packed result
continues to serve both `bvudiv` and `bvurem`. The default translator
and its resource estimates are unchanged.

The [solver](../src/solve.c) also tries its existing concrete assignments
for divisions starting at 64 operand bits. It first tries 2 for each
word that can hold it, then tries setting the low half of each word to
ones. It evaluates the reachable expression graph on each assignment.
Only a true root gives SAT. Failure to find a witness sends the query
to normal lowering. Explicit wire or variable limits, cancellation
callbacks and proof requests bypass these attempts.

The [bit-vector theory](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
and [signed definitions](https://smt-lib.org/logics-all.shtml#QF_BV)
specify the exceptional results. The [integer oracle](../tests/test_divider.py)
checks unsigned division, signed division, remainder and modulus,
including signed minimum divided by −1. Each pinned answer must be
satisfiable and its negation impossible. The tests also read both
projections back from a model, change scopes and check a second layer
of zero padding. The [backend test](../tests/test_backend.c) checks that
a successful witness works without SAT search and that proof export
still reaches the backend.

## Count clauses separately from time

Compare the [earlier counts](../benchmark_results/labels-1-counts.json)
with the [new counts](../benchmark_results/division-1-counts.json).
The probe counts clauses emitted during each divider call and checks
the totals against the ordinary executable. Requesting counts forces
translation even when a concrete assignment would solve the query.

| Fifth sample input | All clauses before → after | Divider clauses before → after |
|---|---:|---:|
| `7b6e4602.smt2` | 1,552,586 → 264,313 | 1,411,943 → 129,234 |
| `d4af409b.smt2` | 1,339,371 → 445,231 | 1,286,449 → 396,206 |

The other 27 count records were unchanged. Several 120-bit and 124-bit
dividends in the first input were already zero or one. In the second,
the sign-extended dividends can still occupy the whole word. The big
time saving there comes from finding a satisfying assignment before
building the circuit.

## Compare the release builds

The [paired runs](../benchmarks/division_pair.py) rotated three solvers
over six passes on each retired sample. Both BSAT builds used
`--simplify` and both added `--expand-let-names` on the fifth sample.
Each run had one second and 1 GiB of address space. Times include model
output. The table gives mean wall time in milliseconds.

| Sample | Host | Lesson 62 | Updated | Bitwuzla |
|---|---|---:|---:|---:|
| Fifth, 29 | [ai01](../benchmark_results/division-1-fifth-ai01.json) | 17.74 | 3.25 | 4.03 |
| Fifth, 29 | [ai02](../benchmark_results/division-1-fifth-ai02.json) | 21.97 | 3.86 | 4.48 |
| Third, 42 | [ai01](../benchmark_results/division-1-third-ai01.json) | 38.10 | 35.97 | 55.23 |
| Third, 42 | [ai02](../benchmark_results/division-1-third-ai02.json) | 44.61 | 42.19 | 54.99 |
| Fourth, 59 | [ai01](../benchmark_results/division-1-fourth-ai01.json) | 1.92 | 1.92 | 4.09 |
| Fourth, 59 | [ai02](../benchmark_results/division-1-fourth-ai02.json) | 2.22 | 2.21 | 4.70 |

All three solvers matched all 780 trials per host. Z3 checked SAT
assignments separately, including the changed witness for `d4af409b`.
All 62 distinct updated UNSAT exports per host passed drat-trim.
This checks the proof against the emitted clauses. Correct translation
still depends on the argument above and independent semantic tests.

Peak BSAT resident memory on the fifth sample fell from about 180 MiB
to 40 MiB on both hosts. Bitwuzla used about 28 MiB. The overall mean
hides two different outcomes.

| Input | Host | Lesson 62 ms | Updated ms | Bitwuzla ms |
|---|---|---:|---:|---:|
| `7b6e4602` UNSAT | ai01 | 192.07 | 39.84 | 2.81 |
| | ai02 | 225.05 | 48.27 | 3.35 |
| `d4af409b` SAT | ai01 | 268.48 | 0.86 | 22.01 |
| | ai02 | 348.50 | 1.24 | 22.77 |

The UNSAT case still takes about fourteen times as long as Bitwuzla.
These inputs guided the work. The [fifth evaluation](61-fifth-evaluation.md)
remains a failed release evaluation.

## Does the UNSAT case even need division?

Two required conditions in `7b6e4602` already contradict each other.
Run the [reduced example](../examples/wide-shift-conflict.smt2).

```sh
logic/build/release/bsat-smt --simplify logic/examples/wide-shift-conflict.smt2
```

The first condition requires the one-bit word e8 to be nonzero.
Since e1 is at most itself, e4 is one. Sign-extending this one-bit
value fills all 120 positions with ones. To make e8 true, v0 must
equal that word. Zero-extending v0 gives a shift count of 2¹²⁰ − 1.

The second condition requires e25 to be nonzero. It is a logical
right shift of a 124-bit word by that count. Shifting every bit out
leaves zero. The two conditions are individually satisfiable and
jointly impossible, so the script prints SAT, SAT, UNSAT.

This suggests a future improvement. Look for required equalities
that force an out-of-range shift before translating independent
divisions. An equality in just one branch of a disjunction would
give no such guarantee.

## Check the older cases

A [separate comparison](../benchmarks/division_checks.py) ran each
of 20 Calysto inputs in both orders on each of six cores. Both builds
matched all 240 trials per host. Mean time fell from 78.59 to 73.52 ms
on [ai01](../benchmark_results/division-1-recheck-ai01.json) and
94.85 to 88.22 ms on [ai02](../benchmark_results/division-1-recheck-ai02.json).
The three changed wget circuits improved in all 36 pairs per host.
Keep watching `bin_eventlogadm_vc351381.smt2`. It slowed from 183.19
to 192.81 ms on ai01 and improved from 238.61 to 237.46 ms on ai02.

The 1,024-query comparison kept all 130 tracked cases. The earlier
column comes from [lesson 60](60-gray-transitions.md). The new
comparison ran the updated solver and Bitwuzla once per input.

| Host | Earlier BSAT | Updated BSAT | Bitwuzla | Updated BSAT peak MiB |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/division-1-wide-ai01.json) | 641 | 641 | 500 | 335 |
| [ai02](../benchmark_results/division-1-wide-ai02.json) | 650 | 649 | 521 | 335 |

Only row 316 on ai02 changed in BSAT's solved set. For a direct
comparison we ran both BSAT builds on each of six cores in both
orders. Each cell counts matches out of twelve within one second.
Row numbers start at zero.

| Row | [ai01](../benchmark_results/division-1-cutoff-ai01.json) before → after | [ai02](../benchmark_results/division-1-cutoff-ai02.json) before → after |
|---|---:|---:|
| 217 | 11 → 11 | 12 → 12 |
| 228 | 0 → 1 | 12 → 12 |
| 316 | 0 → 0 | 5 → 4 |
| 617 | 12 → 12 | 12 → 12 |
| 869 | 0 → 0 | 3 → 3 |
| 890 | 12 → 12 | 12 → 12 |
| 1020 | 0 → 0 | 0 → 0 |

Local variable and clause counts agreed across builds on all seven
inputs. The repeats leave a possible small regression on row 316.
Keep the original scores and continue tracking the cutoff cases.

## Reproduce

Run the release and sanitizer suites and the [report checks](../benchmarks/test_division_study.py)
from the repository root.

```sh
make -C logic -j5 test
make -C logic -j5 sanitize
python3 -B logic/benchmarks/test_report.py
```

For the timings, use each Linux host with the reference tools and
retired input caches from [lesson 60](60-gray-transitions.md#reproduce)
and [lesson 61](61-fifth-evaluation.md#reproduce). The control builder
restores the previous sources in a fresh directory and verifies their
digest. Run the instrumented clause counts separately.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --division "$d/base"
python3 -B logic/benchmarks/division_checks.py "$d/counts.json"
for group in fifth third fourth
do
    python3 -B logic/benchmarks/division_pair.py "$d/base" "$group" "$d/$group.json"
done
python3 -B logic/benchmarks/division_checks.py --recheck "$d/base" "$d/recheck.json"
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/cutoff.json" 217 228 316 617 869 890 1020
```

## Try it

A five-bit dividend is 00101. Which quotient bits can you fill in
before trying the first subtraction? Consider divisors 00000, 00011
and 01000.

**Answer.** The top two quotient bits equal the test for a zero
divisor. They are 11, 00 and 00 respectively. The complete quotient
and remainder pairs are (11111, 00101), (00001, 00010) and
(00000, 00101). The third divisor exceeds every three-bit prefix.

[Previous](62-let-labels.md) · [Contents](README.md) · [Next](64-forced-shifts.md) · [Roadmap](../PLAN.md)
