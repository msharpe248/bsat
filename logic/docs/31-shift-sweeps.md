# 31. Can we prove a shift one count at a time?

A loop and a shift instruction start with the same register. The loop
saves that register on a stack and loads it back before shifting. Does
the output always agree with the instruction? Even a perfect proof of
the loop leaves a question about which value the load returned.

Start with a smaller [eight-bit example](../examples/split-shift.smt2).

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/split-shift.smt2
```

Expect `unsat`, `sat`, `unsat`. Each query asks for a disagreement.
The [bit-vector operations](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
work on fixed-width words. Logical right shift fills with zeros. The
copy step keeps the low seven bits and adds a zero at the top only
when that bit was already zero. Otherwise it keeps the original word.
With count k = 0 the answer is x. With k = 1 both sides shift x by one.
For x = 130 the answers are 130 and 65 in the respective cases.
Equality holds even though there is no single output for both counts.

## Include the last byte

Let p be the address and q be the logical right shift of −p by two.
Negation wraps at eight bits. The signed comparison q − 1 < 2 admits
q = 0, 1 or 2. In particular, q = 0 gives −1. Hence unsigned −p can be
any number from 0 to 11. The second query flips the answer only for
p = 245 (hexadecimal F5) and k = 1. Here −245 wraps to 11. Enumerating
only multiples of four would miss the only faulty address. The third
query excludes precisely that address and the disagreement disappears.

In general, shifting by d ≥ 1 ensures that q fits in the nonnegative
signed range. Subtracting one is safe. For the recognized small constant
b, q − 1 < b implies unsigned −p < (b + 1) × 2^d. For the count we
also need a lower bound. A signed upper bound alone admits negative
counts. The [boundary tests](../tests/test_shift_loop.py) exercise both
mistakes and remove assumptions between queries.

## Sweep the circuit

The [translator](../src/lower.c) starts with facts required by the
[assertions](29-guarded-shifts.md). A literal names a Boolean wire or
its negation. A map records when one literal must equal another.

1. Fix one possible address. Visit cached gates in construction order.
   For example, a choice with a true condition reduces to its first arm.
   An exclusive-or of equal inputs is false. Skip contradictory cases.
2. Intersect the maps of all surviving addresses. Keep a substitution
   only if it holds on every path. Repeat for the shift count. Also
   compare the two candidate words bit by bit *inside* each case.
   The example with outputs 130 and 65 explains why that helps.
3. Repeat the two sweeps once so newly discovered equalities can help
   the other domain. If a required fact contradicts the circuit in every
   case, the query is false. Otherwise leave the query for SAT.

A satisfying assignment has some count and some address in the proved
domains. Each gate simplification preserves that assignment in the
corresponding case. Intersecting conclusions therefore preserves it too.
The shape of a comparison only suggests words to try. It cannot establish
their equality. All temporary substitutions expire with this query.

The optional pass tries at most 64 counts and 128 addresses separately.
Each sweep takes linear work in the number of SAT variables per value.
Scratch space holds three literal maps and one array of gates. The pass
skips circuits above 1,048,576 variables and candidate words above
4,096 bits. Missing cache entries stay opaque. An allocation failure
leaves ordinary SAT search available.

## Trace the large programs

We cut the four largest programs after the loop input and the accumulator
and asked whether each differed from its intended value. These are
separate SAT formulas. Clause counts include the comparison at each cut.

| Program | Input | Accumulator | Full program |
| --- | ---: | ---: | ---: |
| Register 256 | 623,080 | 669,782 | 1,235,366 |
| Immediate 256 | 234,748 | 282,746 | 1,103,778 |
| Register 512 | 1,244,392 | 1,335,631 | 2,463,471 |
| Immediate 512 | 468,732 | 562,547 | 2,200,299 |

The register form loads the saved value before the first shift. BSAT
reached two seconds of search on both isolated register input checks.
The accumulator comparisons expose the masked shift that triggers the
sweep. All four of those comparisons finished, as did the full programs.
The [controls on ai01](../benchmark_results/split-1-controls-ai01.json)
and [ai02](../benchmark_results/split-1-controls-ai02.json) also change
the mask, last step and reload separately. Z3 checked all 12 resulting
models per host with concrete inputs fixed.

Bitwuzla confirmed all four inputs, both 256-bit accumulators and 20
of 27 full scripts in 15 seconds and 1 GiB per query. Five full scripts
timed out and two exhausted resources. With 90 seconds and 4 GiB, the
[ai01](../benchmark_results/split-1-reference-ai01.json) and
[ai02](../benchmark_results/split-1-reference-ai02.json) retries confirmed
three more full scripts and the 512-bit immediate accumulator. The four
full programs in the table and the 512-bit register accumulator still
timed out. These retries overlapped other measurements. They check
answers where available and give no head-to-head speed comparison.
[Lesson 46](46-shift-obligations.md) later confirmed all five remaining
results by splitting the programs into smaller source-level checks.

## Cost and evidence

With two seconds of SAT time, the [ai01](../benchmark_results/split-1-study-ai01.json)
and [ai02](../benchmark_results/split-1-study-ai02.json) studies improved
from 8 to 29 matches on 29 search cases. All six earlier memory cases
fit in 1 GiB. On ai01 the 512-bit register case fell from 326,524 to
116,708 KiB peak resident memory and the immediate case from 298,444
to 110,812 KiB. Both hosts saved about 63–64%. The shift clause counts
stayed the same. Proving a contradiction before search avoids much of
the backend's memory cost.

With a one-second wall limit the [ai01](../benchmark_results/split-1-candidate-ai01.json)
and [ai02](../benchmark_results/split-1-candidate-ai02.json) scores rose
from 540 and 552 to 565 and 576 out of 1,024. Both retained every
previous match, reached 97 of the 98 targeted cases and gained the same
24 shifts. The [export comparison](../benchmark_results/split-1-changed.json)
shows identical SAT formulas for the extra ai01 gain, `newton.5.1.i`.
Z3 checked 280 and 286 models. DRAT-trim checked 283 and 287 proofs.
Two and three more formulas matched earlier certified SAT inputs by
digest. If the translator sets the query to false, the SAT contradiction
can be trivial. A DRAT proof checks the exported clauses. The reasoning
in the translator still needs separate scrutiny.

## Reproduce

Use the [Linux setup](17-holdout.md#reproduce-the-study) from the
repository root. The [control builder](../benchmarks/scan_control.py)
checks the earlier source digests. On the lesson 32 tree, build lesson
31 with `--columns` and use that tree for the candidate measurements.
The runners expect the cached inputs, reports, tools and candidate
binary under the tree they measure.

```sh
host=ai01
base="$PWD/logic/build/lesson29"
candidate="$PWD/logic/build/shift-candidate"
python3 logic/benchmarks/scan_control.py --split "$base"
python3 logic/benchmarks/scan_control.py --columns "$candidate"
cp -R logic/benchmarks logic/benchmark_results "$candidate/logic/"
ln -s "$PWD/logic/build/bench" "$candidate/logic/build/bench"
cd "$candidate"
old="$base/logic/build/release/bsat-smt"
python3 logic/benchmarks/interval_study.py "logic/benchmark_results/scan-1-candidate-$host.json" "$old" logic/build/split.json --control-source "$(cat "$base/source")"
python3 logic/benchmarks/scan_study.py "$old" logic/build/split.json logic/build/shift-study.json
python3 logic/benchmarks/shift_controls.py logic/build/controls.json
python3 logic/benchmarks/shift_retry.py logic/build/controls.json logic/build/reference.json
```

## Try it

For d = 3 and b = 1, how many addresses must the sweep cover?
Which byte is lost if the last possible address is excluded?

**Answer.** There are 16 choices with unsigned −p from 0 to 15.
At eight bits the final value corresponds to p = 241, hexadecimal F1.

[Previous](30-booth.md) · [Contents](README.md) · [Next](32-weighted-columns.md)
