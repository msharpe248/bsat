# 7. Signed words, overflow and shifts

A four-bit register contains 1001. Is that greater than zero? Does moving
the bits one position to the right give 0100 or 1100? To answer either
question, first decide what the operation means.

## A word has two useful readings

An unsigned n-bit word takes its value from 0 through 2ⁿ − 1. For
two's-complement signed arithmetic, subtract 2ⁿ when the top bit is set.
The signed range runs from −2ⁿ⁻¹ through 2ⁿ⁻¹ − 1.

| Bits | Unsigned | Signed |
|---|---:|---:|
| 0000 | 0 | 0 |
| 0111 | 7 | 7 |
| 1000 | 8 | −8 |
| 1001 | 9 | −7 |
| 1111 | 15 | −1 |

This works even at width one. The only signed values are 0 and −1.
The expression `(bvslt #b1 #b0)` is true. The unsigned version
`(bvult #b1 #b0)` is false.

The [comparison circuit](../src/lower.c) examines low bits first. As in
[lesson 2](02-bit-blasting.md), every more significant difference can
override earlier differences. When the two sign bits differ, signed
less-than selects the input with the set sign bit as the smaller one.
For equal sign bits the ordinary unsigned order within the group works.
Greater-than reverses the operands. Less-than-or-equal negates the
reversed strict comparison. This gives all eight [ordering operators](operators.md)
using two basic comparisons.

## A result and an overflow flag answer different questions

Four-bit addition retains four bits regardless of interpretation.
Consider 1001 + 0111 = 0000 with a discarded carry.

* Unsigned, 9 + 7 = 16 exceeds 15. `bvuaddo` returns true.
* Signed, −7 + 7 = 0 fits. `bvsaddo` returns false.

Now consider 0111 + 0001 = 1000. Unsigned 8 fits, yet signed 8 is
outside the range. A carry bit alone cannot detect signed overflow.
For signed addition, the inputs must have the same sign and the result
must have a different sign. For signed subtraction, the inputs must have
opposite signs and the result must differ in sign from the first input.

The [SAT encoder](../src/lower.c) subtracts b from a by adding a, the
bitwise complement of b, and a carry-in of one. For example, 0011 − 0101
becomes 0011 + 1010 + 1 = 1110. This reads as unsigned 14 or signed −2.
The [model checker](../src/solve.c) subtracts machine words directly and
tracks each borrow. Two different algorithms let us catch a mismatch in
either implementation.

Negation is subtraction from zero. Negating 1000 produces 1000 again,
because +8 does not fit in four signed bits. The predicate `bvnego`
detects this unique signed minimum. Zero is also its own modular
negative, so a test of equality with the negation alone would be wrong.

## Find a shift distance

Run the [shift example](../examples/shift.smt2) from the repository root.

```sh
make -C logic -j4 smt
logic/build/release/bsat-smt logic/examples/shift.smt2
```

The script declares an unknown four-bit distance and asks which distance
turns 1001 into 0100 using a logical right shift.

```text
sat
((distance #b0001) (logical #b0100) (arithmetic #b1100))
unsat
```

The first check finds distance one. The second excludes one and finds no
alternative. Both right shifts move the same three surviving bits. Logical
right shift fills the vacancy with zero. Arithmetic right shift copies
the original sign bit. Thus −7 shifted right by one arithmetically gives
−4. Signed integer division by two would truncate toward zero and give −3.

| Operation on 1001 | Distance 0 | Distance 1 | Distance 3 | Distance 4 or more |
|---|---|---|---|---|
| `bvshl` | 1001 | 0010 | 1000 | 0000 |
| `bvlshr` | 1001 | 0100 | 0001 | 0000 |
| `bvashr` | 1001 | 1100 | 1111 | 1111 |

The distance is an **unsigned word of the same width**. Rotations in
[lesson 6](06-wide-words.md) reduce their distance modulo the width.
Shifts discard moved-out bits permanently. Reducing the distance for a
shift would incorrectly leave 1001 unchanged at distance four.

## How the circuit handles a symbolic distance

A literal distance needs only a rearrangement of wires. For an unknown
distance, the encoder builds a **barrel shifter**. At four bits there
are two stages controlled by the low two distance bits.

1. Bit zero selects between doing nothing and shifting by one.
2. Bit one selects between keeping that result and shifting it by two.
3. If either higher distance bit is set, select all fill bits.

At distance three both stages shift. At distance four only the final
selection matters. At width five the low stages alone can request a
distance of seven. Repeated shifting then discards the entire word even
with all higher bits clear. In general the circuit uses a number of
selectors proportional to n log n. The checker instead inspects every
limb of the distance, clamps it to the width, and shifts whole limbs
before moving the remaining bits.

The [small-word tests](../tests/test_logic.c) compare both constant and
symbolic forms. The [wide tests](../tests/wide_cases.py) include distances
2⁶⁴ and 2¹²⁸ + 1, where keeping only the low limb would silently change
the answer. See the [fixed-size theory](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
and [QF_BV definitions](https://smt-lib.org/logics-all.shtml#QF_BV) for
the full semantics.

## Try it

For four-bit 0111 and 1111, which subtraction overflow predicates are
true when subtracting the second from the first?

**Answer.** Both are true. Unsigned 7 − 15 requires a borrow. Signed
7 − (−1) = 8 exceeds the signed maximum. The modular result is 1000.

[Previous](06-wide-words.md) · [Contents](README.md) · [Next, products and quotients](08-division.md)
