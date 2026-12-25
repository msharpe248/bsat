# 79. How many values does an abstract sort need?

Imagine a program that uses a function `f` to look up the parent of
an item. If x and y name the same item, their parents must agree.
Can two different items have the same parent? Yes. A function can
map several inputs to one result.

The [previous lesson](78-ground-projection.md) listed every possible
function table on a tiny, fixed domain. Here we have no prescribed
number of items. We can still check every way the terms in a ground
query could agree or differ.

## An example with five terms

Run the [example](../examples/partitions.smt2) from the repository root.

```sh
make -C logic -j5 smt
logic/build/release/bsat-smt --strict-order --simplify --incremental logic/examples/partitions.smt2
```

The zero in `(declare-sort Item 0)` counts sort parameters. The sort
has at least one element. The five self-equalities keep x, y, f(x),
f(y) and f(f(x)) visible in the input map without constraining them.

Write the values of these five terms in that order. Give the first
value number 0. Reuse that number whenever we see the same value,
and give each new value the next unused number. This produces one
description of each **partition**, a division into equality classes.

| Pattern | Interpretation | Possible? |
|---|---|---|
| 0 0 0 0 0 | One item is its own parent | Yes |
| 0 1 0 0 0 | Two items share parent x, and f(x) = x | Yes |
| 0 0 1 2 0 | x and y agree but their parents differ | No |
| 0 1 0 1 2 | f(x) = x but f(f(x)) differs from f(x) | No |
| 0 1 2 3 4 | All five terms have different values | Yes |

Every extension can join an existing class or start one new class.
For two terms the choices are 00 and 01. Extending 00 gives 000 and
001. Extending 01 gives 010, 011 and 012. These counts grow from 2
to 5, then 15 and 52. They are called **Bell numbers**.

For the five terms, 27 of the 52 patterns respect function congruence.
A temporary assumption applies only to the current check. A pushed
assertion lasts until its matching pop.

| Check | Additional conditions | Surviving patterns | Answer |
|---:|---|---:|---|
| 1 | None | 27 | SAT |
| 2 | Different items with equal parents | 6 | SAT |
| 3 | x differs from f(x) and f(f(x)) = x | 6 | SAT |
| 4 | All five terms differ | 1 | SAT |
| 5 | Push x = y, then ask for different parents | 0 | UNSAT |
| 6 | Keep x = y alone | 4 | SAT |
| 7 | Pop x = y, then ask for different parents | 17 | SAT |
| 8 | None | 27 | SAT |

## Why is the finite check enough here?

Every model gives a partition for each abstract sort. We number
classes separately within each sort. An Item numbered 0 and a Key
numbered 0 have no equality relationship. Boolean terms retain their
ordinary values, true and false.

For the reverse direction, take one element per class in each sort.
Give an unused sort one element so that its domain is nonempty.
Build a table for each function. For every observed call, enter the
argument tuple and its result. A conflicting entry rules out the
pattern by [congruence](13-ground.md). Otherwise, fill each unused
tuple with any element of the result sort. Starting at the constants
and evaluating the calls from the inside out now reproduces every
observed value. Predicates work the same way with Boolean results.

The [reference implementation](../tests/abstract_projection.py) checks
these tables and evaluates the conditions of each query. A conditional
such as `(ite c x y)` takes its value directly from the chosen branch.
The argument relies on having all the ground subterms. A universally
quantified statement could constrain the unused table entries too.

## Checking the translation and the model

The [test driver](../tests/test_translation.py) does three checks.

1. **Translated clauses.** Assign a 32-bit label to each observed
   abstract constant and application result in the exported input map.
   Pin these labels and Boolean values, leaving intermediate gates free.
   Independently solve the clauses for every pattern, including those
   that break congruence. Repeat on the [submitted clauses](76-retained.md)
   in incremental modes. Returning to the base must restore its export.
2. **Live queries.** Run each session freely, then fix one pattern at
   a time using pairwise equalities, disequalities and Boolean literals
   in the source. Read the terms and their same-sort equalities after
   every SAT answer. Check that the returned partition satisfies the
   query and any fixed pattern. Each solver can choose its own names
   and its own satisfying partition when the inputs are free.
3. **Model definitions.** Read BSAT's model before and after asking
   about additional terms such as f(f(y)). Both copies must agree.
   When f(y) = x, this call must return f(x). An unseen input may
   instead use a default. With `--z3`, [replay the definitions](../tests/test_models.py)
   in Z3. They must be consistent, and asking for any reported value
   to differ from its definition must give UNSAT.

## Results and limits

| Session | Patterns | Congruent | Queries | Fixed checks |
|---|---:|---:|---:|---:|
| Iterated unary function | 52 | 27 | 8 | 416 |
| Item to Key and back, with a predicate | 120 | 50 | 7 | 840 |
| Two binary functions on three sorts | 20 | 17 | 6 | 120 |
| Conditional choice between items | 10 | 10 | 6 | 60 |
| **Total** | **202** | **104** | **27** | **1,436** |

For example, the second session has four Item terms, two Key terms
and two Boolean values. This gives 15 × 2 × 2 × 2 = 120 choices.

```sh
make -C logic -j5 translation
# With Z3 on the search path
python3 -B logic/tests/test_translation.py logic/build/release/test_translation --stress --z3
```

Each mode checks two labelings per pattern, giving 2,872 assignments.
The first uses the class numbers directly. The second rotates them
left by 31 bits and complements the result. Under `--stress`, the
checker uses all 32 rotations and complements the odd rotations.
Classes 0 and 1 then differ in each bit position in turn. This gives
45,952 assignments per mode. Both incremental modes also check the
same counts against actual SAT submissions.

The 1,436 fixed queries and 27 unrestricted ones produced 1,463
answers and 340 models per mode. The standard suite passed locally
and on ai01 and ai02. In the local stress run the Python checker
accepted the answers and values from both BSAT and Z3. Z3 also
replayed all 340 BSAT models in each of the four modes.

Two deliberate changes show why fixing a pattern matters. Each
affected query still returns SAT with free inputs.

* Remove the pop in the example. The last check now rejects 0 1 0 0 0
  because x = y remains active.
* Replace g(x,a) with f(y,b) in the binary test's comparison
  f(x,a) ≠ g(x,a). Set x = y and a = b. The two functions may return
  different values on that tuple. Two calls to f must agree.

The checker also rejects a wrong sort annotation, a false equality
report and unequal results for equal arguments. These tests exhaust
the equality patterns of the listed observations. They sample the
32-bit representations and additional function calls. A general
translation certificate remains [open work](coverage.md).

## Try it

In check 3, suppose y = f(x). What is the only possible pattern?

Let x be 0. Its parent must differ, so y and f(x) are both 1.
Since f(f(x)) = x, f(y) must also be 0. The pattern is 0 1 1 0 0,
a cycle of length two.

[Previous](78-ground-projection.md) · [Contents](README.md) · [Next](80-word-lookup.md)
