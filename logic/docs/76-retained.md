# 76. Which clauses survive a query?

Suppose a program asks for a model where a is true, then one where a
is false. Both requests can succeed. If the solver saves the first
request as a permanent clause, the second one fails. How can we see
what actually reached the SAT solver?

## Watch the calls

Run the [example](../examples/retained.smt2) from the repository root.

```sh
make -C logic -j5 translation
BSAT_TEST_TRACE_BACKEND=1 logic/build/release/test_translation \
    --strict-order --incremental --simplify logic/examples/retained.smt2 2>&1
```

The [test driver](../tests/test_translation.c) records calls made by
the [SMT solver](../src/solve.c) to the real SAT library. The trace
goes to standard error. The usual SMT answers go to standard output.
The command above combines them. The first two checks produce this
sequence.

```text
new
add 1
add 2 -2
solve 2
fresh
sat
solve -2
reused
sat
```

* `new` starts a SAT database. Each `add` line records a clause the
  library accepted. These clauses stay until `drop` destroys the handle.
* The unit clause `1` fixes variable 1 to true. The clause `2 -2`
  means a or its negation. It introduces variable 2 without restricting
  its value. A clause that is always true is called a **tautology**.
* `solve 2` asks for a model with a true. The argument applies to one
  call. `solve -2` uses the same database with the opposite assumption.
* `fresh` and `reused` report what the SMT layer believes happened.
  The checker reconstructs the lifetime from the calls and checks the
  report against it.

An SMT assumption list can contain several expressions. BSAT combines
them with the current assertions into one Boolean formula. The literal
for its output is the **root**. In incremental mode that one literal
is the argument of the SAT solve call.

## When can a gate stay?

Check 3 asks for a and b. The solver adds three clauses defining
variable 4 as their conjunction, introduces its ID and assumes it true.

```text
add -4 2
add -4 3
add 4 -2 -3
add 4 -4
solve 4
```

Check 4 goes back to asking for a. The **prefix** is the beginning of
the clause list shared by the two queries. Here it contains only the
unit fixing variable 1, after setting aside tautologies. The longer
database still defines variable 4.

Pick any value of a. We can choose b freely and set variable 4 to
a and b. Every assignment to the shorter query's inputs therefore
extends to the extra gate. The assumption `4` has expired. Check 4
can use `solve 2` without deleting any clauses, and check 5 can go
back to `solve 4` without adding any.

Now consider the next three checks.

| Check | Requested condition | Meaning of SAT variable 4 |
|---:|---|---|
| 6 | a or b | The conjunction of their negations, so the root is −4 |
| 7 | Neither a nor b | The same gate, now with root 4 |
| 8 | a = a, b = b and c | Independent input c, with root 4 |

At check 6 the old conjunction has the wrong definition. At check 8
the two equalities simplify away, but their inputs still have ranges
in the [input map](74-projection.md). Variable 4 now belongs to c.
Keeping the previous gate would silently require c to equal the
Boolean expression `(not (or a b))`. For example, a true, b false and
c true should succeed. The old gate would force c false.

Both the intended and the faulty formulas have some solution. Checking
only the SAT answer would miss the error. BSAT rebuilds the database
at checks 6 and 8. The tests deliberately replay the stale gate at
check 8 and require the checker to reject the changed relation.

## Compare the two clause lists

For each script the [test](../tests/test_translation.py) makes two
runs with the same encoding options.

1. Export each query independently. Read its input map and verify
   the clauses against a Python truth table.
2. Run a live incremental session. [Reconstruct the database](../tests/backend_trace.py)
   from accepted clauses on each handle. Add the current root as a
   unit for this check only. Keep every extra clause, even one whose
   variables exceed the current export's highest ID.
3. Pin the same inputs as in the first run. For each assignment, check
   whether there is a solution for the remaining variables. Both runs
   must match the source truth table.
4. Check the root literal, clause prefix, variable introductions and
   handle changes. Only the structural comparison sets aside tautologies.
   The semantic check keeps them.

The controls also simulate a temporary assumption becoming permanent
and a missing group of conjunction clauses. In each test the semantic
check alone must detect the change.

## Coverage and cost

The default suite has 157 checks per configuration. Twelve come from
the example, including both reset commands. Seventeen come from the
[wide session](75-wide-assumptions.md). The other 128 exercise all
64 ordered pairs from eight Boolean expressions in one session.

| Incremental run | New handle | Same definitions | Extended | Shorter query | Skipped SAT | Assignments checked at SAT boundary |
|---|---:|---:|---:|---:|---:|---:|
| Ordinary | 134 | 18 | 2 | 3 | 0 | 901 |
| Simplified | 59 | 32 | 11 | 54 | 1 | 885 |
| Simplified with wire limit | 60 | 32 | 11 | 54 | 0 | 901 |

The simplified solver finds a witness for the wide division query
before submitting clauses. The checker records the shortcut separately.
Setting `--max-wires 10000000` disables that shortcut and leaves
enough space for the circuit. This exercises all 16 assignments for
the division at the SAT boundary.

For a longer history, run the following with Z3 available.

```sh
python3 -B logic/tests/test_translation.py logic/build/release/test_translation --stress --z3
```

The optional generator uses seed 76 and three Boolean inputs. An
eight-bit truth table holds one output per input triple. It generates
512 pairs of expressions F and G and asks for F, then F together with
G, then F again, then its negation. There is no reset between pairs.

With this extension Z3 agreed on all 2,205 answers. Across the three
configurations the SAT boundary checks covered 51,839 assignments,
including the default cases. The same counts passed locally and on
ai01 and ai02. The production source digest is unchanged from the
[previous comparison](74-projection.md#competition-regressions).

The trace covers accepted input clauses and solve arguments. Learned
clauses, internal simplification and the search itself remain inside
the SAT library. These bounded checks complement [proof checking](10-assurance.md).
They cannot certify all possible histories.

## Try it

Suppose the solver keeps the first assumption in the example as a
permanent clause. Which check first goes wrong, and which input exposes
it?

Check 2 should allow a false. The leaked unit `2` conflicts with the
new assumption `-2`. No choice of the other variables can repair it.

[Previous](75-wide-assumptions.md) · [Contents](README.md) · [Next, cancellation and retry](77-cancellation.md)
