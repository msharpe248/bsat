# How close is BSAT to a full SMT solver?

**Current assessment after [lesson 99](99-difference.md).** BSAT is a
working SMT solver for finite words and selected ground problems. Its
strongest area is quantifier-free bit-vectors. A general-purpose solver
for the range of problems accepted by Z3 or cvc5 remains a substantially
larger project.

Three questions are useful when judging progress.

1. **Can it express the problem?** The parser must accept the script
   and implement the intended sorts, functions and commands.
2. **Can it decide every problem in a stated fragment?** Within that
   fragment we want an exact algorithm and evidence for the translation,
   including cases where no solution exists.
3. **Can it compete?** Independent inputs, reference answers and
   reproducible resource limits are needed for each supported fragment.

The [SMT-LIB catalogue](https://smt-lib.org/logics.shtml) groups
problems into logics. A complete decision procedure is a meaningful
goal for specific decidable logics. Unrestricted quantified logic and
nonlinear integer arithmetic do not admit a decision procedure that
always terminates with the correct yes or no answer. See the
[theory lesson](03-theories.md) for the difference between an incomplete
search and a proof of impossibility.

## What works today?

BSAT implements all 43 word operations in the [inventory](operators.md).
The independent checker can compare a single source query with its
exported clauses for **all 43 operations**. That count measures
the vocabulary available for symbolic translation checks. It says
nothing about solve times or the completeness of other theories.
The [session checker](95-session-check.md) also supports a restricted
script language with [finite functions and arrays](96-table-check.md).
It can run out of decision diagram space, especially for multiplication
and division. The [proof driver](97-proof-chain.md) connects a single
verified translation to the exact CNF checked by DRAT-trim.

| Area | Working implementation | Open work |
|---|---|---|
| Boolean logic and fixed-width words, QF_BV | The [43 inventoried word operators and predicates](operators.md), multiword constants, signed and unsigned arithmetic, division, overflow, shifts, extraction and concatenation. The solver translates formulas to SAT and reconstructs values. | Audit all well-sorted input forms and corner cases against a pinned revision. Widths must fit C `unsigned`. Integer conversions require the integer theory. |
| Uninterpreted functions, QF_UF and QF_UFBV | [Ground calls](13-ground.md), abstract sorts, equality, congruence and reconstructed function tables. Ground means no quantified variables. | Broader sort and definition support, model round trips for abstract values, scalability tests on independent inputs. |
| Arrays, QF_ABV and QF_AUFBV | Word addresses and word cells, reads, updates, conditional arrays, equality, and combinations with scalar function calls. | Nested arrays and array arguments or results of declared functions are unsupported. The eager encoding can grow substantially as observations accumulate. |
| Sessions | Interactive commands, scopes, [separate sort and term names](71-namespaces.md), temporary assumptions, definitions, model queries, [named Boolean assignments](68-assignments.md), [active assertions](69-assertions.md), [solver information](70-solver-info.md), [error replies and output channels](72-channels.md) and [optional strict command ordering](73-command-order.md). | Model inspection after UNKNOWN, remaining option support and independent conformance testing. |
| Evidence | SAT witness replay, [small exhaustive translation checks](74-projection.md), [independent Boolean translation checker](85-boolean-check.md), [word mapping, bitwise logic, slices and equality](86-word-check.md), [signed and unsigned order and extension](87-order-check.md), [modular addition, subtraction and negation](88-carry-check.md), [their five overflow predicates](89-overflow-check.md), [all three shifts](90-shift-check.md), [rotations and repetition](91-rotate-check.md), [wide arithmetic and live assumption checks](75-wide-assumptions.md), [replay of submitted clauses](76-retained.md), [interrupted submissions and retries](77-cancellation.md), [finite function and array projections](78-ground-projection.md), [abstract equality patterns and model replay](79-partitions.md), [mixed word and function checks](80-word-lookup.md), [arrays with abstract address and decoding functions](81-item-memory.md), [partial memories and witness checks](82-sparse-memory.md), external model checks, [joint UNSAT cores and assumption subsets](69-assertions.md), [reused names and referenced definitions](83-reused-names.md), [explanation recovery after interruption](84-recovery.md) and independently checked [Boolean DRAT proofs](10-assurance.md) on selected inputs. | Extend explanation replay to larger domains and check recovery under SAT search timeouts. Extend symbolic checks to abstract sorts, larger tables, labels and retained backend traces. Add SMT-level proof responses and independent checking. |
| Arithmetic over mathematical integers and reals | The separate [native difference solver](99-difference.md) supports conjunctions of rational or integer difference bounds and exact model values. The [Python reference](12-reductions.md) reduces integer bounds to words. | General Boolean combinations, arbitrary precision, linear arithmetic and theory combination are open. |
| Other theories | Some benchmarks encode higher-level computations using bit-vectors supplied as input. | Native floating point, strings, datatypes, recursive definitions, nonlinear arithmetic and quantifier reasoning remain outside the implemented scope. |

The public C expression interface currently exposes Boolean and
bit-vector terms. The native SMT-LIB CLI provides the additional
ground theories. A word addition wraps at its chosen width. Replacing
unbounded integers with arbitrary-width words without a proven bound
can change the answer. For instance, a maximal four-bit x satisfies
`x + 1 = 0`, whereas no nonnegative mathematical integer does.

## How much of the command language?

The [command audit](commands.md) and [executable inventory](../examples/command-inventory.smt2)
cover at least one form of **26 of the 32 command names** in
[SMT-LIB 2.7, figure 3.7](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=51).
The [test](../tests/test_command_inventory.py) verifies the example replies
and rejection of six missing names. The [ordering tests](../tests/test_order.py)
exercise all 26 recognized commands in four execution modes. Several recognized forms have
restrictions. For example, file output requires a dedicated directory and
parameterized definitions cannot contain native theory operations.

The six missing commands cover datatype declarations, sort parameters,
recursive definitions and proofs. Counting commands
does not measure how much solver engineering remains. Adding exact
integer arithmetic requires far more work than adding a query command.

## What would justify a release?

The [roadmap](../PLAN.md#dependency-order-and-exit-criteria) is deliberately
organized by fragment. Steps 0–2 have working implementations. Step 3
has the word inventory in place. Steps 4 and 5 have substantial test
and benchmark infrastructure. Step 6 has working ground fragments.
Step 7 has a standalone native engine for a narrow arithmetic fragment.

1. **Finish the first QF_BV release.** Close the remaining language
   and session gaps for the chosen scope. Extend failure and recovery
   tests. Verify the SAT translation independently and publish a
   precise statement of supported syntax, options and evidence.
2. **Measure on fresh inputs.** The [120-case evaluation](98-word-evaluation.md)
   covers generated arithmetic. The [competition regressions](74-projection.md#competition-regressions)
   use retired data. The [proposed release gate](../PLAN.md#how-we-will-judge-competitiveness)
   calls for at least 95% of the fixed reference's solve count and at
   most 110% of its mean PAR-2 on each Linux host, with no known wrong
   answers. PAR-2 charges twice the time limit for a timeout. Freeze a
   new disjoint evaluation set before running the comparison.
3. **Qualify the ground theories separately.** Test function and array
   models, witnesses and explanations on representative workloads.
   Passing a bit-vector benchmark provides little evidence about these.
4. **Grow the native theory portfolio.** Extend the initial difference
   solver toward exact linear arithmetic. Introduce explicit theory explanations
   and backtracking as needed. Define the intended fragments and
   failure behavior for each subsequent theory.

No official SMT competition result is claimed. SAT competition results
for the underlying engine concern a different input language.
