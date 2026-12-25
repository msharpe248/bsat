# 10. Asking again and checking an answer

We know a four-bit counter is even. Could it be six? Could it be seven?
Does asking about seven change which values are allowed afterwards?

## Temporary assumptions

```sh
make -C logic -j4 smt
logic/build/release/bsat-smt --incremental logic/examples/assumptions.smt2
```

```text
sat
((x #b0110) (even true))
unsat
sat
sat
((x true))
```

In [the script](../examples/assumptions.smt2), the low bit must be zero.
The name `even` denotes that assertion. The first two queries each
conjoin one temporary equality with it. The third query sees just the
original constraint. Adding both equalities with `assert` instead would
leave a contradiction in the third query. The final reset removes the
declaration as well as the assertion, allowing a new Boolean x.

The [2.7 language standard, section 4.2](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf)
allows Boolean terms in `check-sat-assuming`. An empty list works like
`check-sat`. The resulting model includes the effects of the assumptions
until another check or a change to the context. See the
[command table](05-sessions.md#supported-input) for supported forms.

A [label inside an assumption](66-command-labels.md) defines a name
at the current assertion level. For example, after
`(check-sat-assuming ((! false :named never)))` the answer is UNSAT.
The next command can still refer to `never`. In an otherwise empty
session, `(assert (not never))` followed by `(check-sat)` gives SAT.

With the [explanation options](69-assertions.md) enabled, ask
`get-unsat-core` and `get-unsat-assumptions` immediately after the
second check. The replies are `(even)` and `((= x #x7))` if the
assumption uses hexadecimal notation. Use the returned terms together
with any unlabelled assertions when checking the conflict.

## What a solver can reuse

The default builds a fresh SAT solver per check. With `--incremental`,
[solve.c](../src/solve.c) retains a solver with learning enabled.
All gate definitions remain permanent. Instead of asserting the final
root as a unit clause, we pass its literal as a SAT assumption for one
call. The root already incorporates the temporary SMT terms.

On the next check, translation still runs. The implementation compares
the common prefix of gate clauses byte for byte. Any mismatch forces a
rebuild. An extension submits just the additional definitions. A shorter
query after pop can keep the longer prefix under one condition. The first
extra gate output must exceed every variable ID used by the new query.
Each gate has a fresh increasing output and includes it in every clause.
The largest ID in the first extra clause therefore gives this boundary.
Every assignment to the shorter query extends through those extra gates
by computing their outputs in order. If an old output could now denote
a free input, the solver rebuilds. A tautology can introduce a variable without constraining
it. This matters when a Boolean expression such as `x = x` simplifies to
true and the client still wants a value for x. The tautology and final
query unit are excluded from the prefix comparison.

The retained constraints admit the same assignments to the current
variables as a fresh solver. The SAT backend is responsible
for sound learning under assumptions. Permanently adding the old root
would invalidate this argument. Comparing the number of clauses alone
would allow a changed definition to slip through. Reuse costs memory for
the permanent solver and a copy of the prefix. It cannot avoid repeated
translation. [Tests](../tests/test_smt.py) compare all four combinations
of simplification and reuse against fresh checks across pushes and pops.
[The session study](14-external.md) compares repeated and changing scopes.

## Budgets and cancellation

```sh
logic/build/release/bsat-smt --max-wires 2 logic/examples/proof.smt2
logic/build/release/bsat-smt --profile --sat-ms 1000 logic/examples/proof.smt2
```

The first check returns `unknown`. The second should return `unsat` and
print SAT search statistics on the [diagnostic channel](72-channels.md), initially stderr. The wire budget counts reachable
source bits, including intermediate values. The SAT budget measures CPU
milliseconds during search. Neither bounds the entire process. The CLI
uses zero for unlimited. Keep OS limits for hard deadlines.

In the [C API](../include/bsat_logic.h), `bl_set_limits` also accepts a
conservative pre-simplification variable budget and a borrowed cancellation
callback. Checks poll before translation, between reachable terms, during
clause submission and through the SAT backend. A single large operation,
input parsing or model replay can take time between polls. Keep callback
state alive and avoid reentry. A stopped check clears access to the
previous model. Raise the limits or clear the stop request and retry.
A construction or allocation failure still requires discarding the context.
The [cancellation example](77-cancellation.md) shows how to stop a check
partway through clause submission and verify the next answer.

## Check a proof

No unsigned eight-bit value equals itself plus one, even when addition
wraps. Run the [example](../examples/proof.smt2) using a fresh directory
and a [DRAT-trim](https://github.com/marijnheule/drat-trim) executable on PATH.

```sh
out=$(mktemp -d)
logic/build/release/bsat-smt --proof "$out/query.cnf" "$out/query.drat" logic/examples/proof.smt2
drat-trim "$out/query.cnf" "$out/query.drat" -i
python3 logic/benchmarks/proofs.py "$(command -v drat-trim)"
# After downloading the public inputs as in lesson 9
python3 logic/benchmarks/proofs.py "$(command -v drat-trim)" --public
```

Look for `s VERIFIED`. Proof mode uses a fresh certificate-enabled solver
and accepts one check. UNSAT exports the actual submitted CNF and binary
DRAT proof. SAT and UNKNOWN create neither file. Existing files cause
export failure and a failed export can leave incomplete files. Discard
the whole pair on any error.

[The suite](../benchmarks/proofs.py) checked both encodings of 128
independently enumerated UNSAT problems and the 14 public solves from
lesson 9. In total, DRAT-trim verified 284 proofs and rejected a false
proof of a satisfiable formula in each mode. These were separate
certificate runs outside the one-second timing study. The local checker
binary had SHA-256 `6933827a98fcb21685fe2b4535cced9ee541eb2038e1ecac9297d229e9e39aa1`.
The checker establishes a claim about
the exported clauses. The translation from source expressions and the
checker itself remain trusted. See [the validation lesson](04-validation.md).

## Try it

Could a retained solver keep `x` as a permanent unit after a successful
`check-sat-assuming (x)`?

**Answer.** No. Start with no assertions and one Boolean constant x.
The next query with `(not x)` must also be SAT. A permanent unit for x
would make that second answer wrong.

[Previous](09-benchmarks.md) · [Contents](README.md) · [Next, simplifying circuits](11-simplification.md)
