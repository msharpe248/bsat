# 82. Can one write repair a memory?

Two four-cell memories agree at addresses 0 and 1. A comparison says
that the memories differ. Can we make them equal by copying cell 2
from the first memory into the second?

It depends on cell 3. Here are three possibilities.

| A | B | B after copying cell 2 | Equal to A? |
|---|---|---|---|
| 0000 | 0010 | 0000 | Yes |
| 0000 | 0001 | 0001 | No |
| 0000 | 0011 | 0001 | No |

Each row lists the cells in address order, starting with address 0
on the left. The digits are individual cells. In the last row we
repair one difference and leave another.

The [previous lesson](81-item-memory.md) specified every starting cell.
Here we leave cells open. A **completion** chooses a value for every
cell consistent with what we already know. To answer SAT, the solver
needs one such choice that satisfies the current question.

## Run the example

From the repository root, run [sparse-memory.smt2](../examples/sparse-memory.smt2).

```sh
make -C logic -j5 smt
logic/build/release/bsat-smt --strict-order --simplify --incremental logic/examples/sparse-memory.smt2
```

The two arrays use two-bit addresses and one-bit cells. The example
uses four symbolic addresses. The names below are shorthand for the
terms in the file.

| Name | Term | Role |
|---|---|---|
| i | `(addr x)` | A and B must agree here |
| j | `(addr y)` | A and B must also agree here |
| k | `(addr (decode #b0))` | Copy this cell |
| m | `(addr (decode #b1))` | Check whether another difference can remain |

The assertion `distinct` makes these addresses a permutation of the
four possible indices. The four Items passed to addr must also be
distinct. If two were equal, [congruence](79-partitions.md) would
force their addresses to agree.

Call the result of the copy C. In SMT-LIB the term is

```smt2
(store b (addr (decode #b0)) (select a (addr (decode #b0))))
```

This expression leaves A and B available for later questions.
For example, the third check asks whether C = A while a pushed
assertion still requires A and B to differ.

## Count the completions

Fix one permutation. A has 16 possible contents. For each A, B must
match at i and j and is free at k and m. This leaves four choices for
B, giving 64 pairs. The four choices correspond to four possible sets
of differences, namely the empty set, {k}, {m} and {k, m}.

| Check | Question | Allowed pairs | Answer |
|---:|---|---:|---|
| 1 | Only the base agreements | 64 | SAT |
| 2 | Push A ≠ B | 48 | SAT |
| 3 | Temporarily ask for C = A | 16 | SAT |
| 4 | Also push agreement at m, then ask for C ≠ A | 0 | UNSAT |
| 5 | Keep both pushes without the temporary question | 16 | SAT |
| 6 | Pop agreement at m, then ask for C ≠ A | 32 | SAT |
| 7 | Pop A ≠ B, then ask for A = B | 16 | SAT |
| 8 | Return to the base | 64 | SAT |

At check 4 only {k} can remain. Copying k removes the last difference,
so C ≠ A is impossible. At check 6 either {m} or {k, m} works.
A satisfying model for one check does not fix the cells for the next.
In particular, asking for a model at check 3 must leave both choices
available at check 6.

## What if two addresses coincide?

A second session fixes agreement at 0 and 1, then uses addr(x) as
the copy address. It requires a difference at addr(y). A successful
repair now forces both addresses to coincide at 2 or 3. The Items
can be the same or different. That gives four legal combinations.

A third session fixes agreement at 0, 1 and 2. When A ≠ B, a copy
repairs the pair exactly when its target is 3. This case also
exercises queries that [reuse an existing SAT solver](76-retained.md).

## Inspecting an unread cell

The [reference checker](../tests/sparse_projection.py) enumerates
all 16 × 16 pairs of arrays for each legal input pattern. It keeps
every triple (A, B, C) that satisfies the visible cells and the
current query. After SAT it reads all twelve cells and both equality
flags. The three returned arrays must occur together in one allowed
triple. Checking each array separately could accept two memories
from incompatible models.

The checker reads the printed BSAT model before and after inspecting
the arrays. It also runs the same sessions with all model requests
removed. The answers and sequence of fresh and reused SAT handles
must agree. This detects a model request that accidentally adds a
constraint to a later query. Z3 checks the printed definitions against
the reported values. As in [lesson 81](81-item-memory.md), the
separate Z3 model queries compare corresponding cells at all addresses.

## Checking the clauses

The [translation test](../tests/test_translation.py) fixes the input
terms and function results in the exported clauses. Array entries,
defaults and witnesses of disequality remain free. Forcing a particular
witness could wrongly reject a model that differs somewhere else.

Different assignments sometimes leave exactly the same search problem
after unit propagation. The checker drops a clause only if it already
has a true literal in every unresolved assignment. The literal can be
different for each assignment. For each variable in the remaining
clauses, it groups assignments by the three possible states of that
variable, true, false or still free. One independent Boolean search
then suffices for each group. Its result extends to the original
clauses by keeping the forced values for that particular assignment.

## What explains the contradiction?

The [explanation test](../tests/test_explanations.py) changes how the
addresses are supplied. Agreement at i stays in the unnamed background.
The first two named assertions require agreement at j and set addr(x)
to k. Inside a push, a third name requires agreement at addr(y).
Temporary assumptions set addr(y) to m, require A ≠ B and ask for
a remaining difference after copying at addr(x).

The copy must succeed because the three agreements leave only k as
a possible difference. Which constraints does BSAT need to explain
UNSAT? In particular, A ≠ B is redundant. If the copy still differs
from A, the two original arrays already differed somewhere else.

We combine the [returned names and assumptions](69-assertions.md)
with the unnamed background. To test sufficiency, represent each
pair of arrays by the set D of positions where they differ. Every
one of the sixteen sets is possible before adding constraints.
A copy at u leaves exactly D with u removed. We try all sixteen
ordered pairs of values for addr(x) and addr(y) too, because a
returned subset might omit an address constraint.

For all 24 permutations, each returned subset ruled out every
possibility in all four BSAT modes. Fresh BSAT and Z3 sessions
confirmed UNSAT. After the pop, the original assumptions became
satisfiable again because the memories could differ at m.

## Results and controls

| Session | Input patterns tested | Checks | Fixed queries | All queries | Models |
|---|---:|---:|---:|---:|---:|
| Four distinct addresses | 36 | 8 | 288 | 296 | 175 |
| Possibly coincident addresses | 32 | 7 | 224 | 231 | 101 |
| One unseen cell | 4 | 7 | 28 | 35 | 27 |
| **Total** | **72** | **22** | **540** | **562** | **303** |

The first row includes all 24 permutations plus twelve negative tests.
Six merge a pair of Items while keeping their addresses different.
Six merge a pair of addresses while keeping their Items distinct.
The second row includes both equality patterns of x and y and all
sixteen ordered address pairs. The third row tries all four targets.
Each session also runs once with its inputs free.

BSAT agreed with Z3 and cvc5 on all 562 answers. The Python reference
accepted the 303 returned models from each run. Z3 replayed BSAT's
definitions in all four modes. Both the release and sanitizer builds
gave the same answers with and without the intervening model queries.

The standard clause test uses two encodings of the abstract labels,
giving 1,080 assignments per mode. The stress test uses all 32
rotations of the labels, giving 17,280 assignments per mode. Both
tests passed locally and on ai01 and ai02. The incremental modes
also checked the actual clauses submitted to SAT. As a control,
separate searches agreed with the grouped searches in all 32,208
comparisons across the two-cell and four-cell standard tests.

Three deliberate changes left the affected queries SAT with free
inputs. BSAT, Z3 and cvc5 confirmed the following counterexamples.

| Change | Fixed input | Original → changed |
|---|---|---|
| Drop the requirement for four distinct addresses | Four distinct Items with addresses 0, 0, 2, 3 | UNSAT → SAT |
| Copy at addr(y) instead of addr(x) while A ≠ B | In the second session, x and y differ and their addresses are 2 and 0 | SAT → UNSAT |
| Require A = B instead of A ≠ B before asking whether the copy repairs B | In the third session, copy at 0 | UNSAT → SAT |

In the second row, copying at 0 cannot help because the base already
requires equality there. Copying at 2 works when that is the only
difference. The model checks also reject a missing difference, a
stale copied cell, an incorrect equality flag and a model from the
wrong scope.

```sh
make -C logic -j5 smt translation
# With Z3 on the search path
python3 -B logic/tests/test_translation.py logic/build/release/test_translation --stress --z3
# Include joint explanation checks and replay
python3 -B logic/tests/test_theories.py logic/build/release/bsat-smt --z3
# With the cvc5 Python package and Z3 on the search path
python3 -B logic/tests/references.py
```

The tests exhaust the memory completions for the selected patterns.
They sample invalid inputs and representations of abstract values.
Larger memories grow quickly. With eight one-bit cells per array
there are already 65,536 pairs. The production solver is unchanged
from the [last timing study](74-projection.md#competition-regressions).

## Try it

In the example, keep A ≠ B but require the memories to agree at k
instead of m. Can copying k repair B? How many pairs remain?

The only possible difference is at m. Copying k leaves it in place,
so repair is impossible. For each of the sixteen choices of A,
exactly one B agrees at i, j and k and differs at m. Sixteen pairs
remain before the repair question.

[Previous](81-item-memory.md) · [Contents](README.md) · [Next](83-reused-names.md)
