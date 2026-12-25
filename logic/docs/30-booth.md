# 30. Why does a multiplier need a correction?

Multiply 3 by the four-bit word 1101. Unsigned multiplication gives
3 × 13 = 39. Treating 1101 as a signed number gives 3 × (−3) = −9.
The two answers differ by 48, exactly 3 × 16. A circuit that uses
signed digits to implement an unsigned operation has to account for
that difference.

Run the [four-bit example](../examples/booth.smt2). Its first query
asks for any input where the corrected circuit gives the wrong result.
The answer is UNSAT. The second query drops the correction and fixes
the input to 3. It returns SAT.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/booth.smt2
```

## Signed digits in groups of two

Write y[i] for bit i of an even-width multiplier y, with y[−1] = 0.
Radix-4 Booth recoding processes two new bits at a time, retaining the
previous bit. For each even offset i, form the signed digit

```text
d[i] = y[i−1] + y[i] − 2 y[i+1].
```

The only possible digits are −2, −1, 0, 1 and 2. Each partial product
can be built from zero, a copy of x, or x shifted left once, with a
possible negation. For y = 1101 the digits are 1 at offset 0 and
−1 at offset 2. Together they represent 1 − 4 = −3.

Why does this work? An even bit i appears once with weight 2^i. An
interior odd bit j appears negatively with weight −2^j and again with
weight 2^(j+1), giving the correct net weight 2^j. The highest bit has
no following group. Adding the missing term 2^w y[w−1] restores the
unsigned multiplier. Multiply that term by x to get the correction.

## How many bits must survive?

For a 2w-bit result, keep 2w − i bits of each partial product before
shifting left by i. Any discarded multiple of 2^(2w−i) becomes a
multiple of 2^(2w), which vanishes in the result. One fewer bit may
lose the top bit of the product. These are the modular semantics of
[SMT-LIB bit-vectors](https://smt-lib.org/theories-FixedSizeBitVectors.shtml).

For x = 3, y = 13 and w = 4 the rows are as follows.

| Term | Stored bits | Aligned byte |
| --- | --- | --- |
| 3 × 1 | 00000011 | 00000011 |
| 3 × (−1) | 111101 | 11110100 |
| 3 × 1, unsigned correction | 0011 | 00110000 |

Their sum is 295. Dropping the carry out of the byte gives 39.
For each column add all its row bits and the incoming carry. Emit the
low bit of that total and pass the integer quotient by two to the next
column. The carry can exceed one when several rows overlap. For
example, three ones plus an incoming one produce a carry of two.

## Checking the retired circuit

With the [cached retired sample](17-holdout.md#reproduce-the-study),
run the independent [Python checker](../benchmarks/booth_check.py).

```sh
python3 logic/benchmarks/booth_check.py
```

The checker enumerates both operands and compares the column sum
with ordinary integer multiplication. It repeats the calculation with
two deliberate errors. Each mutation is applied separately.

| Width | Pairs | Errors without correction | Errors with first row one bit short |
| ---: | ---: | ---: | ---: |
| 2 | 16 | 6 | 6 |
| 4 | 256 | 120 | 120 |
| 6 | 4,096 | 2,016 | 2,016 |
| 8 | 65,536 | 32,640 | 32,640 |

At width eight the checker also verifies the input digest and reads
the actual word equations of Wienand's `mult_ub_8x8_1.sf.smt2` from
the [manifest](../benchmarks/holdout-1.json). It compares the four
partial products, the correction, the assembled output and the direct
product for every input. All agree. The small runnable example is
part of the [regular tests](../tests/test_guarded.py).

This is an exhaustive check of one circuit with known inputs and
outputs. It takes exponentially many pairs as width grows. A general
rewrite must establish the digit equations, widths, placement,
column carries and final comparison from the expression graph. The
solver at this stage still timed out on the full case. [Lesson 32](32-weighted-columns.md)
shows how to prove the equality directly from the equations.

## Try it

For x = 1 and four-bit y = 1000, what are the signed digits and
what does the uncorrected eight-bit circuit return?

**Answer.** The digits are 0 and −2. The uncorrected value is −8
modulo 256, or 248. Adding the correction of 16 gives 8 modulo 256.

[Previous](29-guarded-shifts.md) · [Contents](README.md) · [Next](31-shift-sweeps.md)
