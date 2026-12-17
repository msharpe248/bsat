# Competition search experiments

## Support search against Kissat

BSAT `db2260e` solved 93 of 150 inputs at 300 seconds, one more than
Kissat 4.0.4. BSAT also led at 60 seconds and had lower mean PAR-2 at
both cutoffs. This is a single [paired run](../benchmark_results/satcomp-support-paired.json)
on the sample used to tune BSAT. The one-case margin needs confirmation
on independent inputs.

| Cutoff | Solver | SAT | UNSAT | Solved | Only this solver | Mean PAR-2 |
|---|---|---:|---:|---:|---:|---:|
| 60 s | BSAT | 41 | 37 | 78 | 30 | 61.48 s |
| 60 s | Kissat | 35 | 20 | 55 | 7 | 79.73 s |
| 300 s | BSAT | 48 | 45 | 93 | 17 | 246.16 s |
| 300 s | Kissat | 50 | 42 | 92 | 16 | 269.99 s |

The two solvers shared 76 solves at 300 seconds. BSAT kept all 88
solves from the [previous comparison](#matching-build-against-kissat)
and added five argumentation cases, all in under ten seconds each.
Kissat solved the same 92 inputs as before.

The runner used the same Kissat binary, pinned inputs, shuffle seed and
nine workers as before. It interleaved default single-threaded runs on
macOS arm64. Both scores come from the same executions. PAR-2 charges
twice the cutoff for a timeout. The runner checked SAT assignments against
the original clauses and compared UNSAT answers with the pinned labels.

Separate proof runs cover 44 of BSAT's 45 UNSAT inputs across builds.
These include the [five new gains](#conditional-support-search), the
[six matching gains](#matching-and-proof-checks) and
[33 earlier inputs](../benchmark_results/satcomp-wide-300s.json).
The score includes `mdp-28-14`, which matched its UNSAT label in 0.2602 s
but timed out during earlier proof generation.

To repeat the comparison from `competition/c`, build `db2260e` with
`make all`, fetch the pinned corpus with
`python3 scripts/fetch_corpora.py fetch satcomp-a89ca16` and run

```sh
python3 scripts/compare_pinned.py --kissat /path/to/kissat --workers 9 \
  --seed 20261217 --timeout 300 --output /tmp/support-paired.json
```

## Conditional support search

The [five proof runs](../benchmark_results/satcomp-support-proofs.json)
cover argumentation inputs that the matching build missed. The solver
used `--time 120 --stats --binary-proof --proof FILE`. The external checker
verified all five proofs. Timings below come from concurrent development
runs, separately from the timed competition comparison.

| Input | Search nodes | Solver CPU | drat-trim time |
|---|---:|---:|---:|
| WS, DC-ST | 32,469,641 | 12.156 s | 62.589 s |
| stb, DC-ST | 37,062,588 | 12.695 s | 73.696 s |
| ER 1, DC-ST | 2,998,752 | 0.968 s | 18.942 s |
| ER 2, DC-ST | 7,793,403 | 2.423 s | 44.189 s |
| ER 1, DC-AD | 3,864,470 | 0.926 s | 23.901 s |

A clause such as `¬g ∨ a ∨ b` requires at least one of `a` or `b` when
`g` is true. With `g ∨ x` it implies the unconditional row `a ∨ b ∨ x`.
With `¬x ∨ g`, selecting `x` activates the original requirement. The
solver tracks available choices and unmet rows in bit sets. It branches
on a row with the fewest available choices and removes options excluded
by a selected variable. When a branch fails it can log a RUP clause
blocking the decisions that led to it. Once the parent clause is available,
the checker can discard those child clauses.

The pass may ignore constraints, so it can only conclude UNSAT. If the
relaxation has a candidate solution or a limit is reached, CDCL takes
over. Bounds include 512 choices, 512 guards, 64 branching decisions
and 60 million nodes by default. Use `--support-budget 0` for the
earlier matching configuration. The small differential tests run with
`python3 tests/validate_support.py --solver bin/bsat --checker /path/to/drat-trim`.

## Matching build against Kissat

The [interleaved comparison](../benchmark_results/satcomp-matching-paired.json)
used BSAT `13c1b63` and Kissat 4.0.4 with default single-threaded options.
A seeded shuffle set the input order and the solver order within each
input. Nine workers ran the 300 jobs. Both cutoffs use the same runs.
The runner verified the input hashes, checked every SAT model against
the formula and compared UNSAT verdicts with the pinned labels.

| Cutoff | Solver | SAT | UNSAT | Solved | Only this solver | Mean PAR-2 |
|---|---|---:|---:|---:|---:|---:|
| 60 s | BSAT | 41 | 32 | 73 | 25 | 65.17 s |
| 60 s | Kissat | 35 | 20 | 55 | 7 | 79.72 s |
| 300 s | BSAT | 48 | 40 | 88 | 14 | 265.82 s |
| 300 s | Kissat | 50 | 42 | 92 | 18 | 269.94 s |

BSAT retained all 82 earlier solves and gained the six UNSAT cases below.
Kissat gained six over its earlier 86. BSAT had lower PAR-2 at both cutoffs
because its completed runs were faster in aggregate. Kissat solved four
more at 300 seconds. The sample has been used for tuning. The long-run
PAR-2 difference is small and machine load can affect close finishes.

```sh
python3 scripts/compare_pinned.py --kissat /path/to/kissat --workers 9 \
  --seed 20261217 --timeout 300 --output /tmp/paired.json
```

## Matching and proof checks

The [proof trials](../benchmark_results/satcomp-matching-proofs.json)
cover six previously unsolved inputs. BSAT refuted each before the first
CDCL conflict. Both text and binary DRAT proofs passed independent checks
with drat-trim. Solver wall times exclude checking. The trials used three
workers, a five-second solver limit and 120 seconds for the checker.

* On `php18-mixed`, 19 disjoint clauses compete for 18 slots. Binary
  implications reveal the mutual exclusions, including those encoded
  through intermediate variables. The two chessboard formulas yield
  242 rows for 240 slots and 200 rows for 198 slots.
* In both relativized pigeonhole cases, a primary choice activates another
  clause. The solver checks each implication and each pair of incompatible
  choices. It can recover the alignment from guards on permuted signed inputs.
* In clique coloring, two vertices picked for the clique must have an edge.
  Assigning the same color to both forbids that edge. The solver verifies
  those opposite implications before projecting vertex choices onto colors.

The check is incomplete. An unsuccessful search leaves the formula intact
for CDCL. Direct detection caps the table at 256 rows and 1,024 choices.
The layered check examines fewer than 1,024 variables, up to 20 primary
rows and 64 intermediate positions. Clause order can affect detection.
The solver checks every proposed exclusion before using the table.
The DRAT proof introduces conjunctions and disjunctions for projected
choices, then removes one row and column at a time. If a surviving row
uses the removed column, it inherits the removed row's slot. This preserves
the deficit until a row has no possible choice.

To test small examples and satisfiable controls, run
`python3 tests/validate_matching.py --solver bin/bsat --checker /path/to/drat-trim`.
The historical runs below predate this pass. Use `--no-matching` with
the current binary to disable it.

## Full sample with clause weighting

The [full run at 1f57b97](../benchmark_results/satcomp-weighted-300s.json)
retained all 79 previous solves and added three checked SAT models.
Folkman took 0.1997 seconds, fsf-2.35 took 0.3019 and fsf-2.9 took
0.4906. The three gains were present at both cutoffs. All 150 input
hashes and expected verdicts matched the pinned manifest.

| Build | Solved at 60 s | Mean PAR-2 at 60 s | Solved at 300 s | Mean PAR-2 at 300 s |
|---|---:|---:|---:|---:|
| BSAT 1f57b97 | 66 | 70.74 s | 82 | 291.45 s |
| BSAT 578f5a4 | 63 | 73.16 s | 79 | 303.54 s |
| CaDiCaL 3.0.1 | 53 | 82.96 s | 78 | 322.91 s |
| Kissat 4.0.4 | 52 | 81.89 s | 86 | 293.77 s |

The runner checked all 48 SAT models against their input clauses. The 34
UNSAT answers matched the labels and covered the same inputs as the
[previous run](#full-sample-with-the-wide-cover-default). Separate runs
verified proofs for 33 of those inputs. The timed run did not log proofs.

Kissat solved 13 cases BSAT missed. BSAT solved nine Kissat missed.
The reference scores come from [earlier trials](../benchmark_results/satcomp-references-300s.json)
with different machine load. This sample guided tuning, and small timing
differences need confirmation on independent inputs. To repeat the current
run from `competition/c` with the pinned corpus installed, use the release
binary and the same shuffle seed.

```sh
python3 scripts/suite_runner.py --corpus satcomp-a89ca16 --workers 9 --timeout 300 \
  --cutoff 60 --shuffle --seed 20261216 --solver weighted=bin/bsat \
  --output /tmp/weighted-300.json
```

## Weighted walk on sparse formulas

The [weighted walk trials](../benchmark_results/satcomp-weighted-walk.json)
targeted misses from the 79-solve run. A one-flip eligibility check after
DIMACS loading selected three of 150 original inputs and none of the 30
larger or 15 additional SCPC inputs. The report stores each sample's size
and eligible count in that order. The three selected cases informed the
design, so these results measure repeatability on known inputs.

| Input | Verified SAT at seeds 1–30 | Seed 1 walk CPU | Seed 1 flips |
|---|---:|---:|---:|
| Folkman-180-5383714 | 30 | 0.147 s | 694,267 |
| fsf-300-354-2-2-3-2.35 | 29 | 0.228 s | 1,004,262 |
| fsf-300-354-2-2-3-2.9 | 29 | 0.378 s | 1,710,913 |

Each trial used `--stats --accounting --time 3 --seed N` with six workers.
All 88 models passed independent clause checks. The two remaining trials
exhausted three million flips, fell back to CDCL and timed out. Use
`--weighted-walk 0` to reproduce the earlier search settings.

The walk starts with all variables false and unit clause weights. Each
variable's gain is the weighted sum of clauses it would satisfy minus
the weight it would break. The walk prefers maximum positive gain and
breaks ties by least recent flip. At a local minimum it increases the
weight of every unsatisfied clause by one or lowers weights above one
on satisfied clauses. It chooses the latter with probability 30% when
each clause has a uniform sign and 10% otherwise. It then picks an
unsatisfied clause at random and chooses between a random variable
and the best gain in that clause with equal probability.

## Full sample with the wide cover default

The [300-second run](../benchmark_results/satcomp-wide-300s.json) of
`578f5a4` solved 79 of the 150 pinned inputs. All 45 SAT models passed
clause checks. All 34 UNSAT verdicts matched the manifest. The timed
run did not request proofs. The 60-second column uses the same executions.

| Build | Solved at 60 s | Mean PAR-2 at 60 s | Solved at 300 s | Mean PAR-2 at 300 s |
|---|---:|---:|---:|---:|
| BSAT 578f5a4 | 63 | 73.16 s | 79 | 303.54 s |
| BSAT d286eca | 52 | 80.23 s | 72 | 332.23 s |
| CaDiCaL 3.0.1 | 53 | 82.96 s | 78 | 322.91 s |
| Kissat 4.0.4 | 52 | 81.89 s | 86 | 293.77 s |

The last three rows come from the [earlier comparison](../benchmark_results/satcomp-references-300s.json).
The new trial ran BSAT alone with nine workers. Machine load and scheduling
differed between trials. The one-case lead over CaDiCaL needs replication.

BSAT retained all 72 earlier solves. Four gains came from SCPC, where the
focused check confirmed the walk found models. The other three were
UNSAT cases (`pcmax-scheduling`, `constraints_18_0.3_2`, and `php17-mixed`)
that finished in 237–254 seconds. The walk cannot account for these gains.
Kissat solved 16 cases BSAT missed, while BSAT solved nine that Kissat missed.

Of the 34 UNSAT inputs, 31 already had verified proofs in the
[earlier fixed-build run](../benchmark_results/satcomp-proof-checks.json).
Separate binary DRAT runs with `578f5a4` verified two more, including
`php17-mixed`. All three new UNSAT gains therefore have proof coverage.
The remaining input, `mdp-28-14`, matched its UNSAT label in 0.257 seconds
without proof logging but timed out after 600 seconds with logging.
The 79-solve score counts this label match. Proof coverage is per input
across runs, not a certificate for each timed execution.

To repeat the BSAT run from `competition/c` after fetching the pinned sample,
use the release build and the following command.

```sh
python3 scripts/suite_runner.py --corpus satcomp-a89ca16 --workers 9 --timeout 300 \
  --cutoff 60 --shuffle --seed 20261216 --solver "wide=bin/bsat --weighted-walk 0" \
  --output /tmp/wide-300.json
```

## CLI default for wide covers

The CLI now limits the automatic walk to overlapping covers with at least
16 literals in every positive clause. The [focused check](../benchmark_results/satcomp-wide-cover.json)
used seed 1 and three CPU seconds per case. All 20 SCPC models passed
independent checking without a conflict. The three `x9` inputs skipped
the walk and timed out. These cases informed the width cutoff. It separates
the observed families, but does not establish an optimal threshold.
An explicit positive limit retains the broader eligibility rules.

The same report records eight 40-second CPU trials on the timetable input
before the change. None solved it, including runs without preprocessing,
chronological backtracking or restarts.

In the historical comparisons below, default BSAT had the walk disabled.
Use `--cover-walk 0` to reproduce that setting.

## Where the earlier 15-second comparison lost solves

The [original reference comparison](../benchmark_results/satcomp-references-15s.json)
contains ten instances solved by at least one reference solver and missed
by BSAT. The follow-up used `d286eca` with ten configurations, seed 1,
`--stats --accounting --time 5` and two workers. The [search profile data](../benchmark_results/satcomp-search-profiles.json)
includes decisions, conflicts, restarts, local search calls and flips, and
inclusive CPU times. All returned SAT assignments passed an independent
clause check. These are diagnostic runs on selected losses. They cannot
estimate a general solve rate.

* On the four missed SCPC instances, the default spent about 0.18–0.20 CPU
  seconds preprocessing. Disabling inprocessing saved most of that time
  and solved none. Always choosing positive phases cut decisions sharply
  but still solved none. VMTF, VSIDS and Luby restarts alone also missed all four.
* Periodic WalkSAT with saved phase feedback solved all four in 0.41–2.48
  CPU seconds. The solver reported a walk win on each. The next experiment
  isolated the walk before CDCL had any opportunity to change saved phases.
* Luby restarts and disabling congruence each solved `x9-10070`.
  Disabling inprocessing solved `brent_63_0.26`. The other four inputs
  remained open at this cutoff across all ten configurations.

## Initial walk on positive covers

Every SCPC input in the pinned sample combines negative binary exclusions
with long all-positive groups. For example, `SCPC-700-82` has 24,437
exclusions and 2,838 groups of 31–80 choices. A true decision can propagate
many false assignments. A complete assignment lets WalkSAT repair unmet
groups and conflicting pairs directly.

The [walk trials](../benchmark_results/satcomp-cover-walk.json) used all
five SCPC instances, including one outside the four prior misses. An
initial sweep varied the noise argument to `local_search_run` in the
standalone walk driver at seeds 1–3, with one million flips per trial.
Noise 0.4 solved 15/15 with at most 345,218 flips. At noise 0.5, 13/15
finished. The CLI trial therefore used noise 0.4 and a 500,000-flip cap.

The integrated trial ran `--seed N --stats --accounting --time 3 --cover-walk 500000`
on decompressed inputs. At seed 1 the five solves took 0.020–0.261 CPU
seconds each, with zero conflicts. At seeds 4–23 the walk solved 97 of 100.
Three attempts exhausted their flips and reached the CPU deadline in CDCL.
All 112 returned models across seeds 1–23 passed independent validation.
The extra seeds test variation on the same five formulas.

| Instance | Solves at seeds 4–23 | Median search CPU including timeouts |
|---|---:|---:|
| SCPC-700-82 | 20/20 | 0.048 s |
| SCPC-700-84 | 19/20 | 0.130 s |
| SCPC-700-86 | 20/20 | 0.064 s |
| SCPC-800-40 | 20/20 | 0.013 s |
| SCPC-800-44 | 18/20 | 0.117 s |

The first version accepted disjoint choice groups as well. On all 200
SATLIB flat100/flat200 inputs and 20 synthetic graph coloring cases, both
profiles solved all inputs, but the walk raised aggregate search CPU from
2.75 to 8.36 seconds. The final filter requires more positive occurrences
than variables. It skipped all 220 cases and preserved every conflict count.
The rerun took 2.72 seconds disabled and 2.74 enabled. The five SCPC
instances retained identical flip counts across all 23 seeds. The walk
was initially opt-in because evidence of a gain is concentrated in one family.

### Additional SCPC cases

After fixing the noise, flip limit and overlap condition, the
[additional sample](../benchmark_results/satcomp-scpc.json) used 15 other
labelled SAT formulas from the 2023 main track. The selection searched
the 2023–2025 SAT lists for SCPC files up to 2 MiB compressed and excluded
the two existing packs. All matches returned by this search came from 2023.
The [comparison](../benchmark_results/satcomp-scpc-15s.json) randomized
case and solver order with seed 20261219. It ran one solver at a time
alongside other benchmarks on macOS arm64. The references used the same
builds as the original comparison. Each model passed an independent clause
check. Each timeout cost 30 seconds in the mean PAR-2 score.

| Solver | Solved in 15 s | Mean PAR-2 |
|---|---:|---:|
| BSAT with `--cover-walk 500000` | 15/15 | 0.137 s |
| BSAT default | 1/15 | 28.670 s |
| Kissat 4.0.4 | 1/15 | 28.849 s |
| CaDiCaL 3.0.1 | 4/15 | 23.168 s |

The slowest successful walk took 0.4232 wall seconds. A separate check
at seeds 2–10 used a three-second CPU budget and solved 130/135 trials
without conflicts. Five exhausted the walk budget and timed out in CDCL.
All inputs in this additional set have the same structure and SAT label.

### Effect across the original competition sample

The [final 15-second comparison](../benchmark_results/satcomp-cover-final-15s.json)
used the same release binary for both profiles. Each of the 150 pinned
inputs ran twice, at seed 1 in randomized profile order. The baseline solved
24 SAT and 20 UNSAT cases. Enabling the walk solved 29 SAT and 20 UNSAT.
It gained exactly the five SCPC inputs and lost none. Mean PAR-2 fell from
21.8053 to 20.8189 seconds. The [earlier version before the disjoint-group
filter](../benchmark_results/satcomp-cover-trial-15s.json) had the same
five gains. The two comparisons overlapped other experiments. Use paired
results within a run since machine load affects the absolute solve count.

A one-flip check on the original and larger samples observed flips on
eight inputs, all in the original sample. The [longer paired check](../benchmark_results/satcomp-cover-eligible-300s.json)
ran these eight with the final build at seed 1. At 60 seconds the walk
solved five and default solved zero. At 300 seconds the walk solved six and
default solved two. Both solved `x9-10070` in about 77 seconds and timed out
on the other two `x9` inputs. Default solved `SCPC-800-40` in 98 seconds.
The walk solved all five SCPC inputs in under 0.32 seconds each. Timeouts
can leave the final flip count unavailable in the report.

## Preprocessing and the first mode switch

The [five-seed follow-up](../benchmark_results/satcomp-search-profiles.json)
used an eight-second CPU budget per run, with inclusive phase accounting.
The solver entered its first stable interval as soon as cumulative work
reached one million ticks, including initial preprocessing.

| Input | Default | No congruence | No symmetry | No inprocessing | Luby |
|---|---:|---:|---:|---:|---:|
| x9-10070 | 0/5 | 3/5 | 2/5 | 0/5 | 1/5 |
| brent_63_0.26 | 3/5 | 3/5 | 3/5 | 2/5 | 1/5 |

On `x9-10070` at seed 1, symmetry added zero clauses. A diagnostic build
measured 66,325 ticks for symmetry. With it enabled, preprocessing left the
work counter at 777,178 and the first mode switch occurred at conflict 363.
Without it, the counter stood at 710,853 and the switch occurred at conflict
442. Keeping symmetry enabled and raising only the first threshold by
66,325 reproduced the SAT solve at exactly 231,883 conflicts and 318,022
decisions. Adjusting for congruence work alone did not reproduce the
congruence result. Disabling that flag also changes periodic work.

On `brent_63_0.26`, default preprocessing already crossed the first mode
threshold before any conflicts. At seed 1 it left 115,394 clauses versus
115,317 without congruence. Skipping all inprocessing left 305,498.
The median preprocessing saving was about 0.42 seconds, and the faster
seed-1 solve did not persist across seeds. These measurements support
retaining the current preprocessing passes.

In a [paired trial on all 150 inputs](../benchmark_results/satcomp-first-mode-5s.json),
starting the first million-tick interval just before CDCL solved 37 cases
at five seconds, matching the default's 19 SAT and 18 UNSAT. It gained
both `brent_63` cases and `case9`, and lost one each from the Pyhäla,
DLTM and WS inputs. Mean PAR-2 changed from 7.73 to 7.68 seconds with
other jobs running. The solve tradeoff and small timing difference give
little support for changing the schedule. To repeat the trial, apply the
[experimental patch](../benchmark_results/satcomp-first-mode.patch) to a
separate checkout and compare both binaries with the initial walk off.

## Longer comparisons against the reference solvers

The [long comparison](../benchmark_results/satcomp-references-300s.json)
used the original 150 inputs, BSAT at `d286eca` with its defaults, and the
same reference binaries as the [earlier 15-second comparison](../benchmark_results/satcomp-references-15s.json).
Each binary ran once per input. The 60-second column counts answers returned
by then in the 300-second run. PAR-2 assigns twice the respective cutoff
to every timeout. The comparisons used nine workers, shuffled input and
solver order, and single-threaded processes on macOS arm64. Other benchmarks
ran concurrently. All completed SAT models passed independent checking.
UNSAT was compared with the pinned labels here. Proof checks ran separately.

| Solver | 60 s SAT | UNSAT | Total | Mean PAR-2 | 300 s SAT | UNSAT | Total | Mean PAR-2 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| BSAT default | 29 | 23 | 52 | 80.23 s | 41 | 31 | 72 | 332.23 s |
| CaDiCaL 3.0.1 | 37 | 16 | 53 | 82.96 s | 48 | 30 | 78 | 322.91 s |
| Kissat 4.0.4 | 32 | 20 | 52 | 81.89 s | 50 | 36 | 86 | 293.77 s |

At 300 seconds all three solved 55 common cases. BSAT alone solved six.
The references solved 24 cases that BSAT missed, including 19 solved by
both references. Four of those 19 were SCPC. The measured gap to Kissat
was nine SAT and five UNSAT cases in total solves. The separate eight-case
walk experiment above uses different runs and cannot be added to these totals.

### Where both references finished and BSAT timed out

The [19 missed cases](../benchmark_results/satcomp-shared-misses.json)
include 11 SAT and eight UNSAT inputs. The report joins the reference
times with the separate proof run by instance ID. That run verified
UNSAT on `pcmax-scheduling` and `constraints_18_0.3_2`. Its binary and
options differed from the reference trial, so those results do not
establish a speedup from any one change.

For 17 cases we compared `a0189fc` with and without `--cover-walk 500000`
using six workers, seed 1 and five CPU seconds per run. The two Ascon
entries have comparison data only. Search times include preprocessing.

* Default timed out on all 17. The walk returned four independently
  checked SCPC models without a CDCL decision in under 0.23 CPU seconds
  each. Default made 3,124–6,162 restarts on these inputs.
* Only `x9-12035` also triggered the walk. It spent 0.082 CPU seconds
  on 500,000 flips and timed out under both settings. This motivated the
  width restriction on the automatic walk.
* Preprocessing took 1.30 CPU seconds on `SC23_Timetable` and less than
  0.30 on each other default run. The timetable case made 6.23 million
  decisions for 42,004 conflicts. A ten-second follow-up at the same seed
  tried default, VSIDS, VMTF, Luby restarts and periodic local search.
  All five timed out. The counters alone cannot distinguish expensive
  propagation from poor branching choices.

## Proof checks after the Gaussian propagation fix

The [proof report](../benchmark_results/satcomp-proof-checks.json) covers
the 75 UNSAT inputs from the original sample and all 30 inputs from
`satcomp-large`. With `a0189fc`, the checker verified all 31 UNSAT proofs
from the first group and both UNSAT proofs from the second. All seven SAT
models from the second group passed clause checks. The remaining 65 runs
timed out. The solver had 300 seconds per input and the checker had a
separate 900 seconds per proof.

On `s38584.cnf.xz`, the solver kept scheduling a disabled Gaussian matrix
after exhausting its proof budget. The fix lets the matrix retain reasons
until a root backtrack without scheduling more work. The fixed solver
returned UNSAT in 0.752 seconds. In six separate runs with seeds 1–3,
both text and binary DRAT proofs verified in every case. Solver time
stayed below 0.8 seconds in each run.

The earlier run at `658b4bc` produced 30 verified proofs and seven checked
models. It used three workers and the fixed run used nine. The difference
in worker counts limits what we can attribute to the fix across the sample.

## Reproduction

Run from `competition/c`. The matrix command uses an external wall
timeout. To reproduce the CPU-limited measurements, pass `--time` to
the solver directly as described above.

```sh
make all
python3 scripts/fetch_corpora.py fetch satcomp-a89ca16 satcomp-large satcomp-scpc
python3 scripts/competition_matrix.py --pinned --scpc --profiles cover-walk \
  --timeout 5 --seeds 1 2 3 4 5 --output /tmp/scpc.json
python3 scripts/competition_matrix.py --pinned --full --profiles no-cover-walk cover-walk \
  --timeout 15 --output /tmp/cover-comparison.json
python3 scripts/suite_runner.py --corpus satcomp-scpc --workers 1 --timeout 15 \
  --solver "default=bin/bsat --cover-walk 0" --solver "cover=bin/bsat --cover-walk 500000" \
  --solver kissat=/path/to/kissat --solver cadical=/path/to/cadical \
  --output /tmp/scpc-references.json
python3 scripts/suite_runner.py --corpus satcomp-a89ca16 --workers 9 --timeout 300 \
  --cutoff 60 --shuffle --seed 20261216 --solver bsat=bin/bsat \
  --solver kissat=/path/to/kissat --solver cadical=/path/to/cadical \
  --output /tmp/references-300.json
python3 scripts/suite_runner.py --corpus satcomp-a89ca16 --expected UNSAT \
  --workers 9 --timeout 300 --shuffle --seed 20261217 --binary-proof \
  --checker /path/to/drat-trim --check-timeout 900 \
  --solver "cover=bin/bsat --cover-walk 500000" --output /tmp/proofs-original.json
python3 scripts/suite_runner.py --corpus satcomp-large \
  --workers 9 --timeout 300 --shuffle --seed 20261217 --binary-proof \
  --checker /path/to/drat-trim --check-timeout 900 \
  --solver "cover=bin/bsat --cover-walk 500000" --output /tmp/proofs-large.json
```

The commands reproduce the profiles and cutoffs. The reference trials
interleaved solver commands per instance using `suite_runner.run_one`.
The stock CLI groups the runs by solver. For the exact original BSAT
baseline, use the binary from `d286eca`. The recorded proof run shuffled
both groups together. The commands above shuffle each group separately.
