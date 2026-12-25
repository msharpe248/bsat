# 85. Did the clauses preserve the Boolean formula?

A controller may start when input a is true and b is false. Suppose
the SAT translation accidentally requires both inputs to be true.
Both problems have a solution. How can we detect the mistake before
we trust an answer from the SAT solver?

[Lesson 74](74-projection.md) tried every input on small problems.
For 128 Boolean inputs that would mean 2¹²⁸ assignments. Here we
compare the functions directly, using the exported clauses as a
description of a circuit.

## Run the checker

From the repository root, translate [boolean-check.smt2](../examples/boolean-check.smt2)
and pass both the original script and its clauses to the
[standalone checker](../tests/check_boolean.py).

```sh
make -C logic -j5 translation
logic/build/release/test_translation --strict-order --simplify logic/examples/boolean-check.smt2 > logic/build/boolean.out
sed '$d' logic/build/boolean.out > logic/build/boolean.cnf
python3 -B logic/tests/check_boolean.py logic/examples/boolean-check.smt2 logic/build/boolean.cnf
```

The [test driver](../tests/test_translation.c) appends an `unknown`
separator after each export. The script contains one query, so the
`sed` command removes that last line. The expected reply is
`VERIFIED 2 inputs, 1 gate, 4 decision nodes`. The checker uses the
Python standard library and never calls BSAT or a SAT solver.

## Recover the gate

The [translator](../src/lower.c) produces this simplified file.

```text
c bits 2 1 @2
c bits 3 1 @3
p cnf 4 6
1 0
-4 2 0
-4 -3 0
4 -2 3 0
4 -4 0
4 0
```

The declaration named `unused` took internal name `@1`. It never
appears in the assertion. The two comments map a and b to wires 2
and 3. Each has width one. The header declares four variables and
six clauses. Each zero ends a clause. Wire 1 is fixed true.

Read a negative number as negation and the literals on a line as
alternatives. Call wire 4 the gate output g.

| Clause | Consequence |
|---|---|
| `-4 2 0` | If g is true, a must be true. |
| `-4 -3 0` | If g is true, b must be false. |
| `4 -2 3 0` | If a is true and b is false, g must be true. |

The next clause, `4 -4 0`, is always true. The last clause requires
g to be true. Keeping this final requirement separate lets us ask
what the circuit computes even on inputs it rejects.

Each gate has a fresh output with a larger number than its inputs.
The checker groups clauses by their largest absolute variable number.
For each combination of values on the incoming wires it tries both
output values. Exactly one must satisfy the group. With at most three
incoming wires, this takes at most sixteen local trials per gate.

This establishes two properties. Every input assignment extends
through the definitions, and the extension is unique. Starting at
wire 1 and proceeding in order proves both by induction. Checking all
the clauses also prevents an unnoticed extra restriction on a free
input. The last signed literal now describes the whole acceptance
condition.

## Compare two functions

A **binary decision diagram** represents a Boolean function by a
sequence of questions. For a AND NOT b, ask about a first. A false
answer goes straight to the false leaf. A true answer leads to a
question about b. Only its false branch reaches the true leaf.

The checker fixes the order of questions by declaration order. It
removes a question if both answers lead to the same place. It also
shares nodes with the same question and the same two successors.
This gives a **reduced ordered binary decision diagram**. The four
nodes reported above include intermediate functions built along the
way. Only two questions remain reachable from the final root.

Why can we compare node identities? A nonconstant function has a
first input on which it depends. Fixing that input gives two smaller
functions. Once those functions have unique nodes, the first question
and its children also identify a unique node. The two constant leaves
start this argument.

The checker builds one root from the SMT-LIB text and another by
composing the recovered gate tables. Both use the same node table.
Equal roots establish the same answer for every setting of the inputs.
If the roots differ, following a branch where they disagree gives
a counterexample. Inputs skipped along that path are free.

## Break a working translation

Change the sign of b in **both** clauses that mention it. This
preserves a complete gate definition but changes its function.

```sh
sed -e 's/^-4 -3 0$/-4 3 0/' -e 's/^4 -2 3 0$/4 -2 -3 0/' logic/build/boolean.cnf > logic/build/wrong.cnf
python3 -B logic/tests/check_boolean.py logic/examples/boolean-check.smt2 logic/build/wrong.cnf
```

The command exits with status 1 and reports
`NOT VERIFIED: source=1, export=0 for a=1, b=0`. The original
accepts this setting. The altered gate computes a AND b and rejects it.

## Evidence and limits

The [regression suite](../tests/test_boolean.py) checks 274 exports
per mode. They include all 256 functions of three inputs and three
128-input examples involving parity, contradiction and conditional
selection. Plain and incremental exports each contained 2,197 gates
in total. Enabling simplification reduced that count to 1,011 in
either mode. This measures the exported circuits only.

The suite also flips individual literal signs in the first 15 cases
with and without simplification. Of 636 changes, 418 altered the set
of accepted inputs according to the [exhaustive checker](../tests/test_translation.py).
The new checker rejected all 418. It can also reject an equivalent
export when a damaged gate has no unique output. With Z3 on PATH and
the cvc5 Python package installed, run
`python3 -B logic/tests/references.py` to compare the source interpreter
against both solvers on 2,546 assignments each.

The scope is intentionally small.

* Start with QF_BV or QF_UF. Use plain Boolean declarations, assertions
  and one final `check-sat` or `check-sat-assuming`. The checker reads
  a subset of [SMT-LIB](https://smt-lib.org/language.shtml) with simple
  unquoted names, constants, `not`, `and`, `or`, `xor`, `=>`, `=`,
  binary `distinct` and Boolean `ite`.
* Both plain and simplified exports can pass. The checker compares
  the net effect of rewrites on this query. It does not justify each
  rewrite rule in general. [Lesson 86](86-word-check.md) adds selected
  bit-vector operations and direct input constraints. Definitions,
  scopes, labels, arrays and function applications remain outside its scope.
* Diagram size can grow exponentially with the chosen input order.
  The checker limits each of its node and operation tables to 250,000
  entries. Unsupported input, resource exhaustion or a mismatch gives
  no verification. Only a mismatch supplies a differing assignment.
* Verification depends on the independent parser, mapping checks,
  gate evaluation and decision diagram implementation. It applies to
  the supplied file. An [UNSAT proof](10-assurance.md) would still
  need to cover the exact clauses used for the SAT query.

## Try it

Delete `4 -2 3 0` and reduce the header's clause count by one.
Which inputs now give the gate two possible outputs?

**Answer.** Set a to true and b to false. Both implications out of
g hold regardless of g. The missing clause was the only one forcing
g to be true on that input. The final unit still requires g, but the
checker tests the definition before applying the unit.

[Previous](84-recovery.md) · [Contents](README.md) · [Next](86-word-check.md)
