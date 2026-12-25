# 84. What survives an interrupted check?

A solver just explained why x cannot be 3. A new query asks about
two much wider numbers and the solver runs out of resources. Can we
still read the explanation about x?

The assertions survive. The old answer expires when the new check
starts. An **UNKNOWN** answer means the solver did not decide the
new question. Either SAT or UNSAT may be the right answer with more
resources.

## Run the same script twice

From the repository root, run [recovery.smt2](../examples/recovery.smt2)
with and without a limit on translation.

```sh
make -C logic -j5 smt
logic/build/release/bsat-smt --strict-order --incremental --simplify --max-wires 64 logic/examples/recovery.smt2
logic/build/release/bsat-smt --strict-order --incremental --simplify logic/examples/recovery.smt2
```

The two-bit unsigned words x and y can normally hold 0 through 3.
The assertions `low-x` and `low-y` require each to be less than
`#b10`, which is 2. The other two words, a and b, are 257 bits wide.

| Check | Temporary question | 64 wires | Unlimited wires |
|---:|---|---|---|
| 1 | x = 3 | UNSAT | UNSAT |
| 2 | a < b | UNKNOWN | SAT |
| 3 | y = 2 | UNSAT | UNSAT |
| 4 | Push a < b as an assertion, then ask for x = 3 | UNKNOWN | UNSAT |
| 5 | Pop the wide assertion and ask for x = 3 again | UNSAT | UNSAT |
| 6 | x = 0 and y = 1 | SAT | SAT |

The [translator](../src/lower.c) counts bit positions in the terms
reachable from the current question. Declaring a and b costs no wire
slots until a check uses them. A single 257-bit input already exceeds
64 slots. Both wide checks stop before SAT search, even though the
contradiction on x in check 4 is easy to see by hand.

Check 2 can succeed with a = 0 and b = 1. Its assumption expires
before check 3. In check 4 the same comparison appears in
`get-assertions` because it was pushed as an assertion. It stays
active until the pop. Repeating check 4 with the same limit and the
same assertions would hit the same limit.

## Which replies are still available?

The example asks for `(get-info :status)` after each wide check.
With the limit in place, you can also insert
`(get-info :reason-unknown)` there. BSAT replies
`(:reason-unknown translation-limit)`. Without the limit those
queries have a definite answer and requesting that reason is an error.

After UNKNOWN, BSAT rejects both explanation requests and model
inspection. It accepts `get-assertions`. The CLI exits on an invalid
request, so the [test](../tests/test_recovery.py) runs each rejection
in a separate process. The successful retry stays in one session.

The first core is `(low-x)` and its failed assumptions are
`((= x #b11))`. Check 3 asks for the assumptions first and returns
`((= y #b10))`, followed by `(low-y)`. This change makes a stale
answer visible. The prior restriction on x and the new equality on y
can both hold. Only the [matching pair](83-reused-names.md) explains
the conflict. After the pop, check 5 returns to the original pair.
Check 6 supplies a model with x = 0 and y = 1.

## What if the interruption happens during explanation?

Once a check proves UNSAT, BSAT can try dropping inputs to shorten
the explanation. A deletion is safe only when the remaining inputs
also give UNSAT. If a trial stops early, BSAT keeps the inputs.
The original UNSAT result remains valid.

The [direct session test](../tests/test_inline_rollback.c) controls a
cancellation callback. Suppose the named assertions require x and y
to be true. First obtain a conflict with `(not x)`. Then check the
assumptions `(not y)` and `true`.

| Where cancellation occurs | Public result | What the client can read |
|---|---|---|
| During the new check | UNKNOWN | Neither the old core nor the old assumptions |
| During the first deletion trial after a successful retry | UNSAT | Both assertion names and both assumptions |
| A new check with no cancellation | UNSAT | Just the name for y and the assumption `(not y)` |

The middle row is deliberately conservative. Even though `true`
adds no restriction, keeping it cannot invalidate the explanation.
Both requests share that selection. The [earlier cancellation lesson](77-cancellation.md)
covers interruption while submitting clauses to the SAT backend.

## Reproduce the checks

The 12 generated sessions use two widths, two choices of first
conflict and three explanation settings. They run with and without
inspection commands. In each of four solver modes, fresh BSAT, Z3
and cvc5 queries confirmed all 36 returned selections as UNSAT.
Replaying the 24 interrupted queries without the limit gave 18 SAT
and six UNSAT answers. These counts measure deterministic translation
limits. They do not measure timeout rates.

With Z3 on PATH and the cvc5 Python package installed, run

```sh
python3 -B logic/tests/test_theories.py logic/build/release/bsat-smt --cases 256 --z3
python3 -B logic/tests/references.py
make -C logic -f tests/rollback.mk rollback
UBSAN_OPTIONS=halt_on_error=1 make -C logic -f tests/rollback.mk MODE=sanitize rollback
```

The rollback suite also emits nine expected diagnostics from earlier
negative tests.

## Try it

Change the temporary question in check 4 to x = 1. What changes
with and without the wire limit?

**Answer.** With the limit, a and b still exceed the budget. The
answer remains UNKNOWN. Without the limit, choose x = 1, y = 0,
a = 0 and b = 1. The answer is SAT. After the pop, neither the
scoped assertion nor the temporary equality constrains check 5.

[Previous](83-reused-names.md) · [Contents](README.md) · [Next](85-boolean-check.md)
