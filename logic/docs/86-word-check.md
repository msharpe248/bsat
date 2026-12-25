# 86. Did the right bits reach the output?

A device builds a six-bit field from a 65-bit counter x and a
three-bit tag. The field should start with bits 64 and 63 of x,
continue with the tag and end with bit 0 of x. Someone starts the
slice one bit too low. Both versions can produce the requested
field. How can we tell them apart?

## Work through the field

In [word-check.smt2](../examples/word-check.smt2), the assertion is

```smt2
(assert (= (concat ((_ extract 64 63) x) tag ((_ extract 0 0) x)) #b101101))
```

Number the bits of a word from zero at the right. The indices on
`extract` are inclusive, so 64 through 63 gives two bits. The first
operand of `concat` occupies the high end of the result. Split
`101101` into `10`, `110` and `1`. We need x[64] = 1, x[63] = 0,
tag = 6 and x[0] = 1. The 62 other bits of x are free.

A [limb](06-wide-words.md) holds 64 bits in BSAT. Here x[63] ends
the first limb and x[64] begins the second. Setting x to 2⁶⁴ + 1
and the tag to 6 gives the requested field. If we extract bits 63
and 62 instead, both of those bits are zero.

## Check the translation

Run these commands from the repository root. The last line of the
[test driver](../tests/test_translation.c) output is a separator.
Remove it to leave one DIMACS file.

```sh
make -C logic -j5 translation
logic/build/release/test_translation --strict-order --simplify logic/examples/word-check.smt2 > logic/build/word.out
sed '$d' logic/build/word.out > logic/build/word.cnf
python3 -B logic/tests/check_boolean.py logic/examples/word-check.smt2 logic/build/word.cnf
```

The [checker](../tests/check_boolean.py) reports
`VERIFIED 2 inputs, 5 gates, 75 decision nodes`. The two inputs
are declarations. Together they occupy 68 SAT variables. The first
two lines of the simplified file are

```text
c bits 2 65 @1
c bits 67 3 @2
```

Wire 1 is reserved for true. Each input starts with its **least**
significant bit. For example, x[64] is wire 2 + 64 = 66. The
checker requires a disjoint range of the declared width for each
referenced input, in declaration order.

| Field position | Source | Wire | Required value |
|---:|---|---:|---:|
| 5 | x[64] | 66 | 1 |
| 4 | x[63] | 65 | 0 |
| 3 | tag[2] | 69 | 1 |
| 2 | tag[1] | 68 | 1 |
| 1 | tag[0] | 67 | 0 |
| 0 | x[0] | 2 | 1 |

The checker stores a word as a sequence of Boolean functions in
increasing bit order. A slice takes the corresponding subsequence.
Concatenation puts the right operand's sequence first. A one-bit
word is still a sequence. For example, `(bvcomp x y)` returns a
one-bit word while `(= x y)` returns a Boolean. Only the latter
can appear directly as an assertion.

## Expose a misplaced slice

Keep the export unchanged and compare it with a deliberately
altered source file.

```sh
sed 's/extract 64 63/extract 63 62/' logic/examples/word-check.smt2 > logic/build/shifted.smt2
python3 -B logic/tests/check_boolean.py logic/build/shifted.smt2 logic/build/word.cnf
```

This command should exit with status 1. The checker finds an input
where the altered source accepts and the export rejects. Complete
the reported assignment by setting every unmentioned bit to zero.
That gives x = 2⁶³ + 1 and tag = 6.

| x | Original slice | Altered slice | Which version accepts? |
|---|---|---|---|
| 2⁶³ + 1 | 01 | 10 | Altered source |
| 2⁶⁴ + 1 | 10 | 00 | Original export |

## Keep the decision diagram small

[Lesson 85](85-boolean-check.md) compared Boolean functions using a
fixed order of questions. Consider equality between two 257-bit
words. Asking about every bit of x before looking at y would require
remembering each possible x. Instead the checker asks about x[256],
y[256], x[255], y[255] and so on. As soon as a pair disagrees, the
equality is false. When a pair matches, both ways of matching share
the same remaining comparison.

Boolean inputs come first, then [direct shift counts](90-shift-check.md),
then other words. Within each group the checker visits bits from high
to low, with declaration order breaking ties. This order affects the cost of
representing a function. The input mapping in DIMACS still runs from
low to high. Diagram size can grow exponentially on other formulas.

## When the last literal is true

Consider the assertion `(= (bvand x y) #b0)` on two one-bit words.
It forbids both bits being one. The [simplifier](../src/lower.c)
can put this restriction directly into the clauses and replace
the equality with true. Here is the complete clause list for that
case with simplification enabled and incremental mode off.

```text
1 0
-2 -3 0
3 -3 0
1 0
```

Reading only the final unit would accept every input. The second
clause rules out x = y = 1. The checker recognizes pairs of negative
input literals and conjoins these restrictions with the final query
function. The third clause is a tautology. The tests remove the
second clause, correct the header count and verify that the checker
finds the lost restriction.

## Evidence and scope

The [word cases](../tests/test_word_check.py) check 94 translations
per mode, through 257 bits. For each accepted translation the two
decision diagrams represent the same function over **all** inputs.
As a separate check on the source interpreter, integer calculations,
Z3 and cvc5 agree on 6,804 assignments. These include exhaustive
small cases and selected wide assignments. The tests also swap
adjacent wires across limb boundaries, overlap input ranges and
supply malformed slices and mismatched sorts.

For the one-bit and two-bit cases, the suite flips each literal sign
in turn in the plain and simplified exports. An independent exhaustive
check found that 838 of the 1,356 changes altered which input assignments
the clauses accepted. The symbolic checker rejected all 838.

The translation tests run with the build command above. With Z3 on
PATH and the cvc5 Python package installed, run the external checks
with `python3 -B logic/tests/references.py`.

The checker handles binary, hexadecimal and indexed decimal literals,
`bvnot`, `bvand`, `bvor`, `bvxor`, `bvnand`, `bvnor`, `bvxnor`,
`bvcomp`, `concat`, `extract`, equality, binary `distinct` and
Boolean-controlled `ite`. See the [operator inventory](operators.md)
for the larger solver vocabulary and specification links. The
[next lesson](87-order-check.md) adds order comparisons and extensions.
[Lesson 88](88-carry-check.md) adds modular sums, differences and
negation. [Lesson 90](90-shift-check.md) adds shifts. Definitions and
scoped sessions remain outside this checker. The single-query and diagram limits from
lesson 85 still apply. Word width is also capped at 250,000 bits.
A verified translation alone cannot certify a SAT solver's answer.

## Try it

Keep the slice and tag fixed but change the desired field from
`101101` to `101100`. Which wire changes its required value?
How many values of x are possible now?

**Answer.** Only the rightmost bit changes. Wire 2, which carries
x[0], must now be zero. The same 62 positions are still free, so
there are 2⁶² possible values of x.

[Previous](85-boolean-check.md) · [Contents](README.md) · [Next](87-order-check.md)
