# Benchmarking

Build with `make all`. Record the revision, compiler, flags, binary hashes,
host, thread counts, inputs and time limits. Use separate runs for speed,
profiling and proof checking. Logging a proof can change which passes run.

## Run a corpus

```sh
make wide-list
make wide-fetch PACK="synthetic-hard satlib-core"
make wide-test CORPUS=satlib-core TIMEOUT=10 WORKERS=4
python3 scripts/suite_runner.py --corpus synthetic-hard --timeout 15 --workers 2 \
  --solver bsat=bin/bsat --solver "bsat-j4=bin/bsat -j 4" --output /tmp/wide.json
```

[fetch_corpora.py](../scripts/fetch_corpora.py) caches inputs under
`dataset/corpora/` at the repository root. [suite_runner.py](../scripts/suite_runner.py) checks SAT
assignments against the input and compares results with available labels.
The model check requires a DIMACS CNF header, in-range variables,
terminated clauses and the declared number of clauses. A SAT answer on
truncated input fails verification. Clauses may span lines or share a line.
`--workers` controls concurrent jobs. `-j` controls threads inside one BSAT
process. Avoid oversubscribing the host.

To check UNSAT answers run a single-threaded proof-capable configuration.

```sh
python3 scripts/suite_runner.py --corpus synthetic-hard --timeout 15 \
  --solver bsat=bin/bsat --binary-proof --checker /path/to/drat-trim \
  --check-timeout 120 --output /tmp/checked.json
```

Use [benchmark.py](../tests/benchmark.py) for serial, hash-pinned workloads.
`--retain-unverified DIR` saves failed verification artifacts for diagnosis.
Keep the original outcome when retrying with a higher checker limit.

### Sequential entry on SATLIB

The [native macOS results](../benchmark_results/cdcl/entry-satlib.json.gz)
use package `4d3c7723`, four workers, five seconds per input, and
DRAT-trim with a separate 90-second timeout. We checked all 343 SAT
models and 164 UNSAT proofs. Four cases timed out, all in `gcp-large`.
The archive records 511 distinct SHA-256 input hashes and paths
relative to `dataset/corpora/`.

| Sample | SAT | UNSAT | Timeout |
|---|---:|---:|---:|
| satlib-core selection | 271 | 141 | 0 |
| satlib-hard selection | 40 | 10 | 4 |
| satlib-scale selection | 32 | 13 | 0 |

The core selection includes all instances of aim, blocksworld,
flat100-239, hanoi, logistics, pigeon-hole, qg, uf150-645 and
uuf150-645. For each family of the other two corpora, sort manifest
entries by the SHA-256 digest of their UTF-8 relative path and take
the first five or all if fewer. Run the two selections with
`--solver "entry=../../run.sh {input} {proof_dir}" --timeout 5 --workers 4 --checker /path/to/drat-trim --check-timeout 90`.

## Historical competition archive

On ai02 the archive lives in `/opt/msharpe/bsat-ai/keep/competition`.
[competition_archive.py](../scripts/competition_archive.py) mirrors the
pinned lists below. It stores compressed inputs once per GBD ID. It
does not run solvers or assign labels.

| Source | Listed | Newly included | Manifest split |
| --- | ---: | ---: | --- |
| [2002–2024 consolidated archive](https://zenodo.org/records/15125952) | 7,330 | 7,330 | historical |
| [2025 main track](https://satcompetition.github.io/2025/downloads.html) | 400 | 300 | development |
| [2026 main track](https://satcompetition.github.io/2026/downloads.html) | 400 | 278 | reserved |

Only first appearances in 2026 are reserved. Keep these out of training,
model selection and tuning. An ID can occur in several years. The earliest
source determines its split. GBD IDs alone cannot exclude related variants
from the same generator. Group by problem family before fitting models.

The archive contains the following files.

- `sources/` holds the published filename mapping and track lists.
- `archives/sc02to24.zip` holds the original ZIP. The downloader checks
  its length, the published MD5 and exact member names. Match by filename,
  since the ZIP and index orders differ.
- `archives/2025/` and `archives/2026/` contain individual CNF.XZ files
  and metadata. The downloader checks response names and sizes, reads each
  XZ stream to the end, checks for a DIMACS header and records SHA-256.
- `manifest.jsonl` and `SHA256SUMS` appear after verification. Each
  manifest row includes the GBD ID, split and relative path. Historical
  rows also include the ZIP member. Recent rows include file hashes.
  `main_tracks` records membership in the two newer track lists only.

The verified ai02 snapshot contains 7,908 IDs and 35,488,675,362 bytes
of compressed input. The [recorded SHA-256 values](../benchmark_results/competition-archive.sha256)
pin the ZIP and manifest independently of the host. The manifest also
pins each recent file. Use these values to detect changes on a new mirror.

For the managed ai02 copy, run these commands on that host.

```sh
cd /opt/msharpe/bsat-ai
tail keep/competition/mirror.log
du -sh keep/competition/archives/* scratch/competition
# Resume after an interruption, reusing completed files and partial ranges.
python3 -Bu keep/competition/mirror.py .
# Recheck a completed mirror.
python3 -Bu keep/competition/mirror.py . --verify
```

The mirror holds the workspace lock against cleanup and other managed jobs.
Partial ranges live in `scratch/competition/`. Completed ZIP assembly removes
the range files. Cleaning scratch after an interruption discards resumable
progress. Keep the compressed sources, hashes and manifest in `keep/`.

## Compare with Kissat

For the 36-formula experiment with two seeds, CPU affinity and independent
checks of all answers, see the [30-second comparison](../ai/LONG.md).

```sh
python3 scripts/fetch_corpora.py fetch satcomp-a89ca16
python3 scripts/compare_pinned.py --kissat /path/to/kissat --workers 9 \
  --seed 20261217 --timeout 300 --output /tmp/support-paired.json
```

[compare_pinned.py](../scripts/compare_pinned.py) checks the 150 input
hashes and labels, shuffles cases and solver order, and checks binary hashes
again at the end. The seed here controls scheduling. Both solvers run with
default options. The report derives the 60-second and 300-second cutoffs
from the same executions. PAR-2 charges twice the cutoff for each timeout.
Inspect the cases solved by only one solver alongside totals and mean PAR-2.

The 150 development cases are tuning inputs. These macOS arm64 runs used
nine timed workers and the same 300-second cutoff.

| Run | Solved by 60 s | Solved by 300 s | Mean PAR-2 at 300 s |
|---|---:|---:|---:|
| [BSAT `030e71b`, isolated repeat](../benchmark_results/satcomp-competition-repeat.json) | 91 | 106 | 197.60 s |
| [BSAT `350b5f1`, concurrent checks](../benchmark_results/satcomp-competition-300s.json) | 86 | 104 | 206.99 s |
| [BSAT `db2260e`, paired reference](../benchmark_results/satcomp-support-paired.json) | 78 | 93 | 246.16 s |
| [Kissat 4.0.4, paired reference](../benchmark_results/satcomp-support-paired.json) | 55 | 92 | 269.99 s |

Only the reference rows ran as a pair. The isolated repeat kept all 104
solves and added two at 250 and 290 seconds. The build and background load
both changed. Allow for timing variation near the cutoff.

```sh
python3 scripts/suite_runner.py --corpus satcomp-a89ca16 --shuffle --seed 20261217 \
  --solver bsat=bin/bsat --timeout 300 --cutoff 60 --workers 9 --output /tmp/run.json
```

All 53 SAT models in the repeat passed original-clause checks. The
[independent UNSAT checks](../benchmark_results/satcomp-competition-checks.json)
cover every UNSAT input solved in either development run. They include
45 binary DRAT proofs checked by drat-trim and eight
[exhaustive checks](PROOFS.md#independent-exhaustive-checks), including
`mdp-28-14`. The report identifies proofs regenerated with the support
replay fix in `030e71b`. Proof generation and checking have separate
budgets. These measurements do not establish proof-track performance.

## Evaluate a frozen candidate

The [30-case holdout](../benchmark_results/satcomp-holdout.json) contains
five SAT and five UNSAT inputs per year from 2023 through 2025. Its GBD IDs
are disjoint from the development, large and SCPC packs. Freeze the binary
and settings before the first comparison. Once results guide tuning, reserve
a new sample for independent evaluation.

```sh
python3 scripts/fetch_corpora.py fetch satcomp-holdout
python3 scripts/compare_pinned.py --corpus satcomp-holdout --kissat /path/to/kissat \
  --seed 20261218 --timeout 300 --workers 9 --output /tmp/holdout.json
```

The [first paired run](../benchmark_results/satcomp-holdout-paired.json)
used BSAT `350b5f1` and Kissat 4.0.4 on macOS arm64. Each solver used
one thread per case. Nine workers ran the shuffled pairs while independent
checks ran in the background.

Each solver faced 15 satisfiable (SAT) and 15 unsatisfiable (UNSAT)
instances. The total counts both kinds of answers.

| Cutoff | Solver | SAT | UNSAT | Total | Mean PAR-2 |
|---|---|---:|---:|---:|---:|
| 60 s | BSAT | 7 | 10 | **17** | 62.83 s |
| 60 s | Kissat | 6 | 4 | 10 | 86.48 s |
| 300 s | BSAT | 9 | 10 | **19** | 239.62 s |
| 300 s | Kissat | 11 | 5 | 16 | 314.30 s |

At 300 seconds BSAT solved five more UNSAT cases and two fewer SAT
cases, for a lead of three overall. Both solvers finished 12 of the same
cases. BSAT alone solved seven and Kissat alone solved four. BSAT returned
nine checked models and ten
[independently checked UNSAT answers](../benchmark_results/satcomp-holdout-checks.json)
(seven DRAT and three exhaustive).

### SAT tuning on the original holdout

Three SAT timeouts from this pack guided the model searches. In a
[60-second rerun](../benchmark_results/satcomp-model-recovery.json) with
default options, BSAT `9fa858f` timed out on all three. BSAT `90ac588`
solved two disjoint choice instances in 3.01 and 1.54 seconds and one
conditional support instance in 0.89 seconds. All three models passed
original-clause checks. Kissat solved the first two in the original
300-second run. These selected cases measure the effect of tuning.
Keep the original paired score and use fresh inputs to assess generalization.

The [seed checks](../benchmark_results/satcomp-choice-controls.json) used
solver seeds 1–8 with a 10-second cutoff. The two choice cases solved with
eight and three seeds respectively. The support case solved with all eight.
The single-pass cost update in `fe5b579` preserved all 19 solves and five
timeouts. Use the default seed for the head-to-head comparison.

### Independent 60-case comparison

The [validation sample](../benchmark_results/satcomp-validation.json)
contains ten SAT and ten UNSAT cases from each of 2023–2025. It excludes
the four earlier packs by GBD ID and limits compressed inputs to 2 MiB.
The [paired run](../benchmark_results/satcomp-validation-paired.json)
used the frozen BSAT `90ac588` release and the same Kissat 4.0.4 binary as
the 30-case comparison. Nine workers ran on macOS arm64 with background
testing and proof checks. Both solvers used their single-thread defaults.

```sh
python3 scripts/fetch_corpora.py fetch satcomp-validation
python3 scripts/compare_pinned.py --corpus satcomp-validation --kissat /path/to/kissat \
  --seed 20261219 --timeout 300 --workers 9 --output /tmp/validation.json
```

| Cutoff | Solver | SAT | UNSAT | Total | Mean PAR-2 |
|---|---|---:|---:|---:|---:|
| 60 s | BSAT | 17 | 12 | 29 | 66.13 s |
| 60 s | Kissat | 20 | 11 | **31** | 62.84 s |
| 300 s | BSAT | 20 | 18 | 38 | 243.95 s |
| 300 s | Kissat | 21 | 18 | **39** | 229.81 s |

At 300 seconds both solvers finished 34 of the same cases. BSAT alone
solved one SAT and three UNSAT cases. Kissat alone solved two SAT and
three UNSAT cases. Neither finished the remaining 17. The net difference
was one SAT case. Keep the two samples separate because they use different
inputs and BSAT revisions.

All 20 BSAT models passed original-clause checks. In separate proof runs
the frozen binary generated [18 binary DRAT proofs](../benchmark_results/satcomp-validation-checks.json).
The independent drat-trim checker verified all 18.

On validation instance `50019e44`, the [choice search control](../benchmark_results/satcomp-choice-controls.json)
took 0.098 seconds with default settings and 33.78 seconds with
`--no-choice-walk` on the same binary. Both runs returned checked models
within 60 seconds. The later `fe5b579` build also solved this case in the
control run. Its time is excluded from the paired table.

### Three seeds on 90 fresh cases

The [multiseed sample](../benchmark_results/satcomp-multiseed.json)
reserves 15 SAT and 15 UNSAT cases per year from 2023–2025. It excludes
the previous packs by GBD ID and caps compressed size at 5 MiB. Each
solver ran 90 cases at seeds 0, 1 and 2 with 20 wall seconds per trial.
The [runner](../scripts/compare_seeds.py) shuffles case and seed pairs,
then shuffles solver order within each pair. Nine workers ran on macOS
arm64 with background validation and proof checking.

```sh
python3 scripts/fetch_corpora.py fetch satcomp-multiseed
python3 scripts/compare_seeds.py --baseline /path/to/previous-bsat \
  --bsat bin/bsat --kissat /path/to/kissat --workers 9 --output /tmp/seeds.json
```

The [results](../benchmark_results/satcomp-multiseed-results.json) count
each case and seed as one trial. The last two columns count distinct inputs.

| Solver | SAT | UNSAT | Trials out of 270 | Mean PAR-2 | All seeds | Any seed |
|---|---:|---:|---:|---:|---:|---:|
| BSAT `ef655e5` | 44 | 48 | 92 | 27.84 s | 27 | 37 |
| BSAT `73ed1b8` | 47 | 48 | **95** | 27.55 s | 28 | 38 |
| Kissat 4.0.4 | 40 | 26 | 66 | 31.67 s | 16 | 28 |

BSAT `73ed1b8` solved 30, 32 and 33 cases by seed. Kissat solved 19,
24 and 23. The updated BSAT retained every baseline solve and added three
SAT trials across two cases. All 47 SAT assignments passed original-clause
checks. The [independent checks](../benchmark_results/satcomp-multiseed-checks.json)
cover all 16 distinct UNSAT results with 12 verified binary DRAT proofs
and four exhaustive checks. Repeated seeds share the same inputs. These
measurements apply to the 20-second cutoff, and the earlier 300-second
comparison used different cases.

A separate repeat of the three gains ran six jobs without concurrent
proof checks. The updated build solved all three again. The baseline
solved one in 18.61 seconds and timed out on the other two. The repeat
is recorded in `gain_repeat` and excluded from the table.

## Development controls

The [development measurements](../benchmark_results/satcomp-development-controls.json)
use inputs from the earlier samples. On `REGRandom-K4-L1-Seed5`, BSAT
`73ed1b8` took 1.37 seconds by default and timed out at 15 seconds with
`--no-auto-factor`. A separate DRAT proof verified. This input guided
the automatic factoring policy.

On 17 development cases at seeds 1 and 2 with 12 CPU seconds per trial,
the same build solved 30 of 34 trials by default, 27 with `--random-bursts`,
26 with `--stable-conflicts` and 29 with both. Keep the controls opt-in.
At fixed conflict limits, the propagation and VMTF changes preserved
the recorded search counters across 18 paired trials. Total CPU time
changed from 28.84 to 28.56 seconds. A difference this small needs
additional measurements before claiming a speedup.

## Isolate a change

```sh
python3 scripts/competition_matrix.py --pinned --full --timeout 60 \
  --profiles default no-support --seeds 1 2 --output /tmp/profiles.json
```

The [matrix runner](../scripts/competition_matrix.py) pairs profiles on the
same cases and solver seeds. The default pilot favors previously solved
cases. Use `--full` to check for losses outside a target family. Freeze a
separate holdout before tuning. Repeat close comparisons under matched
host load. For incremental use replay the same ordered additions, assumptions,
limits and checkpoints. A fresh process per query misses reuse and replay costs.

## Interpret diagnostics

- For a single CDCL solve, `--stats` splits work ticks into three
  non-overlapping counts. `Startup work` includes initial propagation
  and everything before entering the main loop, including early answers.
  `Periodic work` counts simplification rounds inside the loop.
  `Search work` covers the rest of the loop, including rephasing and
  any local search. These counters use the existing literal inspection
  clock with phase timers off. They measure the current solve only.
  With retained clauses the clock can include earlier queries.
- `--accounting` enables [inclusive phase timers](../src/accounting.c).
  Search includes preprocessing and propagation. Adding nested times double
  counts work. Compare speed with accounting off. The `pre_*` timers
  cover startup. The `periodic_*` timers measure individual passes in
  full periodic simplification rounds, included in `simplify`. The latter
  also includes round setup, cleanup and garbage collection.
- The `c Pass` lines aggregate work and effects per simplification pass.
  Additions and deletions count arena records, so rewriting a clause
  contributes to both. Units measure root trail growth. Unchanged counts
  successful calls with none of these effects. This misses other outputs
  such as a Gaussian matrix or saved phases. Some work such as allocating
  and sorting candidates contributes time without charging inspections.
- Parsed and final capacities measure requested storage for watches, arena,
  input, variables and other owned structures. Check temporary congruence
  storage and overlapping old and new cores during rebuilds separately.
  Measure process peak RSS for deployment sizing.
- For a hot-loop change compare work counters and proof prefixes at a fixed
  conflict limit, then repeat with normal deadlines. Matching counters can
  hide different trails. A conflict cap also disables the initial CLI
  shortcuts, so exercise those separately.
- Report solver, export and checker costs separately. A fast solve can
  still produce a proof that exceeds the checker's time or memory budget.

## Trace a long search

```sh
make MODE=diagnostic all
BSAT_TRACE_SEARCH=1 bin/bsat_diagnostic --accounting --time 300 input.cnf 2>trace.log
```

For one single-threaded decision query, the diagnostic executable emits
`c search-sample` records to stderr near 5, 30, 60, 120 and 300 CPU seconds
and at termination. Use the recorded CPU times. Subtract consecutive counts
to measure interval rates. Focused decisions, learned clauses, glue clauses
and restarts are totals minus their stable counts. A mode transition counts
as a restart in the mode being left. Owned bytes are capacity estimates.
The diagnostic build changes clause layout and instrumentation cost and can
follow a different search path. Confirm any gains with a release build.
