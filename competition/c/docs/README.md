# C solver guides

Start with [build and run](../README.md) for a first solve. All shell commands
in these guides run from `competition/c` unless indicated otherwise.

| I want to… | Where to look |
|---|---|
| Choose flags or check a default | [CLI reference](../FEATURES.md) |
| Trace a formula from input to the start of search | [Preprocessing and inprocessing](PREPROCESSING.md) |
| Follow propagation, learning, restarts and parallel search | [CDCL search](SEARCH.md) |
| Check a model or certify an UNSAT query | [Answers and proofs](PROOFS.md) |
| Install the shared library or write a client | [Installation](../INSTALLING.md) and [API contract](../API_CONTRACT.md) |
| Change assumptions or reuse learned clauses | [Incremental solving and IPASIR](INCREMENTAL.md) |
| Set limits, checkpoint a journal or recover a worker | [Service operation](SERVICE.md) |
| Find a regression test or run the fuzzers | [Test coverage](../tests/FEATURE_COVERAGE.md) |
| Investigate the remaining Kissat gaps | [Conventional search profiles and results](CONVENTIONAL.md) |
| Compare GCC, Clang, LTO and PGO | [Linux compiler results](COMPILERS.md) |
| Compare solvers or interpret timing and memory | [Benchmarking](BENCHMARKING.md) |
| Build and verify the sequential competition package | [Competition entry](ENTRY.md) |
| Evaluate a build for deployment | [Release gates](../PRODUCTION_READINESS.md) |

## Reading the code

[main.c](../src/main.c) applies command-line defaults and dispatches input
formats and specialized queries. The library enters through
[bsat.c](../src/bsat.c) or [ipasir.c](../src/ipasir.c). Both paths reach
[solver.c](../src/solver.c). Start at `solve_internal_account_impl` for the
order of passes and `solver_inprocess` in [inprocess.c](../src/inprocess.c)
for the work done in each simplification round.

For an introduction to the algorithms, see the
[Python CDCL walkthrough](../../../docs/modern-cdcl.md).
