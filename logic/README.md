# BSAT Logic

**Can adding one make a number smaller?** For an eight-bit unsigned counter,
yes. This experimental C11 library and CLI let you pose the question, inspect how it
becomes a SAT problem, and read back the counterexample. The current
frontend handles the 43 word operations in our quantifier-free fixed-size
bit-vector (QF_BV) inventory. Full script conformance remains open.

[Learn SMT](docs/README.md) · [Operator coverage](docs/operators.md) · [Command audit](docs/commands.md) · [Read the plan](PLAN.md) ·
[Browse the C interface](include/bsat_logic.h) · [Reproduce the checks](docs/04-validation.md)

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
reach the search limit.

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
| Sessions | Declarations, definitions, simultaneous `let`, named assertions, scopes, temporary assumptions, resets, `get-model` and `get-value` for all supported ground sorts. |
| Sorts | Bool and multiword bit-vectors. Widths must fit in a positive C `unsigned`. Memory and SAT representation limits apply. No implicit coercion. |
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
| [test_theories.py](tests/test_theories.py) | Seeded grammar tests, small finite oracles and optional native comparisons with Z3 |
| [Benchmarks](benchmarks/) | Pinned development and holdout inputs, reference tools, resource limits and report checks |
| [test_smt.py](tests/test_smt.py) and [references.py](tests/references.py) | CLI regressions and optional independent solver comparisons |
| [test_logic.c](tests/test_logic.c) and [test_backend.c](tests/test_backend.c) | Semantic checks and simulated backend failures |
| [wide_cases.py](tests/wide_cases.py) | Independent Python arithmetic and cross-solver queries |

The build places the Logic archive and programs under `logic/build/`.
The SAT library variants use `logic` and `logic-san` as their build modes in
`competition/c/`. The competition executable and its release mode stay separate.
