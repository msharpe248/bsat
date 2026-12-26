# 12. Reducing higher-level questions to words

Could two equal inputs produce different values from the same function?
Can two writes leave different memories? Can two events be less than a
second apart when timestamps count whole seconds?

These small Python reference implementations emit ordinary QF_BV scripts.
They give a reader a way to inspect the translation before solving. The
native CLI accepts the emitted words and Boolean terms. [The next lesson](13-ground.md)
runs functions and arrays directly in the CLI. [Lesson 99](99-difference.md) compares the Python reduction
with a separate native difference-logic executable.

```sh
make -C logic -j4 smt
python3 logic/reference/ground.py | logic/build/release/bsat-smt
python3 logic/reference/difference.py | logic/build/release/bsat-smt
```

Expect `unsat` for a memory counterexample and `sat` for the scheduling
problem. Omit the pipe to inspect each script.

## Unknown functions

A **ground** problem has no quantified variables. Named constants stand
for values we can choose. An **uninterpreted function** has no prescribed
formula, but each argument tuple has one result. The following asks for
two equal inputs with different outputs.

```sh
python3 - <<'PY' | logic/build/release/bsat-smt
from logic.reference.ground import Ground
p = Ground()
x, y = p.value(), p.value()
p.constrain(x, y)
p.constrain(p.call("f", x), p.call("f", y), equal=False)
print(p.script())
PY
```

[ground.py](../reference/ground.py) gives each observed call a result
word. For every pair of calls to the same function it adds an implication.
If all corresponding arguments agree, their results must agree. Without
that condition we could assign the first call zero and the second one
and report a spurious SAT answer. The implication forces UNSAT here.

Conversely, any satisfying assignment defines a partial function on
the observed tuples. Assign an arbitrary value elsewhere to make it
total. For one abstract sort, the number of observed scalar terms bounds
the number of different values we need. Encode their equivalence classes
as words wide enough for that many labels. The pairwise method, called
Ackermann reduction, can need quadratically many constraints.

## Memory without enumerating every address

`Ground(8)` fixes a word domain of 256 values. Each base array acts like
an unknown function from addresses to words. A store creates a new array
with one additional write. A read starts at the base value and applies
the writes in order, selecting the new value whenever the addresses are
equal. The last matching write wins. In the first runnable example the
read address equals the write address. Asking for a different result is
impossible.

A claim of array **disequality** needs a fresh witness address with
different reads. A claim of equality requires agreement at all observed
read, write and witness addresses, including those added later. Outside
that set, use the same default for every base array. No write or query
can distinguish those remaining cells, so this construction extends a
satisfying assignment to total arrays. Checking only explicit reads
would miss a difference at a write address.

This reference accepts conjunctions of scalar and array equalities and
disequalities. All scalar terms share one sort. Arrays require that single
fixed word width for both addresses and contents. The reference produces
a decision query. General model printing, arbitrary Boolean combinations
of array equalities, multiple abstract sorts and theory combination are
outside this Python reference.

## Discrete and continuous time

[difference.py](../reference/difference.py) accepts conjunctions of
`x - y <= c` and `x - y < c` with exact integer or rational constants.
The example asks for a time difference strictly between zero and one.
A real difference of one half works. With integers, the upper bound
becomes at most zero and the lower bound becomes at least one.

For integer differences, round a non-strict bound down. Replace a strict
bound by its ceiling minus one. For reals, first multiply by the least
common multiple of denominators. Now every edge in the
[constraint graph](03-theories.md#scheduling) has an integral weight
and a strictness flag. With n variables, multiply all weights by n+1
and subtract one for each strict edge.

Why is this exact? A negative cycle stays negative, and a zero-weight
cycle containing a strict edge becomes negative. These are precisely
the cycles that contradict the original bounds. A positive simple cycle
weighs at least n+1 after scaling and loses at most n units, so it stays
positive. Conversely, divide a satisfying integer assignment by the
scale to recover rational timestamps satisfying every strict bound.

Let M be the maximum absolute scaled edge weight. Shortest distances
from a new zero-cost source lie between −nM and zero in a consistent
graph. A shortest path can discard repeated vertices because no negative
cycle exists. Translate all times by nM to obtain values in [0,nM].
The encoding reserves one extra sign bit so subtracting any two values
in this interval is exact. Without it a negative difference might look
positive. The separate shortest-path evaluator supplies a model for
comparison. This fragment excludes unrestricted linear sums and products.

## Test the boundary

```sh
python3 logic/reference/test_reductions.py logic/build/release/bsat-smt
# With the optional Z3 environment from lesson 4
logic/build/references/bin/python logic/reference/test_reductions.py logic/build/release/bsat-smt --z3
```

The [tests](../reference/test_reductions.py) exercise 138 cases offline.
The optional suite adds 80 generated function and array problems and
checks 128 arithmetic problems against Z3's native sorts. Both modes
check the emitted formulas with the original engine and with reuse plus
simplification. The reference examples are for learning and validation.
Their performance is outside the benchmark study.

## Try it

Can three distinct constants inhabit one abstract sort? What if each
constant must instead be a one-bit word?

**Answer.** The abstract sort can use three equivalence classes. Two bits
suffice to label them. A one-bit word has only two values, so one of the
three pairwise disequalities must fail.

[Previous](11-simplification.md) · [Contents](README.md) · [Next, native functions and memory](13-ground.md)
