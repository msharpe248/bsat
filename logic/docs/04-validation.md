# 4. How to trust an answer

A solver says that an eight-bit counter can wrap. We can check its answer
by adding one to 255. Now suppose it says no other value can wrap. What
would you need to check that answer?

## Two kinds of evidence

For **SAT**, a model supplies a witness. Read the input values and evaluate
the original formula under them. Evaluating just the SAT clauses would miss
a translator that accidentally reversed a comparison. The
[replay code](../src/solve.c) uses ordinary unsigned arithmetic for addition
and comparison, independently of the adder and comparator circuits. It
compares all reachable terms with the corresponding wires, including both
branches of a conditional. A missing value, a mismatch or a false root
causes an error. The evaluator still shares the original expression graph
and sort information with the translator. A mistake in how a question was
modeled can survive both paths.

For **UNSAT**, there is no witness to read. For the eight-bit example we
can check the claim mathematically. For x from 0 through 254, x + 1 is
between 1 and 255, so it is greater than x. At x = 255 the result is zero.
This proves the claim for the example. General queries need a different
strategy.

An [**unsatisfiable core**](69-assertions.md) identifies a sufficient subset of conflicting
assertions. It may include unnecessary assertions. A **proof** supplies
checkable steps deriving a contradiction. A SAT proof checked against the
exact clauses would establish Boolean UNSAT. Relating that conclusion to
the original question also requires a correct encoding, including every
rewrite and assumption. Default checks trust the backend. See the [proof exercise](10-assurance.md)
for optional binary DRAT export and independent verification. The
[assurance milestone](../PLAN.md#architecture-and-trust) covers both levels.

## Reproduce the native checks

Run from the repository root. The final command exercises the public SAT
library directly. Keep the full repository checkout, including the C
solver's headers under `competition/c/ai/`.

```sh
make -C logic -j4 test
make -C logic -j4 sanitize
make -C competition/c -j4 MODE=logic OPTFLAGS="-O3 -DNDEBUG" embedding-test
```

The sanitizer build instruments both the Logic code and the SAT library
with AddressSanitizer and UndefinedBehaviorSanitizer. It uses separate
build products. A passing run only covers the paths exercised by the tests.

| Test | What would make it fail? |
|---|---|
| [Boolean truth tables](../tests/test_logic.c) | Any of the eight assignments to three inputs disagrees with the host-language operators, or an alternative output is allowed. |
| Small words | At widths 1, 2, 3 or 4, arithmetic, comparisons, shifts, overflow predicates, bitwise operations or the parts of a join disagree with the C oracle. There are 4 + 16 + 64 + 256 = 340 pairs. |
| [Wide words](../tests/wide_cases.py) | The solver disagrees with Python integer arithmetic for any of 196 pinned input pairs across 19 widths. Tests include multiword borrows, opposite sign bits, minimum signed values, zero divisors, large shifts, slices through joins, rotation and extension. |
| Overflow family | At a tested width, the witness differs from the maximum word or an additional witness exists. The C test checks equivalence in both directions at widths 1 through 64. |
| Ownership and errors | A stale model leaks through, a bad sort or foreign handle is accepted, or sharing fails after growth. A chain of 20,000 negations exercises iterative traversal. |
| DIMACS | Enumerating all 64 assignments in a tiny exported example finds anything other than exactly one extension for each satisfying input and none for the other inputs. The check also covers an unused symbol and escaped names. |
| [Projection of exported clauses](74-projection.md) | An input range overlaps another or some source assignment has the wrong answer when its bits are fixed in the exported formula. |
| [Simulated backend](../tests/test_backend.c) | An invalid backend answer becomes a usable model, UNKNOWN poisons the next query, or a false intermediate value in an unselected branch is missed. |
| [Ground theories](../tests/test_theories.py) | An equality, application, read or write violates a small-domain oracle or a generated script yields different results in the two modes. |
| [Theory models](../tests/test_models.py) | A request changes the current model, a retired temporary value reappears or Z3 finds a counterexample to a printed definition in optional replay. |
| [SMT-LIB frontend](../tests/test_smt.py) | A malformed request produces a solver result instead of an error, a popped declaration remains visible, a local binding captures a definition, or a client needs to close stdin to get a reply. |

The CLI tests run scripts from files and pipes, replay printed definitions
in a new process, and compare 48 queries from one scoped history with 48
fresh processes. A 20,000-level formula tests both the reader and the
iterative term compiler. Negative cases check exit status, diagnostic
category and exact stdout, including earlier replies on late errors.

The small-word tests pin both inputs, combine the expected outputs into a
single formula, and demand SAT. They also demand UNSAT when **any** output
differs under the same inputs. Both checks matter. A translator that admits
too many assignments might still happen to return the expected witness.

The [projection tests](../tests/test_translation.py) place input pins
in the clauses **after** translation. This also checks rewrites that
might behave differently if the inputs were already fixed in the source.
The checker uses its own Boolean search. [Wide arithmetic and
assumptions](75-wide-assumptions.md) extends the checks to whole words
and runs a separate live session with nested scopes. Run
`make -C logic translation` to execute this suite. [Replaying the SAT calls](76-retained.md)
checks the clauses and assumptions actually submitted at each step,
including gate definitions left over from a longer query. The
[ground theory checks](78-ground-projection.md) enumerate functions
and array cells and compare the returned tables with the allowed
interpretations.

The wide tests distinguish circuit coverage from model evaluation.
Every pair checks the product, quotients, remainders and modulus through
`get-value`. Their quadratic circuits are also asserted at widths through
65 and on selected 129-bit inputs. Product overflow uses double-width
circuits and is asserted through width 33 and on selected 65-bit inputs.
The [divider regression](../tests/test_logic.c) additionally counts SAT
variables to check that quotient and remainder share one divider.

## Optional comparison with other solvers

Use a separate Python environment with a matching Z3 executable on its
path. The following versions reproduce the local comparison. Availability
of binary packages varies by platform.

```sh
python3 -m venv logic/build/references
. logic/build/references/bin/activate
python -m pip install z3-solver==5.5.0.0 cvc5==1.5.0
make -C logic test
python logic/tests/references.py
deactivate
```

The [reference test](../tests/references.py) runs the
[SMT-LIB example](../examples/overflow.smt2) through BSAT Logic, Z3 and cvc5. It keeps
the original script at width eight and substitutes matching widths and
literals for the other cases. All three solvers must find the maximum input,
produce zero after increment, and report UNSAT after that input is
excluded. The native test asks the related stronger question of whether
the two predicates can disagree in either direction. Both paths compare
against the same mathematical prediction.

The same script checks the [scope example](../examples/scopes.smt2) and
two sets of 256 deterministic generated queries. Seed 782 preserves the
original cases. Seed 783 adds nested arithmetic, shifts, exceptional
inputs and overflow predicates. Each solver
reads the same expressions and answers inside each push/pop scope.
We compare the statuses directly. The generated cases can have many
models, so matching a particular solver's choice of values would be
too restrictive. These checks provide no measurement of general speed.

## Initial record

On 2026-12-22 the SAT checkout was `2cd7eda` (tag
`competition-baseline-aa772dee`, ABI 1). Local tests used macOS on arm64
and Apple Clang 21.0.0. Optimized and sanitizer runs passed, as did the
12,000-query BSAT embedding test. The reference checks passed with Python
3.9.6, Z3 5.5.0 and cvc5 1.5.0. The overflow suite covers widths 1
through 64 and 12 additional widths up to 513. All three frontends
agreed with the Python oracle on the 196 word pairs, with each other
on the scoped example and on all 512 generated answers
(385 SAT and 127 UNSAT). A [separate Linux comparison](09-benchmarks.md)
exercises unmodified public scripts. General SMT-LIB conformance,
performance on held-out families and end-to-end proof checking remain open.
For a proposed controlled evaluation see [the benchmark plan](../PLAN.md#how-we-will-judge-competitiveness).

## Try it

A new optimization replaces `x + 1 < x` with false because addition
increases integers. Would the SAT witness checker catch it?

**Answer.** The optimized question would be UNSAT, so the witness checker
would never run. The overflow regression would fail because the expected
SAT witness disappears. This illustrates why we need tests for missing
solutions as well as checks on the solutions we receive.

[Previous](03-theories.md) · [Contents](README.md) · [Next, SMT-LIB sessions](05-sessions.md)
