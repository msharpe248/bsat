# BSAT C Solver

BSAT is a C11/POSIX CDCL SAT solver with a tick-budgeted inprocessing engine,
dynamic GF(2) Gaussian elimination, exact syntactic symmetry breaking,
multi-core clause-sharing portfolio solving, DRAT proof logging, and an opaque
ABI-v1 C/C++ embedding library (plus IPASIR 1.0).

It is built to be competitive and to be learned from. The Python package in
[`src/bsat/`](../../src/bsat/) teaches the algorithms in their simplest form;
this solver shows what they become when engineered for performance, and
[`docs/`](docs/) records the experiments behind each design decision, including
the ones that were rejected.

Start with [PRODUCTION_READINESS.md](PRODUCTION_READINESS.md) for the
capability matrix and release gates, [FEATURES.md](FEATURES.md) for the full
option and default reference, and [API_CONTRACT.md](API_CONTRACT.md) for
embedding rules.

---

## Build and Verify

Requires a C11/POSIX compiler, `make`, and Python 3 for validation and
benchmarking.

```sh
cd competition/c
make all test                                            # Release build + 77 unit tests
make all test MODE=debug                                 # Debug build (ASan + UBSan)
make all test MODE=diagnostic                            # Build with opt-in detailed search counters
make shared                                              # Build libbsat shared library (also used by Python bsat.solve_c)
make pgo                                                 # Profile-guided optimization (macOS/Clang; runs `clean` first)
python3 tests/validate.py --solver bin/bsat --cases 200  # Independent oracle, model & RUP check
```

Build artifacts are separated by mode (`release`, `debug`, `diagnostic`, `tsan`,
`profile`). Additional verification targets:
- `make fault-test` / `make recovery-fault-test`: deterministic OOM allocation-failure testing
- `make embedding-test soak-test package-test`: ABI v1 shared library, soak, and staged install checks
- `make MODE=tsan embedding-test soak-test`: ThreadSanitizer check for concurrent library handles
- `make MODE=tsan bin/tests/tsan/test_gauss_and_amo && ./bin/tests/tsan/test_gauss_and_amo`: ThreadSanitizer check for `-j N` portfolio solving

See [tests/FEATURE_COVERAGE.md](tests/FEATURE_COVERAGE.md) for the test
coverage index.

---

## Run

```sh
./bin/bsat input.cnf                          # Default one-shot solve (DIMACS CNF or XOR-CNF)
./bin/bsat -j 4 input.cnf                     # 4-thread clause-sharing portfolio
./bin/bsat --proof proof.drat input.cnf       # Text DRAT proof
./bin/bsat --binary-proof --proof p.drat in.cnf
./bin/bsat --lrat proof.lrat input.cnf        # Native linearly checkable text LRAT proof
./bin/bsat --lrat p.blrat --binary-lrat in.cnf # Native binary LRAT proof
./bin/bsat problem.wcnf                       # Core-guided Weighted Partial MaxSAT (RC2/OLL)
./bin/bsat problem.opb                        # Pseudo-Boolean decision or optimization (.opb)
./bin/bsat --models all --project 1,2,3 in.cnf # AllSAT / projected model enumeration
./bin/bsat --backbone in.cnf                  # Exact global backbone literals
./bin/bsat --mus in.cnf                       # Minimal Unsatisfiable Subset (MUS)
./bin/bsat --cover-walk 500000 input.cnf     # Include shorter positive cover clauses
/path/to/drat-trim input.cnf proof.drat
```

**Exit codes**: `10` SAT, `20` UNSAT, `30` optimum found (`.wcnf`, or `.opb`
with an objective), `0` UNKNOWN / resource limit, `1` input, I/O, or internal
error. Every returned SAT model is verified against the
retained original input before returning.

**Conditional support search.** With root assignments and many binary
exclusions, the CLI can try a bounded refutation before CDCL. It looks
for clauses where a true guard requires one of several positive choices.
The default is 60 million nodes. Use `--support-budget 0` to disable it.
A budget limit or a surviving branch returns control to CDCL. The pass
cannot report SAT. It uses the same query restrictions as the pigeonhole
check and stays off by default in the library. See the [support proof
checks](docs/COMPETITION_SEARCH.md#conditional-support-search) for costs.

**Pigeonhole check.** The CLI looks for disjoint positive clauses whose
choices fit into fewer mutually exclusive groups than there are clauses.
It checks binary implications for each exclusion. For two-stage choices
it also checks whether all first choices activate a second row whose
options compete for a smaller set of slots. The [matching trials](docs/COMPETITION_SEARCH.md#matching-and-proof-checks)
include direct and conditional exclusions. When logging DRAT it
derives smaller pigeonhole instances by introducing fresh variables until
unit propagation refutes the last row. Use `--no-matching` to disable
this check. It skips LRAT, proof journals, assumptions, retained learning,
explicit decision or conflict limits and zero preprocessing budgets.
The library leaves the check disabled by default.

**Weighted walk.** Before CDCL, the CLI tries up to three million flips
on formulas with only three- and four-literal clauses, no root assignments,
at most 16,384 variables and between 1,024 and three times the variable
count in clauses. It favors flips that reduce the total weight of unsatisfied
clauses. At a local minimum it adjusts clause weights and tries a variable
from an unsatisfied clause. An additional limit of 200 million scanned entries
bounds work on high-degree variables and large candidate sets.

Use `--weighted-walk 0` to disable it. An explicit positive flip limit also
allows fewer than 1,024 clauses. The library keeps this pass off by default.
The same query and budget restrictions apply as for the cover walk below.
See [weighted walk trials](docs/COMPETITION_SEARCH.md#weighted-walk-on-sparse-formulas)
for the selection criteria, measured costs and fallback behavior.

**Initial cover walk.** The CLI tries up to 500,000 flips when every
positive clause has at least 16 literals and the cover checks below pass.
Use `--cover-walk 0` to disable it. An explicit positive limit also allows
shorter groups. The library leaves the walk disabled by default.

The walk targets formulas that must select at
least one variable from each group and certain pairs cannot both be selected.
The solver recognizes normalized formulas containing both all-positive
clauses of length 3–128 and all-negative binary clauses, with no other clause
types. It requires more positive literal occurrences than variables so it
skips disjoint groups such as graph colors. It runs WalkSAT before probing,
starting from the initial phases
(normally all false) at noise 0.4. The temporary index is limited to inputs
with at most 16,384 variables, 100,000 clauses and one million stored input
entries including clause terminators.

If the walk runs out of flips, BSAT frees the index and continues with its
usual preprocessing and CDCL search. `--local-search` controls the separate
periodic walk. The initial walk skips assumption calls, retained learning,
certificate journals, LRAT, zero preprocessing budgets and explicit conflict
or decision limits. CPU deadlines still apply. `--stats` reports the number of
cover flips and `--accounting` includes detection and setup in `pre_cover_walk`.

**DIMACS input**: Uses a 64 KiB buffered reader (`src/dimacs.c`) enforcing
strict DIMACS syntax—one `p cnf <vars> <clauses>` header, in-range literals,
exact clause count, zero-terminated clauses (which may span or share lines),
and rejection of embedded NULs or integer overflow. Duplicate literals and
tautologies are normalized automatically. Empty formulas are SAT; empty clauses
are UNSAT.

**XOR-CNF input**: XOR constraints are written `x 1 2 3 0`, with `x` as its own
token. The CryptoMiniSat spelling `x1 2 3 0` (no space) is rejected.

Use one proof format at a time for a single SAT decision. The CLI rejects
proof output for OPB, MaxSAT, enumeration, backbone, MUS and multi-threaded
solving. Proof paths must be distinct from the input, including hard links.
A failed proof flush is an error. Native LRAT requires an empty-clause
derivation for UNSAT.

**DRAT & Native LRAT proofs**: Text (chunked decimal) and binary DRAT are supported across
search, minimization, block shrinking, OTFS, probing/HBR, probing intersection,
multi-gate congruence (2-input AND/XOR/ITE + N-ary AND + `MAJ3` + `XOR3`),
Tarjan SCC substitution, Mini-Kitten SAT sweeping, global backbone extraction,
subsumption/SSR, gate-aware and semantic Mini-CDCL definition BVE, binary
transitive reduction, BCE, bounded factoring (`--factor`), prefix-sharing
vivification, and **DRAT/RAT proof-producing** SBVA (`--sbva`), AMO Sinz
sequential-counter re-encoding, exact syntactic symmetry breaking (`--sym`),
Root GF(2) XOR-chain RREF, and bounded live in-search Bird/Han-Jiang GF(2)
propagation (`src/gauss.c`, compact matrices `<= 128` rows / `<= 2,048`
cumulative proof-row merges with automatic level-0 CDCL fallback above budget).
For direct linear-time verification without `drat-trim`, `--lrat` /
`--binary-lrat` (`src/lrat.c`) emits native text and binary LRAT proofs across
CDCL search, block-level all-UIP shrinking, binary-resolution minimization,
OTFS, and an LRAT-native RUP inprocessing pipeline (root cleanup, forward
subsumption & 2-hint SSR, gate-aware BVE, prefix-sharing vivification, and GC)
with exact 64-bit clause IDs, trail-ordered antecedent hints, buffered
deletions, and zero overhead when disabled. `--lrat` does not run symmetry
breaking, SBVA, AMO re-encoding, GF(2) Gaussian elimination, or gate
congruence, so instances that depend on them (pigeonhole, Tseitin/parity) can be
far slower and produce much larger proofs than in default or DRAT mode. The
bundled `lrat_verify_file` checker is part of the solver (`src/lrat.c`), not an
independent tool. All RAT/non-RUP passes stay
disabled in append-only `BSAT_CERTIFICATES` journals so standard incremental
RUP/DRAT/LRAT checkers remain strictly valid.

---

## Architecture & Current Defaults

Default one-shot solving uses:

- **Search & Branching**: Tick-based alternation (`--alternating`) between
  **Focused mode** (VMTF conflict-recency queue, fast/slow Biere–Fröhlich LBD
  EMA restarts, trail reuse, saved phases) and **Stable mode** (4-ary heap
  VSIDS with dynamic decay `0.80 → 0.95`, reluctant doubling restarts, separated
  `target_phase[]`), with chronological backtracking (`--chrono`,
  `--chrono-levels 100`), reason-side activity bumping (`num_vars >= 300`), and
  level-0 6-step Kissat-style `B/W/I/B/W/O` rephasing
  (`--rephase-interval 1000`).
- **Conflict Analysis & Clause DB**: 1-UIP learning, 3-state binary-aware DFS
  minimization (`--minimize-budget 10000`), block-level all-UIP shrinking
  (`--shrink`), binary-resolution minimization (`--binary-minimize`), on-the-fly
  self-subsumption (OTFS), dynamic LBD updates (`--dynamic-lbd`), and a 3-tier
  learned database (`--protect-used`, `--reduce-interval 1000`,
  `--reduce-increment 100`) with portable deterministic tie-breaking and lazy
  watch sweeping.
- **Hot-Loop BCP**: Literal-indexed `lit_values[]` shadow array during search,
  compact 16-byte `ClauseHeader`, binary-first watch partitioning, single-branch
  tagged/implicit binary dispatch, 1-ahead long-clause prefetching, and two-pass
  circular watch scanning (`--no-circular` to disable).
- **Tick-Budgeted Inprocessing** (`--inprocess`; scheduled by work ticks.
  `--inprocess-interval 10000` governs only the lighter simplification path used
  with assumptions, certificate journals, learnt reuse, `--factor`, or
  `--local-search`):
  1. Root cleanup and unit propagation
  2. Failed-literal probing, Hyper-Binary Resolution (HBR), and RUP-certified
     double-lookahead probing intersection
  3. Preprocessing & periodic iterative fixpoint gate congruence closure
     (2-input AND/XOR/ITE up to `800k` clauses + N-ary AND + 3-input
     `MAJ3`/`XOR3` full-adder gates) and model-guided global backbone extraction
  4. In-place Tarjan SCC equivalence substitution
  5. Global 64-bit gate-DAG simulation + dual-cone embedded Mini-Kitten CDCL SAT
     sweeping with RUP lemma projection
  6. Forward subsumption and self-subsuming resolution (SSR)
  7. Gate-aware cascading BVE (syntactic AND/XOR/ITE + semantic Mini-CDCL
     UNSAT-core definitions) with compact model reconstruction
  8. Post-BVE binary transitive reduction
  9. O(n) prefix-sharing clause vivification
  10. Active-clause-gated, tick-capped Kissat-style ProbSAT phase seeding
      (`(1 + break)^(-2.3)`, low-energy basin gating)
- **Proof-Producing Structural Engines** (all emit standard DRAT/RAT under
  `--proof`, using monotonic proof-only auxiliary variable IDs where temporary
  variables are needed; skipped in append-only `BSAT_CERTIFICATES` journals,
  assumption calls, `BSAT_REUSE_LEARNTS`, and under `--lrat`, `--local-search`,
  or `--factor`):
  - **SBVA** (`--sbva`, `src/sbva.c`): Arbitrary-length Structured Bounded
    Variable Addition with 3-hop structural tie-breaking and RAT-valid DRAT
    emission. Attempted only on formulas with 500 to 250k clauses that are at
    least half binary or dense (`<= 5,000` variables and `>= 8` clauses per
    variable).
  - **AMO Cliques** (`src/inprocess.c`): Linear Sinz sequential-counter
    re-encoding for `>=80%`-binary formulas with temporary backward RAT
    definitions + 1-step RUP blocking binaries.
  - **Exact Syntactic Symmetry Breaking** (`--sym`, `src/symmetry.c`): Exact
    clause hash set over level-0-reduced clauses, verified involution
    automorphisms, variable transposition chains, and BreakID-style
    disjoint-support matrix row-interchange breaking; in `--proof` mode emits
    DRAT/RAT proofs via O(n) single-pair conditional-swap peeling + failed-literal
    RUP (mutex columns) and insertion-sort conditional-swap chains (non-mutex
    columns).
  - **GF(2) Gaussian Elimination** (`src/gauss.c`): 2..7-var XOR extraction with
    subsumed-XOR recovery, Tseitin XOR-chain stitching, connected-component root
    Gauss-Jordan RREF (emitting linear Tseitin XOR-chain addition DRAT proofs
    from RREF history bitmasks under `--proof`), and live in-search
    Bird/Han-Jiang two-watched-column matrices (with persistent row Tseitin
    XOR-chain DRAT proofs on compact matrices `<= 128` rows / `<= 2,048`
    cumulative proof-row merges, falling back cleanly at level 0 above budget).
- **Multi-Core Clause-Sharing Portfolio** (`-j <N>` / `--threads <N>`,
  `src/portfolio.c`, non-proof mode): Worker 0 runs full BSAT (imports only);
  Workers `1..N-1` cycle through 7 named diversified logically-equivalent
  profiles, with a parametric fallback beyond that (including a
  zero-preprocessing fast-start profile on Worker 2, with no destructive
  BVE/BCE/SBVA/symmetry) sharing LBD-filtered learned clauses
  (`size <= 8, LBD <= 3`, plus all units/binaries) through a dedicated unit
  broadcast ring + mutex-guarded clause ring with 64-bit canonical hash
  deduplication, 8 MiB worker stacks, and immediate atomic cancellation on first
  winner.
- **Deployment & Acceptance Starter Kit**:
  - [scripts/acceptance_gate.py](scripts/acceptance_gate.py) +
    [scripts/acceptance_policy.example.json](scripts/acceptance_policy.example.json):
    turnkey candidate integrity (git rev + binary/checker SHA-256), POSIX
    `setrlimit` child containment (`RLIMIT_CPU`, `RLIMIT_FSIZE`,
    `RLIMIT_DATA`/`RLIMIT_AS`), peak RSS (`wait4`), `drat-trim` verification,
    and numerical SLO evaluation (`min_solve_rate`, `max_bad`, `max_p95_sec`,
    `max_par2_sec`, `max_rss_mb`, `max_proof_mb`).
  - [examples/contained_worker.c](examples/contained_worker.c)
    (`make contained-worker-example`): POSIX supervised worker with a durable
    `fsync()`'d CRC-framed append-only WAL (torn-tail resilient), `setrlimit`
    worker containment, SIGKILL recovery, and certified query export.
- **Incremental Protection**: Destructive inprocessing and non-RUP passes are
  automatically skipped under assumption queries, `BSAT_CERTIFICATES`, and
  `BSAT_REUSE_LEARNTS`. Variables can also be pinned against
  elimination/substitution/BCE/symmetry via the public `bsat_freeze` /
  `bsat_melt` / `bsat_is_frozen` (internally `solver_freeze` / `solver_melt` /
  `solver_is_frozen`).

Run `./bin/bsat --help` or see [FEATURES.md](FEATURES.md) for all flags and
defaults.

---

## On-Demand Wide Benchmark & Proving Suites

For testing BSAT across hundreds to thousands of known SAT/UNSAT problems beyond
the fast check-in suite, use [scripts/fetch_corpora.py](scripts/fetch_corpora.py)
and [scripts/suite_runner.py](scripts/suite_runner.py) (cached in gitignored
`dataset/corpora/`):

```sh
cd competition/c
make wide-list                                  # Show offline, SATLIB & SAT Comp 2023-2025 packs
make wide-fetch PACK="synthetic-hard satlib-core"
make wide-test CORPUS=satlib-core TIMEOUT=10 WORKERS=4

# Fetch balanced size-filtered SAT Competition 2024 instances with known SAT/UNSAT labels:
python3 scripts/fetch_corpora.py fetch satcomp-2024 --limit 60 --max-mb 2

# Compare single-thread vs 4-thread portfolio side by side:
python3 scripts/suite_runner.py --corpus satcomp-2024 --timeout 20 --workers 2 \
    --solver bsat=bin/bsat --solver "bsat-j4=bin/bsat -j 4" --output /tmp/wide_results.json
```

`suite_runner.py` transparently decompresses `.cnf.gz`/`.cnf.xz`/`.cnf.bz2`/`.cnf.zst`,
independently checks every SAT model against all clauses of the original CNF,
validates ground-truth labels and cross-solver agreement, and supports external
DRAT verification via `--proof --checker /path/to/drat-trim`.

For strict serial PAR-2 benchmarking with SHA-256-pinned manifests and `drat-trim`
checking, see [tests/benchmark.py](tests/benchmark.py).

---

### Competition search and larger inputs

[Search experiments](docs/COMPETITION_SEARCH.md) cover the ten earlier
reference misses, the initial walk, graph coloring controls and mode
switching. Fetch the disjoint 30-instance pack with
`python3 scripts/fetch_corpora.py fetch satcomp-large`. To score the same
runs at multiple limits, use `suite_runner.py --timeout 300 --cutoff 60`
with the usual corpus and solver arguments. Each cutoff uses its own
double-timeout penalty and retains any failed checks.

### Paired preprocessing experiments

[competition_matrix.py](scripts/competition_matrix.py) runs each selected
profile on the same inputs and seeds in randomized order. The checked-in
[60-second pilot](benchmark_results/pilot-60s.json) covers six SAT and six
UNSAT instances selected from previous solves, including two Tseitin cases.
Both seeds solved all 12. These runs used Apple Silicon, concurrent development
workloads and manifest labels for UNSAT. SAT models were checked independently.
The sample favors solved cases and cannot establish a competition ranking.

The [three-second comparison](benchmark_results/pilot-ablation.json) used seed
1. Default, `--no-sym`, `--no-sbva` and `--adaptive-gauss` each solved 9/12.
Disabling Gaussian elimination solved 5/12. It brought Brent 63 (0.26) under
the cutoff but lost both Tseitin cases, both par32 cases and mdp-32-10.
Disabling inprocessing solved 2/12. Inclusive phase counters are intrusive.
For Piccolo BEQ the accounting run spent 1.24 of 1.92 search CPU seconds in
preprocessing. Avoid adding overlapping phase totals.

The experimental `--adaptive-gauss` skips parity table construction when at
least 4,096 live clauses have length 2–7 and at least 90% of those are binary.
In the [binary-heavy sample](benchmark_results/binary-heavy.json), both
profiles solved 2/8 within two seconds. The adaptive run skipped extraction
once on c880. Timed-out processes may lack counters. The evidence supports
keeping the default unchanged.

Run from `competition/c` with the cached 2023–2025 manifests. Input hashes in
the reference reports detect changes to the compressed files. The two pilot
reports predate the skip counter added for the binary-heavy run.

```sh
make all
python3 scripts/competition_matrix.py --timeout 60 --seeds 1 2 \
  --reference benchmark_results/pilot-60s.json --output /tmp/pilot.json
python3 scripts/competition_matrix.py --timeout 3 \
  --profiles default no-sym no-sbva no-gauss adaptive no-inprocess accounting \
  --reference benchmark_results/pilot-ablation.json --output /tmp/ablation.json
python3 scripts/competition_matrix.py --binary-heavy --timeout 2 --profiles default adaptive \
  --reference benchmark_results/binary-heavy.json --output /tmp/binary-heavy.json
```

Use `--full` for all 150 cached instances, `--timeout 300` or `--timeout 1800`
for longer trials, and `--checker /path/to/drat-trim` for binary DRAT runs.
Each additional seed or profile repeats the selected corpus.

### Full competition sample and Piccolo follow-up

[Per-instance results and SHA-256 hashes](benchmark_results/satcomp-a89ca16.json)
cover the 150 cached SAT Competition 2023–2025 inputs on Apple Silicon at
`a89ca16`. Each solver used one thread. Six processes ran concurrently on
the default runs, three on the separate proof run. Other development work
overlapped these runs. Wall times include process startup and exclude checking.

| Run | SAT | UNSAT | Timeout | PAR-2 |
|---|---:|---:|---:|---:|
| 15 s, all 150 | 27 | 20 | 103 | 21.202 s |
| 60 s, all 150 | 34 | 25 | 91 | 76.209 s |
| 15 s, binary DRAT, 75 known UNSAT | — | 18 | 57 | 23.043 s |

The longer run retained every earlier solve and added seven SAT and five
UNSAT answers. Compare solved counts across cutoffs since the PAR-2 penalty
also changes. All SAT models passed independent clause checks. Default UNSAT
answers agreed with the manifest. The proof run verified all 18 returned
proofs using the CI-pinned `drat-trim`. Inputs were selected by label and
compressed size. These runs provide no new head-to-head solver comparison.

With `--accounting`, the `pre_*` counters report inclusive CPU time for
individual initial preprocessing passes. They are included in `preprocess`
and exclude periodic rounds. On Piccolo BEQ and JALR, [phase timings](benchmark_results/piccolo-phases.json)
put about half of initial preprocessing CPU time in congruence closure.
The default scales the initial budget with clause count. Explicit
`--congruence` runs closure earlier with a 100 million tick budget.
In [five paired seeds](benchmark_results/piccolo-paired.json) the JALR
median fell from 2.535 s to 1.249 s and the BEQ median moved from 1.264 s
to 1.254 s. [Both profiles produced verified binary DRAT proofs](benchmark_results/piccolo-drat.json)
on both instances at seed 1. Two similar circuits give limited evidence for
changing a general-purpose default, so the explicit profile remains opt-in.

```sh
# Run from competition/c. Reuse matching local files or fetch the exact GBD IDs.
python3 scripts/fetch_corpora.py fetch satcomp-a89ca16
python3 scripts/suite_runner.py --corpus satcomp-a89ca16 --workers 6 --timeout 60 --output /tmp/full60.json
python3 scripts/suite_runner.py --corpus satcomp-a89ca16 --expected UNSAT --workers 3 --timeout 15 --binary-proof \
  --checker /path/to/drat-trim --check-timeout 120 --output /tmp/proof15.json
python3 scripts/competition_matrix.py --pinned --piccolo --seeds 1 2 3 4 5 --timeout 15 \
  --profiles default congruence --reference benchmark_results/piccolo-paired.json \
  --output /tmp/piccolo.json
```

### Paired comparison with Kissat

On the [150-input paired benchmark](docs/COMPETITION_SEARCH.md#support-search-against-kissat),
BSAT solved 93 inputs to Kissat 4.0.4’s 92 at 300 seconds and 78 to
Kissat’s 55 at 60 seconds. Mean PAR-2 at 300 seconds was 246.16 s for
BSAT and 269.99 s for Kissat. The sample guided tuning. Independent
proof checks across builds cover 44 of BSAT’s 45 UNSAT inputs.

### Fresh reference comparison at 15 seconds

The [weighted walk run](docs/COMPETITION_SEARCH.md#full-sample-with-clause-weighting)
solved 82/150 at 300 seconds and 66 at 60 seconds.
The [wide-cover CLI run](docs/COMPETITION_SEARCH.md#full-sample-with-the-wide-cover-default)
solved 79/150 at 300 seconds. In the earlier run on the same inputs,
BSAT solved 72, CaDiCaL 78 and Kissat 86.
See the [longer comparison](docs/COMPETITION_SEARCH.md#longer-comparisons-against-the-reference-solvers)
and the separate [proof checks](docs/COMPETITION_SEARCH.md#proof-checks-after-the-gaussian-propagation-fix).

[Results by instance and corpus group](benchmark_results/satcomp-references-15s.json)
cover the same 150 pinned inputs. BSAT at `0253928` and fresh builds of the
[CI-pinned reference solvers](../../.github/workflows/c-fresh-competitiveness.yml)
ran on macOS arm64 with six concurrent single-threaded processes. Each
reference used its default `./configure` and `make` build.

| Solver | SAT | UNSAT | Total | Mean PAR-2 | Gained vs BSAT | Lost vs BSAT |
|---|---:|---:|---:|---:|---:|---:|
| BSAT | 27 | 20 | 47 | 21.227 s | — | — |
| Kissat 4.0.4 | 24 | 18 | 42 | 22.334 s | 5 | 10 |
| CaDiCaL 3.0.1 | 28 | 9 | 37 | 23.345 s | 8 | 18 |

All three solved 26 of the same instances. BSAT alone solved seven, and
the references solved ten that BSAT missed. Four of those ten were SCPC
instances solved by CaDiCaL. BSAT's largest advantage here was on UNSAT.
The sample favors small compressed inputs, and development work overlapped
the runs. These single runs give limited evidence about longer cutoffs or
other machines.

The runner checked SAT models against every input clause and UNSAT answers
against the manifest labels. No proof checker ran in this comparison. The
compact report uses the GBD identifier at the beginning of each filename
as the key in `solved_seconds`. Look up the verdict in the pinned manifest.
Missing IDs were UNKNOWN and incurred twice the timeout. Each group in
`paired_by_family` is a competition year and expected verdict.

```sh
python3 scripts/suite_runner.py --corpus satcomp-a89ca16 --workers 6 --timeout 15 \
  --solver bsat=bin/bsat --solver kissat=/path/to/kissat --solver cadical=/path/to/cadical \
  --output /tmp/references.json
```

### Preprocessing on the pinned sample at five seconds

[Paired results for eight profiles](benchmark_results/satcomp-ablation-5s.json)
use the same report format, machine, six workers and answer checks as the
reference comparison. Each profile used the release binary from `08e3344`
at seed 1. The default row comes from a separate rerun after the binary
was finalized. The table excludes an earlier default run that overlapped
a rebuild. Other development work overlapped some of the trials.

| Profile | SAT | UNSAT | Total | Mean PAR-2 | Gained | Lost |
|---|---:|---:|---:|---:|---:|---:|
| Default | 22 | 18 | 40 | 7.540 s | — | — |
| `--no-congruence` | 21 | 15 | 36 | 7.728 s | 4 | 8 |
| `--congruence` | 20 | 18 | 38 | 7.627 s | 1 | 3 |
| `--adaptive-gauss` | 23 | 18 | 41 | 7.503 s | 1 | 0 |
| `--no-gauss` | 21 | 15 | 36 | 7.810 s | 2 | 6 |
| `--no-sym` | 22 | 17 | 39 | 7.624 s | 2 | 3 |
| `--no-sbva` | 20 | 18 | 38 | 7.618 s | 1 | 3 |
| `--no-inprocess` | 11 | 6 | 17 | 8.970 s | 2 | 25 |

Gains and losses count cases solved only by the selected profile or only
by default, respectively. Disabling inprocessing also disables several
initial passes. To isolate gate closure, `--no-congruence` skips initial
and periodic closure including n-ary gates, while keeping Gaussian
elimination available. Both Piccolo cases fell out of the solved set.
Disabling Gaussian elimination lost two instances each from the mdp,
par32 and Tseitin families.

The one extra adaptive solve was `brent_51_0.17`. In a follow-up with
`--stats --time 8` at seeds 1, 2 and 3, the adaptive counter recorded zero
skips on all three runs. At seed 1 both profiles solved it in about 5.2 CPU
seconds with 211,029 conflicts and independently checked SAT models. Both
timed out on the other seeds. The five-second result is consistent with
timing variation and gives no reason to change the default.

```sh
python3 scripts/suite_runner.py --corpus satcomp-a89ca16 --workers 6 --timeout 5 \
  --solver default=bin/bsat --solver "no-congruence=bin/bsat --no-congruence" \
  --solver "congruence=bin/bsat --congruence" --solver "adaptive=bin/bsat --adaptive-gauss" \
  --solver "no-gauss=bin/bsat --no-gauss" --solver "no-sym=bin/bsat --no-sym" \
  --solver "no-sbva=bin/bsat --no-sbva" --solver "no-inprocess=bin/bsat --no-inprocess" \
  --output /tmp/ablation.json
```

## Earlier performance benchmarks

All measurements below were collected on an **Apple M4 Pro (12-core, macOS)** using the checked-in [`suite_runner.py`](scripts/suite_runner.py) harness with full independent SAT model verification, ground-truth label checking, and 0 SAT/UNSAT disagreements against **Kissat 4.0.4** (built from source on the same machine).

> **Evidence status.** These are single recorded runs; the raw result files are not checked into `benchmark_results/`. A re-run of the current build reproduced the 1-thread `bsat` rows (48/150, SATLIB Core 492/492, Synthetic Hard 118/118) and the proof sizes. The Kissat and `drat-trim` figures have not been independently re-run, and the `-j 4` portfolio result varies between runs ([PRODUCTION_READINESS.md](PRODUCTION_READINESS.md) records 47/150 and 51/150 for an earlier run of the same pack). Treat the comparisons as indicative.

### SAT Competition 2023–2025 (150 Balanced Main-Track Instances, 15 s Timeout)

Balanced size-filtered pack (`<= 3 MB` compressed) across SAT Competition 2023 (60), 2024 (30), and 2025 (60) — 75 SAT and 75 UNSAT instances:

| Solver | Threads | Solved / 150 | Rate | SAT | UNSAT | SC'23 (60) | SC'24 (30) | SC'25 (60) | Mean PAR-2 | Median Solved |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`bsat -j 4`** *(portfolio)* | 4 | **57 / 150** | **38.0%** | **37** | **20** | 28 | 13 | 16 | **19.485 s** | 0.370 s |
| **`bsat`** *(1-thread)* | 1 | **48 / 150** | **32.0%** | **28** | **20** | 21 | 12 | 15 | **21.098 s** | **0.278 s** |
| **Kissat 4.0.4** *(1-thread)* | 1 | 42 / 150 | 28.0% | 24 | 18 | 21 | 8 | 13 | 22.331 s | 0.952 s |

- Single-thread complementarity: both solvers solve **37** common instances; **`bsat`** solves **11** instances that Kissat 4.0.4 times out on, while **Kissat 4.0.4** solves **5** instances that 1-thread `bsat` times out on (virtual best: 53/150).
- Adding 4-thread clause-sharing portfolio search (`-j 4`, including the WalkSAT-hybridized SAT-hunter worker) lifts SAT solves from 28 to **37** (+9 instances, PAR-2 `21.098 s` → `19.485 s`).

### SATLIB Core & Structured Hard Benchmarks (10 s Timeout, 1 Thread)

| Suite | Instances | Solver | Solved | Rate | SAT | UNSAT | Mean PAR-2 | Median | Total Time |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| **SATLIB Core** *(16 classic families)* | 492 | **`bsat`** | **492 / 492** | **100.0%** | 323 | 169 | **0.043 s** | **0.007 s** | **21.40 s** |
| | 492 | **Kissat 4.0.4** | 482 / 492 | 98.0% | 313 | 169 | 0.451 s | 0.023 s | 122.03 s |
| **Synthetic Hard** *(PHP, Tseitin XOR, miters, coloring, Latin sq., planted 3-SAT)* | 118 | **`bsat`** | **118 / 118** | **100.0%** | 68 | 50 | **0.018 s** | **0.006 s** | **2.13 s** |
| | 118 | **Kissat 4.0.4** | 104 / 118 | 88.1% | 68 | 36 | 2.416 s | 0.010 s | 145.12 s |

- On **SATLIB Core**, `bsat` solves all 10 `par32-*` parity learning benchmarks (`<= 0.45 s` each) via GF(2) RREF and is faster on random 3-SAT (`uf150-645` PAR-2 `0.011 s` vs `0.033 s`, `uuf150-645` `0.039 s` vs `0.059 s`) and `dubois`; Kissat 4.0.4 is faster on `bmc` (`0.232 s` vs `0.402 s`) and `flat100` (`0.004 s` vs `0.007 s`).
- On **Synthetic Hard**, `bsat`'s BreakID-style symmetry breaking (`php_31_30` in `0.072 s`) and GF(2) Gaussian elimination (`tseitin_v100` in `0.010 s`) account for the 14 timeouts on pure-CDCL Kissat 4.0.4.

### Proof Generation & Verification (`cal3-query.cnf`, Industrial UNSAT)

| Solver & Proof Mode | Solve Time | Check Time | End-to-End | Proof Size | Checker |
|---|---:|---:|---:|---:|---|
| **`bsat`** *(no proof)* | **0.368 s** | — | **0.368 s** | — | — |
| **Kissat 4.0.4** *(no proof)* | 0.719 s | — | 0.719 s | — | — |
| **`bsat` native binary LRAT** (`--lrat --binary-lrat`) | 0.833 s | 0.217 s | 1.050 s | 9,281 KiB | In-tree `lrat_verify_file` |
| **`bsat` binary DRAT** (`--proof --binary-proof`) | 0.628 s | 0.441 s | 1.069 s | 3,842 KiB | `drat-trim` |
| **Kissat 4.0.4 binary DRAT** | 0.725 s | **0.124 s** | **0.849 s** | **2,986 KiB** | `drat-trim` |

### Native C (`solve_c`) vs. Pure-Python (`solve_cdcl`)

Measured through the Python bindings described under [Python Bindings](#python-bindings):

| Benchmark (SATLIB 3-SAT) | Pure-Python `solve_cdcl` | Native C `solve_c` (`libbsat`) | Speedup |
|---|---:|---:|---:|
| **100-var 3-SAT** (20 instances: 12 SAT, 8 UNSAT) | 0.304 s *(15.2 ms/inst)* | 0.023 s *(1.13 ms/inst)* | **13×** |
| **150-var 3-SAT** (10 instances) | 46.262 s *(4,626 ms/inst)* | 0.021 s *(2.08 ms/inst)* | **2,221×** |

To reproduce these comparisons locally:

```sh
cd competition/c && make all
make wide-fetch PACK="synthetic-hard satlib-core"
python3 scripts/suite_runner.py --corpus satlib-core --timeout 10 --workers 4 \
    --solver bsat=bin/bsat --solver kissat=/path/to/kissat
```

---

## C & IPASIR Embedding API

Include [include/bsat.h](include/bsat.h) and build with `make shared` (or
`make install` — see [INSTALLING.md](INSTALLING.md)). The opaque ABI-v1
library provides:

- Independent concurrent handles (serialize calls per handle; distinct handles
  run safely on separate threads with thread-local CPU limits and no library
  signal handlers)
- Permanent clause addition, temporary assumptions, model and failed-core
  queries, cooperative termination callbacks, and per-query limits/statistics
- Opt-in `BSAT_REUSE_LEARNTS` for retaining learned clauses across compatible
  incremental queries
- Opt-in `BSAT_CERTIFICATES` (and optional `BSAT_CERTIFIED_PROBING`) with
  `bsat_export_query` for exporting exact query CNFs and proof journals without
  re-solving
- Additive ABI-v1 extensions: `bsat_freeze` / `bsat_melt` / `bsat_is_frozen`,
  thread count, DRAT/LRAT output, XOR / at-most / pseudo-Boolean constraints,
  backbone, and MUS (see [API_CONTRACT.md](API_CONTRACT.md) for preconditions)
- Standard IPASIR 1.0 adapter via [include/ipasir.h](include/ipasir.h)

See [API_CONTRACT.md](API_CONTRACT.md) for full ownership, error-poisoning, and
concurrency rules. `include/solver.h` is an internal development interface with
no stable ABI.

---

## Python Bindings

The `bsat` Python package ships zero-dependency `ctypes` bindings to `libbsat`
in [`src/bsat/c_solver.py`](../../src/bsat/c_solver.py). Build the shared
library once with `make shared`, then:

```python
from bsat import CNFExpression, CSATSolver, solve_c, is_c_solver_available

cnf = CNFExpression.parse("(x | y) & (~x | z) & (~y | ~z)")

if is_c_solver_available():
    model = solve_c(cnf)              # One-shot: Dict[str, bool] or None (UNSAT)

    with CSATSolver() as solver:      # Incremental handle
        solver.add_cnf(cnf)
        model = solver.solve()
```

`solve_c` mirrors the other `bsat.solve_*` helpers; `CSATSolver` exposes
assumptions and failed cores, query limits, statistics, freeze/melt, threads,
DRAT/LRAT output, XOR/at-most/PB constraints, backbone, MUS, and certified query
export. Tests live in [`tests/test_c_solver.py`](../../tests/test_c_solver.py).

---

## Key Design Lessons Retained

- **Portable reduction ordering**: `src/reduction_sort.c` uses a fixed typed
  sort instead of platform `qsort` so tied learned-clause scores produce
  identical reduction decisions across Linux and macOS.
- **16-byte `ClauseHeader`**: Compacting headers further or dropping activity
  tracking did not improve throughput; the 16-byte layout with separate dense
  `values[]` / `lit_values[]` arrays and 4-byte trail entries is retained.
- **Fresh deadline checkpoints in non-BCP loops**: Long inner loops that do not
  increment `s->work` rapidly (local search, ProbSAT phase seeding, and
  inter-pass inprocessing boundaries) poll `solver_budget_exhausted_now()` so
  short CPU deadlines hold even in unoptimized sanitizer builds.
- **Conservative incremental/certified boundaries**: Destructive simplification
  and non-RUP passes stay strictly isolated from assumption queries,
  `BSAT_CERTIFICATES`, and `BSAT_REUSE_LEARNTS` sessions, and only
  logically-equivalent portfolio workers export clauses.

Historical experiment reports, rejected prototypes, and milestone analyses are
archived in [`docs/`](docs/).
