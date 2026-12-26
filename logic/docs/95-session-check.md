# 95. Did a temporary assumption leak into the next query?

Suppose a four-bit counter satisfies x + 1 = 0. Its only possible
reading is 15. Asking whether x could differ from 15 should give
UNSAT. Asking again without that condition should give SAT.

The [example](../examples/session-check.smt2) defines an increment
function and a name for its application. It also creates a Boolean
flag between two nested scopes. From the repository root run

```sh
make -C logic -j4 smt translation
logic/build/release/bsat-smt --incremental logic/examples/session-check.smt2
logic/build/release/test_translation --incremental logic/examples/session-check.smt2 > logic/build/session.out
python3 -B logic/tests/check_session.py logic/examples/session-check.smt2 logic/build/session.out
```

Keep the separators in the export stream. The checker reads one block
per query and reports `VERIFIED sat unsat sat unsat sat`.

| Query | What changes | Answer |
|---|---|---|
| 1 | Assert the increment is zero | SAT |
| 2 | Assert flag, then temporarily require its negation | UNSAT |
| 3 | Pop the inner level, ask whether incrementing zero gives one | SAT |
| 4 | Pop the flag's level, temporarily exclude x = 15 | UNSAT |
| 5 | Drop that temporary exclusion | SAT |

## What to save at a push

The [session checker](../tests/check_session.py) stores the name
environment, live scalar declarations and Boolean assertion function.
A pop restores this snapshot. Declaration numbers keep increasing
across pops so that two uses of the same name cannot alias. Each
formal parameter of a definition also reserves a number in the
[frontend](../src/smt/main.c).

A function body uses the names visible at definition time. A
simultaneous `let` evaluates every right side before adding any new
binding. For example, when a is true, `(let ((a false) (b a)) b)`
returns true. Sequential binding would give the wrong answer.

For a check, conjoin the current assertions with just this query's
assumptions. Compare the resulting function with the one computed
by the exported gates. Keep the original assertion function for
the next query. A stale last block from query 4 would exclude x = 15.
The [regressions](../tests/test_session_check.py) deliberately make
that substitution.

The checker accepts simple unquoted names, scalar definitions,
assertions, push/pop, checks, resets and exit in a restricted script
language. Limits include 4,096 scopes, 4,096 bits per declared word,
250,000 expression visits and the [diagram limits](85-boolean-check.md).
Snapshots copy environments. Long sessions may exhaust resources.
This compares exports. The separate [backend trace](76-retained.md)
tests the clauses actually retained between calls.

## Try it

If query 4 used a permanent assertion instead of an assumption,
what would query 5 say?

**Answer.** UNSAT. No pop or reset intervenes to remove the exclusion.

[Previous](94-signed-check.md) · [Contents](README.md) · [Next](96-table-check.md)
