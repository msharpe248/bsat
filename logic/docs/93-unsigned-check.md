# 93. Does the division identity survive zero?

Dividing 13 by 3 gives quotient 4 and remainder 1. The calculation
3 × 4 + 1 reconstructs 13. What if the divisor is zero?

In [fixed-size bit-vectors](operators.md), `bvudiv` returns an
all-ones quotient for a zero divisor. `bvurem` returns the dividend.
Thus 0 × 15 + 13 = 13 at four bits. A translator that silently returned
zero for both outputs would fail on this input.

The [example](../examples/unsigned-check.smt2) asks for a violation
of the reconstruction identity, leaving both operands free.

```sh
make -C logic -j4 smt translation
logic/build/release/bsat-smt logic/examples/unsigned-check.smt2
logic/build/release/test_translation logic/examples/unsigned-check.smt2 | sed '$d' > logic/build/unsigned.cnf
python3 -B logic/tests/check_boolean.py logic/examples/unsigned-check.smt2 logic/build/unsigned.cnf
```

Expect `unsat` and `VERIFIED`. The identity alone leaves the
zero-divisor quotient unconstrained, since zero times anything is
zero. The [tests](../tests/test_product_division.py) also check the
quotient directly.

## One bit at a time

The [checker](../tests/check_boolean.py) starts with remainder zero.
Read the dividend from the top. Double the running remainder and add
the next bit. If this prefix reaches the divisor, subtract once and
emit quotient bit one. Otherwise emit zero.

| Next bit of 1101 | Prefix | Quotient bit | Remainder |
|---|---:|---:|---:|
| 1 | 1 | 0 | 1 |
| 1 | 3 | 1 | 0 |
| 0 | 0 | 0 | 0 |
| 1 | 1 | 0 | 1 |

For positive divisor d the old remainder is below d. Therefore the
new prefix is below 2d and one subtraction suffices. For zero every
comparison succeeds, each subtraction leaves the prefix intact and
the quotient becomes all ones. The extra bit in the prefix keeps
comparisons exact. The checker uses quadratic bit work and bounds
w² by eight times the diagram limit. The [solver](../src/lower.c)
can simplify or share divider gates independently.

## Try it

Can we always assert that the remainder is less than the divisor?

**Answer.** Only with a nonzero divisor. Even 0 divided by 0 gives
remainder 0, and 0 is not strictly less than 0.

[Previous](92-product-check.md) · [Contents](README.md) · [Next](94-signed-check.md)
