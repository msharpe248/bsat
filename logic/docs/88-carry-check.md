# 88. Did the carry reach the next bit?

A counter has 65 bits. Its top bit is clear. After one increment the
top bit is set. What was the counter reading?

Start with four bits. Only `0111` becomes `1000` when we add one
to a reading with a clear top bit. Each of the three low ones turns
into a zero and passes a **carry** to the next position. At 65 bits,
all 64 low bits must be ones. The reading was 2⁶⁴ − 1, or
18,446,744,073,709,551,615.

That last carry crosses a **limb** boundary. A limb is a machine-sized
piece of a wider number. A program handling 64 bits at a time could
increment the low limb correctly and still miss the only solution.

## Run the example

The [script](../examples/carry-check.smt2) declares one 65-bit word.
`extract` with identical upper and lower indices selects one bit,
numbered from zero at the right. The assertion fixes the old top bit.
The temporary assumption tests the top bit after addition.

```smt2
(set-logic QF_BV)
(declare-const x (_ BitVec 65))
(assert (= ((_ extract 64 64) x) #b0))
(check-sat-assuming ((= ((_ extract 64 64) (bvadd x (_ bv1 65))) #b1)))
```

From the repository root, solve the query and check its translation.
The test driver ends each export with a separator. Remove that last
line to leave the DIMACS clauses and their mapping comments.

```sh
make -C logic -j5 smt translation
logic/build/release/bsat-smt --strict-order logic/examples/carry-check.smt2
logic/build/release/test_translation --strict-order --simplify logic/examples/carry-check.smt2 > logic/build/carry.out
sed '$d' logic/build/carry.out > logic/build/carry.cnf
python3 -B logic/tests/check_boolean.py logic/examples/carry-check.smt2 logic/build/carry.cnf
```

BSAT answers `sat`. The checker reports
`VERIFIED 1 input, 128 gates, 259 decision nodes`. The one input
is the declared word. The comparison covers all 2⁶⁵ possible readings.

## Lose the carry on purpose

Try extracting the low 64 bits, adding one at width 64, then
[extending with a zero](87-order-check.md). Keep the original export.

```sh
sed 's/(bvadd x (_ bv1 65))/((_ zero_extend 1) (bvadd ((_ extract 63 0) x) (_ bv1 64)))/' logic/examples/carry-check.smt2 > logic/build/lost-carry.smt2
python3 -B logic/tests/check_boolean.py logic/build/lost-carry.smt2 logic/build/carry.cnf
```

The checker exits with status 1. It prints `source=0, export=1`
with `x[64]=0` and every lower bit set. On that input the 64-bit
sum wraps to zero. Extending zero still gives zero. The original
65-bit sum is 2⁶⁴. In fact, the edited source always puts zero in
bit 64, so the temporary assumption can never hold.

## What happens at each position?

For a width w, keep the remainder modulo 2ʷ in the range 0 through
2ʷ − 1. The [fixed-size bit-vector specification](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
defines the word operations. The checker handles these three.

| Expression | Meaning | Four-bit example |
|---|---|---|
| `(bvadd x y)` | Sum, also accepting more operands | 15 + 1 = 0 |
| `(bvsub x y)` | Difference | 0 − 1 = 15 |
| `(bvneg x)` | Difference from zero | −8 gives the bit pattern `1000` |

The [checker](../tests/check_boolean.py) visits the
[low bits first](86-word-check.md). Let a and b be the current bits
and c the incoming carry or borrow, initially zero. A **borrow** means
the lower positions needed one unit from this position.

| Operation | Integer at this position | Send a one to the next position when |
|---|---|---|
| Addition | a + b + c | At least two of a, b, c are one |
| Subtraction | a − b − c | At least two of 1 − a, b, c are one |

Both result bits are the parity of a, b and c, computed with XOR.
For addition the integer equals the result bit plus twice the outgoing
carry. For subtraction it equals the result bit minus twice the outgoing
borrow. For example, 0 − 1 − 1 = −2 gives a zero bit and a borrow of one.
At the next position that borrow has exactly twice the weight.
Repeating this argument accounts for every position. Discarding the
last carry or borrow leaves the remainder modulo 2ʷ unchanged.

This direct borrow calculation lets us check a
[two's-complement subtractor](21-carries.md) independently. Each
binary operation takes a linear number of bit steps. Each step works
on Boolean functions, whose [decision diagrams](85-boolean-check.md)
can grow exponentially. Reaching a table limit gives no verification.

## What the tests establish

The [arithmetic tests](../tests/test_arithmetic_check.py) compare
85 queries per mode with their [actual exports](../src/lower.c).
At widths from 1 to 257, equality with a separate result word makes
every result bit observable. Other queries check unsigned wraparound
and when negation leaves a word unchanged. Exactly zero and the signed
minimum work, since twice the word must be zero modulo 2ʷ. At width
one these are the only two words.

Another 18 queries seek violations of three identities at six widths.
Adding y then subtracting y restores x. Subtracting y gives the same
result as adding its negation. Negating twice restores the input.
All 18 queries must be UNSAT.

At bits 64, 128, 192 and 256 the tests deliberately lose a carry or
borrow, or replace the top result bit with zero. All 16 counterexamples
per mode are replayed with integer arithmetic and a
[separate Boolean solver](../tests/test_translation.py) on the original
clauses with fixed inputs. Of 1,109 individual literal sign changes
on small exports, 834 changed which inputs worked. The checker caught
all 834.

With Z3 on PATH and the cvc5 Python package installed, run
`python3 -B logic/tests/references.py`. Each solver agreed on
19,519 concrete assignments and all 18 identities. These checks
exercise the source interpreter exhaustively through four bits and
sample larger widths. The symbolic comparison checks each supplied
export for every input. It does not verify a whole incremental session
or certify the SAT solver's answer. See the [operator inventory](operators.md)
for the wider solver vocabulary.

## Try it

Set the old top bit to one, use `bvsub` to subtract one, and require
the new top bit to be zero. Which reading works?

**Answer.** Only 2⁶⁴. Its low limb is zero, so subtracting one must
borrow from bit 64. The result is 2⁶⁴ − 1. Any larger reading can
supply the one entirely from the low limb.

[Previous](87-order-check.md) · [Contents](README.md) · [Next](89-overflow-check.md)
