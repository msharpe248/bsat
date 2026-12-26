# 91. Where do the bits go when they wrap around?

A four-bit register contains `1001`. What happens if you move every
bit one place to the right and put the bit that falls off back at
the left end?

The result is `1100`. This is a **right rotation**. A left rotation
moves the bits the other way and gives `0011`. After four steps in
either direction every bit is back where it started. Rotating by
five therefore has the same effect as rotating by one.

| Expression on `1001` | Result | What happens |
|---|---|---|
| `((_ rotate_right 5) x)` | `1100` | The low bit wraps to the top |
| `((_ rotate_left 5) x)` | `0011` | The high bit wraps to the bottom |
| `((_ repeat 2) x)` | `10011001` | Join two copies, keeping all eight bits |

These [SMT-LIB operators](operators.md) take one word. The numeral
inside the indexed operator is part of its name. A rotation distance
can be zero. A repetition count must be positive. Repeating a word of
width w exactly k times gives a word of width k × w.

Compare this with [shifting](90-shift-check.md). A logical right shift
of `1001` by four gives `0000`. A right rotation by four gives `1001`.
Only the rotation reduces the distance modulo the width.

## A rotation hidden inside a repeated word

Number the bits of two adjacent copies from the right. Select bits
4 through 1, including both ends.

```text
position     7 6 5 4 3 2 1 0
two copies   1 0 0 1 1 0 0 1
window             1 1 0 0
```

The high bit of the window comes from the low bit of the upper copy.
Its three remaining bits come from the lower copy. This works for
every four-bit word, so the window implements a right rotation by one.

The [example](../examples/rotate-check.smt2) asks for a word whose
window equals hexadecimal C, or binary `1100`. A temporary assumption
requires the right rotation by five to give the same value.

```smt2
(set-logic QF_BV)
(declare-const x (_ BitVec 4))
(assert (= ((_ extract 4 1) ((_ repeat 2) x)) #xC))
(check-sat-assuming ((= ((_ rotate_right 5) x) #xC)))
```

From the repository root, solve the query, export the clauses and
remove the driver's final separator before checking the translation.

```sh
make -C logic -j5 smt translation
logic/build/release/bsat-smt --strict-order logic/examples/rotate-check.smt2
logic/build/release/test_translation --strict-order --simplify logic/examples/rotate-check.smt2 > logic/build/rotate.out
sed '$d' logic/build/rotate.out > logic/build/rotate.cnf
python3 -B logic/tests/check_boolean.py logic/examples/rotate-check.smt2 logic/build/rotate.cnf
```

BSAT answers `sat`. The checker reports
`VERIFIED 1 input, 3 gates, 11 decision nodes`. To find the input,
undo the right rotation by rotating `1100` left once. Only `1001`
works.

## Catch a direction error

Keep the original clauses. Change only the direction in the source.

```sh
sed 's/rotate_right/rotate_left/' logic/examples/rotate-check.smt2 > logic/build/reversed.smt2
python3 -B logic/tests/check_boolean.py logic/build/reversed.smt2 logic/build/rotate.cnf
```

The checker exits with status 1 and reports

```text
NOT VERIFIED: source=0, export=1 for x[3]=1, x[2]=0, x[1]=0, x[0]=1
```

The window still requires `1001`. Rotating it left gives `0011`,
so the edited query is UNSAT. Testing only one- or two-bit words
would miss this error. On both widths, a step left and a step right
reach the same position.

## How to check every position

The [solver](../src/terms.c) joins two slices for rotation and builds
repeated copies by doubling and sharing intermediate terms. The
[checker](../tests/check_boolean.py) uses a different representation.
It stores each bit as a Boolean function, [lowest bit first](86-word-check.md).
For output bit i of a width-w rotation by d, the source indices are

| Direction | Source index |
|---|---|
| Left | (i − d) modulo w |
| Right | (i + d) modulo w |

For example, in a left rotation input bit j moves to j + d. Solving
for j gives the first row. Each index names exactly one input bit and
the opposite rotation undoes the mapping. For repetition, output bit
i always reads input bit i modulo w. The checker implements this by
copying the sequence of references to the input bits.

An index can be much larger than the word. Reading one decimal digit
at a time, replace the current remainder r with (10 × r + digit)
modulo w. This keeps the same remainder as the decimal prefix read
so far. Even a 5,001-digit rotation needs only a small remainder.
A repeat count determines the output size, so the checker checks
the product k × w against its width limit before making any copies.

Rotation takes one pass over the digits and one over the bits.
Repetition needs k × w references. Neither operation creates new
input variables. The surrounding comparisons can still require large
[decision diagrams](85-boolean-check.md), especially when comparing
distant positions in two free words.

## What the tests establish

The [tests](../tests/test_rotate_check.py) compare 205 translations
per mode at input widths from 1 to 257. They check full results against
free output words on small cases. Wider rotations expose a moving bit.
Wider repetitions compare all copies with a fixed pattern. Another
141 queries ask for a violation of an inverse rotation, a window
identity or the equality between repetition and explicit concatenation.
All must be UNSAT.

The [reference checks](../tests/references.py) with Z3 and cvc5
each confirmed 11,402 assignments and all 141 identities. Eight
separate cases use 21- and 5,001-digit rotation indices. The tests
compare BSAT's exports with both the original indices and residues
computed independently by modular exponentiation.

Each mode replays 34 counterexamples to reversed rotations or a
missing or misaligned middle copy. Of 1,716 single literal sign
changes on small exports, 1,058 changed the accepted inputs. The
checker caught all 1,058. These checks apply to individual queries.
The [coverage assessment](coverage.md) lists the remaining operations.

## Try it

Keep the two copies of `1001`. Which four-bit window gives a **left**
rotation by one? What value does it contain?

**Answer.** Left by one is right by three at width four. Start at
position 3 and read bits 6 through 3 with `((_ extract 6 3) ((_ repeat 2) x))`.
The result is `0011`.

Now rotate both copies together by one position to the left. Does
that give the same value as rotating x first and then repeating it?

**Answer.** Yes, both give `00110011`. For any positive number of
copies the pattern repeats every w bits. Wrapping around the entire
repeated word therefore selects the same source bit modulo w as
wrapping around a single copy. This holds in both directions for
every rotation distance.

[Previous](90-shift-check.md) · [Contents](README.md) · [Next](92-product-check.md)
