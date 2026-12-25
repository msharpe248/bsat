# 64. Can a shift rule out every input?

Imagine a register that must contain at least one set bit after a
logical right shift. A second assertion fixes the shift count. When
can we reject the request without inspecting the register?

For a four-bit register, shifting 1000₂ right by three yields 0001₂.
Shifting by four yields 0000₂, as does shifting by five. A logical
shift fills vacated positions with zeros. At or beyond the width,
all original bits are gone. The same argument works for logical
left shift. **Arithmetic right shift is different.** It copies the
sign bit. Shifting 1000₂ arithmetically right by four gives 1111₂.

In [SMT-LIB bit-vectors](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
the distance is an unsigned word of the same width as the data.
A host-language implementation that reads only the low 64 bits
can mistake a distance of 2⁶⁴ for zero. BSAT checks every higher
limb first. A limb is one 64-bit chunk of a word. Once the shift
count reaches the width, its precise magnitude no longer matters.

## Find the required facts

Run the [reduced example](../examples/wide-shift-conflict.smt2)
from [lesson 63](63-wide-division.md#does-the-unsat-case-even-need-division).

```sh
make -C logic -j6 smt
logic/build/release/bsat-smt --simplify logic/examples/wide-shift-conflict.smt2
```

The answers are SAT, SAT and UNSAT. The first two checks establish
that each condition has a model of its own. The final check requires
both. The one-bit word e8 is built like this.

```smt2
(ite (= ((_ sign_extend 119) e4) v0) #b1 #b0)
```

If e8 must be nonzero, the equality must hold. Here e4 is the one-bit
value 1, so sign extension produces 120 ones. That fixes v0. The
shift count e7 is v0 with four leading zeros, still far greater than
124. A logical shift by e7 cannot satisfy the second condition, which
requires a nonzero 124-bit result.

A tempting mistake is to collect every equality anywhere in the query.
Suppose the only constraint on k is `(or (= k #x4) p)`. With p true,
k can be zero. A nonzero shift result is then possible. An equality
can contribute to a contradiction only when it is required or has
been justified separately.

## How the implementation works

The [solver](../src/solve.c) tries the bounded model proposals first.
After they miss, a fresh simplified check can look for this contradiction
before building SAT clauses. The expression graph stores every child
before its parents. We use that order in both directions.

1. **Walk backward.** Mark the root as required. A required conjunction
   requires both operands. A required test that `(ite p #b1 #b0)` is
   nonzero requires p. Stop at optional branches. For a required
   nonzero logical shift, mark its count for evaluation. Also mark
   both sides of required equalities involving a variable.
2. **Walk forward.** Constants have known values. Evaluate a marked
   operation only when every input is known. A required equality
   between a known word and an unknown variable fixes that variable.
   An unconstrained variable remains unknown, even if its storage
   happens to contain zeros.
3. **Revisit unresolved terms once.** The shift count may have been
   constructed before the equality that fixes it. If any required
   shift now has a distance at least its width, return UNSAT.
   Otherwise continue with normal translation and search.

Every known value follows from constants or an equality required in
every model. Induction over the assignments therefore justifies the
distance used in the final test. A cycle with no fixed starting value
yields no fact. Long chains can need more passes than the solver
allows. Missing a deduction only costs time.

The check targets shifts of at least 64 bits in conjunctions with
a root ID below 16,384. Marked values have a 4,096-bit width limit
and a 65,536-bit total budget. Multiplication and division are skipped
during this pass. Allocation failure also returns to ordinary lowering.
The temporary values are specific to one query. No input wire or
retained gate changes.

## What verifies the shortcut?

The [backend tests](../tests/test_backend.c) run with a deliberately
unavailable SAT backend. A forced contradiction must still return
UNSAT. Optional equalities, proof requests, incremental checks and
a cancellation callback must reach the backend. Low wire or variable
limits must still return UNKNOWN. The [boundary tests](../tests/test_forced_shift.py)
exercise 348 queries in each of three modes and cover scope rollback,
cycles, high limbs, a reversed equality and signed fill. Z3 also
agreed with these cases.

A proof request always uses full translation. A DRAT proof verifies
the emitted clauses independently. It does not certify the early
decision procedure. Comparing the answer with that separate solve,
checking unchanged proof and CNF hashes, and testing nearby satisfiable
cases give complementary evidence.

## Measure the change

[Six paired passes](../benchmarks/shift_pair.py) compared the previous
and updated release builds with Bitwuzla on three retired samples.
The run order rotated. Each trial allowed one second and 1 GiB of
address space. Both BSAT builds used `--simplify`, with
`--expand-let-names` added on the fifth sample. Model output is timed.
Independent replay and proof checking are separate.

| Input or sample | Host | Lesson 63 mean ms | Updated mean ms | Bitwuzla mean ms |
|---|---|---:|---:|---:|
| `7b6e4602` | ai01 | 42.32 | 1.07 | 2.88 |
| `7b6e4602` | ai02 | 49.72 | 1.37 | 3.26 |
| Fifth, 29 | [ai01](../benchmark_results/shift-1-fifth-ai01.json) | 3.36 | 1.93 | 4.04 |
| Fifth, 29 | [ai02](../benchmark_results/shift-1-fifth-ai02.json) | 3.96 | 2.26 | 4.52 |
| Third, 42 | [ai01](../benchmark_results/shift-1-third-ai01.json) | 35.53 | 35.67 | 55.04 |
| Third, 42 | [ai02](../benchmark_results/shift-1-third-ai02.json) | 41.84 | 41.70 | 54.45 |
| Fourth, 59 | [ai01](../benchmark_results/shift-1-fourth-ai01.json) | 1.93 | 1.93 | 4.12 |
| Fourth, 59 | [ai02](../benchmark_results/shift-1-fourth-ai02.json) | 2.21 | 2.20 | 4.63 |

Each solver matched all 780 trials per host. Z3 confirmed the SAT
models. On both hosts all 62 distinct updated UNSAT exports passed
drat-trim and matched the previous clause and proof hashes. Peak BSAT
resident memory on the fifth sample fell from about 40 MiB to 8 MiB.
The updated build used about 2.9 MiB for the target query itself.

The 20 Calysto inputs also ran in both orders on each of six cores.
Both builds matched all 240 trials per host. Mean time went from
73.35 to 73.75 ms on [ai01](../benchmark_results/shift-1-recheck-ai01.json)
and from 87.40 to 87.50 ms on [ai02](../benchmark_results/shift-1-recheck-ai02.json).
Keep watching `bin_eventlogadm_vc351381.smt2`, which went from
185.75 to 186.07 ms and from 229.07 to 234.76 ms respectively.

## Check the one-second boundary

All 130 tracked cases still passed. The one-pass totals on the first
retired sample were unchanged for BSAT. On ai02, row 316 finished
and row 1020 timed out, reversing their previous outcomes.

| Host | Lesson 63 matches | Updated matches | Bitwuzla matches | Updated BSAT peak MiB |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/shift-1-wide-ai01.json) | 641 | 641 | 501 | 342 |
| [ai02](../benchmark_results/shift-1-wide-ai02.json) | 649 | 649 | 521 | 335 |

A repeat on all six cores in both solver orders gives twelve trials
per build. The entries are matches within one second, with zero-based
row indices. Neither change in the one-pass solved set repeated as a
difference between builds. Row 869 on ai02 remains a possible
regression. The repeats do not replace the original observations.

| Row | [ai01](../benchmark_results/shift-1-cutoff-ai01.json) before → after | [ai02](../benchmark_results/shift-1-cutoff-ai02.json) before → after |
|---|---:|---:|
| 217 | 12 → 12 | 12 → 12 |
| 228 | 0 → 1 | 12 → 12 |
| 316 | 0 → 0 | 5 → 5 |
| 617 | 12 → 12 | 12 → 12 |
| 869 | 0 → 0 | 5 → 3 |
| 890 | 12 → 12 | 12 → 12 |
| 1020 | 0 → 0 | 0 → 0 |

These are development comparisons on previously seen inputs.
They leave the [original fifth evaluation](61-fifth-evaluation.md)
unchanged. Keep simplification and legacy label expansion opt-in.

## Reproduce

From the repository root, run the solver suites and
[offline checks](../benchmarks/test_shift_study.py). To see the
difference on the example, compare the last search line with the
earlier build. Both executables should print SAT, SAT and UNSAT.
The updated final check reports zero SAT propagations.

```sh
make -C logic -j5 test
make -C logic -j5 sanitize
python3 -B logic/benchmarks/test_report.py
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --forced-shift "$d/base"
"$d/base/logic/build/release/bsat-smt" --simplify --profile logic/examples/wide-shift-conflict.smt2
logic/build/release/bsat-smt --simplify --profile logic/examples/wide-shift-conflict.smt2
```

On each Linux host, use the same tools and input caches as in
[lesson 63](63-wide-division.md#reproduce). Continue with the
restored control in the same shell.

```sh
for group in fifth third fourth recheck
do
    python3 -B logic/benchmarks/shift_pair.py "$d/base" "$group" "$d/$group.json"
done
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/cutoff.json" 217 228 316 617 869 890 1020
```

## Try it

Let k be a 65-bit word whose low 64 bits are zero. Can a logical
left shift by k leave a nonzero result? What if the top bit is one?

**Answer.** With no constraint on the top bit, k can be zero.
A nonzero input then survives unchanged. With the top bit fixed
to one, k is 2⁶⁴ and the shift must return zero. The distinction
between unknown and fixed bits is essential.

[Previous](63-wide-division.md) · [Contents](README.md) · [Next](65-inline-labels.md) · [Roadmap](../PLAN.md)
