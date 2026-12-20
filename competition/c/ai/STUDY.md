# Competition study

See the [checked results](STUDY_RESULTS.md) for outcomes by experiment.

The historical sample uses six compressed-size quantiles from each of 24
named planning, puzzle, graph, scheduling and combinatorial families, up to
2 MiB compressed per input. Exclude all IDs listed in either recent main
track. This deliberately weights families equally. It cannot estimate the
score on the whole competition mix. The [manifest](results/study-baseline.json)
pins all 144 inputs. The holdout uses only explicitly identified, size-bounded
general-purpose families from the 278 reserved 2026 IDs. The selection code
is frozen in [study_pack.py](study_pack.py). No holdout timing or labels are
used to choose profiles, seeds or thresholds.

* Screen the 20 distinct initial BSAT profiles and Kissat on seeds 211 and
  223 for three wall seconds. The competition profile aliases default.
* Independently run default, horizon-heap and Kissat on seed 227 at 90 s.
* Use the same host and core per formula, shuffle mode order, and time
  proof-producing solver processes including input and inference. Check
  SAT models against the input and UNSAT certificates with DRAT-trim outside
  that budget. Charge twice the limit for a timeout. Reject missing results,
  failed checks, duplicate rows and disagreements in the analysis.
* Measure oracle headroom within BSAT, separately by run and with one choice
  per formula across both seeds. Compare a family selector trained on other
  formulas against a similarly trained global choice. Do not use a seed of
  the test formula for training.

## Reproduction

From competition/c, use the [managed hosts](README.md) and the [pinned
dependencies](LONG.md). On ai02 run the pack builder from the workspace
root with the mirror under keep/competition, e.g.

```sh
ssh ai02.homeip.net 'cd /opt/msharpe/bsat-ai && umask 077 && flock -n keep/job.lock python3 -B - baseline' <ai/study_pack.py
ssh ai02.homeip.net 'cd /opt/msharpe/bsat-ai/scratch/study && tar -cf - baseline' | tar -xf - -C "$BSAT_DATA_DIR"
ai/host ai01 study-baseline &
ai/host ai02 study-baseline
wait
```

Each host saves checked JSONL rows by core alongside a source snapshot
under keep. Only scratch contains bulk derived inputs and build products.

### Conventional search comparisons

See the [search results](../docs/CONVENTIONAL.md) for budgets, switches,
seed lists and checks. To repeat the restart and packing comparisons,
use the baseline pack above and run `study-switch` or `study-tiles`
on both hosts. The same pack supports `study-grid` for binary alternatives
and `study-reasons` for priority updates. Use the wide pack for
`study-averages` to compare focused restart sampling. The separate `study-wide` comparison uses the
[wide manifest](results/study-wide.json). Build it with the two SSH
commands above, replacing `baseline` with `wide`. The pack builder
excludes the baseline and fresh cases and skips the block puzzle family.
It selects the first and third size quartiles of the remaining inputs
in each of 23 families.

```sh
for stage in wide recheck picks
do
    ai/host ai01 "study-$stage" &
    pid=$!
    ai/host ai02 "study-$stage"
    wait "$pid"
done
for stage in switch tiles wide recheck picks seeds
do
    python3 -B ai/study_report.py "$stage"
done
python3 -B ai/study_report.py audit
```

The `recheck` stage repeats the four modes on seeds 761 and 769.
It orders core assignments by total solver time on seed 757, capped at
60 seconds per mode, and shifts the second seed by nine cores. Each
formula and seed keeps the same pinned core across all four modes.
The `seeds` report joins the original and repeated trials. It counts
solved runs, formulas solved at least once and formulas solved on all
three seeds separately. Resampling keeps all seeds of a formula together.

The `picks` stage compares default and specialists on the six wide
inputs where the original selector changed the profile. The new binary
alternatives route has a separate [proof check](check_pair_routes.py). Classification was
fixed before running seeds 797 and 809. Each host handles one seed of
each input. This selection includes the PCMAX development case. Use the
[separate local evaluation](../docs/CONVENTIONAL.md#automatic-specialist-selection)
to judge transfer to other inputs.

Run `study-modes`, `study-implications` and `study-closure` with the wide pack.
The last stage reuses the nine mode cases with seeds 991 and 997 at 20
seconds. Compare default and mixed to their respective `--binary-closure`
variants on the same core, with Kissat as a reference. Only completed
runs reliably print statistics, so count extra inspections and removals
separately from timing all runs, including timeouts.
Use the baseline pack for `study-crosscheck`, `study-scheduling`, `study-mixed`
and `study-closure-repeat`. The repeat tests the same five settings as
`study-closure` on the 18 mixed development formulas with seeds 1009 and
1013 at 12 seconds. The two sets of formulas are disjoint. Report each
time limit separately.
Use the [fresh pack](results/study-fresh.json) for `study-breadth`.
The breadth check includes all 69 inputs, with six seconds per trial
and two seeds. It compares default, specialists, mixed and Kissat.
With the same pack and solvers, `study-endurance` retries nine formulas
from nine families where at least one solver timed out in the short run.
Each has two new seeds (977 and 983) and a 120-second limit. Each
formula–seed pair runs on one core. Resample whole formulas across
families and keep the two seeds together. Report this selected subset
separately from the full sample.
For context see [phase lengths and binary coverage](../docs/CONVENTIONAL.md#binary-coverage-and-search-schedules).
Run each stage on both hosts. The label `cover-paired` is shorthand for
`--profile paired-modes --binary-cover`.

Build `general` and `j30` using the same two SSH commands as for
`baseline`. The [pack builder](study_pack.py) excludes the baseline,
fresh and wide selections and an additional frozen set of 25 historical
IDs found by matching names or IDs in the repository at `52a583b`.
All inputs are historical and outside the two recent main tracks.
Tests check compressed hashes against eight earlier packs. Different
encodings of one problem can still share structure.

The [general pack](results/study-general.json) uses the upper median by
compressed size of each of 18 preselected families. This excludes J30,
the previously studied block puzzles, mchess and tseitingrid (two easy
families for BSAT preprocessing), rphp and Schur. Run `study-general` on
both hosts. Each core compares default BSAT, mixed and Kissat in shuffled
order on one formula using seed 1019 and 180 wall seconds per solver.
The bootstrap resamples whole formulas. With one seed and one formula
per family this measures coverage, without estimating seed variation.

After the general comparison yielded only SAT models, we picked a
[separate set of 12 new inputs](results/study-proofs.json) to exercise
proof generation. The pack builder lists the exact names. Build `proofs`
as above and run `study-proofs` on both hosts. Each family contributes
two cases, one per machine, with seed 1049 at 90 seconds. Compare
default and Kissat. Verify all returned answers independently of the
file names. Report proof sizes and checker times for common UNSAT solves
separately. Bootstrap within families. Keep this targeted panel separate
from the 180-second sample.

The `study-refute` follow-up reuses the proofs pack and excludes the
three inputs BSAT solved without CDCL conflicts. That leaves nine
inputs, including earlier timeouts. Compare seeds 1087 and 1091 at
30 seconds per solver on both hosts. These inputs were used during
development. Report them separately from independent evidence.

| Setting | Change from default |
|---|---|
| `short` | `--short-clauses` |
| `thin` | `--reduce-fraction=.25 --reduce-increment=25` |
| `thin-short` | Both changes |
| `heap-only` | `--vsids --no-alternating` |

Run default BSAT and Kissat alongside them. Compare conflicts and proof
bytes only for matching verified UNSAT runs. Resample whole formulas
across families, keeping seeds together.

Repeat on the same pack using `study-refute-repeat` at 30 s for six
new seeds (1103, 1109, 1117, 1123, 1129 and 1151). This diagnostic
selects Battleship 1, clique coloring 2 and Gripper 4 after inspecting
the development runs. Each had a BSAT solve over one second. Cross
`heap-only` and `thin-short` in a two-by-two comparison with the same
Kissat control. Report each formula separately. This measures seed
sensitivity on three selected formulas and cannot establish transfer.

For the branching comparison use `study-branching` with the proofs pack,
the same three inputs and six fresh seeds (1201, 1213, 1217, 1223, 1229,
1231). Compare `--adaptive-branch` with default, VSIDS without alternation,
VSIDS with normal phase changes (`--profile horizon-heap --heap-after=0`)
and Kissat at 30 seconds. Count sample winners on completed searches
only. Use all runs for PAR-2. Repeating these formulas measures seed
sensitivity, with three independent formulas at most.

Run `study-focused-order` on the same proofs pack at 30 seconds using
seeds 1291, 1297, 1301, 1303, 1307, 1319. Compare adaptive branching
with and without alternation, fixed VSIDS without alternation, default
and Kissat. This isolates the effect of the phase schedule when both
branching orders remain available.

Run `study-gripper` on both hosts with the proofs pack. Assign each
seed from 1401 through 1418 a separate pinned core and run nine
settings in shuffled order at 30 s on Gripper 4. The controls are
default, Kissat, fixed VSIDS and fixed VMTF without alternation, and
adaptive branching with normal phase changes. Compare focused adaptive
branching against each of those and against three one-change variants.

| Variant | Change to `--adaptive-branch --no-alternating` |
|---|---|
| periodic | Replace the adaptive flag with `--periodic-branch` |
| root-restart | Add `--no-reuse-trail` |
| no-rephase | Add `--no-rephase` |

Resample paired seeds on this single input. Compare conflict counts,
restarts, reused levels and proof sizes only on shared verified
refutations. PAR-2 includes all trials. Do not infer family-level
effects from the variation over seeds.

To separate stable-phase behavior on the same input, run
`python3 -B ai/study.py local OUT phase-controls ROOT` with an empty
output directory and a root containing `bin/bsat`, `checker`,
`drat-trim.c` and the proofs pack. Use seeds 1461–1466 and three
local workers at 40 seconds per run. Cross `--stable-saved-phases`
and `--stable-focused-restarts` with adaptive branching enabled.
Include default and focused adaptive as references. Compare solver
time separately from checking time and keep local timings separate
from the Linux results. Local workers have no CPU affinity.

Use `gripper-check` as the pack name with the pinned mirror builder
and run `study-gripper-check` on both hosts. These [three other
inputs](results/study-gripper-check.json) are fresh 22 (shuffled
Gripper 10u), baseline 48 (Gripper 10) and wide 14 (Gripper 11).
They have appeared in earlier studies. Run seeds 1451–1456 at 30 s
and compare default, adaptive focused, periodic focused, adaptive
focused without rephasing, and Kissat. Keep the per-input results
separate. The two Gripper 10u encodings are related.

For a transfer check run `study-focus-transfer` on both hosts using
the general pack with Gripper excluded. Use seeds 1481 and 1483 at
15 s for each of 17 families. Repeat the stable-phase comparisons,
include fixed focused VSIDS and periodic focused branching, and
compare with default and Kissat. Keep all modes for a formula and seed
on one core. Resample formulas with both seeds together. One input
per family limits the scope of any family-specific result.

Run `study-focus-search` on the baseline pack with the same modes,
a 10 s limit and seeds 1531, 1543 and 1549. Use baseline indices 17,
29, 44, 67, 68 and 126, the non-Gripper defaults taking at least
0.7 s and finishing on seed 211 at 3 s. This intentionally selects
for measurable search on previously solved cases. Keep the results
separate from the general pack.

Run `study-j30` on both hosts with the [J30 pack](results/study-j30.json).
Use every remaining J30 formula (seven) at 45 seconds, with seed 1033 on
one host and 1039 on the other. Alternate the seed assignment by formula.
Group the bounds and encodings of each of the three project IDs together
when resampling. With only three projects, intervals are descriptive.

| Setting | Options beyond paired modes and binary cover |
|---|---|
| `cover-paired` | None |
| `cover-full` | `--binary-closure` |
| `cover-selective` | `--selective-closure` |
| `cover-stable` | `--stable-conflicts` |
| `project-scheduling` | `--stable-conflicts --selective-closure` |

Default and Kissat run alongside these five settings. Only completed
solves reliably print counters. Include every run in the scores.

Build the [calendar pack](results/study-calendar.json) from the pinned
mirror with the same commands, substituting `calendar` for `baseline`.
Run `study-calendar` on both hosts. The J30 pool is exhausted, so this
tests transfer to five timetable inputs, two course inputs and both
remaining PCMAX inputs. The pack builder lists the exact names. Use
60 seconds, seeds 1051 and 1061 and 18 distinct pinned cores. Compare
default, cover-paired, cover-selective, project-scheduling and Kissat.
Resample whole formulas within families, keeping both seeds together.

For a separate synthetic scheduling check, run
`python3 -B ai/jobshop.py "$BSAT_DATA_DIR"` and compare the resulting
`jobshop/manifest.json` with the [pinned hashes](results/study-jobshop.json).
Use `study-jobshop` on both hosts with the same five settings as calendar.
At each of 14, 16 and 18 jobs, generate three independent projects
(seeds 51000 through 51008 in order). Each job visits every machine once
in random order with integer durations from 1 through 10. There is one
fewer machine than jobs. For each size, set deadlines at 115%, 120%
and 125% of the larger of longest job and busiest machine, rounding up.
These deadlines apply to different instances. They do not form a sweep
over a single project. Use 20 seconds and solver seeds 1093 and 1097.
Check each model against both the CNF and the original schedule and
verify every refutation with DRAT-trim. Resample whole instances.
Report these generated cases separately from competition results.

Run `study-jobshop-cost` on both hosts with the same job-shop pack
and seeds 1181 and 1187. At 20 seconds compare default and Kissat with
`--preprocess-budget=0` alone and with `--no-inprocess` added. The
budget suppresses startup work while periodic database simplification
can still run. Compare total time and propagation counts only over
cases solved by all settings. Include every run in PAR-2. These are
repeat measurements on the same nine generated projects.

Build the [budgets pack](results/study-budgets.json) with
`python3 -B ai/jobshop.py "$BSAT_DATA_DIR" budgets`. The generator uses
13, 15 and 17 jobs, deadlines of 115%, 125% and 145%, and generation
seeds 52000–52008. Run `study-budgets` on both hosts at 20 seconds
with seeds 1259 and 1277. Compare default, no startup preprocessing,
`--adaptive-preprocess`, both adaptive flags and Kissat. Decode and
check every SAT schedule. Keep the same instances together in resampling.

Use `study-budget-repeat` for the same comparison on the earlier nine
job shops at 20 seconds with seeds 1321 and 1327. This checks the
more difficult projects used during development, including the project
that timed out on every earlier run. Keep these results separate.

For a wider regression check run `study-adaptive-check` against the
previous general pack. Compare each adaptive flag separately and
together, default and Kissat at 15 seconds with seed 1283. Resample
the 18 formulas across families. Solver counters are available only on
completed runs. Use all trials for PAR-2.

Generate the [startup pack](results/study-startup.json) with
`python3 -B ai/jobshop.py "$BSAT_DATA_DIR" startup`. Use 15, 17 and
19 jobs with deadlines of 115%, 130% and 155%, generation seeds
53000–53008. Run `study-startup` on both hosts with solver seeds 1423
and 1427. Run `study-startup-repeat` on the earlier jobshop pack
with seeds 1433 and 1439. Each setting has 20 seconds. Compare default,
zero startup budget, adaptive and deferred preprocessing and Kissat.
Record the conflict threshold and first periodic pass. Report these
counters on completed searches only, including those with no periodic
passes. Check each SAT model against the schedule as well as the CNF.

Run `study-work-delay` on startup (seeds 1511, 1523) and
`study-work-repeat` on jobshop (1493, 1499) on both hosts. Keep the
20 s limit. Compare the work-only and deferred policies against
default, zero startup budget and Kissat with statistics. For each
joint solve compare every collected BSAT counter except the two
policy parameters. Report timeouts separately. Identical counters
alone cannot establish identical proof contents.

Use `study-shop-gap` on the jobshop pack to test which Kissat
features affect three costly shared refutations (indices 4, 6, 7).
Use seeds 1561–1566 at 20 s each. Include BSAT default and work-only.
Run Kissat 4.0.4 with statistics in every arm. Disable one option
at a time relative to stock using `--preprocess=0`, `--factor=0`,
`--vivify=0` or `--stable=0`. Compare coverage and PAR-2 on all
trials, then time and counters on paired completions per project.
A timer includes writing the proof. The checker runs separately.
An ablation includes all downstream changes to search.

To check the host effect, run `ai/host ai01 study-shop-ai01` and
`ai/host ai02 study-shop-ai02` with the jobshop pack. Each host
repeats every shop-gap cell, with the same randomized order within
a project and seed. Pin each seed to its own physical core (1–6)
for all three projects. Both hosts use six workers. BSAT builds use
the usual native optimization flags. Record binary digests and check
the SHA-256 of each verified proof across hosts. Only completed
searches supply final counters and proof digests. The 20 s wall
limit includes proof output and excludes checking and hashing.

For a compilation control, use `study-target-ai01` on ai01 and
`study-target-ai02` on ai02. On each host build both native BSAT
and BSAT targeting x86-64-v3 with the same optimization level and LTO.
Compare default and work-only using both binaries at 40 s with proof
checking. Projects 4 and 6 with seeds 1561–1563 include every original
BSAT timeout. Pin the six project and seed pairs to distinct cores
on both hosts. This targeted repeat has different concurrency per
project and a longer deadline. Keep its timings separate from the
full comparison. Check the v3 binary hashes before attributing a
difference to machines running identical binaries.

On ai02 repeat with `study-target-reverse` to check for order
effects. Reverse the four modes within each project and seed block,
leaving all other settings and core assignments unchanged. Check
that native and v3 solver digests match their first-run counterparts.
Treat the repeat as a check on the same six cases.

Replay the individual host stages with `ai/study_report.py` using
the action name without the `study-` prefix. Run
`python3 -B ai/study_report.py shop-hosts` and
`python3 -B ai/study_report.py shop-targets` to pair the full schedules.
The reports give per-mode and per-project coverage, proof and counter
matches, and median paired wall-time ratios on common solves. They
also show outcomes for the original timeouts. A timeout contributes
only to the coverage counts in these comparisons.

For a separate local CPU breakdown, run
`python3 -B ai/jobshop_passes.py "$BSAT_DATA_DIR" bin/bsat CHECKER`
with the jobshop pack and the path to DRAT-trim in place of CHECKER.
It measures work-only and deferred on projects 4, 6 and 7 at seed 1553,
checks each proof and writes CSV. Compare the proof digests within
each project. The [local timings](results/jobshop-passes.csv) are
intrusive, inclusive CPU seconds and separate from Linux wall times.

Run `python3 -B ai/study.py local OUT shop-passes ROOT` separately
with the same local layout as phase-controls and the jobshop pack.
Use projects 4, 6 and 7, seeds 1571, 1579 and 1583 and a 20 s limit.
Each of three local workers handles one seed without CPU affinity.
Compare default, work-only and adding either `--no-subsumption` or
`--no-probing` to work-only. These switches affect multiple operations.
Compare against work-only within this run with accounting off.

To isolate traversal work, `python3 -B ai/closure_cost.py` checks the
[local counters](results/closure-cost.csv) from the 11 earlier J30
formulas in baseline, fresh and wide. To measure them again, append
`PACK_DIR bin/bsat CHECKER` and redirect standard output to a new CSV.
The pack directory must contain all three input packs. Both modes run
with paired modes, binary cover and binary proofs. The script checks
early answers and excludes that pair from the equal-conflict totals.
These diagnostic calls are separate from the timed study inventory.

The report commands read the shipped results. To check a new run,
copy both sets of `core-*.jsonl` to separate local directories. Pass
the stage and both sets of files to `python3 -B ai/study_report.py`.
The [schedule](study.py) pins inputs and host assignments. Missing,
duplicate or inconsistent rows fail validation.

## Adaptive backtracking

`--profile dynamic` applies the [DynamicSAT](https://doi.org/10.4230/LIPIcs.CP.2025.34)
clause-change trigger and UCB reward to BSAT. Every 100 decisions, count
learned additions and reduction deletions. At 30% of the current original
clause count start an epoch. Sample thresholds 100, 90, 110 and suppression
of new chronological jumps. Choose the arm with the highest score
`−mean(window LBD) + 2 × sqrt(log(total samples) / arm samples)`. Exclude empty windows. Restart estimation after another 30%
change and at least eight samples. Deterministic exploration replaces the
paper's random warm-up. The off arm preserves reason levels and watch repair
for earlier chronological assignments. Explicit `--chrono-levels` or
`--no-chrono` disables tuning. No tuning on assumptions or learned reuse.

## Watch storage

`--profile compact` or `--compact-watches` starts with two slots per
populated literal and grows by 50%. The propagation loop skips copying
an unmoved suffix on conflict and uses memmove for overlapping ranges.
Run `python3 -B ai/watch_check.py "$BSAT_DATA_DIR/baseline"` to compare
the two implementations at 300 conflicts. On the local arm64 release build,
all 144 runs had identical verdicts, models, search counts and proof bytes.
[Final owned watch capacity](results/study-watch.csv) fell on 130 cases,
by 15.1% at the median and 15.3% in aggregate. These figures measure one
data structure at the end of search. Peak process RSS also includes the
clause arena, heap, preprocessing data and allocator overhead.

### Tighter growth and cache behavior

Use `--profile watch-tight` when watch storage matters. It counts the
initial watches in a separate pass, uses compact growth and enables
`--watch-cache` to prefetch the next list and skip redundant writes.
Combining lean allocation with compact watches limits growth to 25%
for lists with at least 32 slots. Explicit `--no-compact-watches` and
`--no-watch-cache` still take precedence.

The [fixed-work measurements](results/study-watch-tight.csv) compare six
settings on the same 144 historical cases on arm64 macOS. We ran three
shuffled rounds per case with six workers and a limit of 300 conflicts.
All 2,592 launches agreed within each case on exit status, model, decision,
propagation and conflict counts, and SHA-256 digest of proof output.
This checks parity during collection. Many runs hit the conflict limit.

| Setting | Initial watch bytes | Final watch bytes | Parse CPU (s) | Propagation CPU (s) |
|---|---:|---:|---:|---:|
| Default | 784,103,520 | 941,976,704 | 2.320 | 11.344 |
| Compact | 632,702,080 | 798,052,080 | 2.461 | 11.393 |
| Lean | 553,484,384 | 819,217,264 | 2.211 | 11.345 |
| Default with watch cache | 784,103,520 | 941,976,704 | 2.316 | 11.321 |
| Watch-tight without cache | 553,484,384 | 740,862,480 | 2.203 | 11.569 |
| Watch-tight | 553,484,384 | 740,862,480 | 2.210 | 11.495 |

Each column sums per-formula medians. Watch-tight saved 29.4% of initial
and 21.4% of final watch capacity against default. Propagation CPU time
increased by 1.34% (paired 95% interval 0.25% to 2.90%). Disabling the
cache raised that estimate to 1.99%. Enabling just the cache on default
saved an estimated 0.20% (−0.27% to 0.67%). These exploratory intervals
resample formulas within families. Timing includes accounting overhead.

To replay the summary or collect fresh measurements, run from competition/c.

```sh
python3 -B ai/watch_check.py --report ai/results/study-watch-tight.csv
make -j8 all
python3 -B ai/watch_check.py --tight "$BSAT_DATA_DIR/baseline" > "$BSAT_DATA_DIR/watch.csv"
python3 -B ai/watch_check.py --report "$BSAT_DATA_DIR/watch.csv"
```

## Native controls

On arm64 macOS run eight local workers, with no affinity pinning.
Use 5 s on seeds 229 and 233 for default, compact, dynamic, fixed jump
thresholds 90, 110 and disabled new jumps, and a two-by-two comparison
of probing on/off with default and delayed heap branching. The fixed
100 threshold is default. Compare only within the same experiment.

```sh
mkdir -p "$BSAT_DATA_DIR"/{bin,native}
cp bin/bsat "$BSAT_DATA_DIR/bin/"
cc -O2 "$BSAT_DATA_DIR/drat-trim.c" -o "$BSAT_DATA_DIR/checker"
python3 -B ai/study.py local "$BSAT_DATA_DIR/native" native "$BSAT_DATA_DIR"
python3 -B ai/study_report.py native "$BSAT_DATA_DIR"/native/core-*.jsonl
```

## Backbone experiment

This is a conceptual replication of [NeuroBack](https://proceedings.iclr.cc/paper_files/paper/2024/file/2f27964513a28d034530bfdd117ea31d-Paper-Conference.pdf).
We reproduce supervised backbone phase learning, a 0.9 confidence gate
and one initial phase intervention. BSAT, a small two-round signed graph
network, generated training data and shorter budgets replace the paper's
Kissat integration, transformer architecture, DataBack and 5,000 s runs.

Generate 2,048 planted 3-SAT and 2,048 list coloring problems with 60
variables, plus 256 larger test problems per family with 90 variables.
Random signed permutations remove polarity shortcuts. Intersect satisfying
models and require the next one to flip at least one remaining candidate.
Each new clause implies the earlier blocking clauses because the candidate
set only shrinks. UNSAT establishes all remaining phases as forced. An
empty intersection also terminates. Train only on forced labels. The two
family models start with pooled weights and fine-tune on their own split.
Test inputs are excluded from fitting. The signed architecture reverses
its output if a variable's positive and negative literal nodes are swapped.

```sh
make -j6 shared
python3 -B ai/test_backbone.py
python3 -B ai/backbone_data.py "$BSAT_DATA_DIR/backbone.jsonl.gz"
ai/host ai02 backbone-fit
```

The GPU training job uses the existing workspace lock, temperature checks
and cooldown policy. The training corpus and Python environment stay under
scratch. The export, held-out metrics, reference logits and source stay in keep.

### Matched intervention and transfer

Use default, pooled phases and a control using the same confidence mask
with random phases from a separate generator. Run `study-neural` on the
same two hosts as above for both 10 s seeds (239, 241) on all 144 cases,
plus 300 s (251) on 36 preselected inputs spanning all 24 families. The
long subset rotates within each 18-formula block so each core gets two.
Run `special` like `native` locally, adding both specialists to all three
controls. This separate test uses 48 new formulas per family, 180 to 360
variables, two seeds (257, 263) at 5 s. All are satisfiable by construction.
No solver receives a ground-truth label. Compare against both default and
random before attributing a speedup to learned signs.

## Independence and final decision

Fourteen historical IDs also occur in earlier satcomp JSON reports. Use the
historical sample strictly for development. No ID from the 278 reserved
inputs appears in those reports. Before opening that pack, choose a native
candidate with the lowest mean PAR-2 among the non-default native controls,
breaking ties in schedule order. Include default, that candidate, the
best fixed BSAT arm from the three-second screen, the pooled phase network
and Kissat. Deduplicate modes. Use seeds 269 and 271 with 60 s per trial.
Report all modes regardless of ranking and make no subsequent changes
based on these timings. This limited holdout is a check of transfer to the
eligible families. Its score cannot be extrapolated to all 278 inputs.

Store retrieved per-core files from both hosts under separate directories
to preserve identically named shards. Merge with
`python3 -B ai/study_save.py STAGE HOST1/core-*.jsonl HOST2/core-*.jsonl`
and print statistics with `python3 -B ai/study_report.py STAGE`.
The 95% intervals use 10,000 paired resamples of formulas within family,
keeping all seeds together. They condition on this family mix.

Use `--profile backbone` for pooled inference, `backbone-planted` or
`backbone-listcolor` for a specialist, and `backbone-random` for the
matched control. Each network has 120 parameters. After preprocessing
it makes two passes over the original signed literal graph, then sets
saved polarities for unassigned, live variables above the gate. Decisions
remain reversible. The control uses the same pooled logits and a separate
generator to randomize the selected signs. Explicit AI phase switches
override the profile. Skip inference for assumptions, retained learning,
disabled phase saving, allocation failure, inputs over eight million
literal and clause-end entries, or more than 500,000 variables. With
statistics enabled a flushed backbone-event records scored, selected,
changed and CPU seconds, even if later search times out.

Install the trained backbone.h under ai/models and the reference.json
and metrics.json exports under ai/results with the backbone- prefix.
Run `make test-ai` to compare all 270 reference logits and signed flips.

### Exploratory follow-up to saturated transfer results

Run the same five modes on seeds 277 and 281, locally. Stage `large`
uses 48 larger planted inputs of 3,000 to 7,500 variables and five
seconds. Stage `graphs` uses 24 historical development formulas from
clqcolor, fclqcolor, grid and frb at ten seconds. These are exploratory
transfer checks and do not change the frozen holdout decision.

The frozen comparison uses `--chrono-levels=110` and `--profile auto`
alongside default, backbone and Kissat. The [72 eligible cases](results/study-final.json)
come from the general-purpose family allowlist and are capped at 8 MiB
compressed, one million variables and two million clauses. Rebuild with
`final` in place of `baseline` in the pack and transfer commands. Run
`ai/host ai01 study-final` and `ai/host ai02 study-final`. Score only the
full 720-cell matrix.

### Stable phase follow-up

The stable-mode diagnostic motivated a separate local experiment with
both phase stores updated. The 48-formula exploratory comparison uses
5 s on seeds 283 and 293 for default, pooled and matched random phases
with saved phases alone or with target phases too. Freeze the repeat on
192 fresh planted formulas, 3,000 to 7,500 variables, 5 s on seeds 307
and 311. Compare default with the two target interventions. On the same
seeds repeat that three-way comparison on all 144 historical inputs at
10 s. Keep these separate from the frozen five-arm 2026 comparison.

Reproduce locally using the native launch command with stages `target`,
`repeat` and `transfer` and distinct output folders. Add `--backbone-target`
to a backbone profile to enable the intervention. It leaves the best
saved trail unmodified. The generated studies pin the exact DIMACS bytes
using [the input digests](results/study-generated.sha256). The stable
target switch was developed separately and was absent from the frozen
holdout binary.
