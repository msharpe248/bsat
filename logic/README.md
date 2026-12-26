# BSAT Logic

**Can adding one make a number smaller?** For an eight-bit unsigned counter,
yes. This experimental C11 library and CLI let you pose the question, inspect how it
becomes a SAT problem, and read back the counterexample. The current
frontend handles the 43 word operations in our quantifier-free fixed-size
bit-vector (QF_BV) inventory. Full script conformance remains open.

[Current SMT coverage](docs/coverage.md) · [Learn SMT](docs/README.md) · [Operator coverage](docs/operators.md) · [Command audit](docs/commands.md) · [Read the plan](PLAN.md) ·
[Native difference arithmetic](docs/99-difference.md) · [Browse the C interface](include/bsat_logic.h) · [Reproduce the checks](docs/04-validation.md)

The [new arithmetic comparison](docs/98-word-evaluation.md) reports 120 generated cases on two Linux hosts.
The [benchmark lesson](docs/09-benchmarks.md) follows 27 public scripts
through parsing and translation. A [paired study](docs/11-simplification.md)
adds 256 generated cases, checks models and compares two Linux machines.
The [higher-level examples](docs/12-reductions.md) use a Python reference
API to reduce functions, arrays and time differences to QF_BV.
The CLI now accepts [ground functions and word arrays](docs/13-ground.md)
directly. The [512-script study](docs/14-external.md) includes independent
model and proof checks and a comparison of 3,000-query sessions.
[The follow-up](docs/16-rewrites.md) covers constant-array input, smaller
theory encodings and 510 matches with simplification on that same development set.
[The holdout study](docs/17-holdout.md) measures how those improvements
transfer to independently selected SMT-LIB problems on two Linux hosts.
[The regression study](docs/18-regressions.md) isolates the costs of
gate simplification and explains 13 additional matches on a targeted
98-case subset. This subset is now development data.
[Sharing shift circuits](docs/19-slices.md) raises the simplified result
from 46 to 69 matches on both hosts. [The memory study](docs/20-memory.md)
tracks six allocation failures during submission and search.
[The carry and comparison study](docs/21-carries.md) revisits the three
repeatable losses and checks how the changes affect all 148 problems
in their families. [Making a wide circuit fit](docs/22-memory.md)
brings all six memory cases within 1 GiB in simplified mode. One new
checked model takes the targeted result to 73 of 98. Five cases still
reach the search limit. [Recognizing ripple-carry circuits](docs/23-ripple.md)
solves ten more arithmetic cases. The one-second results were 80 and
82 of 98, with no repeatable losses in alternating reruns.
[Packed products and division](docs/24-packed.md) completes all 39
log-slicing cases. The new comparison reached 89 of 98 on both hosts.
[Tracing top-bit tests](docs/25-top-bit.md) shows how the same rewrites
help smaller unrolled shift programs. [Rounding up and finding bitwise
extrema](docs/26-extrema.md) adds three checked results, reaching 92
of 98 on both hosts. [Comparing four solvers](docs/27-comparison.md)
shows where BSAT leads on the retired sample and where Bitwuzla
still wins. [Interval scans and shift loops](docs/28-interval-scans.md)
raise the targeted score to 93. [Guarded reads and shift witnesses](docs/29-guarded-shifts.md)
reduce memory on the two largest shifts and recover 11 common cases
outside that set. The [Booth multiplier exercise](docs/30-booth.md)
checks all 65,536 input pairs independently. [Splitting shift counts](docs/31-shift-sweeps.md)
and [tracking column weights](docs/32-weighted-columns.md) complete
the targeted set on both Linux hosts. At that stage the one-second
results reached 565 and 576 matches out of 1,024.
[Scaled arithmetic](docs/33-scaled-arithmetic.md) improves a later
paired run of 118 floating-point programs encoded as bit-vectors from
27 to 39 and 33 to 42. [Trying guarded assignments](docs/34-guarded-models.md)
solves all 11 satisfiable Newton scripts before SAT search. The full
one-second comparison reached 585 and 598 matches against Bitwuzla's
507 and 523. Outside the 98 targeted cases the lead was 15 and 14.
These are development results. The [timed model pilot](docs/35-timed-models.md)
replayed all 107 SAT responses across five configurations on macOS.
In the [second Linux evaluation](docs/36-release-check.md) simplified BSAT
matched 25 and 23 of 205 trials against Bitwuzla's 35 and 45, missing
the release threshold on both hosts. Simplification remains opt-in.
After retiring that sample, [direct mask constraints and checked model
proposals](docs/37-disjoint-masks.md) recovered 11 of the 20 Bouvier
inputs on both hosts. The [mask bound](docs/38-mask-bound.md) then
solved the remaining nine. On the older 1,024-case development sample,
including timed SAT model production, simplified BSAT matched 583 and
599 cases against Bitwuzla's 503 and 524.
[Word-level simplification](docs/39-word-choices.md) recovered eleven
shared misses on both hosts. [Product bounds and interval minima](docs/40-product-bounds.md)
then recovered all five Brummayer targets. [Control bits and guarded
counters](docs/41-control-bits.md) recovered six more. [Narrower division
and arithmetic shifts](docs/42-widened-loops.md) brought the total to
629 and 640 matches against Bitwuzla's 501 and 521 on that same
development sample. [Guarded products and carry selection](docs/43-guarded-products.md)
raised that to 631 and 641 against 501 and 520. Both hosts kept all 124
earlier targets and added the Buchwald and FFT cases.
[Search policies](docs/44-search-policies.md) brought VS3 and sine
under one second on both hosts and retained all 126 earlier targets.
Simplified BSAT reached 634 and 642 matches against Bitwuzla’s 502
and 522. [Guarded counts and overlapping windows](docs/45-counter-pairs.md)
then raised the score to 641 and 650 against 500 and 522, retaining
every previous match and bringing the tracked total to 130. These are
development results on inputs used for tuning. A separate
[source-level check](docs/46-shift-obligations.md) confirmed the
five outstanding logical shift results. The [PicoRV32 register check](docs/47-watched-register.md)
also passed for all 32 addresses, with independent source checks and
one verified SAT proof per address.

On [42 fresh inputs from three projects](docs/48-third-evaluation.md),
simplified BSAT solved 34 on ai01 and 33 on ai02 in each of five rounds.
Bitwuzla solved all 42 every time. All BSAT misses were Calysto timeouts.
The candidate missed both performance thresholds on both hosts, so
`--simplify` remains opt-in. This sample is now reserved for development.

[Direct equations](docs/49-named-equations.md) reduced the Calysto
clause count by 38.4%. In three development rounds on the same 42
inputs, simplified BSAT improved from 102 to 126 matches on ai01 and
from 99 to 121 on ai02. Bitwuzla reached 126 on both with lower time
and memory use. All 130 earlier regression targets still passed.

[Input ordering](docs/50-input-order.md) recovered the final two Calysto
cases. In six rounds on the retired sample both updated BSAT and Bitwuzla
solved 252 of 252 trials per host. BSAT averaged 72 and 85 ms against
Bitwuzla's 56 ms, with peak memory around 210 and 146 MiB respectively.

[Batch loading](docs/51-watch-storage.md) reduced BSAT peak memory to
183 MiB and mean time to 63 and 70 ms in the same comparison. Bitwuzla
still averaged 56 ms at 146 MiB. Both solved all 252 trials per host.

[Compact watch lists and checkpoints](docs/52-watch-growth.md) reduced
peak memory during a forced rebuild from 302 to 286 MiB. Checkpoint CPU
time fell by 10% on ai01 and 9% on ai02. Ordinary one-shot queries
still peaked at 183 MiB and averaged slightly longer. All 130 tracked
cases passed on both hosts, with two other ai02 queries timing out.

[Clause storage and ownership](docs/53-clause-lifetime.md) brought
the one-shot peak down to 160 MiB and the forced-checkpoint peak to
280 MiB. In six rounds on the same 42 inputs, BSAT averaged 61.8 and
68.1 ms against Bitwuzla's 55.6 and 55.8 ms. Both solvers matched all
252 trials on each host.

[Variable reservation](docs/54-variable-capacity.md) reduced the peak
to 142 MiB, compared with 146 MiB for Bitwuzla on these inputs. BSAT
averaged 58.5 and 63.5 ms against Bitwuzla's 55.5 and 55.3 ms. Both
solvers again matched every trial. The forced-checkpoint peak fell
to about 251 MiB.

[Reusing batch validation](docs/55-clause-import.md) brought the mean
down to 48.6 ms on ai01 and 59.7 ms on ai02. Bitwuzla averaged 55.6
and 54.8 ms respectively. Both matched all 252 trials per host, with
peak RSS around 142 MiB for BSAT and 146 MiB for Bitwuzla.

[Direct watch replay](docs/56-watch-replay.md) reduced checkpoint
time on 19 of 20 Calysto queries per host. [Two unit scans](docs/57-unit-scans.md)
then detected seven contradictions before SAT setup. Across the 42
development inputs BSAT averaged 38.6 and 44.8 ms against Bitwuzla's
54.8 and 55.0 ms, with peak RSS around 127 and 146 MiB respectively.
Both matched all 252 trials per host. The remaining 13 Calysto queries
cost BSAT an extra 3.5 and 1.8 ms on average.

The [fourth evaluation](docs/58-fourth-evaluation.md) added 19 public
utility queries and 40 generated circuit checks. Every solver matched
295 of 295 trials per host. Simplified BSAT led on the utility queries
but missed the overall timing target on both hosts. It remains opt-in.

[Priority chains](docs/59-priority-chains.md) cut the 20 arbiters from
121,656 to 22,322 clauses. In development runs across all 59 queries,
BSAT improved from 10.90 to 6.65 ms on ai01 and 11.72 to 6.79 ms on
ai02. Bitwuzla averaged 3.96 and 4.49 ms. Gray-code counters accounted for
most of that gap.

[Gray transitions](docs/60-gray-transitions.md) now preserve the fact
that exactly one bit changes, including at wraparound. On those same
59 development cases simplified BSAT averaged 1.89 and 2.17 ms against
Bitwuzla's 4.00 and 4.60 ms. All 130 tracked cases passed. The older
42-query sample slowed slightly. The original evaluation still stands
and simplification remains opt-in.

The [fifth evaluation](docs/61-fifth-evaluation.md) used two public
test suites with 29 queries. Simplified BSAT matched 100 of 145 trials
per host. Nine scripts used labels referring to enclosing let bindings.
The [updated frontend](docs/62-let-labels.md) accepts closed labels
inside a let and offers `--expand-let-names` for those legacy inputs.
With that option all 174 development trials per host passed.
[Wide division](docs/63-wide-division.md) reduced mean time on the
same 29 queries from 17.74 and 21.97 ms to 3.25 and 3.86 ms, against
4.03 and 4.48 ms for Bitwuzla. Peak BSAT memory fell from about 180
to 40 MiB. [Required shift counts](docs/64-forced-shifts.md) then
exposed a contradiction before the remaining expensive division
circuit was built. The follow-up averaged 1.93 and 2.26 ms with
peak RSS near 8 MiB. The sample is retired and both options remain
opt-in.

## Run the first example

From the repository root with GNU Make, a C11 compiler and an archiver on
macOS or Linux, run the following commands. The build makes its own variant
of the [BSAT shared library](../competition/c/include/bsat.h). The command-line
tests use Python 3.9 or later and its standard library. The solver itself requires no Python.

```sh
make -C logic -j4
logic/build/release/bsat-smt logic/examples/overflow.smt2
```

```text
sat
((x #b11111111) ((bvadd x #x01) #b00000000))
unsat
```

The first answer gives the input 255 and the sum zero in binary. The
second excludes 255 and finds no solution. Omit the filename to read
commands from stdin. See [the SMT-LIB lesson](docs/05-sessions.md) for
the supported language, scope rules, model queries and error messages.

For portable scripts, set production options before `set-logic`.
Use `logic/build/release/bsat-smt --strict-order logic/examples/command-order.smt2`
to check [command order and option timing](docs/73-command-order.md).
The default mode still accepts scripts that omit logic selection or
enable model output immediately afterward.

When a command fails, BSAT sends an `(error "...")` reply on stdout,
writes a location and reason to stderr and exits with status 1.
[Output channels](docs/72-channels.md) can change during a session.
Pass `--output-dir DIR` with a dedicated directory to let scripts
append to files there. File selection is disabled by default.

For a wider calculation, run
`logic/build/release/bsat-smt logic/examples/carry.smt2`.
[Keeping the carry](docs/06-wide-words.md) shows how to preserve the
extra bit when incrementing a full 64-bit register.

Two [arithmetic](docs/07-signed-arithmetic.md) and
[division](docs/08-division.md) examples ask the solver to find an
unknown shift distance and a signed dividend.

```sh
logic/build/release/bsat-smt logic/examples/shift.smt2
logic/build/release/bsat-smt logic/examples/division.smt2
```

Run `make -C logic translation` to check the translation and live queries.
The [projection tests](docs/74-projection.md) pin inputs in the exported
clauses and check them independently of BSAT search. The
[independent checker](docs/85-boolean-check.md) reads one Boolean
or [bit-vector query](docs/86-word-check.md) and its DIMACS export.
It compares the two functions using decision diagrams and reports
a differing input on a mismatch. The word fragment includes bitwise
logic, slices, concatenation, equality, conditional selection,
[signed and unsigned comparisons and extensions](docs/87-order-check.md),
[modular addition, subtraction and negation](docs/88-carry-check.md),
[their overflow predicates](docs/89-overflow-check.md),
[all three shifts](docs/90-shift-check.md),
[rotations and repetition](docs/91-rotate-check.md),
[products](docs/92-product-check.md), [unsigned](docs/93-unsigned-check.md)
and [signed division](docs/94-signed-check.md), including overflow.
This covers the vocabulary of all 43 word operators. Diagram limits
still apply. The [session checker](docs/95-session-check.md) also
supports [small function and array tables](docs/96-table-check.md).
For a single UNSAT query, the [proof driver](docs/97-proof-chain.md)
compares the checked export with the exact certificate CNF.
The [wide arithmetic and session tests](docs/75-wide-assumptions.md) also
exercise a retained solver with temporary assumptions and nested scopes.
The [backend trace](docs/76-retained.md) reconstructs each SAT query from
the clauses accepted on that handle. The [cancellation tests](docs/77-cancellation.md)
check the last model and the next query after an interruption. Add
`--stress` to the Python test for 45 nested shift queries, 2,048 additional
Boolean queries and a sweep of the division example's clause submission polls.
The [ground theory tests](docs/78-ground-projection.md) compare small
function and array problems with exhaustive table enumeration and
validate model values after each satisfiable query.
The [abstract sort tests](docs/79-partitions.md) enumerate equality
patterns and check that inspecting new function calls preserves the
model. Add `--stress` to test every label bit and `--z3` to replay the
model definitions with Z3. The [mixed function tests](docs/80-word-lookup.md)
combine word arithmetic, abstract values and conditional arguments.
They check the highest address bit at widths through 257 bits.
The [memory tests](docs/81-item-memory.md) combine functions and arrays
to check aliasing, indirect reads and scoped updates. The
[partial memory tests](docs/82-sparse-memory.md) enumerate possible
contents of unread cells and check whether a single write can make
two arrays equal. They repeat the sessions without model requests
to check the next answer and solver reuse. The
[scoped explanation tests](docs/83-reused-names.md) replay the
selected assertions and assumptions when a name changes meaning
after a pop. The optional [reference suite](tests/references.py)
checks the memory sessions and explanation replays with cvc5.
The [recovery tests](docs/84-recovery.md) retry queries after a
translation limit and check that an interrupted attempt to shorten
a core preserves the proven conflict.

```sh
logic/build/release/bsat-smt --strict-order --incremental --simplify logic/examples/wide-assumptions.smt2
```

### Compare the C API

```sh
make -C logic -j4 demo
make -C logic test
logic/build/release/overflow --dimacs > logic/build/release/overflow.cnf
```

The [example](examples/overflow.c) checks two queries and prints

```text
sat   x = 255, x + 1 = 0
unsat when x != 255
```

Here is the first query in C. The complete example checks the result, reads
both values and destroys the context.

```c
bl_context *ctx = bl_create();
bl_expr x = bl_bv_var(ctx, "x", 8);
bl_expr next = bl_bvadd(ctx, x, bl_bv(ctx, 8, 1));
bl_expr wraps = bl_bvult(ctx, next, x);
bl_result result = bl_check(ctx, wraps);
```

The second query asks for `wraps AND x != 255`. Each call to `bl_check`
supplies the entire query. Compare the equivalent
[SMT-LIB script](examples/overflow.smt2), where
assertions accumulate. See [the walkthrough](docs/02-bit-blasting.md)
for the exact clauses and the distinction between the two interfaces.

## Current contract

| Feature | Implemented in this prototype |
|---|---|
| Input | C API and a [subset of SMT-LIB](docs/05-sessions.md#supported-input). One context owns immutable, shared expressions. |
| Sessions | Declarations, definitions, [separate sort and term namespaces](docs/71-namespaces.md), simultaneous `let`, [labels in assertions](docs/65-inline-labels.md), [definitions and assumptions](docs/66-command-labels.md), [model requests](docs/67-model-labels.md), [Boolean assignments](docs/68-assignments.md), [active assertions and UNSAT explanations](docs/69-assertions.md), [solver information and acknowledgements](docs/70-solver-info.md), [optional let expansion in assertions](docs/62-let-labels.md), scopes, temporary assumptions, resets, `get-model` and `get-value` for all supported ground sorts. |
| Sorts | Bool and multiword bit-vectors. Widths must fit in a positive C `unsigned`. Memory and SAT representation limits apply. No implicit coercion. |
| Separate arithmetic executable | [bsat-difference](docs/99-difference.md) handles conjunctions of integer or real difference bounds. Build with `make -C logic/arithmetic test`. |
| Native CLI theories | [Ground fragments](docs/13-ground.md) of QF_UF, QF_UFBV, QF_ABV and QF_AUFBV. Abstract sorts, function applications, constant arrays, reads, writes, conditional arrays and extensional equality. [Inspect a reconstructed model](docs/15-models.md). |
| Boolean operators | `bl_not`, `bl_and`, `bl_or`, `bl_xor`, `bl_implies`. Binary except for negation. |
| Both sorts | Variables, constants, same-sort equality and if-then-else with Boolean condition and matching branches. |
| Bit-vectors | Modular arithmetic, signed and unsigned order, division, remainders, modulus, overflow tests, shifts, bitwise logic, concatenation, extraction, repetition, extension and rotation. See [operator coverage](docs/operators.md). |
| Queries | One Boolean root per check. Fresh solves by default. Optional `--incremental` reuses matching SAT clause prefixes. `--simplify` enables rewrites. |
| Results | SAT with replayed reachable terms, UNSAT from BSAT, UNKNOWN or ERROR. Optional [binary DRAT export and independent checking](docs/10-assurance.md). |
| Resource controls | `--max-wires`, `--sat-ms`, `--profile`. C callers can also set a variable ceiling and cooperative cancellation callback. |

Still planned are a full conformance audit, checked translation
and additional theories. There is no SMT competition score or stable Logic
ABI yet. See [the milestones and evaluation criteria](PLAN.md).

### C API ownership and errors

* Serialize access to a context. Keep terms within their creating context.
  Destroying it frees all its terms and the last model. Reuse a symbol name
  only at its original sort. Equality of handles indicates structural sharing.
  Use `bl_eq` to ask about equality of values.
* A failed constructor returns NULL. The first error sticks until destruction.
  Check `bl_error(ctx)` for the diagnostic. An invalid query or failed model
  replay returns `BL_ERROR`. Only `BL_UNSAT` asserts impossibility.
* `bl_value` reads a term reachable from the most recent `BL_SAT` query.
  A Boolean is returned as 0 or 1. Failure leaves the output untouched.
  A new check invalidates the model even on UNKNOWN. Constructing additional
  terms or successfully exporting DIMACS preserves it. An error disables it.
* Use `bl_bv_words` and `bl_value_words` for full-width [multiword
  values](docs/06-wide-words.md). Supply 64-bit limbs least significant
  first. `bl_bv` zero-extends a narrow input to the requested width.
  `bl_value` fails for any term wider than 64 bits without truncating it.
* `bl_dimacs` flushes the supplied stream. The caller must close it and
  discard partial output on failure.

### Where to change things

| Start here | Responsibility |
|---|---|
| [terms.c](src/terms.c) | Sort checks, symbol identity, structural sharing and memory ownership |
| [internal.h](src/internal.h) | Node, query and model layouts |
| [lower.c](src/lower.c) | Reachability, Boolean gates, bit-blasting and DIMACS output |
| [solve.c](src/solve.c) | The only production caller of the public BSAT API, plus source-level evaluation |
| [SMT-LIB frontend](src/smt/) | Command reader, symbol table, term compilation and session state |
| [theory.c](src/smt/theory.c) | Abstract sorts, ground congruence, array witnesses and scoped observations |
| [model.c](src/smt/model.c) | Complete function tables, array defaults, new reads and value queries |
| [test_models.py](tests/test_models.py) | Recheck printed definitions in Z3 and test lifetime across scopes |
| [test_conflicts.py](tests/test_conflicts.py) | Independent conflicts, scoped names and replay of referenced definitions |
| [test_recovery.py](tests/test_recovery.py) | Interrupted translations, explanation lifetimes and independent replay after a retry |
| [test_theories.py](tests/test_theories.py) | Seeded grammar tests, small finite oracles and optional native comparisons with Z3 |
| [Benchmarks](benchmarks/) | Pinned development and holdout inputs, reference tools, resource limits and report checks |
| [test_smt.py](tests/test_smt.py) and [references.py](tests/references.py) | CLI regressions and optional independent solver comparisons |
| [test_logic.c](tests/test_logic.c) and [test_backend.c](tests/test_backend.c) | Semantic checks and simulated backend failures |
| [check_boolean.py](tests/check_boolean.py) and [test_boolean.py](tests/test_boolean.py) | Standalone Boolean translation checker, input mapping and gate corruption tests |
| [test_word_check.py](tests/test_word_check.py) | Independent word interpretation, limb boundaries, type checks and altered input ranges |
| [test_order_check.py](tests/test_order_check.py) | Signedness, strictness, width extension and independent replay of counterexamples |
| [test_arithmetic_check.py](tests/test_arithmetic_check.py) | Modular arithmetic, wraparound, carry and borrow across 64-bit boundaries, and replay of lost high bits |
| [test_overflow_check.py](tests/test_overflow_check.py) | Five overflow predicates, signed and unsigned limits, and equivalence with tests at the original width |
| [test_shift_check.py](tests/test_shift_check.py) | Symbolic distances, fixed shifts through 257 bits, sign fill, and replay of masked counts |
| [test_rotate_check.py](tests/test_rotate_check.py) | Rotation direction, long decimal indices, repeated slices and checks for missing or misaligned copies |
| [test_product_division.py](tests/test_product_division.py) | Exhaustive small products, quotients, residues and overflow, plus selected wide operands |
| [test_session_check.py](tests/test_session_check.py) | Scoped definitions, finite table projection and stale query controls |
| [check_chain.py](tests/check_chain.py) | Check translated clauses against the exact CNF in a DRAT certificate run |
| [test_translation.py](tests/test_translation.py) | Independent checks of exported clauses, wide arithmetic and live sessions |
| [backend_trace.py](tests/backend_trace.py) | Replay accepted SAT clauses and check assumptions, gate reuse, resets and cancellation |
| [theory_projection.py](tests/theory_projection.py) | Enumerate finite interpretations and check function and array values in live sessions |
| [abstract_projection.py](tests/abstract_projection.py) | Enumerate equality patterns by sort and validate function congruence and model values |
| [word_projection.py](tests/word_projection.py) | Combine arithmetic, conditional function arguments and abstract values across scopes |
| [memory_projection.py](tests/memory_projection.py) | Check two-cell memories with abstract addresses and decoders against independent tables |
| [sparse_projection.py](tests/sparse_projection.py) | Check whole models against all completions of partially observed four-cell arrays |
| [wide_cases.py](tests/wide_cases.py) | Independent Python arithmetic and cross-solver queries |

The build places the Logic archive and programs under `logic/build/`.
The SAT library variants use `logic` and `logic-san` as their build modes in
`competition/c/`. The competition executable and its release mode stay separate.
