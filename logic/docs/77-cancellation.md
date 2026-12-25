# 77. What can we reuse after cancellation?

A solver has already answered one query. Halfway through adding the
clauses for a second query, its caller asks it to stop. The caller
then asks the same question again. Can the solver pick up where it
left off?

The answer depends on which clauses the SAT library has accepted.
The last model and the database of clauses have different lifetimes.
A new check immediately invalidates the old model. A complete database
can remain useful across several checks.

## Start with a question we can solve by hand

The [example](../examples/cancel.smt2) declares two unsigned two-bit
inputs x and y. Its permanent assertion is x < y. A temporary condition
asks whether the low bit of this unsigned 33-bit quotient is zero.

```text
q = (2³² + y) divided by x
```

The dividend fits in 33 bits. There are sixteen input pairs, and only
six satisfy the permanent assertion.

| x | y | Unsigned quotient | Even? |
|---:|---:|---:|---|
| 0 | 1, 2 or 3 | 2³³ − 1 | No |
| 1 | 2 | 4,294,967,298 | Yes |
| 1 | 3 | 4,294,967,299 | No |
| 2 | 3 | 2,147,483,649 | No |

[Unsigned division by zero](08-division.md) gives a word of all ones.
The even quotient has exactly one witness, x = 1 and y = 2. Adding
`(= x #b00)` to that assumption list makes the query unsatisfiable.
The test uses both versions so a retry must sometimes find a witness
and sometimes rule out every pair.

## Stop an extension

Run these commands from the repository root. The environment variables
are supported by the [test driver](../tests/test_translation.c) only.
The driver calls the real solver and installs a cancellation callback
on the second check.

```sh
make -C logic -j5 translation
BSAT_TEST_TRACE_BACKEND=1 BSAT_TEST_CANCEL_AFTER=1 \
    logic/build/release/test_translation --strict-order --incremental --simplify \
    logic/examples/cancel.smt2 2>logic/build/cancel.log
grep -E '^(new|drop|solve|cancel|unknown|fresh|reused)' logic/build/cancel.log
```

The six answers on standard output are `sat`, `unknown`, `sat`, `sat`,
`sat`, `sat`. The first three checks produce this part of the trace
after filtering out individual clause additions.

```text
new
solve 7
fresh
cancel 1014
drop
unknown
new
solve 1661
fresh
```

Why did a request to stop after one clause allow 1,014 through?
Cancellation is **cooperative**. The caller sets a condition and the
solver polls it at selected points. During submission the
[translation layer](../src/solve.c) checks the condition every 1,024
positions in the full list of definitions. In this run the first query
already supplied ten definitions, including the unit for true. The
next poll comes after 1,024 − 10 = 1,014 additional clauses. A
[tautology introducing a variable](76-retained.md) is separate from
that list.

A threshold is the earliest requested stop. It gives no hard bound on
elapsed time. Using accepted clause counts makes this test repeatable
on machines with different speeds.

## Three possible states

| When the callback first asks to stop | What the SAT library holds | What happens on retry |
|---|---|---|
| Before new clauses arrive | The previous complete prefix | Extend the same handle |
| Partway through submission | A partial extension, possibly ending inside one gate | Drop the handle, forget the saved prefix and rebuild |
| Inside the SAT call | The complete new clauses | Supply the current root again on the same handle |

To see why a partial extension matters, consider the three clauses
for a gate g = a and b.

```text
(¬g ∨ a)
(¬g ∨ b)
(g ∨ ¬a ∨ ¬b)
```

Suppose only the first two arrived. They allow a and b both true with
g false. A later query requiring g false could get an extra solution
if BSAT treated the gate as complete. Simply forgetting the new clauses
in the SMT layer would also leave them inside the SAT library. BSAT
discards the incomplete handle and rebuilds the next query.

In the third case the gates are complete. The last root was a
temporary assumption, so the caller can retry without appending any
definitions. The trace establishes that the SAT call began. It does
not establish how far search progressed before the callback fired.

## What the tests verify

The [C driver](../tests/test_translation.c) reads an input from the
first SAT model. After cancellation it checks that `bl_value` fails
and leaves the caller's output unchanged. The context must have no
sticky error. A check stopped before SAT has zero search statistics.
The callback never calls back into the context, and the driver restores
the previous limits before retrying.

The [trace reader](../tests/backend_trace.py) counts accepted additions
and checks that a partial extension is dropped before the UNKNOWN
reply. The [session test](../tests/test_translation.py) compares each
partial sequence with an uninterrupted control. It checks the
[reason for UNKNOWN](70-solver-info.md), either `translation-limit`
before SAT or `search-stopped` inside SAT in these runs.

The remaining four checks retry the condition, return to x < y, ask
the condition again and finally ask for an odd quotient. For each,
the checker fixes all sixteen input pairs in the reconstructed clauses
and in a fresh export. Both must agree with the Python calculation.
The SAT retry also has to return the unique pair through `get-value`.

| Configuration | First, middle and late stops during submission | Full additions before SAT, even query | Full additions before SAT, even with x = 0 |
|---|---|---:|---:|
| Incremental | 1,004 / 9,196 / 17,388 | 17,824 | 17,838 |
| Simplified incremental | 1,014 / 4,086 / 6,134 | 6,583 | 6,589 |

The default suite covers five stops for each configuration and
outcome, including a stop before submission and one in the SAT call.
That makes 20 interruptions and 20 × 4 × 16 = 1,280 assignment checks.

For a sweep of all submission polls in this example, run the following
with Z3 available.

```sh
python3 -B logic/tests/test_translation.py logic/build/release/test_translation --stress --z3
```

The sweep includes 17 partial stops per ordinary run and six per
simplified run. Including both endpoints and both outcomes gives
54 interruptions and 3,456 assignment checks. Z3 checks the two
uninterrupted source scripts. The cancellation events themselves
are specific to BSAT. The sweep passed locally, under sanitizers
and on both Linux hosts, ai01 and ai02. It covers these two scripts
and one interruption per session. Cancellation deep in SAT search and
repeated interruptions in a single session remain separate cases.

## Try it

In the version that requires x = 0, why should the base query still
return SAT immediately after an UNSAT retry?

The retry only required x = 0 and an even quotient for that one call.
The permanent assertion is still x < y. For example, x = 0 and y = 1
satisfy it, even though the quotient is odd.

[Previous](76-retained.md) · [Contents](README.md) · [Next, functions and arrays](78-ground-projection.md)
