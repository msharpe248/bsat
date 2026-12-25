# 75. Does the next query still work?

A 129-bit divider with two arbitrary operands has 2²⁵⁸ input pairs.
If we choose four interesting dividends and four interesting divisors,
two bits per operand select all sixteen pairs. We can now check every
choice, even when the generated circuit contains hundreds of thousands
of clauses.

There is a second question once we keep a SAT solver alive between
queries. If the previous query failed, can the next one still succeed?
This lesson uses the same small input domains to check both the
translation and the answers of a running solver.

## Crossing a machine word

Run the [example](../examples/wide-assumptions.smt2) from the repository
root.

```sh
make -C logic -j5 smt
logic/build/release/bsat-smt --strict-order --incremental --simplify logic/examples/wide-assumptions.smt2
```

The two inputs x and y each range from 0 through 3. Extending them
with zeros to 65 bits preserves their values. Let E = 2⁶⁴, the first
unsigned number that needs a second 64-bit [limb](06-wide-words.md).

| Expression in the script | Meaning | Independent test |
|---|---|---|
| `sum` | E − 2 + x + y | Between E − 2 and E + 4 |
| `carry` | Bit 64 of the sum is set | x + y ≥ 2 |
| `borrow` | E + x − y falls below E | x < y |

Take x = 0 and y = 1. The sum is E − 1, so there is no carry.
The subtraction also gives E − 1. It borrows from the second limb
and leaves the low 64 bits all set. The permanent assertion
`(or carry borrow)` holds.

Now change y to 2. The sum reaches E and sets the carry bit.
At width 64 that sum would wrap to zero. Keeping the extra bit lets
us test the carry directly.

## Following one session

A `check-sat-assuming` query temporarily adds its Boolean conditions
to the active assertions. A `push` opens a new level. An assertion
there stays active across checks until the corresponding `pop`.
These lifetimes overlap in the example.

| Check | Change or temporary condition | Answer with free inputs |
|---:|---|---|
| 1 | Permanent assertion only | SAT |
| 2–3 | Require no carry twice | SAT both times |
| 4 | Require a carry instead | SAT |
| 5–6 | Make p equal to borrow, first with p true and then false | SAT both times |
| 7 | Require p and its negation together | UNSAT |
| 8 | Use an empty assumption list | SAT |
| 9 | Push, assert no borrow, temporarily require a borrow | UNSAT |
| 10 | Keep the pushed assertion alone | SAT |
| 11 | Push again and assert no carry | UNSAT |
| 12 | Pop once, temporarily require no carry | UNSAT |
| 13 | Require p and make it equal to carry | SAT |
| 14 | Pop again, require a borrow without a carry | SAT |
| 15–16 | Test the low bit of a quotient and then of a shifted sum | SAT both times |
| 17 | Permanent assertion only | SAT |

At check 12 the second assertion level is gone. The first still
forbids a borrow. Temporarily forbidding a carry therefore rules out
every pair. Check 13 can succeed because the temporary condition has
expired. After the second pop, check 14 can use x = 0 and y = 1 again.

Input p occurs only in checks 5, 6, 7 and 13 of the unpinned script.
The [projection checker](74-projection.md) requires its DIMACS range
on exactly those checks. There are 13 × 16 + 4 × 32 = 336 assignments
across the 17 exports. An extra variable left over from the previous
query would be visible even if every SAT answer were correct.

## Checking whole results

The [case generator](../tests/projection_cases.py) computes expected
values using Python integers. A table built from nested `ite` terms
selects the expected word for the chosen x and y. For example, a
division test asserts a relation of this form.

```smt2
(= agree (and (= (bvudiv a b) expected-quotient)
              (= (bvurem a b) expected-remainder)))
```

After translation we pin x and y in the exported clauses. With
`agree` true the clauses must admit a solution. With `agree` false
they must rule out every solution. The second check detects a circuit
that allows even one wrong result alongside the right one. Separate
predicates test carry, borrow and zero remainder directly.

| Wide operations | Widths in bits | Boundary cases |
|---|---|---|
| Addition and subtraction | 64, 65, 127, 128, 129, 193, 257 | Carry, borrow, wraparound and chains of equal limbs |
| Left, logical right and arithmetic right shifts | 65, 129, 257 | Distances around 64 and the word width, a high count bit and sign fill |
| Multiplication | 65, 129 | Products with high bits set and truncation |
| Unsigned quotient and remainder | 65, 129 | Zero and divisors with only a high bit set |
| Signed quotient, remainder and modulus | 65, 129 | Minimum signed value divided by −1, zero divisors and opposite signs |

For signed division we divide magnitudes and apply the sign to round
toward zero. For instance, −7 divided by 3 has quotient −2 and
remainder −1. Its modulus is 2. Python's `//` on the signed operands
would round down to −3 and give the wrong quotient.

## Checking many assignments together

The [checker](../tests/test_translation.py) uses one bit of a Python
integer per assignment on large exports. Each literal has a mask
recording the assignments for which it is forced true. Consider a
clause (a ∨ b ∨ c). Wherever both a and b are known false, c must be
true. The checker can record every such deduction in one operation.

```python
forced[c] |= forced[-a] & forced[-b]
```

If a variable and its negation are both forced, that assignment is
impossible. If every clause has a true literal and no conflict exists,
the partial assignment already supplies a witness. A single pass can
miss a deduction when clauses arrive in a different order. The checker
hands unresolved assignments to the independent Boolean search from
[lesson 74](74-projection.md). Tests change the clause order, remove a
constraint, add a contradiction and swap two input ranges.

## Testing reuse

Fresh exports show what each query means in isolation. The separate
live test runs all 17 queries without a reset between them. It runs
the session once with free inputs, then once for each of the 32 fixed
triples of x, y and p. A reset separates these 33 sessions. That gives
561 answers per execution mode.

The [test driver](../tests/test_translation.c) calls the real
`bl_check` for this pass and records `bl_last_search().reused` on a
separate stream. The [solver](../src/solve.c) can retain a compatible
prefix of gate definitions and supply the current root as a temporary
SAT assumption. It must rebuild when the definitions are incompatible.
The test checks for a fresh start after each reset, reuse on the
repeated query and a later rebuild. Both incremental modes reported
198 reused queries each. The two ordinary modes reported zero.

## A fault a single answer can hide

In a copy of the example, delete the first `(pop 1)`. Check 12 still
returns UNSAT. The extra assertion and the temporary assumption both
forbid a carry, so this answer alone misses the fault. At check 13 take x = 1, y = 1 and p = true. There is a carry
and no borrow. The original session accepts that triple. The changed
one rejects it because the ban on carry is still active.

We tried this change and the checker reported its first mismatch at
check 13 with that triple. Separate experiments changed a division to
a remainder and changed the shift distance. Those mismatches appeared
at checks 15 and 16 respectively.

## Reproduce

```sh
make -C logic -j5 translation
# With Z3 on the search path
python3 -B logic/tests/test_translation.py logic/build/release/test_translation --z3
```

The 29 wide formulas contribute 768 assignments per configuration.
Ordinary, simplified and simplified incremental exports all passed.
The session test adds the unsimplified incremental mode and passed
in all four modes locally and on ai01 and ai02. Z3 agreed on the
31,554 standalone assignments, including the earlier small cases,
and all 561 live answers.

The solver sources and build settings are unchanged from the
[previous comparison](74-projection.md#competition-regressions).
These checks cover selected operand families and a specific session
history. An independent check of every rewrite or a certificate for
arbitrary inputs would give stronger evidence.

## Try it

Fix x = 0, y = 1 and p = false. Which of checks 8, 10 and 17 succeeds?

Checks 8 and 17 succeed through the borrow. At check 10 the first
pushed assertion forbids the only way this pair can satisfy the
permanent assertion. The contradictory assumptions of check 7 have
already expired by check 8.

[Previous](74-projection.md) · [Contents](README.md) · [Next, retained clauses](76-retained.md)
