# 1. From a question to a formula

A counter stores one byte. Someone claims that incrementing it always makes
its value at least as large. How could we disprove this with a single test?

## First, ask for a counterexample

A Boolean variable has two possible values, true and false. A SAT solver
takes a Boolean formula and asks whether **any** assignment makes it true.
For example, `a AND (a implies b) AND NOT b` has no such assignment. The
first two conditions force b to be true and the third forces it to be false.

To check a claim, ask for an assignment satisfying the premises **and the
negation of the claim**. If there is one, it is a counterexample. If there
is none, the claim holds for every assignment satisfying the premises.
First check that the premises can hold at all. Contradictory premises make
every implication vacuously true.

For our counter, the negated claim is `x + 1 < x`. The answer depends on
what `+`, `1` and `<` mean.

| Domain and interpretation | Is the negated claim satisfiable? |
|---|---|
| Mathematical integers | No. Adding one strictly increases an integer. |
| Eight-bit words with unsigned comparison | Yes. The word 11111111 becomes 00000000. |
| Eight-bit words with signed two's-complement comparison | Yes. The word 01111111 becomes 10000000, interpreted as −128. |

Only the unsigned word case is implemented here today. In all three rows
the solver has to respect rules beyond Boolean connectives. This is
**satisfiability modulo theories**, or SMT.

## Learn the vocabulary by reading an expression

In `(bvult (bvadd x #x01) x)`, read the operator first, followed by its
arguments. The [fixed-size bit-vector theory](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
defines the operations.

* A **sort** is the kind of value an expression denotes. `(_ BitVec 8)`
  denotes eight-bit words. `Bool` denotes truth values. Even a one-bit
  word needs an explicit comparison to become a Boolean condition.
* A **term** is a well-sorted expression. `x` and the literal `#x01` both
  have width eight. The two hexadecimal digits supply four bits each.
  `bvadd` adds words of equal width and retains the low eight bits here.
* A **formula** is a term of sort Bool. `bvult` compares its operands as
  unsigned numbers. The [Core theory](https://smt-lib.org/theories-Core.shtml)
  supplies equality, Boolean connectives and `ite` (if-then-else).
* A **theory** fixes the intended rules for symbols such as addition. A
  **logic** selects a language and restrictions. In `QF_BV`, QF means
  quantifier-free and BV means bit-vectors. The width is part of the sort.
* A **model** interprets the symbols so that every assertion is true.
  Here the only symbol we need to choose is `x`. In other theories we
  may also need to describe a function, an array or an entire domain.

## Read a solver session

[SMT-LIB](https://smt-lib.org/language.shtml) is a standard language for
describing problems and interacting with a solver. This is the
[reference script](../examples/overflow.smt2). Run it with the
[BSAT command-line solver](05-sessions.md), then compare the
[C example](../examples/overflow.c) or try the same input in Z3 and cvc5.

```smt2
(set-option :produce-models true)
(set-logic QF_BV)
(declare-const x (_ BitVec 8))
(assert (bvult (bvadd x #x01) x))
(check-sat)
(get-value (x (bvadd x #x01)))
(assert (distinct x #xff))
(check-sat)
(exit)
```

The declaration introduces a symbol whose value is initially unknown.
The first check asks whether the asserted condition is possible. The answer
is `sat`. Reading the two terms gives `#xff` and `#x00`, or 255 and 0.

One witness does not show uniqueness. The second assertion excludes 255
while keeping the first assertion active. The answer is `unsat`. Together
the two checks establish exactly one possible value of x. A result of
`unknown` would leave the corresponding question open. An input error
would mean the solver could not accept the question as written.

Multiple checks over changing assertions form an **incremental session**.
A solver with `push` and `pop` can save the current scope, try an extra
constraint, then remove it. Query assumptions can temporarily constrain
one check. A client should read a model while it still belongs to the
query that produced it.

## Try it

Suppose we change the increment to two, keeping unsigned eight-bit words.
Will excluding 255 still make the second query UNSAT?

**Answer.** No. At 254 the sum wraps to zero. At 255 it wraps to one.
Any smaller input produces a sum at most 255 without wrapping. To test
uniqueness in a modified C example, also update the checks that expect
the specific witness and the second result.

[Contents](README.md) · [Next, turn words into gates](02-bit-blasting.md)
