# 32. Where did the carry go?

Three one-bit wires a, b and c feed a two-bit adder. Its low output
goes to column 2 of a multiplier. Its high output goes to column 3.
Could we replace those outputs by the inputs when checking the product?

Try the [generator](../tests/test_columns.py) with and without the carry
out of column 2. Run from the repository root.

```sh
make -C logic smt
PYTHONPATH=logic/tests python3 -c 'from test_columns import multiplier; print(multiplier(4))' | logic/build/release/bsat-smt --simplify --profile
PYTHONPATH=logic/tests python3 -c 'from test_columns import multiplier; print(multiplier(4, "missing"))' | logic/build/release/bsat-smt --simplify --profile
```

The first query asks whether a circuit assembled from [signed
digits](30-booth.md) can disagree with unsigned multiplication. BSAT
answers `unsat` with zero decisions. The second answers `sat`. To see
why the wire matters, take a = b = 1 and c = 0. The sum is binary 10.
At column 2 it contributes 4 × 2 = 8. Omitting the high wire loses all
eight units.

## Work backwards from the difference

In a w-bit answer, bit j contributes 2^j times its Boolean value.
All arithmetic here is modulo 2^w, as in the
[fixed-size bit-vector specification](https://smt-lib.org/theories-FixedSizeBitVectors.shtml).
Give the assembled answer positive weights and the direct product
negative weights. Now push each weight back to the wires that produced
it. If every coefficient cancels, the difference is always zero.

* **Concatenation and extraction** join or select bits. Move the weight
  to the corresponding input bit. A selected zero contributes nothing.
* **Arithmetic** needs more care. The weights on an n-bit sum must be
  c, 2c, 4c, … so its contribution is c times the whole sum. A dropped
  overflow is harmless only if c × 2^n vanishes modulo 2^w or if overflow
  is impossible. For a two-bit adder, three zero-extended bits sum to at
  most three. A fourth input can reach four and invalidate the shortcut.
  For subtraction, negate the weights on the second operand.
* **Products** in this check share one left factor x, allowing zero
  padding. Keep separate coefficients for ordinary bits and bits
  multiplied by x. For a term x × d, transfer its weights to the
  second group on d. The same width and wrap checks apply. A different
  factor or another multiplication inside that group ends the attempt.

For example, in an eight-bit result a six-bit row shifted left two
places has c = 4. A wrap loses 4 × 64 = 256, invisible in eight bits.
A five-bit row at the same offset can lose 128. Silently accepting the
shorter row would be wrong. Checking just the digit equations would
also overlook the missing carry in the example.

The [implementation](../src/lower.c) uses only definitions required
by the asserted conjunction. An equation behind an optional guard
cannot justify substitution. It follows one named definition at a time
and visits terms in reverse creation order, accumulating contributions
from all users before processing a term. A forward edge, cycle, unmatched
weight or unsupported operation stops the proof. For a successful
identity BSAT adds the existing equality to the SAT query. All solutions
already satisfy it, so this preserves exactly the solutions of the query.

The pass is optional. It examines at most four candidate comparisons
in graphs of at most 8,192 terms. Each term has two arrays of 32
unsigned coefficients. For fixed width the work and scratch space are
linear in the number of terms. Larger words and allocation failures
fall back to ordinary solving. The check relies on the circuit's
equations and contains no benchmark names.

## Check the original and the mistakes

The [exhaustive check](../benchmarks/booth_check.py) confirms all
65,536 input pairs of the eight-bit circuit. The
[small generated tests](../tests/test_columns.py) also cover wrong
factors, optional definitions, short rows and missing or duplicated
carries at widths four and six. The [Linux study](../benchmarks/booth_study.py)
changes the original circuit in three ways, one at a time. It removes
the unsigned correction, drops one carry or draws an overlapping digit
from the wrong bit. Z3 accepted a complete counterexample for each
mutation on both hosts.

| Profile of the original | [ai01](../benchmark_results/columns-1-study-ai01.json) | [ai02](../benchmark_results/columns-1-study-ai02.json) |
| --- | ---: | ---: |
| Earlier decisions before 3 seconds of search expired | 111,977 | 118,279 |
| New decisions | 0 | 0 |
| New propagations | 21 | 21 |
| New wall time | 3.73 ms | 4.81 ms |

DRAT-trim checks the clauses including the added equality. It cannot
establish that the equality follows from the source equations. This is
why the separate enumeration and counterexample checks matter.

## What changed in the whole sample?

At one second wall time and 1 GiB the [ai01](../benchmark_results/columns-1-candidate-ai01.json)
and [ai02](../benchmark_results/columns-1-candidate-ai02.json) results
were as follows. All 1,024 scripts are now development data.

| Matches | ai01 | ai02 |
| --- | ---: | ---: |
| Targeted subset | 98 / 98 | 98 / 98 |
| Other scripts | 467 / 926 | 478 / 926 |
| Total | 565 / 1,024 | 576 / 1,024 |
| Earlier Bitwuzla on the other scripts | 469 / 926 | 484 / 926 |

The totals were unchanged from [lesson 31](31-shift-sweeps.md). The
multiplier was the only gain shared by both machines. ai01 lost
`sudoku.in2`. ai02 gained `newton.7.1.i` and lost
`156.48.1960.36.1721325287.dat` and `rand_100_400_1159666138_1.lp`.
For these four changes the [exported SAT inputs](../benchmark_results/columns-1-changed.json)
were byte-identical. That leaves timing and work outside the exported
formula as possible causes. The [149 earlier circuit checks](../benchmark_results/columns-1-dimacs.json)
kept their previous fingerprints.

Z3 checked 279 and 285 models. DRAT-trim verified 284 and 288 proofs,
including one queens proof per host that initially exceeded the separate
60-second export limit. The [ai01](../benchmark_results/columns-1-retry-ai01.json)
and [ai02](../benchmark_results/columns-1-retry-ai02.json) retries used
a 180-second allowance and reproduced the earlier formula and proof
digests. Two and three more queries matched archived certified formulas.
On the separate 512-script suite both hosts retained 188 checked models,
322 verified proofs and two input errors.

The [four-solver comparison](27-comparison.md) predates these changes.
The smaller gap on the other scripts warrants a fresh holdout with timed
model production before deciding on defaults.

## Reproduce

Use the [pinned Linux setup](17-holdout.md#reproduce-the-study). The
control builder verifies the lesson 31 source digest. Choose fresh output
paths. The fingerprint comparison reads the archived pairs from both hosts.

```sh
make -C logic test
make -C logic sanitize
PATH="$PWD/logic/build/bench/bin:$PATH" python3 logic/tests/test_rewrites.py logic/build/release/bsat-smt --z3
python3 logic/benchmarks/booth_check.py
host=ai01
base=logic/build/lesson31
python3 logic/benchmarks/scan_control.py --columns "$base"
old="$base/logic/build/release/bsat-smt"
python3 logic/benchmarks/interval_study.py "logic/benchmark_results/split-1-candidate-$host.json" "$old" logic/build/columns.json --control-source "$(cat "$base/source")"
python3 logic/benchmarks/booth_study.py logic/build/columns.json "$old" logic/build/booth.json
python3 logic/benchmarks/ripple_compare.py logic/build/columns-dimacs.json
python3 logic/benchmarks/changed_queries.py --columns "$base/logic/src/lower.c" logic/build/columns-changed.json
```

The candidate runner saves the report before flagging any unchecked
answer. For an expired UNSAT export, run the following separately.
Keep both reports. An unverified answer still requires investigation.

```sh
python3 logic/benchmarks/interval_retry.py logic/build/columns.json logic/build/retry.json
```

## Try it

An eight-bit answer uses a five-bit row. What is the smallest left
shift that makes a wrap in that row invisible?

**Answer.** Three places. The discarded amount is then 8 × 32 = 256.

[Previous](31-shift-sweeps.md) · [Contents](README.md) · [Next](33-scaled-arithmetic.md)
