# 78. Where can two arrays differ?

Suppose two arrays agree at every address a program has read. Could
they still be different? With a one-bit address, reading two distinct
locations covers the entire array. With two-bit addresses, the same
two reads leave half the array unexplored.

This distinction matters when solving a formula such as
`(distinct a b)`. The solver has to allow a difference anywhere in
the domain. An address at which the two values differ is a **witness**
to the disequality.

## Work through a session

Run the [two-cell example](../examples/witness.smt2) from the repository
root.

```sh
make -C logic -j5 smt
logic/build/release/bsat-smt --strict-order --simplify --incremental logic/examples/witness.smt2
```

The permanent constraints say that a[x] = u and b[x] = v. The
self-equalities keep each scalar visible in the exported input map.
All nine queries return SAT with the inputs free. Each check can choose
a different interpretation. To follow one particular input, insert
these commands before the first `check-sat`.

```smt2
(assert (= x #b0))
(assert (= y #b1))
(assert (= u #b0))
(assert (= v #b0))
```

Both arrays now hold zero at address 0. At check 3 we ask for agreement
at address 1 and a difference somewhere.

```smt2
(check-sat-assuming ((and (= (select a y) (select b y)) (distinct a b))))
```

| Check | Active condition in addition to the base | Answer with these inputs |
|---:|---|---|
| 1 | None | SAT |
| 2 | The arrays are equal | SAT |
| 3 | They agree at y and differ somewhere | UNSAT |
| 4 | None | SAT |
| 5 | Push agreement at y, then temporarily require a difference | UNSAT |
| 6 | Keep agreement at y and temporarily require equality | SAT |
| 7 | Keep agreement at y alone | SAT |
| 8 | Pop that agreement, then require a difference | SAT |
| 9 | None | SAT |

At check 5 the only two addresses have equal values in the two arrays.
After the pop, check 8 can use a = [0, 0] and b = [0, 1]. In a second
test we give x and y two bits each. Check 5 can then use a = [0, 0, 0, 0]
and b = [0, 0, 1, 0]. Address 2 supplies the missing witness.

## Enumerating all interpretations

A ground formula contains no quantifiers. Its free constants, functions
and arrays still need values. For a one-bit address and one-bit cells
there are four possible arrays, [0, 0], [0, 1], [1, 0] and [1, 1].
With two address bits there are sixteen arrays and 256 ordered pairs.

The [Python reference](../tests/theory_projection.py) enumerates these
pairs. For each choice of x, y, u and v, it keeps the pairs consistent
with the permanent constraints and the current query. A nonempty set
predicts SAT for that input. When BSAT returns a model, we read every
cell of both arrays with `get-value`. The resulting pair must be a
member of this set. We also check that the reported value of `(= a b)`
agrees with a direct comparison of the two tables.

Functions have a similar finite representation. For example, there
are four total functions from one bit to one bit. The following two
constraints make the function table visible as scalar inputs.

```smt2
(assert (= (f #b0) f0))
(assert (= (f #b1) f1))
```

The pair (f0, f1) = (1, 0) gives bit inversion. The pair (1, 1)
gives a constant function. A function must produce equal results for
equal arguments, a property called **congruence**. Different arguments
can also produce equal results. A constant function shows why a test
that assumes every function is one-to-one would be wrong.

For a binary Boolean function the four outputs are ordered by argument
pairs 00, 01, 10 and 11. With false represented by 0 and true by 1,
the lookup index is 2x + y. Swapping the arguments can change the answer.

## Which variables do we pin?

[Ground reduction](13-ground.md) introduces fresh variables for
application results, array reads, default values and witnesses.
The [projection checker](../tests/test_translation.py) validates their
ranges and checks that they do not overlap source inputs. It pins only
the scalar coordinates of the source problem. Pinning a particular
witness could exclude valid solutions where the arrays differ at some
other address.

For each query we independently solve the exported clauses under
every scalar assignment. The answer must match the Python calculation.
In the incremental modes we repeat that comparison on the
[actual clauses and root](76-retained.md) sent to SAT, including any
older gates still in the database. Returning to the original assertions
must restore the original scalar ranges, clauses and variable count.
New internal names are allowed.

A separate live pass executes each session once with free inputs and
again with each input tuple fixed in the source. It requests a model
after every SAT answer. This exercises model inspection between queries
and the removal of temporary calls and observations.

## Results and limits

| Session | Logic | Queries | Fixed input checks per mode |
|---|---|---:|---:|
| Unary function, nested calls and a pushed equality | QF_UFBV | 8 | 128 |
| Binary Boolean function | QF_UF | 6 | 384 |
| Repeated writes, conditional reads and several comparisons | QF_ABV | 9 | 576 |
| Two-cell witness | QF_ABV | 9 | 144 |
| Four-cell witness | QF_ABV | 9 | 576 |
| Functions applied to reads and used as addresses | QF_AUFBV | 6 | 384 |
| **Total** | | **47** | **2,192** |

Every mode passed 2,192 fresh checks and 2,239 live answers including
the 47 free-input queries. Each returned 1,378 models. Both incremental
modes also passed 2,192 checks of the submitted clauses apiece.
The results agreed locally and on ai01 and ai02. Z3 independently
confirmed the live answers. Valid models can differ across solvers.

As a control we deliberately changed four scripts, one change at a
time. With the inputs free, both versions of each affected query
returned SAT. The checker identified these counterexamples and we
confirmed the differences with Z3.

| Change | Fixed inputs | Original → changed |
|---|---|---|
| Remove the constraint on f(1) | x = 0, y = 1, f0 = f1 = 0 | UNSAT → SAT |
| Omit the second write | x = y = 0, all cells initially zero | UNSAT → SAT |
| Require the difference to occur at x | x = y = u = v = 0 | SAT → UNSAT |
| Omit the pop before the final checks | x = y = u = 0, v = 1 | SAT → UNSAT |

In the first row both calls must return zero in the original script.
Removing the constraint allows f(1) to differ from f(0), even though
the two scalar table entries still agree.

```sh
make -C logic -j5 translation
# With Z3 on the search path
python3 -B logic/tests/test_translation.py logic/build/release/test_translation --z3
```

These are exhaustive checks of the small domains in the table.
The QF_UF example uses Boolean arguments and results. An abstract sort
with no prescribed size needs a different argument about which finite
interpretations suffice. The costs also grow rapidly. A 32-bit address
already gives 2³² cells in a single array. Enumerating them all would
defeat the purpose of symbolic memory.

## Try it

Keep u = v = 0 and set x = y = 0 in the two-cell example. What changes
at check 3?

Agreement at y now repeats a condition that holds at x. Address 1 is
free. The arrays [0, 0] and [0, 1] make the query SAT.

[Previous](77-cancellation.md) · [Contents](README.md) · [Next](79-partitions.md)
