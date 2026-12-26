# 90. What if the shift distance exceeds the word width?

A four-bit register holds `1001`. What remains after a right shift
by four? Every original bit has left the register. The answer depends
on what comes in from the left.

A **logical shift** fills vacant positions with zeros. An **arithmetic
right shift** copies the original sign bit into each vacant position.
Here the sign bit is one. Read the patterns using
[two's complement](07-signed-arithmetic.md) and the arithmetic column
shows −7, −4, −1, −1 and −1. Division by a power of two rounds toward
negative infinity here.

| Distance | Left `bvshl` | Logical right `bvlshr` | Arithmetic right `bvashr` |
|---:|---|---|---|
| 0 | `1001` | `1001` | `1001` |
| 1 | `0010` | `0100` | `1100` |
| 3 | `1000` | `0001` | `1111` |
| 4 | `0000` | `0000` | `1111` |
| 8 | `0000` | `0000` | `1111` |

All three [SMT-LIB operations](operators.md) take two words of the
same width and return a word of that width. The second operand is
always an **unsigned** distance. The four-bit pattern `1000` means
eight even in an arithmetic right shift.

## Try a count that needs 65 bits

In the [example](../examples/shift-check.smt2) the top bit of d is
one. Every permitted distance is at least 2⁶⁴. The temporary assumption
asks whether shifting −2 right by d positions gives −1.

```smt2
(set-logic QF_BV)
(declare-const d (_ BitVec 65))
(assert (= ((_ extract 64 64) d) #b1))
(check-sat-assuming ((= (bvashr (bvneg (_ bv2 65)) d) (bvneg (_ bv1 65)))))
```

From the repository root, run the solver and verify its exported
clauses. The first `sed` command removes the test driver's separator.

```sh
make -C logic -j5 smt translation
logic/build/release/bsat-smt --strict-order logic/examples/shift-check.smt2
logic/build/release/test_translation --strict-order --simplify logic/examples/shift-check.smt2 > logic/build/shift.out
sed '$d' logic/build/shift.out > logic/build/shift.cnf
python3 -B logic/tests/check_boolean.py logic/examples/shift-check.smt2 logic/build/shift.cnf
```

BSAT answers `sat`. The checker reports
`VERIFIED 1 input, 65 gates, 326 decision nodes`. All 2⁶⁴ permitted
distances work. The sign bit of −2 is one, so the result consists
entirely of ones.

## Why a mask can hide a bug

Suppose a translator keeps only the low six bits of the distance.
The mask 63 has ones in exactly those positions. Edit the source
and keep the original clauses.

```sh
sed 's/(_ bv2 65)) d/(_ bv2 65)) (bvand d (_ bv63 65))/' logic/examples/shift-check.smt2 > logic/build/masked-shift.smt2
logic/build/release/bsat-smt --strict-order logic/build/masked-shift.smt2
python3 -B logic/tests/check_boolean.py logic/build/masked-shift.smt2 logic/build/shift.cnf
```

The edited script also gives `sat`. For example, d = 2⁶⁴ + 1
leaves a masked distance of one, enough to turn −2 into −1.
The checker exits with status 1 and reports

```text
NOT VERIFIED: source=0, export=1 for d[64]=1, d[5]=0, d[4]=0, d[3]=0, d[2]=0, d[1]=0, d[0]=0
```

Set the omitted bits to zero. With d = 2⁶⁴, the edited script shifts
by zero and leaves −2 unchanged. The original export still accepts
this input. Agreement on SAT alone missed the difference.

## How the checker moves the bits

The [checker](../tests/check_boolean.py) represents a word as a
[sequence of Boolean functions](86-word-check.md). It considers
powers of two smaller than the width, largest first. For each power,
it makes a shifted copy using slices and padding. The corresponding
distance bit selects the shifted copy or the current word.

Two shifts in the same direction compose by adding their distances.
After processing a set of bits, the result therefore reflects the
sum of their selected powers of two. Once the sum reaches the width,
only fill bits remain. At width five, the steps four and one together
can do this. Any single distance bit worth eight or more can do it
alone. The checker combines all such high bits with OR. At width one
this last test handles the entire distance.

The [C implementation](../src/lower.c) visits the low steps first.
The checker independently interprets the source and recovers the
function of each exported gate from its clauses. The two functions
must agree for every input.

The source calculation uses O(w log w) bit selections for width w.
A selection on [decision diagrams](85-boolean-check.md) can itself
be expensive. Imagine asking for the low bit of `(bvlshr x d)`.
If d is unknown, any bit of x could matter. If d is already known,
at most one bit of x matters. The checker therefore orders Boolean
inputs first, then words named directly as shift distances, then
other words. Both interpretations use this same order. Computed
distances and large result comparisons can still exhaust the diagram
limits. In that case the checker returns no verification.

## What the tests establish

The [shift tests](../tests/test_shift_check.py) compare 37 translations
in each of four modes. At widths 1, 2, 3, 4, 5, 8 and 9 they equate
the full result with a free output word. At widths 16, 63, 64, 65
and 129 they observe the highest bit after a left shift or the lowest
bit after a right shift. Each can select every input position. The
worked example supplies the remaining query.

Another 150 queries compare whole results at fixed distances against
slices, extensions and constants through width 257. All seek a
disagreement and must be UNSAT. The [reference tests](../tests/references.py)
confirmed these identities and 16,800 concrete assignments with each
of Z3 and cvc5. The assignments are exhaustive through four bits.

Each mode replays 33 counterexamples to incorrect masking or fill
using integer arithmetic and the [original clauses](../tests/test_translation.py).
Of 620 individual literal sign changes on small exports, 490 changed
the accepted inputs. The checker rejected all 490.

For nested operations, run the extended suite from the repository root.

```sh
python3 -B logic/tests/test_translation.py logic/build/release/test_translation --stress
```

Its 45 additional shift queries give both x and d two roles. Each
serves as data and as a shift distance. A third distance is their
modular sum. The tests cover every pairing of shift operations at
widths one through five, or 12,276 assignments.

## Try it

For a one-bit word x, which shifts always preserve x if you replace
the distance by zero? Which shift makes the replacement harmless
for **every** original distance?

**Answer.** All three preserve x at distance zero. Arithmetic right
shift also preserves x at distance one because the only bit is the
sign bit. The logical shifts turn `#b1` into `#b0` at distance one.

[Previous](89-overflow-check.md) · [Contents](README.md) · [Next](91-rotate-check.md)
