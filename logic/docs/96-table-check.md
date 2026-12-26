# 96. Can two different tables explain the same input?

A one-bit function has four possible tables. Its values at zero
and one can each be zero or one. A one-bit memory has the same
four possibilities. If memory a agrees with function f at x, can
they disagree at y?

The [example](../examples/table-check.smt2) makes agreement at x
permanent and adds disagreement at y inside a scope.

```sh
make -C logic -j4 smt translation
logic/build/release/test_translation --incremental logic/examples/table-check.smt2 > logic/build/table.out
python3 -B logic/tests/check_session.py logic/examples/table-check.smt2 logic/build/table.out
```

Expect `VERIFIED sat sat unsat unsat sat`. For the second query,
x = 0 and y = 1 work with a = [0, 0] and f = [0, 1]. Requiring
x = y then makes disagreement impossible. After the pop, writing
f(x) at x leaves a unchanged. Asking for different arrays must fail.

## Which bits should agree?

The [solver reduction](../src/smt/theory.c) introduces variables
for particular calls, reads and witnesses. The [checker](../tests/check_session.py)
creates independent Boolean inputs for every entry of each table.
A call selects the entry at the argument tuple. A store replaces
the matching cell. Equality compares every cell, including cells
that the source never reads explicitly.

A tempting shortcut gives each call an independent result. It
would allow f(0) to differ from f(0). Sharing one table rules that
out. But the two implementations still have different internal
variables. Comparing their raw variable numbers would make no sense.

Instead, keep the declared scalar inputs and **existentially project**
the remaining bits on each side. At a hidden bit of a decision diagram,
either branch is allowed, so take their Boolean OR. At a visible bit,
retain the test. This gives the scalar assignments that admit at
least one completion. For query 2 the accepted pairs are exactly
(0, 1) and (1, 0). A simple SAT answer would lose that distinction.

The [tests](../tests/test_session_check.py) include unary functions,
a binary Boolean function, conditional memories, nested stores and
partial arrays. Together with the scalar sessions they cover 64
query exports per mode. The checker handles finite Boolean and word
domains, with declarations before ground assertions, at most six
argument bits and 256 result bits across each table. Table size
doubles for each additional argument bit. Abstract domains, arbitrary
array-valued functions and general model equivalence remain open.
Projection checks existence of some table, not which completion a
particular SAT model chose. [Model replay](15-models.md) tests that.

## Try it

If only address zero is constrained to agree, can two one-bit memories
be different?

**Answer.** Yes. Tables [1, 0] and [1, 1] witness the difference at one.

[Previous](95-session-check.md) · [Contents](README.md) · [Next](97-proof-chain.md)
