# 13. Functions and symbolic memory in the native solver

A program writes 42 at address i. Later it reads a value other than 42
at address j. Can the two addresses be equal? We can answer without
choosing a memory size small enough to enumerate.

```sh
make -C logic -j4 smt
logic/build/release/bsat-smt logic/examples/arrays.smt2
logic/build/release/bsat-smt --incremental logic/examples/congruence.smt2
```

Both examples give four answers in order, `sat`, `unsat`, `unsat`, `sat`.
The C frontend reads these files directly. The [Python examples](12-reductions.md)
are separate teaching implementations.

[Where can two arrays differ?](78-ground-projection.md) works through
a two-cell example and independently checks the reduction on small
finite domains.

## From calls to constraints

Start with [congruence.smt2](../examples/congruence.smt2). The declaration
`(declare-sort Item 0)` gives us a nonempty set with no prescribed
operations. The zero means that the sort takes no parameters. A constant
of that sort denotes some member. Different names can denote the same
member. A function is total and deterministic. Two calls with equal
arguments must give equal results. Nothing requires different arguments
to give different results.

The script states that x equals y and that `allowed(f(x))` differs from
`allowed(f(z))`. Initially we can choose two distinct values for x and z
and have f preserve those values. Pushing y = z merges all three. Their
images under f must then merge, followed by the Boolean results of
`allowed`. This contradicts the last assertion. Popping removes the
equality. A temporary assumption equating just the two images is enough
for another contradiction. The last check has neither restriction.

**Ground** means there are no quantified variables to instantiate. The
solver sees finitely many calls. It replaces each application with a fresh
result and adds an implication for each pair of calls to the same function.
For example, let u stand for f(x, p) and v for f(y, q).

```text
(x = y AND p = q) implies u = v
```

This is called Ackermann reduction. Given a model for the original
formula, use the actual call results. In the other direction, build a
table from argument tuples to results. The implications prevent two
different results at one tuple. Give unobserved tuples any fixed result
of the correct sort. This constructs a total function.

[theory.c](../src/smt/theory.c) also computes **congruence closure**.
A union-find structure records classes of terms known equal. Only
positive equalities reached through top-level conjunctions seed it.
Repeated scans merge results whose arguments are all in the same
respective classes. Each successful merge reduces the number of
classes. When a pair is already congruent, an unconditional result
equality suffices. Other pairs retain their implication. Treating x = y
as a fact inside `(or (= x y) (= x z))` could rule out a valid model
with x = z and x different from y.

Abstract values use 32-bit labels internally. The compiler keeps the
sort identity separately and prevents mixing labels with words or with
another abstract sort. Each abstract constant or call result can take
its own label. Conditionals choose existing values. The session checks
the serial bound before accepting more abstract values. Unmentioned
elements need no fresh labels. This finite argument applies to the
accepted ground fragment. [Lesson 79](79-partitions.md) works through
the equality patterns of five terms and checks them against this encoding.

## How to avoid allocating four billion cells

[The memory example](../examples/arrays.smt2) uses 32-bit addresses
and 8-bit values. `store` returns a new array, leaving the original
available. A read obeys the [array axioms](https://smt-lib.org/theories-ArraysEx.shtml).

```text
select(store(A, i, v), j) = ite(i = j, v, select(A, j))
```

The first query can choose different addresses and a different old
value at j. The assumption i = j forces the read to return 42. The
third query tries to change memory by writing back its own value.
The last query succeeds because the old value at i may differ from 42.

Each base array acts as a function from addresses to values. Collect
the addresses of all reads and writes. For each compared pair A, B,
add a fresh address k as a possible witness to a difference. Introduce
a Boolean e representing equality. At every collected address of the
right width, e implies equal reads. At k, require equivalence between
e and equal reads. Thus if e is false there must be a real difference.
The same Boolean can occur under negation, in a disjunction or in an
assumption. For a conditional array, distribute the read over both
branches and select the result with the same condition.

Why include writes and witnesses? With no explicit reads,
`(distinct A (store A i (select A i)))` still has to fail. And checking
a single explicit read cannot show that two arrays agree everywhere.
Without constant arrays, a common default outside the observed
addresses extends the reduction to total arrays. With constant arrays,
[lesson 16](16-rewrites.md) explains how to preserve different defaults. Every write address was collected, so the update equations
remain valid there. Equal addresses have consistent values by the
function constraints. A false equality has its witness.

## Scope, cost and supported input

| Logic | Accepted fragment |
|---|---|
| QF_UF | Bool, nullary abstract sorts, ground functions and predicates |
| QF_UFBV | Functions with Boolean, word or abstract arguments and results |
| QF_ABV | Words, Boolean logic and arrays with positive word index and element widths |
| QF_AUFBV | The preceding scalar functions and word arrays together. Reads can feed functions and function results can index arrays. |

All four modes accept ordinary Boolean connectives and scoped declarations.
Nullary sort aliases work, including separate address and element aliases.
The CLI also accepts `((as const ArraySort) value)` for uniform word
arrays. Array arguments and results of declared functions, nested arrays
and quantifiers are unsupported. Parameterized definitions
have scalar Boolean or word parameters and results and cannot use native
theory operations in their bodies. Zero-argument definitions may use them.
SAT replay checks the reduced scalar formula. The CLI reconstructs
[function tables and array values](15-models.md) on request. The public
C expression API still exposes Bool and words.

The session saves heads of persistent lists at push and restores them
at pop. Temporary observations from assumptions stay available while
inspecting a model and are discarded before the next check or mutation.
Each check computes its own equality classes. Derived arrays generate
equations at requested reads. An array comparison can still require
reads at every observed address of matching width.
For m calls of a single function, there are up to m(m−1)/2 pairs per
scan. Closure can take multiple scans. This eager approach is intended
for small ground problems. [Lesson 16](16-rewrites.md) measures how
grouping congruent calls reduces the number of clauses.

## Reproduce the tests

```sh
python3 logic/tests/test_theories.py logic/build/release/bsat-smt
# Optional, with the Z3 executable on PATH
python3 logic/tests/test_theories.py logic/build/release/bsat-smt --cases 1000 --seed 84632 --z3
```

[The generator](../tests/test_theories.py) evaluates four-bit arithmetic
in Python, enumerates all four unary functions on one-bit inputs and
checks the exact condition under which writes commute. The seed fixes
literals, generated expressions, whitespace and comments. It compares
fresh checks with simplified incremental checks. The optional command
also compared 4,018 answers across 3,005 scripts with Z3. Separate negative
tests exercise type mistakes, missing delimiters and unsupported forms.

## Try it

If two arrays have one-bit addresses and agree at both #b0 and #b1,
can a fresh witness still make them different?

**Answer.** No. Every possible witness equals one of the two observed
addresses. Congruence forces the corresponding read values to agree.
The regression starts with disequality, adds agreement at each address
in turn and expects SAT, SAT, UNSAT.

[Previous](12-reductions.md) · [Contents](README.md) · [Next, external testing](14-external.md)
