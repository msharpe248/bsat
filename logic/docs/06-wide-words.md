# 6. Keeping the carry

Suppose a device counts events in a 64-bit register. After one more event
the counter reads zero. Did the software observe a wrap? Can we recover
the bit that fell off the left edge?

The key decision is **when to widen the input**. Add two four-bit values
first and the sum also has four bits. Increasing its width afterwards
cannot recover anything that was discarded.

| Calculation | Binary result | Unsigned value |
|---|---|---:|
| Four-bit 1111 plus four-bit 0001 | 0000 | 0 |
| Extend that result with a leading zero | 00000 | 0 |
| Extend both inputs first, then add 01111 and 00001 | 10000 | 16 |

The top bit of the five-bit result is the carry. The low four bits agree
with the original calculation. The same reasoning works when the original
register already fills a machine word.

## Run a 65-bit query

```sh
make -C logic -j4 smt
logic/build/release/bsat-smt logic/examples/carry.smt2
```

The [complete script](../examples/carry.smt2) gives names to the
intermediate words. Read the nested parentheses in two steps. First
`(_ zero_extend 1)` specifies an operator that adds one leading zero.
Then the enclosing parentheses apply it to x.

```smt2
(declare-const x (_ BitVec 64))
(define-fun extended () (_ BitVec 65) ((_ zero_extend 1) x))
(define-fun total () (_ BitVec 65) (bvadd extended (_ bv1 65)))
(define-fun carry () (_ BitVec 1) ((_ extract 64 64) total))
(define-fun low () (_ BitVec 64) ((_ extract 63 0) total))
(assert (= carry #b1))
(check-sat)
```

Bit zero is the least significant bit. Extraction includes both endpoints,
so positions 63 through 0 contain 64 bits. Position 64 alone is a one-bit
word. To assert that the carry is set we compare it to `#b1`. Writing
`(assert carry)` would confuse a word with a Boolean.

The solver reports SAT. It prints 64 ones for x, `#b1` for carry and
64 zeros for low. The script then excludes the all-ones input and obtains
UNSAT. Every smaller unsigned input can absorb the increment in 64 bits.

## Slices, joins and sign bits

Concatenation places its first operand above its second. For example,
`(concat #b101 #b01)` gives `#b10101`. Extracting positions 3 through 1
from that result gives `#b010`, crossing the boundary of the two original
values. Joining two words adds their widths. Extracting high through low
gives width high − low + 1. The [SAT translation](../src/lower.c) copies
wire IDs in both cases. It needs no new gate to rearrange existing bits.

A word has no inherent signedness. Operations choose an interpretation.
For example, the four bits 1001 mean unsigned 9 or signed −7 in two's
complement. Zero extension to six bits produces 001001, still unsigned 9.
Sign extension copies the highest bit twice to give 111001, still signed
−7. Extending by zero positions leaves a word unchanged.

```smt2
(set-logic QF_BV)
(set-option :produce-models true)
(check-sat)
(get-value (((_ zero_extend 2) #x9) ((_ sign_extend 2) #x9)
            ((_ repeat 3) #x9) ((_ rotate_left 5) #x9) ((_ rotate_right 1) #x9)))
(exit)
```

Try pasting the block into the CLI. The remaining three results are
100110011001, 0011 and 1100. Repeating joins complete copies. Rotating
moves bits that cross one end back in at the other end. Five left steps
on a four-bit word have the same effect as one. The compiler reduces
a rotation distance modulo the width and joins two slices. It constructs
repeats by doubling shared subexpressions and combining the required sizes.

## How values fit in C

A **limb** is one fixed-size part of a larger integer. The implementation
keeps a value of up to 64 bits inline. Wider values use an array of
64-bit limbs, with the least significant limb at index zero. The width
is part of the sort, so 65-bit zero and 128-bit zero have different sorts
even though both arrays contain two zero limbs.

| 129-bit value | Limb 0 | Limb 1 | Limb 2 |
|---|---:|---:|---:|
| 2¹²⁸ − 1 | 18446744073709551615 | 18446744073709551615 | 0 |
| 2¹²⁸ | 0 | 0 | 1 |
| 2¹²⁹ − 1 | 18446744073709551615 | 18446744073709551615 | 1 |

Only the low bit of the last limb belongs to a 129-bit word. Unused bits
must be zero. Otherwise a comparison could report unequal values for two
identical words. The [C API](../include/bsat_logic.h) rejects nonzero
padding and copies the supplied values. In an existing context c, this
fragment builds the first row and computes the second.

```c
uint64_t input[] = {UINT64_MAX, UINT64_MAX, 0};
bl_expr x = bl_bv_words(c, 129, input, 3);
bl_expr next = bl_bvadd(c, x, bl_bv(c, 129, 1));
uint64_t output[3];
if (bl_check(c, bl_bvult(c, x, next)) == BL_SAT &&
    bl_value_words(c, next, output, 3)) {
    /* output contains {0, 0, 1}. */
}
```

For positive width w, supply exactly `1 + (w - 1) / 64` limbs, using
integer division. The narrow constructor zero-extends its input to a wider
sort. The narrow reader rejects a wide term even when its value happens
to fit in 64 bits. Failed reads leave the caller's array untouched.

## Two implementations of the same calculation

The [adder circuit](02-bit-blasting.md) propagates a carry one bit at a
time. The [model checker](../src/solve.c) works a limb at a time. First
it adds two limbs. If the unsigned sum is less than the first operand,
the addition wrapped. It then adds the incoming carry. Even if the first
addition fit, adding one to an all-ones sum also wraps. Either event sets
the carry into the next limb. Finally it masks unused top bits.

The checker compares unsigned values starting with the highest limb.
For slices and joins it shifts and combines adjacent limbs. A shift by
exactly 64 would be invalid in C. Moving whole limbs first and handling
a residual shift of zero separately avoids this case.

[Python integer tests](../tests/wide_cases.py) compute expected answers
independently, including for operators defined in terms of other operators.
A mistake in the expansion of a rotation could survive replay if both the
SAT encoder and checker saw the same mistaken expansion. Comparing to the
original arithmetic and to other solvers helps catch that kind of error.

## Practical limits

Widths fit in a positive C `unsigned`. The compiler checks width arithmetic,
allocation sizes and the count of signed SAT variable IDs. The backend
and available memory further constrain practical instances. No particular
large width is guaranteed to fit. The circuit still stores individual bit
wires even when an operation needs no additional clauses. A large repetition
can therefore use substantial memory. Resource errors do not establish
UNSAT.

## Try it

For x equal to four-bit 1001, compare the low four bits of its zero-extended
and sign-extended six-bit forms. Can those low bits tell you which extension
was used?

**Answer.** Both give 1001. Bits 5 through 4 distinguish the operations
on this input. They are 00 after zero extension and 11 after sign extension.
For an original word with the top bit clear, even the extended forms agree.

[Previous](05-sessions.md) · [Contents](README.md) · [Next, signed arithmetic](07-signed-arithmetic.md)
