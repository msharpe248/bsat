# 8. Products, quotients and remainders

A four-bit signed number divided by three gives quotient −2 and remainder
−1. What was the number? Can the same division have a positive modulus?

## Solve the puzzle

```sh
make -C logic -j4 smt
logic/build/release/bsat-smt logic/examples/division.smt2
```

The [script](../examples/division.smt2) declares x and defines q, r and m as
its signed quotient, signed remainder and signed modulus with divisor 3.
It constrains q and r, then asks for all four values.

```text
sat
((x #b1001) (q #b1110) (r #b1111) (m #b0010))
unsat
```

Read the bits using [two's complement](07-signed-arithmetic.md).
The first answer says x = −7, q = −2, r = −1 and m = 2.
The final check asks whether x can differ from q times 3 plus r under
the same constraints. No such input exists.

## Multiplication first

To compute 0111 times 0011, add two rows. The low multiplier bit selects
0111. The next bit selects 1110, a copy shifted left by one. The sum is
10101, of which only 0101 fits in four bits. Higher product bits cannot
affect a lower sum bit, so the [encoder](../src/lower.c) omits columns
beyond the requested width.

A variable multiplier needs gates to select each row. A literal multiplier
allows zero rows to disappear and the first active row to be copied. The
general circuit grows quadratically in the word width. The [checker](../src/solve.c)
multiplies 32-bit digits and accumulates each product with a carry and
the previous digit in an unsigned 64-bit value.

For an overflow check, first widen both operands to twice their width.
Use zeros for unsigned values and sign extension for signed values. The
exact product fits at this width. Extract the low half, extend it again
using the same rule, and compare with the exact product. Any difference
means overflow. For example, four-bit 1111 times 0010 is unsigned 15 × 2,
which overflows, or signed −1 × 2, which fits. Both yield the bits 1110.

## One circuit for two results

Unsigned **restoring division** resembles long division on paper. Divide
1101 (13) by 0011 (3). Start with remainder zero. For each dividend bit,
from high to low, append that bit to the remainder. Try subtracting three.
Keep the difference and emit one when it fits. Otherwise keep the
pre-subtraction value and emit zero.

| Incoming bit | After appending | Trial difference | Quotient bit | Remainder kept |
|---|---:|---:|---:|---:|
| 1 | 1 | −2 | 0 | 1 |
| 1 | 3 | 0 | 1 | 0 |
| 0 | 0 | −3 | 0 | 0 |
| 1 | 1 | −2 | 0 | 1 |

Reading down the quotient column gives 0100. Check that 4 × 3 + 1 = 13.
After each step, the prefix consumed so far equals the partial quotient
times the divisor plus the remainder. For a positive divisor the remainder
stays smaller than the divisor, so the next step requires at most one
subtraction. The trial input never exceeds the prefix already read.

The circuit uses the subtraction carry to detect success and a selector
to choose the next remainder. For n-bit inputs the current implementation
uses 4n² gate variables. [Term construction](../src/terms.c) puts the
quotient in the upper half of one shared result and the remainder in the
lower half. Both are available by extraction. A [DIMACS regression](../tests/test_logic.c)
checks the variable count when a formula requests both halves.

For operands up to 64 bits, the model checker uses native unsigned
division after checking for zero. For wider operands it compares the
partial value against the divisor before subtracting with a limb borrow.

## Signed division and the two leftovers

Signed division uses the unsigned magnitudes of the operands and then
restores the sign. The quotient rounds toward zero. A nonzero remainder
has the sign of the dividend. A nonzero modulus has the sign of the
divisor. When the signs differ and the remainder is nonzero, adding the
divisor to the remainder gives the modulus.

| Dividend | Divisor | `bvsdiv` | `bvsrem` | `bvsmod` |
|---:|---:|---:|---:|---:|
| 7 | 3 | 2 | 1 | 1 |
| −7 | 3 | −2 | −1 | 2 |
| 7 | −3 | −2 | 1 | −2 |
| −7 | −3 | 2 | −1 | −1 |
| −6 | 3 | −2 | 0 | 0 |

Using Python's floor division directly for the signed quotient would
give −3 for −7 divided by 3. The [independent oracle](../tests/wide_cases.py)
instead divides absolute values and applies the sign, then recovers
the remainder from the quotient.

## Exceptional inputs still have defined results

The [fixed-size theory](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
and [QF_BV definitions](https://smt-lib.org/logics-all.shtml#QF_BV)
give these operations values even on exceptional inputs.

* With a zero divisor, unsigned division gives all ones. Every subtraction
  of zero succeeds. The unsigned remainder is the original dividend.
* Signed division by zero gives the word for one on a negative dividend
  and all ones otherwise. Signed remainder and modulus return the dividend.
* Four-bit −8 divided by −1 has mathematical result 8. The four-bit
  quotient wraps to 1000, the remainder is zero, and `bvsdivo` is true.
  The minimum divided by −1 is the only signed division overflow case.
  Division by zero has a separate meaning.

When modeling a program that rejects division by zero, add a nonzero
divisor assertion. The solver will otherwise consider zero a legal input.

## Try it

A four-bit dividend is 1001 and the divisor is 0011. How would the puzzle
change if we asked for unsigned division?

**Answer.** The dividend now means 9. The quotient is 0011 and the
remainder is 0000. The original signed constraints would exclude it.

[Previous](07-signed-arithmetic.md) · [Contents](README.md) · [Next, measuring a solver](09-benchmarks.md)
