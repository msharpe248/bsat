# 24. How can a word hold a multiplication table?

**Goal.** Follow a multiplier assembled from masks and adders. Decide
when its result also proves the quotient and remainder of a division.

## Multiply 3 by 3 in two bits

Run the [example](../examples/packed.smt2) from the repository root.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify --incremental logic/examples/packed.smt2
```

The first check asks if the low two bits of the circuit can differ
from `bvmul`. It returns UNSAT. The second fixes both inputs to 3.

```text
unsat
sat
((rows #b1111) (lo #b0011) (hi #b0110) (total #b1001) ((bvmul x y) #b01))
```

Each bit of y chooses a **partial product**, either x or zero. To
perform both choices in parallel, repeat x twice and repeat each bit of
y twice. Bitwise AND selects both rows. The rightmost row corresponds
to the least significant bit of y.

| Calculation | Bits | Value |
| --- | --- | ---: |
| Selected rows | 11 11 | Two copies of 3 |
| Keep the low row | 0011 | 3 |
| Move the high row down one place | 0110 | 6 |
| Add using the [carry equations](23-ripple.md) | 1001 | 9 |
| Keep two low bits | 01 | 1 |

Why move the high row down? It started at position two so the rows
would fit side by side. Its weight in the product is two, so its low
bit belongs at position one. The [fixed-size bit-vector rules](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
give the low two bits of 9 as the result of the two-bit multiplication.

## Merge rows without mixing products

Use the smallest power of two p at least as large as the width w,
starting at p = 2. Pad each input to p bits. A p²-bit word holds p rows of p bits each. Initially row j
holds x times bit j of y. The [translator](../src/lower.c) checks
every repeated bit against the [asserted slice equalities](19-slices.md).
It can use different names for identical copies.

Suppose a group of g rows holds x times the corresponding g-bit
piece of y. Its neighbour starts pg bits above it. To merge the two,
keep the low group and move the high group down pg − g positions.
After this move, adding gives

```text
x × low + 2ᵍ × x × high = x × (low + 2ᵍ × high).
```

The product is less than 2 raised to the power p + 2g. Since p + 2g
is at most 2pg for p ≥ 2 and g ≥ 1, the result fits in the combined
group. No carry can leak into the next group. Repeat with twice as
many rows per group until one product remains.

The implementation verifies both addends bit by bit, including every
position that must be zero. It requires the full carry recurrence at
each stage. For a modular product only the low w bits of the factors
matter. Division needs a stronger claim.

## When does multiplication prove division?

Let a be the dividend and b the divisor. Suppose we find words q and r
with **a = bq + r over the integers** and **0 ≤ r < b**. Then b is
positive. Dividing the equality by b gives q ≤ a/b < q + 1. This fixes
the unsigned quotient uniquely and determines the remainder.

Consider four-bit inputs. A modular equality alone would allow
a = 1, b = 5, q = 3 and r = 2. The remainder is below 5, but
5 × 3 + 2 = 17, which wraps to 1. The true quotient is zero.
Even a final addition that does not carry can hide an earlier overflow.
For b = 5, q = 4 and r = 0, the product 20 already wraps to 4.

BSAT checks that both factors have zero padding. It then requires the
following conditions in the implication sent to SAT.

* The dividend equals the sum and the divisor equals the proposed factor.
* The upper w bits of the product are zero.
* Adding the low product to r has no final carry.
* An unsigned comparison gives r < b.

Only then must the two halves of the internal divider equal q and r.
The implication leaves division by zero to the normal circuit.
For `bvsrem`, the [term builder](../src/terms.c) divides unsigned
magnitudes and restores the dividend's sign. The implication applies
to that internal unsigned division. The sign logic remains in SAT.

## How to test a missing condition

The [rewrite suite](../tests/test_rewrites.py) includes 395 new checks.
For two-bit x, y and r it enumerates every triple, then compares the
candidate quotient and remainder with Python arithmetic. It also
changes the dividend or divisor and tests zero divisors. A separate
three-bit test uses nonzero padding. The padded values 13 and 10
multiply to 130. Its low six bits represent 2, so looking at only those
bits could falsely certify 2 = 5 × 2.

A [mutation test](../benchmarks/packed_mutations.py) compiles a temporary
copy with one condition removed. A good test must catch a lost SAT
model in each copy. The intact solver agrees with Z3.

| Omitted condition | Queries incorrectly changed from SAT to UNSAT |
| --- | ---: |
| Dividend equals sum | 15 |
| Divisor equals factor | 9 |
| No carry from the addition | 4 |
| High product bits are zero | 18 |
| Remainder below divisor | 35 |
| Both factors have zero padding | 1 |

The pass is opt-in through `--simplify`. It inspects at most 384
asserted equations, 64 recognized sums and 256 candidate row layouts
in a query with at most 4,096 term slots. It supports operands from
2 to 32 bits here. Other widths still use ordinary bit-blasting.
It adds at most one product or division implication and only spends
SAT variables saved by simplification. A failed match leaves the
original arithmetic constraints in place. A checked DRAT proof covers
the generated CNF. The implication itself depends on the reasoning,
source-level comparisons and negative tests above.

## Results

The [one-second comparison](../benchmarks/retired_study.py) used the
previous carry build as a fresh control. Both Linux hosts reached
**89 of 98** with simplification, up from 83. The six new matches
complete all 39 log-slicing cases on this retired sample. Each result
was checked separately. The [profile driver](../benchmarks/packed_study.py)
also ran with a two-second SAT budget under the same 1 GiB limit.

| Operation | Bits | Old clauses | New clauses | Larger SAT CPU time across hosts |
| --- | ---: | ---: | ---: | ---: |
| Multiply | 14 | 150,977 | 85,881 | 0.0002 s |
| Multiply | 15 | 151,203 | 87,139 | 0.0001 s |
| Unsigned divide | 20 | 754,720 | 410,557 | 0.143 s |
| Unsigned remainder | 13 | 154,572 | 89,037 | 0.043 s |
| Unsigned remainder | 22 | 756,224 | 415,548 | 0.147 s |
| Signed remainder | 13 | 157,857 | 92,613 | 0.143 s |

Every control exhausted the SAT budget. Five candidate runs per host
needed no decisions. The signed case still needed search. The table
excludes reading, translation, clause submission and proof production.

| Reports | ai01 | ai02 |
| --- | --- | --- |
| Targeted | [Before](../benchmark_results/packed-1-before-ai01.json), [after](../benchmark_results/packed-1-after-ai01.json), [checks](../benchmark_results/packed-1-evidence-ai01.json) | [Before](../benchmark_results/packed-1-before-ai02.json), [after](../benchmark_results/packed-1-after-ai02.json), [checks](../benchmark_results/packed-1-evidence-ai02.json) |
| Profiles and shift pilot | [ai01](../benchmark_results/packed-1-study-ai01.json) | [ai02](../benchmark_results/packed-1-study-ai02.json) |
| Three families | [55 → 55](../benchmark_results/packed-1-neighbors-ai01.json), [retry](../benchmark_results/packed-1-retry-ai01.json) | [61 → 61](../benchmark_results/packed-1-neighbors-ai02.json), [retry](../benchmark_results/packed-1-retry-ai02.json) |
| External development | [510 of 512](../benchmark_results/packed-1-dev-ai01.json) | [510 of 512](../benchmark_results/packed-1-dev-ai02.json) |

On ai02 two ASP cases traded places at the one-second deadline.
The [DIMACS comparison](../benchmark_results/packed-1-dimacs.json)
confirmed identical translations across all 148 family cases and the
additional slow case from lesson 23. One family proof on each host
needed the separate longer retry. The 89 targeted matches include
20 models checked with Z3 and 69 proofs checked with DRAT-trim.

## Reproduce

Use the [paired protocol](23-ripple.md#reproduce) with the carry build
as control. After building the packed candidate, run the following
from the repository root with the saved control and fresh output paths.

```sh
python3 logic/benchmarks/packed_mutations.py
python3 logic/benchmarks/packed_study.py logic/build/control logic/build/before.json logic/build/packed.json
python3 logic/benchmarks/ripple_compare.py logic/build/packed-dimacs.json
```

The study also measures the shift experiment described in the
[next lesson](25-top-bit.md). The 98-case set is development data.
The solver's default mode is unchanged.

## Try it

For four-bit unsigned division, could a circuit with a zero final carry
and an exact product of 12 certify that 14 divided by 3 has quotient 4
and remainder 2? What about quotient 3 and remainder 5?

**Answer.** The first claim holds because 3 × 4 + 2 = 14 and 2 < 3.
The second also reconstructs 14 without overflow, but 5 is too large
to be the remainder. That is why the comparison is essential.

[Previous](23-ripple.md) · [Contents](README.md) · [Next](25-top-bit.md)
