# 3. Beyond bit-vectors

Suppose a program calls the same pure function twice. If the arguments
are equal, can the results differ? You can answer without knowing how the
function works. The interesting part is how to teach a SAT engine enough
about functions to reach that answer.

Try the [reference reductions](12-reductions.md) for three examples.
The current [implementation](../README.md#current-contract)
uses the eager method in lesson 2. For the general algorithms see
[Barrett and Tinelli's SMT survey](https://theory.stanford.edu/~barrett/pubs/BT18.pdf).
The [SMT-LIB theory catalogue](https://smt-lib.org/theories.shtml) defines
the symbols and their meanings.

## Two ways to connect a theory to SAT

An **uninterpreted function** has no prescribed implementation. A model
chooses a total function with the declared input and output sorts. Equal
arguments must give equal results. Consider these two atoms, the smallest
pieces we will treat as Boolean propositions.

```text
p means x = y
q means f(x) = f(y)
```

The Boolean formula `p AND NOT q` has a satisfying Boolean assignment.
It cannot describe a function. The theory rules out that assignment with
the clause `NOT p OR q`. There is no general rule in the reverse direction.
A constant function maps different arguments to the same result.

**Eager reduction** adds the required constraints before search. For this
example we can give the two function calls fresh result symbols and add
the implication above. In a larger ground problem we need consistency for
every relevant pair of applications of each function, with equality itself
implemented correctly. The number of pairs can grow quadratically. For
fixed-width words we can then use the familiar Boolean circuits.

**Lazy solving** lets SAT propose truth values for atoms. A theory solver
checks whether the chosen literals can hold together. In our example it
can detect the conflict and return the same clause to SAT. This clause,
called a theory lemma, must hold in every model of the theory. SAT can
then avoid the entire conflicting combination in future searches. A
solver can also propagate q as soon as p becomes true, giving the lemma
as its explanation.

In **DPLL(T)** a Boolean search engine coordinates theory checks, propagation
and backtracking. The T stands for a theory. When search undoes a decision,
the theory solver must also undo its consequences. It needs a complete
consistency check before accepting a candidate model. One algorithm for
equality with uninterpreted functions is **congruence closure**. Merge
classes of equal terms. Whenever the arguments of applications of the
same function become equal, merge their results too. A required disequality
inside a class signals a conflict. Explanations record why the merges
followed from asserted equalities.

## Pick a theory by the behavior you need

| Question | Useful vocabulary | First pitfall |
|---|---|---|
| Can a machine counter wrap? | QF_BV, fixed-width words | Signed and unsigned comparisons differ. |
| Can these two calls disagree? | QF_UF, equality with uninterpreted functions | An unknown function must be consistent across calls. |
| What does memory contain after a write? | QF_ABV, arrays with word indices and values | Two symbolic addresses may coincide. |
| Can these tasks meet their deadlines? | QF_IDL, integer differences | A cycle of constraints can be impossible even if each edge looks fine. |
| Can a resource be divided continuously? | QF_LRA, linear real arithmetic | Exact rational values can matter at a boundary. |
| Can a count be split evenly? | QF_LIA, linear integer arithmetic | A fractional solution can be illegal. |
| Can rounding change a result? | QF_FP, floating point | Rounding modes, infinities, signed zeros and NaNs need explicit semantics. |
| Can a string satisfy several patterns? | Strings, length and regular languages | Combining string operations with arithmetic changes the problem. |
| Is this a well-formed tree? | Algebraic datatypes, constructors and selectors | A finite tree cannot contain itself as a proper subtree. |

A logic name selects a particular set of allowed expressions. Check the
[logic declarations](https://smt-lib.org/logics.shtml) before mixing operators.

## Three small examples

### Memory

`store(A, i, v)` denotes a new array with v written at i. A read is
`select(A, j)`. The [array axioms](https://smt-lib.org/theories-ArraysEx.shtml)
give the following rewrite.

```text
select(store(A, i, v), j) = ite(i = j, v, select(A, j))
```

Always returning v gets the case i ≠ j wrong. Always reading the old
array gets a write to the same address wrong. Extensionality means that
arrays agreeing at every index are equal. To explain why two arrays
differ, a solver can introduce a witness index at which their reads differ.

### Scheduling

Suppose start times satisfy `x - y <= 2` and `y - x <= -3`. Add the two
inequalities and obtain `0 <= -1`, a contradiction. Difference constraints
`x - y <= k` correspond to directed edges from y to x with weight k.
The two edges form a cycle of negative total weight. Detecting such cycles
decides consistency of a conjunction of these bounds.

More general linear constraints need more machinery. The equation
`2*x = 1` is satisfiable over the reals with x = 1/2 and impossible over
the integers. An integer solver might first solve a real relaxation and
then branch on `x <= 0` versus `x >= 1`. These branches exhaust all
integers and exclude the fractional candidate. Rounding the candidate
alone can violate the equation.

### Combining theories

Assume x and y are integers and f is an uninterpreted function on integers.
The constraints `x <= y` and `y <= x` force equality. The additional
constraint `f(x) != f(y)` makes the combination impossible. Checking the
arithmetic and function constraints in isolation would miss the conflict.
A combination procedure must reconcile the shared values. Classical
Nelson–Oppen combination has conditions on the component theories,
including disjoint signatures apart from equality and stable infiniteness
for shared sorts. Finite word domains need special care. See the
[survey's discussion of theory combination](https://theory.stanford.edu/~barrett/pubs/BT18.pdf).

## Quantifiers and limits

`exists x. P(x)` asks for a witness. `forall x. P(x)` requires P at every
value in the domain. Over one eight-bit word the latter could be expanded
into 256 checks. At width 64 that approach already needs more than
18 quintillion cases. Integers have no fixed finite range to enumerate.

Quantified solvers may instantiate a universal assertion on selected terms.
A contradiction among those instances can refute the original assertions.
A model satisfying a few instances can still violate another instance.
Returning SAT therefore requires a justification that covers the remaining
domain. Some restricted fragments have complete procedures. For unrestricted
first-order logic or general nonlinear integer arithmetic there is no
terminating decision procedure for every input. Even a decidable fragment
can exceed a particular run's resource budget.

## Try it

For an uninterpreted f, which implication is always valid,
`x = y implies f(f(x)) = f(f(y))` or its converse?

**Answer.** The forward implication follows by applying congruence twice.
For the converse choose a domain with two elements, choose different x
and y, and let f always return the first element. Both nested calls agree.

[Previous](02-bit-blasting.md) · [Contents](README.md) · [Next, checking results](04-validation.md)
