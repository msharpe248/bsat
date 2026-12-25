# 2. From words to clauses

How can a SAT solver with only true and false answer a question about a
counter? **Bit-blasting** replaces each word with Boolean wires and each
operation with a circuit on those wires. We will build the circuit, express
its gates as clauses, then follow the answer back to the counter.

## A word by hand

Begin with three bits. Written from most to least significant, 111 means
4 + 2 + 1 = 7. Add 001. Work from the rightmost bit to the left. Wire
number zero carries the units digit.

| Bit position | x | Increment | Carry in | Sum bit | Carry out |
|---|---|---|---|---|---|
| 0 | 1 | 1 | 0 | 0 | 1 |
| 1 | 1 | 0 | 1 | 0 | 1 |
| 2 | 1 | 0 | 1 | 0 | 1 |

The low three bits are 000. Discard the last carry. Keeping it would
produce the four-bit number 1000 and change the question. In general a
width w sum is reduced modulo 2 raised to the power w.

The [adder](../src/lower.c) repeats the following rules for input bits
a and b and incoming carry k. XOR is true exactly when its inputs differ.
The operation ite picks the second argument when the first is true and
the third otherwise.

```text
different = a XOR b
sum       = different XOR k
nextCarry = ite(different, k, a)
```

For equal inputs, 0 + 0 cannot generate a carry and 1 + 1 always does.
For different inputs, 1 + k generates a carry exactly when k is 1.
This accounts for every input combination. The carry into position zero
is false. The last carry needs no gate because nobody uses it.

For unsigned less-than, start with `less = false`. At each position, from
low to high, compute `less = ite(a XOR b, b, less)`. A new difference
overrides every lower bit. If b has a 1 there and a has a 0, a is smaller.
On a tie the previous answer survives. For example, comparing 010 with
001 first gives false at position zero, then true at position one, and
the tie at position two preserves true.

## Share the work

Follow [overflow.c](../examples/overflow.c) into [terms.c](../src/terms.c).
The first query has four distinct terms.

```text
x       = variable of width 8
one     = constant 1 of width 8
next    = bvadd(x, one)
wraps   = bvult(next, x)
```

Both occurrences of x refer to one node. The structure is a directed
acyclic graph (DAG). A node points only to previously created children.
A hash table finds candidates for reuse and an exact comparison confirms
their identity. This technique is called **hash-consing**. The same ordered
arguments to the same operator produce the same handle. Reversing the
arguments can produce a different handle even for a commutative operator.

[Lowering](../src/lower.c) marks the root and visits nodes in reverse
creation order to mark all its children. It then emits gates in forward
order. Children already have wires when their parent needs them. Unrelated
terms get no gates. Neither pass needs recursive calls. The index scan and
temporary slot array still scale with the root's position in the context.
That cost matters for long sessions.

## Tell SAT what a gate means

A **literal** is a Boolean variable or its negation. A **clause** is an OR
of literals. A formula in **conjunctive normal form** (CNF) is an AND of
clauses. To encode a circuit, introduce a fresh variable for each gate
output and constrain it to equal the gate's function. This is a definitional
Tseitin encoding.

For `z = x AND y`, require all three clauses.

```text
(¬z ∨ x)        if z is true, x must be true
(¬z ∨ y)        if z is true, y must be true
(z ∨ ¬x ∨ ¬y)   if x and y are true, z must be true
```

Omit the last clause and x = y = true, z = false becomes legal. That would
let a query asking for a false AND succeed on two true inputs. Defining
both directions also gives a unique extension to all the gate variables
once the inputs are fixed. XOR uses four clauses to rule out its four
incorrect triples. A conditional uses two clauses for each possible
selection. Negation changes the sign of a wire and needs no gate.

Finally assert the root with a one-literal clause. Without it SAT could
choose inputs that make the question false and still satisfy every gate
definition. This is why a correct reduction preserves satisfiability in
both directions. Every source witness extends to a satisfying circuit,
and every satisfying circuit projects to a source witness by following
the gate definitions in order. The argument depends on implementing each
operation correctly.

## Inspect the exact reduction

```sh
make -C logic
logic/build/release/overflow --dimacs > logic/build/release/overflow.cnf
head -n 7 logic/build/release/overflow.cnf
```

```text
c bits 2 8 x
p cnf 48 158
1 0
-10 2 1 0
-10 -2 -1 0
10 -2 1 0
10 2 -1 0
```

DIMACS uses positive integers as variables, minus signs for negation and
zero to terminate a clause. The comment maps x to eight consecutive
variables beginning at 2, least significant bit first. Names in these
comments use percent escapes for spaces, percent signs and nonprinting
bytes. Each reachable input keeps its own range even if the simplifier
can reuse another word after an equality. [Lesson 74](74-projection.md)
shows how to test the mapping. The unit clause `1 0` fixes variable 1 to true. The literal −1 is
therefore false. The four clauses after it define wire 10 as the XOR of
x's low bit and true. The final clause in the file asserts the result
of the comparison.

| Contribution | SAT variables | Clauses |
|---|---:|---:|
| Shared true wire | 1 | 1 |
| Eight unknown input bits | 8 | 0 |
| Two XORs per sum bit and seven carry selectors | 23 | 92 |
| Eight comparison XORs and eight selectors | 16 | 64 |
| Assert the resulting literal | 0 | 1 |
| Total | 48 | 158 |

These counts describe the current direct encoding before SAT preprocessing.
Both circuits grow linearly with the word width. Running time also depends
on the search for a satisfying assignment or a contradiction.

## Turn the answer back into a word

[solve.c](../src/solve.c) reads the signed wires of each reachable term.
Bits 2 through 9 of the SAT assignment are all true for x. Their weights
sum to 255. The eight sum wires are all false. A separate evaluator uses
unsigned C arithmetic and masking to check that 255 + 1 gives zero and
zero is less than 255. It checks every reachable intermediate result and
requires a true root before publishing a model. [Lesson 4](04-validation.md)
explains how we test the checker.

## Try it

Predict the header for the same query on three-bit words before any gate
simplification.

**Answer.** One true wire, three inputs, eight adder gates and six comparison
gates give 18 variables. Four clauses per gate plus two unit clauses give
58 clauses. The header would read `p cnf 18 58`.

[Previous](01-foundations.md) · [Contents](README.md) · [Next, other theories](03-theories.md)
