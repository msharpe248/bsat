# 87. When does widening a word change the answer?

Two four-bit readings x and y satisfy x < y when read as unsigned
numbers. After widening both to 65 bits, can x be **greater** than y
in a signed comparison?

Try x = 7 and y = 8. The bits of x are `0111`. The bits of y are
`1000`. In [two's complement](07-signed-arithmetic.md), that high bit
makes the second reading −8. Which value survives widening depends
on what we put in the 61 new positions.

| Original reading | New high bits | Signed value after widening |
|---|---|---:|
| `0111` | 61 zeros | 7 |
| `1000` | 61 copies of its sign bit, all ones | −8 |
| `1000` | 61 zeros | 8 |

**Sign extension** repeats the old top bit. **Zero extension** fills
with zeros. In the indexed SMT-LIB operators the number is the count
of bits to add. Adding zero bits is legal and leaves the word alone.

## Run the example

The [script](../examples/order-check.smt2) makes the unsigned test
permanent and uses the signed test as a temporary assumption.

```smt2
(assert (bvult x y))
(check-sat-assuming ((bvsgt ((_ sign_extend 61) x) ((_ sign_extend 61) y))))
```

From the repository root, run the solver and check its translation.

```sh
make -C logic -j5 smt translation
logic/build/release/bsat-smt --strict-order logic/examples/order-check.smt2
logic/build/release/test_translation --strict-order --simplify logic/examples/order-check.smt2 > logic/build/order.out
sed '$d' logic/build/order.out > logic/build/order.cnf
python3 -B logic/tests/check_boolean.py logic/examples/order-check.smt2 logic/build/order.cnf
```

The solver answers `sat`. The test driver exports the clauses with
a trailing separator, which the `sed` command removes. The checker
reports `VERIFIED 2 inputs, 70 gates, 49 decision nodes`.

How many input pairs work? When both top bits match, signed and
unsigned comparisons agree. For the inequalities to point opposite
ways, x must be in 0 through 7 and y in 8 through 15. That leaves
8 × 8 = 64 of the 256 pairs. The [decision diagram](85-boolean-check.md)
for the final condition needs only the two sign bits. The node count
also includes intermediate functions.

## Read a counterexample

Change the source to zero extension and keep the original clauses.

```sh
sed 's/sign_extend/zero_extend/g' logic/examples/order-check.smt2 > logic/build/use-zero.smt2
python3 -B logic/tests/check_boolean.py logic/build/use-zero.smt2 logic/build/order.cnf
```

The second command exits with status 1 and prints

```text
NOT VERIFIED: source=0, export=1 for x[3]=0, y[3]=1
```

Here `source` is the edited script. Both zero-extended operands are
nonnegative, so their signed order agrees with the original unsigned
order. The edited script accepts no pairs. The original export still
accepts all 64 pairs with the displayed sign bits. Fill every omitted
bit with zero to get the concrete example x = 0 and y = 8.

Now change only the unsigned comparison in the original script.

```sh
sed 's/bvult/bvule/' logic/examples/order-check.smt2 > logic/build/inclusive.smt2
python3 -B logic/tests/check_boolean.py logic/build/inclusive.smt2 logic/build/order.cnf
```

This check passes. The only new possibility in the first test is
x = y. Equal words stay equal after sign extension, so the strict
signed test already rules out those pairs.

## How the checker compares words

The [checker](../tests/check_boolean.py) represents each bit as a
Boolean function. Extension appends copies of the sign function or
the constant false to the [low-bit-first sequence](86-word-check.md).
For comparison, the most significant position where the two words
differ decides the answer.

| Relation | Unsigned | Signed | Answer on equal inputs |
|---|---|---|---|
| < | `bvult` | `bvslt` | false |
| ≤ | `bvule` | `bvsle` | true |
| > | `bvugt` | `bvsgt` | false |
| ≥ | `bvuge` | `bvsge` | true |

For signed order, toggle the top bit of both operands before comparing
them as unsigned words. This moves all negatives ahead of nonnegative
values and preserves the order within each group. For four-bit words,
−8, −1, 0 and 7 become unsigned 0, 7, 8 and 15 respectively. The same
rule works for the one-bit signed values −1 and 0.

Swap operands for greater-than tests. Begin with the equal-input answer
from the table. Visit corresponding bit pairs from low to high.
Matching bits leave the answer alone. A differing pair overrides it
with true for 0 versus 1 and false for 1 versus 0. After the final
pair the answer therefore reflects the highest difference, if any.
The checker compares this function with the one recovered from the
[exported gates](../src/lower.c).

## What the tests establish

The [ordering tests](../tests/test_order_check.py) run 121 queries
per mode, covering all eight comparisons at 12 widths, 24 extension
queries and the worked example. The largest words have 257 bits.
The tests include equal operands, adjacent values, the signed minimum
and maximum, and extensions that cross 64-bit boundaries.

Another 56 queries ask whether the same comparison can give different
answers before and after widening both inputs. Signed comparisons use
sign extension and unsigned comparisons use zero extension. Each
query must be UNSAT. For example, no pair of four-bit inputs can make
`bvslt` change its answer after both operands are sign-extended to
65 bits. These checks cover every input pair at the chosen widths.

For each mode, the checker reports 35 counterexamples to deliberate
changes of signedness, strictness or extension. The tests complete the
reported bit assignments, evaluate both readings with Python integers
and [solve the original clauses](../tests/test_translation.py) with
those inputs fixed. A separate test flipped 1,114 individual literal
signs across the small plain and simplified exports. The checker
rejected all 776 changes that altered the set of accepted inputs.

With Z3 on PATH and the cvc5 Python package installed, run
`python3 -B logic/tests/references.py`. Each reference solver agreed
on 7,202 concrete assignments. These samples check the source
interpreter. The symbolic comparison covers every input for each
verified export. The [operator inventory](operators.md) lists the
wider solver vocabulary. The [next lesson](88-carry-check.md) adds
modular arithmetic. [Lesson 90](90-shift-check.md) adds shifts.
Multiple queries and proof checking remain outside this translation
checker.

## Try it

Keep sign extension. Change **both** strict comparisons to inclusive
ones, using `bvule` and `bvsge`. How many pairs work now?

**Answer.** The original 64 unequal pairs still work. Each of the
16 equal pairs now satisfies both comparisons. The total is 80.

[Previous](86-word-check.md) · [Contents](README.md) · [Next](88-carry-check.md)
