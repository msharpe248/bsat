# BSAT C solver

BSAT is a C11/POSIX conflict-driven clause learning (CDCL) solver. It runs
as a command-line program or a shared library with C, C++, IPASIR and
Python clients.

[Solver guides](docs/README.md) · [CLI flags](FEATURES.md) ·
[API contract](API_CONTRACT.md) · [Installation](INSTALLING.md) ·
[Release gates](PRODUCTION_READINESS.md)

## Build and Verify

From the repository root, use a C11/POSIX compiler and Make. The validation
scripts also require Python 3.

```sh
cd competition/c
make all test
python3 tests/validate.py --solver bin/bsat --cases 100
```

`make all test MODE=debug` enables ASan and UBSan. `MODE=diagnostic` adds
detailed counters. `make pgo` uses Clang profile-guided optimization and
runs `clean` first. The [Linux compiler comparison](docs/COMPILERS.md)
covers isolated GCC and Clang builds, CPU tuning, LTO and PGO.
See the [test index](tests/FEATURE_COVERAGE.md) for
external proof checks, fault injection, fuzzing and concurrency tests.

## Run

This formula forces variable 1 true. The solver prints `s SATISFIABLE` and
a model on `v` lines, then exits with status 10.

```sh
example=$(mktemp)
printf 'p cnf 2 2\n1 2 0\n1 -2 0\n' > "$example"
bin/bsat "$example"
```

DIMACS requires one `p cnf <variables> <clauses>` header, in-range literals,
an exact clause count and a zero terminator per clause. Clauses may span or
share lines. In XOR-CNF, write `x 1 2 3 0` with a separate `x` token.

| Task | Example |
|---|---|
| Limit a decision query to ten CPU seconds | `bin/bsat --time 10 input.cnf` |
| Try the [assignment profile](ai/README.md#assignment-searches) | `bin/bsat --profile assignment --stats input.cnf` |
| Try [column-based model search](docs/CONVENTIONAL.md#battleship-and-school-timetables) | `bin/bsat --profile group-cover --stats input.cnf` |
| Choose [conventional specialists](docs/CONVENTIONAL.md#automatic-specialist-selection) from the input | `bin/bsat --profile specialists --stats input.cnf` |
| Try [two placement orders](docs/CONVENTIONAL.md#second-placement-order) | `bin/bsat --profile packing-sweep --stats input.cnf` |
| Test [stall restarts](docs/CONVENTIONAL.md#restart-and-rounding-screen) | `bin/bsat --profile diversify --stats input.cnf` |
| Try [selective watch cleanup](docs/CONVENTIONAL.md) | `bin/bsat --profile watch-local --stats input.cnf` |
| Try [phase saving and watch profiles](ai/CLASSIC.md) | `bin/bsat --profile phase-transient --stats input.cnf` |
| Try [packing, timetable, witness or lean](ai/FOCUS.md) | `bin/bsat --profile witness --stats input.cnf` |
| Try [automatic specialist selection](ai/WALK.md) | `bin/bsat --profile router-rules --stats input.cnf` |
| Check [all model weights and rebuild instructions](ai/TRAINING.md) | `python3 -B ai/test_ai.py Tests.test_shipped_weights` |
| Run four parallel workers | `bin/bsat -j 4 input.cnf` |
| Write a binary DRAT proof | `bin/bsat --proof answer.drat --binary-proof input.cnf` |
| Write native LRAT | `bin/bsat --lrat answer.lrat input.cnf` |
| Solve weighted partial MaxSAT or pseudo-Boolean input | `bin/bsat problem.wcnf` or `bin/bsat problem.opb` |
| Enumerate projected models | `bin/bsat --models all --project 1,2,3 input.cnf` |
| Find forced literals or a minimal unsatisfiable subset | `bin/bsat --backbone input.cnf` or `bin/bsat --mus input.cnf` |

Exit codes are **10** for SAT, **20** for UNSAT, **30** for an optimum,
**0** for UNKNOWN and **1** for an error. Scripts must handle the nonzero
success codes explicitly. See [answers and proofs](docs/PROOFS.md) for
independent verification and supported combinations.

## How a solve works

The CLI tries bounded refutations and model searches on eligible formulas
before general simplification. The [preprocessing guide](docs/PREPROCESSING.md)
explains how matching, support search, walks, symmetry, parity and elimination
interact. [CDCL search](docs/SEARCH.md) alternates focused and stable modes,
with work-based simplification rounds during search. Use
[benchmarking](docs/BENCHMARKING.md) to compare configurations and interpret
`--accounting`.

## Embedding

Run `make shared embedding-test`. Include [bsat.h](include/bsat.h) for the
opaque ABI-v1 handle or [ipasir.h](include/ipasir.h) for IPASIR 1.0. The
internal `solver.h` layout can change. See [incremental solving](docs/INCREMENTAL.md)
for assumptions and reuse, and [service operation](docs/SERVICE.md) for
limits and recovery.

### Python bindings

With the repository's Python package installed and the shared library built,
the [ctypes wrapper](../../src/bsat/c_solver.py) supports both one-shot and
incremental queries.

```python
from bsat import CNFExpression, CSATSolver, solve_c

cnf = CNFExpression.parse("(x | y) & (~x | z) & (~y | ~z)")
model = solve_c(cnf)

with CSATSolver() as solver:
    solver.add_cnf(cnf)
    model = solver.solve()
```

See [binding tests](../../tests/test_c_solver.py) for failed assumptions,
native constraints, limits, statistics and certificate export.

Neural development is closed. The [experiment archive](ai/README.md)
documents the decision and preserves the optional profiles, weights and
reproduction instructions. The competition default requires no learned advice.
