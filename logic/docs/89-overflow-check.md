# 89. Can addition overflow without a carry out?

Add one to `0111`. The four-bit result is `1000`. As an unsigned
calculation, 7 + 1 = 8 fits. As a signed calculation, 8 exceeds the
maximum of 7 and the stored bits read as −8. There was a carry **into**
the top bit and no carry **out of** the word.

**Overflow** means the exact mathematical result lies outside the
range of the chosen interpretation. A predicate reports this as a
Boolean. The [modular result](88-carry-check.md) always keeps the
same low bits under either interpretation.

| Four-bit sum | Stored bits | Unsigned overflow | Signed overflow |
|---|---|---|---|
| `0010 + 0001` | `0011` | No, 2 + 1 = 3 | No, 2 + 1 = 3 |
| `0111 + 0001` | `1000` | No, 7 + 1 = 8 | Yes, 7 + 1 = 8 |
| `1111 + 0001` | `0000` | Yes, 15 + 1 = 16 | No, −1 + 1 = 0 |
| `1000 + 1000` | `0000` | Yes, 8 + 8 = 16 | Yes, −8 + (−8) = −16 |

## Two ways to ask the same question

The [example](../examples/overflow-check.smt2) asks for a 65-bit
increment that overflows only in the signed reading. The assertion
excludes unsigned overflow. The temporary assumption requires signed
overflow.

```smt2
(set-logic QF_BV)
(declare-const x (_ BitVec 65))
(assert (not (bvuaddo x (_ bv1 65))))
(check-sat-assuming ((bvsaddo x (_ bv1 65))))
```

From the repository root, export the clauses and check them against
two different sources.

```sh
make -C logic -j5 smt translation
logic/build/release/bsat-smt --strict-order logic/examples/overflow-check.smt2
logic/build/release/test_translation --strict-order --simplify logic/examples/overflow-check.smt2 > logic/build/overflow.out
sed '$d' logic/build/overflow.out > logic/build/overflow.cnf
python3 -B logic/tests/check_boolean.py logic/examples/overflow-check.smt2 logic/build/overflow.cnf
python3 -B logic/tests/check_boolean.py logic/examples/carry-check.smt2 logic/build/overflow.cnf
```

BSAT answers `sat`. Both checks report `VERIFIED` for the same 194
gates. The [previous example](../examples/carry-check.smt2) asks
whether bit 64 changes from zero to one. Only the largest signed
value, 2⁶⁴ − 1, makes that happen on increment. It is also the only
signed value whose successor is out of range. The checker compares
the full sets of accepted inputs, so agreement on this one witness
alone would be insufficient.

Now accidentally use the unsigned predicate in both places.

```sh
sed 's/bvsaddo/bvuaddo/' logic/examples/overflow-check.smt2 > logic/build/wrong-flag.smt2
python3 -B logic/tests/check_boolean.py logic/build/wrong-flag.smt2 logic/build/overflow.cnf
```

The checker exits with status 1 and reports `source=0, export=1`
for the signed maximum. The edited script both requires and forbids
the same carry. No input can satisfy it.

## Why one extra bit works

The [checker](../tests/check_boolean.py) extends the operands by one
bit before computing a sum, difference or negation. Let w be the
original width. Bit w is the extra bit and bit w − 1 was the sign
position. These rules cover five
[SMT-LIB predicates](operators.md).

| Predicate | Operation after [extension](87-order-check.md) | Overflow test |
|---|---|---|
| `bvuaddo` | Zero-extend and add | Extra bit is one |
| `bvusubo` | Zero-extend and subtract | Extra bit is one |
| `bvsaddo` | Sign-extend and add | Top two bits differ |
| `bvssubo` | Sign-extend and subtract | Top two bits differ |
| `bvnego` | Sign-extend and subtract from zero | Top two bits differ |

The largest unsigned sum is 2ʷ⁺¹ − 2, which fits at the new width.
A negative unsigned difference wraps modulo 2ʷ⁺¹ into the upper half
of the widened word. Every nonnegative difference stays in the lower
half. For instance, subtracting one from zero at five bits produces
`11111`, with the extra bit set.

For signed operands, the exact sum or difference lies between −2ʷ
and 2ʷ − 1. Negation also fits in that range. Narrowing and then
sign-extending reproduces the exact result precisely when the top
two bits match. For example, signed 7 + 1 gives `01000` at five bits.
Narrowing to `1000` and sign-extending gives `11000`. The leading bit
changed, so the four-bit result overflowed.

The [solver](../src/terms.c) uses comparisons and sign changes at
the original width. For signed addition, operands of the same sign
must produce a result of the opposite sign for overflow to occur.
For subtraction the operands must have different signs and the
result must differ in sign from the first operand. The checker can
test these rules without assuming them.

## Evidence and limits

The [tests](../tests/test_overflow_check.py) cover 81 queries per
mode, including all five predicates at 16 widths from 1 to 257.
They also ask for violations of five identities at six widths.
All 30 queries must be UNSAT. The [reference checks](../tests/references.py)
with Z3 and cvc5 each confirmed the identities and 3,833 concrete
assignments, exhaustive through four bits.

Each mode replays 47 counterexamples against integer arithmetic and
the original clauses. These cover 30 signedness changes, 16 attempts
to count zero as negation overflow, and the edited example. Among
1,103 individual literal sign changes in small exports, 697 changed
the accepted inputs. The checker rejected all 697.

Widening costs one additional arithmetic position. The underlying
[decision diagrams](85-boolean-check.md) can still grow exponentially.
The checker verifies a single translation. Multiplication and division
overflow are outside this check. See the [coverage assessment](coverage.md)
for the remaining work.

## Try it

At width one, can you find a pair where signed and unsigned
addition overflow disagree? What about subtraction?

**Answer.** Neither has such a pair. The bit pattern `1` represents unsigned 1
or signed −1. Only `1 + 1` overflows, producing an exact 2 or −2.
Only `0 − 1` overflows, producing an exact −1 or 1 respectively.
The other three pairs fit for each operation.

[Previous](88-carry-check.md) · [Contents](README.md) · [Next](90-shift-check.md)
