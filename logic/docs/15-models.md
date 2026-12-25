# 15. Reading a function or memory model

If a solver tells us that reading memory at address 1 produces 42, can
we ask about address 2 without running the search again? Yes, once we
have chosen a value for every address. This lesson shows how to do that
without enumerating the address space.

```sh
make -C logic -j4 smt
logic/build/release/bsat-smt --incremental logic/examples/models.smt2
```

## Read the answer

In [models.smt2](../examples/models.smt2), ram maps two-bit addresses to
eight-bit words. The function `load` takes an address and a Boolean.
The assertion for `load(i, true)` connects that call to memory. The
query temporarily requires `load(i, false)` to be 7. Both calls use
address 1. The model contains definitions equivalent to these.

```smt2
(define-fun ram () (Array (_ BitVec 2) (_ BitVec 8))
  (store ((as const (Array (_ BitVec 2) (_ BitVec 8))) #x00) #b01 #x2a))
(define-fun load ((a (_ BitVec 2)) (p Bool)) (_ BitVec 8)
  (ite (and (= a #b01) (= p false)) #x07
    (ite (and (= a #b01) (= p true)) #x2a #x00)))
```

The solver prints binary words. Here we used hexadecimal bytes to
make the constants shorter. The constant array starts with zero in
every cell. A store changes address 1. Read the nested conditions in
order, using the last zero when neither argument pair matches.

| First value request | Answer | Reason |
|---|---|---|
| `(load #b01 false)` | 7 | The temporary assumption still applies. |
| `(load #b10 true)` | 0 | An unobserved tuple gets the chosen default. |
| `(select (store ram #b10 #xff) i)` | 42 | The store changed a different address. |
| `(= ram (store ram i #x2a))` | true | The cell already contains 42. |

After the second check the first call gives zero. The assumption expired
and this model uses its default. Seven would also satisfy the permanent
assertions. A value in a model need not be forced in every solution.

## From SAT bits to a total interpretation

[Lesson 13](13-ground.md) showed how each observed call gets a scalar
result. [model.c](../src/smt/model.c) completes previously unused inputs,
then compares tuples by the **values** of their arguments. Comparing only
the input syntax would mishandle `f(i)` and `f(#b01)` when i equals 1.
Equal tuples agree by functional consistency. Only one row for a concrete
tuple is needed. Omit rows whose result equals the default. A Boolean
function defaults to false, a word function to zero and an abstract
function to one distinguished value of its result sort.

Abstract values look like `(as @bsat!1!0 Item)`. Treat the symbol as an
opaque name within this model. Its digits carry no ordering or arithmetic
meaning. Different abstract sorts stay separate. The printer chooses a
prefix that avoids active term names. The [separate sort
namespace](71-namespaces.md) supplies the vocabulary for reading the
answer. A term may have the same spelling as its sort.

For a new array read, follow the chosen branch of each conditional and
the latest store at the requested address. Otherwise look up the base
array. A comparison in a value request checks all known addresses,
including witnesses and new writes introduced by the request. All
remaining addresses use each array's default. Different defaults imply
different arrays whenever an address remains unobserved. Inventing a fresh
unconstrained equality bit here could make the answer inconsistent with
the model that was just printed.

The CLI accepts the [constant-array form](16-rewrites.md) shown above
as input. A printed abstract value still needs a declaration to replay
in a fresh session. See the
[command audit](commands.md) and the [SMT-LIB language reference](https://smt-lib.org/language.shtml).
The current table lookups are linear scans. Printing many distinct
tuples can take quadratic time.

## Check a printed model in another solver

```sh
python3 logic/tests/test_models.py logic/build/release/bsat-smt
# With Z3 on PATH
python3 logic/tests/test_models.py logic/build/release/bsat-smt --cases 256 --z3
```

[The test](../tests/test_models.py) replaces declarations with BSAT's
printed definitions. For each abstract sort it declares the printed
values and requires different labels to denote distinct elements.
First it asks Z3 whether those definitions are consistent. Then it
asks whether **any** original assertion, temporary assumption or returned
value can be false under them. SAT followed by UNSAT is the expected
pair. Testing only the second answer could accept contradictory
definitions. A deliberately changed equality must permit a counterexample.

The expanded optional run checked 260 cases in each of two modes, fresh and
simplified incremental. Cases include a multi-sort function chain,
array disequality with a one-bit index, and generated mixed problems
with up to 65-bit indices and 129-bit values. This independent test
covers those scripts. Normal SAT checking still replays the reduced
scalar graph internally. No second solver is required at runtime.

## When can a temporary term be freed?

A push saves the current count of interned terms, the visible names,
the assertion root and the heads of the theory lists. Pop restores
those references, then [bl_rewind](../src/terms.c) removes newer terms
in reverse allocation order. Every edge points to an older term.
Rehashing inserts terms in ascending order, so the newest remaining
term is at the head of its hash bucket. The model's corresponding
slots must also be retired. Otherwise a new term reusing an ID could
inherit a previous value of a different width.

An assumption lives through model inspection. The next check or
context change retires it. A [named subterm](66-command-labels.md)
and its dependencies belong to the enclosing assertion level and
survive that change if the level remains active.
A value request releases its unnamed temporary expressions after
printing. For [labels in a value request](67-model-labels.md), the CLI
keeps the current interpretation through model inspection and saves
the [compact labelled syntax](68-assignments.md) for the next symbolic query. The CLI owns all
these handles. The public C API keeps its original context lifetime.
Storage for active terms and table capacity can still grow. Retained
SAT clauses have their own [reuse checks](10-assurance.md).

### Measure the effect

```sh
make -C logic -j4 smt
python3 logic/benchmarks/lifetimes.py logic/build/lifetimes.json
```

The [experiment](../benchmarks/lifetimes.py) builds a temporary control
with reclamation disabled. Both executables use `--incremental`. Each
script uses 8,192 different values. The scope test declares a new local
name per round. The assumption test pins the same variable temporarily.
The last test asks for a new sum each time. All replies must match
independently generated expectations. Four trials alternate execution
order. Linux runs used core 2 and the small C supervisor so Python's
peak memory did not inflate the child measurement.

Each cell gives the control followed by the regular build. Times are
median milliseconds for the entire script. Memory is maximum peak
resident size across the four trials, in KiB.

| Host | Workload | Time (ms) | Peak RSS (KiB) |
|---|---|---:|---:|
| [ai01](../benchmark_results/lifetimes-ai01.json) | Scopes | 840 → 220 | 8,532 → 2,840 |
| ai01 | Assumptions | 619 → 215 | 6,980 → 2,860 |
| ai01 | Values | 196 → 8 | 5,336 → 2,820 |
| [ai02](../benchmark_results/lifetimes-ai02.json) | Scopes | 803 → 250 | 8,628 → 2,684 |
| ai02 | Assumptions | 658 → 242 | 7,004 → 2,668 |
| ai02 | Values | 199 → 13 | 5,184 → 2,488 |
| [macOS](../benchmark_results/lifetimes-macos.json) | Scopes | 508 → 182 | 9,584 → 2,768 |
| macOS | Assumptions | 417 → 170 | 7,152 → 2,720 |
| macOS | Values | 138 → 23 | 5,664 → 2,128 |

The evaluator visits terms in ID order. Reusing space keeps that scan
short in these workloads. An application retaining every assertion in
one large scope can have quite different behavior.

## Try it

What happens if the solver frees assumption-only calls immediately
after finding a model but before the first `get-value`?

**Answer.** The first call in the example could fall through to zero.
That contradicts the very assumption under which the solver reported
SAT. The temporary table must survive for as long as its model.

[Previous](14-external.md) · [Contents](README.md) · [Next, testing rewrites](16-rewrites.md)
