# 99. Can two events be less than one tick apart?

Suppose start < finish and finish − start < 1. If both timestamps
are integers, there is no solution. If they are real, even the
stronger bound finish − start < 1/3 has a solution. Try start = −1/12
and finish = 0.

A **difference constraint** bounds x − y by a constant. The native
[experimental executable](../arithmetic/main.c) accepts conjunctions
of these constraints over either mathematical integers (a subset of
QF_IDL) or reals with rational bounds (a subset of QF_RDL). It uses
a graph directly. The [earlier reference](12-reductions.md) translates
a restricted integer problem to words.

## Try both domains

```sh
make -C logic/arithmetic test
logic/build/release/bsat-difference logic/arithmetic/examples/integer-gap.smt2
logic/build/release/bsat-difference logic/arithmetic/examples/real-gap.smt2
```

The [integer example](../arithmetic/examples/integer-gap.smt2) first
answers `unsat`. After popping the upper bound it answers `sat`
and prints a model. The [real example](../arithmetic/examples/real-gap.smt2)
answers `sat` both times. The first model gives start = −1/12,
finish = 0. The command `get-value` asks for exact values of the
listed variables. Other valid solutions exist.

## Turn inequalities into paths

Make a vertex for each variable and an extra vertex for zero. Write
x − y ≤ c as x ≤ y + c. Draw an edge from y to x with weight c.
A path adds bounds. A cycle of negative weight would prove x < x.
For instance, x − y ≤ 2 together with y − x ≤ −3 implies 0 ≤ −1.

The [C solver](../arithmetic/difference.c) initializes every distance
to zero. Whenever an edge gives a better upper bound it decreases
the destination distance. This is the Bellman–Ford algorithm with an
implicit source reaching every component. With V vertices and no
negative cycle a shortest simple path uses at most V − 1 edges.
A change on pass V therefore proves inconsistency. Otherwise the
final distances satisfy every edge. Subtract the zero vertex's
distance from all of them to get a model. For E edges this costs
O(VE) time and O(V + E) storage per query.

## Strictness without rounding

For integers, x − y < 3 means x − y ≤ 2. Applying this same step
to real numbers would incorrectly rule out 2.5. Instead, multiply
all rational bounds by the least common multiple of their denominators.
Now every cycle has integer weight in these scaled units.

Subdivide each unit into V + 1 parts. Subtract one part from each
strict edge. A positive simple cycle starts at one unit or more
and has at most V edges, so it stays positive. A zero cycle containing
a strict edge becomes negative, exactly the impossible case. Negative
cycles stay negative. This proves the transformation preserves
feasibility, and dividing the resulting distances by the combined
scale recovers rational witnesses. No floating-point tolerance is used.

## Contract and checks

The executable uses the [shared reader](../src/smt/reader.c). Use one
logic per process, simple ASCII variable names, `declare-const` or
nullary `declare-fun`, assertions, push/pop, `check-sat` and exit.
For `get-value` on variables set `:produce-models true` before the
logic. Supported comparisons are <, ≤, =, ≥ and >, written in SMT-LIB
with ASCII operators. Compare a variable with another variable, or
a variable or difference with a constant on either side. Use unary
minus for negatives. Reals also allow decimal constants and ratios
such as `(/ 1 3)`. Combine bounds using `and` or separate assertions.

The current limits are 256 variables, 8,192 directed edges, 256
scope levels, 128 nested conjunction levels and signed 64-bit
intermediates. Equality needs two edges. Unsupported syntax,
out-of-range literals and structural limits produce an error.
Overflow while scaling, finding distances or normalizing a model
returns `unknown`. A user can pop a difficult bound and try again.
This separate executable leaves the `bsat-smt` logic list unchanged.
Disjunctions, general linear combinations, arbitrary precision,
shared SAT search and theory explanations remain open.

The [tests](../arithmetic/test_difference.py) use exact rational
all-pairs closure as a second decision procedure. Each of 512 integer
and 512 real checks agreed with Z3 and cvc5. The tests replayed
273 integer and 286 real models against the original inequalities.
With Z3 on PATH and the cvc5 Python package installed, run

```sh
python3 -B logic/arithmetic/test_difference.py logic/build/release/bsat-difference --references
make -C logic/arithmetic MODE=sanitize test
```

## Try it

Would replacing both strict inequalities in the integer example by
inclusive ones change the result?

**Answer.** Yes. Equal timestamps satisfy 0 ≤ finish − start ≤ 1.
A gap of one works too.

[Previous](98-word-evaluation.md) · [Contents](README.md) · [Coverage](coverage.md)
