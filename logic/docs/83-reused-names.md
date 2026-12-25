# 83. How can the same name explain two different conflicts?

BSAT answers UNSAT twice and returns the core `(second)` both times.
The first conflict is about copying a memory cell. The second is
about two items having different addresses. What changed?

## Run the example

From the repository root, run [reused-names.smt2](../examples/reused-names.smt2).

```sh
make -C logic -j5 smt
logic/build/release/bsat-smt --strict-order --simplify --incremental logic/examples/reused-names.smt2
```

A and B are [four-cell memories](82-sparse-memory.md). The three
unnamed assertions say the memories agree at 0 and 1 and that the
address of x is 2. These facts stay active throughout the session.

Each check makes two temporary assumptions. Each has a different
way to conflict with a named assertion.

| Assumption | Named assertion that contradicts it | Reason |
|---|---|---|
| x and y have different addresses | x = y | A [function](79-partitions.md) must return the same result on equal inputs. |
| After copying cell 2 from A into B, the result still differs from A | A and B agree at 3 | Only cell 2 could differ. The copy makes that cell equal too. |

The copy is the term `(store b (addr x) (select a (addr x)))`.
The assumption compares this new array with A. The original B
remains available for the next check.

## Read the core in context

Each `push` opens a scope. The first `(pop 2)` closes both scopes,
so the next two pushes can reuse both names. Here is the observed
run, with the active bindings taken from `get-assertions`.

| Check | first | second | Answer | Core | Failed assumption |
|---|---|---|---|---|---|
| 1 | x = y | Agree at 3 | UNSAT | second | Copy leaves a difference |
| 2 | Agree at 3 | x = y | UNSAT | second | Addresses differ |
| 3 | — | — | SAT | — | — |

The first check requests the core first. The second requests the
failed assumptions first. Both read the assertion stack between the
two requests. [Replay the replies together](69-assertions.md) using
the bindings at that check. Either complete conflict would suffice.
An explanation can also contain extra terms.

For a witness to the last answer, take distinct items with addresses
2 and 3. In address order from 0 to 3, let A be 0000 and B be 0001.
The copy leaves the difference at 3 intact.

## Check a proposed explanation

The [test](../tests/test_conflicts.py) permutes the two known
addresses, the copy address k and the remaining address m. For each
permutation, only two choices matter for checking the formulas.

* Equal items force the address of y to be k. Distinct items allow
  any of four addresses, including k. That gives five possibilities.
* The set of cells where A and B differ can be empty, {k}, {m}
  or {k, m}. Every set occurs by taking A all zero and setting
  exactly the listed cells of B to one.

These 20 combinations cover every relevant truth pattern. The test
checks that none satisfies the returned subset together with the
unnamed assertions. It also crosses the two rows of the first table.
Each mismatched pair must admit a model. This catches an explanation
that accidentally looks up `second` in the previous scope.

The 24 permutations and two request orders give 48 sessions of 18
checks. Together with the three checks in the example, that gives
578 UNSAT and 289 SAT answers per mode. The suite repeats the checks
without inspection commands. It also tests duplicate assumptions,
isolates each conflict and repeats both requests in reverse order.

## Keep a definition when dropping an assertion

Suppose we name the statement x = y `base`. Another assertion called
`choice` says that either `base` holds or the memories agree at 3.
Temporarily assume that `base` is false and the memories differ at 3.
The core can contain just `choice` if both assumptions are returned.

How can a replay use `base` without asserting it? After the original
declarations and unnamed assertions, write

```smt2
(define-fun base () Bool (= x y))
(define-fun choice () Bool (or base (= (select a #b11) (select b #b11))))
(assert choice)
(assert (not base))
(assert (not (= (select a #b11) (select b #b11))))
(check-sat)
```

Delete the last assertion and the answer becomes SAT. Distinct items
and identical memories work. Accidentally adding `(assert base)`
would make even this weaker problem UNSAT and could hide a bad core.

The test exchanges the two predicates after a pop and tries each of
three settings. With only core output enabled, replay keeps all
assumptions. With only failed assumptions enabled, it keeps every
assertion. With both enabled, it uses both returned subsets. This
adds 18 UNSAT checks, six SAT checks and two SAT replay controls per
mode.

## Reproduce the independent checks

With Z3 on PATH and the cvc5 Python package installed, run

```sh
python3 -B logic/tests/test_theories.py logic/build/release/bsat-smt --cases 256 --z3
python3 -B logic/tests/references.py
```

In plain, simplified, incremental and combined modes, BSAT, Z3 and
cvc5 each replayed all 596 selections as UNSAT and all 50 controls
as SAT. The [reference suite](../tests/references.py) checks
the selected formulas. Solvers can choose different cores. These
finite checks neither establish minimality nor certify the general
[translation to SAT](coverage.md).

## Try it

Keep only the outer scope of the second check. Which assumption
can you keep by itself and still get SAT?

**Answer.** Keep the different addresses. The outer assertion only
requires agreement at 3. Choose identical arrays and distinct items
at addresses 2 and 3. The other assumption would require a difference
after the copy, which agreement at 3 rules out.

[Previous](82-sparse-memory.md) · [Contents](README.md) · [Next](84-recovery.md)
