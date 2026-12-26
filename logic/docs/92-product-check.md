# 92. Why can the same product overflow only once?

Double the four-bit pattern `1111`. The low four bits of the result
are `1110`. Unsigned 15 × 2 = 30 is too large for four bits. Signed
−1 × 2 = −2 fits. This distinction matters to three
[word operations](operators.md). `bvmul` returns the low bits.
`bvumulo` and `bvsmulo` ask if the exact unsigned or signed product,
respectively, falls outside the original range.

The [example](../examples/product-check.smt2) asks for an x whose
double ends in hexadecimal E, overflows unsigned and fits signed.
From the repository root run

```sh
make -C logic -j4 smt translation
logic/build/release/bsat-smt --strict-order logic/examples/product-check.smt2
logic/build/release/test_translation --strict-order logic/examples/product-check.smt2 | sed '$d' > logic/build/product.cnf
python3 -B logic/tests/check_boolean.py logic/examples/product-check.smt2 logic/build/product.cnf
```

Expect `sat` and `VERIFIED`. The double alone allows 7 and 15.
The two overflow conditions select 15. Treating a nonzero upper
half as signed overflow would reject that solution. In eight bits
−2 is `11111110`, with four leading ones exactly matching the sign
of its four-bit result.

## Reconstructing the product

For each one bit of y at position i, add x shifted left by i.
For a symbolic bit the [checker](../tests/check_boolean.py) selects
each row bit using a Boolean condition. Summing these rows works
because y is the sum of its selected powers of two. Omitted high
columns contribute multiples of 2ʷ and cannot change the low w bits.

For overflow, first [extend](87-order-check.md) each operand to
twice its width. The full product fits. Test whether the upper half
consists of zeros for unsigned multiplication or copies of the low
half's sign bit for signed multiplication. This interpretation can
be compared with the [exported gates](../src/lower.c) for each input.

The [tests](../tests/test_product_division.py) exhaust widths 1–4,
including a three-factor product. They also check selected operands
at 65, 129 and 257 bits. A dense multiplication uses quadratically
many bit steps. Intermediate decision diagrams can grow exponentially.
The checker limits the estimated product work to eight times its
diagram limit per multiplication and can reject an expensive check
even when the solver itself finishes.

## Try it

Which flags hold for four-bit 7 × 2?

**Answer.** Unsigned 14 fits. Signed 14 exceeds 7, so only
`bvsmulo` holds. Truncating gives the same `1110` as before.

[Previous](91-rotate-check.md) · [Contents](README.md) · [Next](93-unsigned-check.md)
