# BSAT learning experiments · archived

**Neural development closed on 19 December 2026.** We stopped training,
dataset expansion and deployment work. The competition default runs
without learned advice. The existing opt-in profiles, model weights,
training code, benchmark tooling and results remain available for replay.
No GPU service or scheduled training is required.

The [10,000-formula selector](DIVERSE.md) trailed its hand-written
control by two solved runs on 2,000 trials. Neither independent
[decision test](DECISIONS.md) cleared the predeclared improvement
threshold. In the [historical follow-up](CLASSIC.md), the network
added zero solves over default at both five and thirty seconds.
See [how the papers measured their gains](RUNTIME.md#what-the-published-improvements-measure)
for the limits of that conclusion. The research plan below is historical.
The active competition work focuses on [conventional CDCL performance](../docs/CONVENTIONAL.md).

[Rebuild every model from scratch](TRAINING.md) or verify the shipped checkpoints.

The current competition CLI remains the baseline. A profile bundles option
defaults. Explicit flags win in either order. Learned advice may influence
search and preprocessing choices only. Propagation, result checks and proof
obligations remain with BSAT. Train offline, run inference in C on the CPU.

The [competition study results](STUDY_RESULTS.md) summarize 31,948 solver calls,
including independent 2026 checks against Kissat. The [protocol](STUDY.md)
covers dynamic backtracking, compact watches, CPU backbone prediction
and specialist training. The [family comparisons](FOCUS.md) cover the
optional witness, timetable, packing and lean profiles. See the
[local search and routing results](WALK.md) for neural flips, predicted
progress, learned restart phases, offline rule search and automatic routing.
The [timing study](RUNTIME.md) covers the 2 KiB flip table, training on
elapsed time, comparisons with fixed policies and data sources in the literature.

The [mixed workload experiment](DIVERSE.md) compares training on 6,000
and 10,000 formulas. It includes a separate test of the deployed CPU
selector, `--profile diverse`, against `--profile diverse-rules`.

The [search decision study](DECISIONS.md) compares variable, phase and
restart interventions with linear and neural scoring on identical
search prefixes. The [historical follow-up](CLASSIC.md) tests phase
saving, branching, restarts and watch allocation. See also
[what the published results measure](RUNTIME.md#what-the-published-improvements-measure).

For the larger three-head model, solver-feedback policy, CPU costs and
paired results, see [General CPU advice](GENERAL.md).

For repeated decisions during longer searches and their fixed heap control,
see [Branching during long searches](HORIZON.md). The [heap timing and policy
study](HEAP.md) compares switch times, restart trail reuse and a single
learned departure from heap branching. The [30-second comparison](LONG.md)
tests the fixed switch against default BSAT and Kissat on 36 fresh formulas.
[Stall prediction](STALL.md) tests whether a small network can detect
a stalled search and choose a single intervention after the switch.

## Archived roadmap and acceptance criteria

1. **AI-1** Give conventional and experimental configurations names, expose
   their settings and test override precedence.
2. **AI-2** Extract formula features once and collect search statistics.
3. **AI-3** Generate repeatable multi-profile runs, group instances by family
   before splitting and keep raw data disposable.
4. **AI-4** Learn a profile selector. Compare against every fixed profile,
   including the existing CLI, charging the full cost of inference.
5. **AI-5** Explore restart policies online with a bandit that accounts for
   search effort.
6. **AI-6** Predict initial phases with a literal and clause graph network.
7. **AI-7** Evaluate a separate variable priority head and ablate each head.
8. **AI-8** Rank eligible learned clauses and select preprocessing settings.
   Keep the existing protection and proof checks.
9. **AI-9** Train a policy with solver feedback. Start with one action per
   formula before considering repeated decisions.
10. **AI-10** Validate with unseen families, multiple seeds, independent SAT
    model checks and UNSAT proof checks. Compare solved counts, PAR-2, memory
    and inference overhead against BSAT and Kissat. Require a separate full
    competition-scale evaluation before proposing any default change.

Research starting points include
[NeuroBack](https://proceedings.iclr.cc/paper_files/paper/2024/file/2f27964513a28d034530bfdd117ea31d-Paper-Conference.pdf),
[GraSS](https://arxiv.org/abs/2405.11024),
[DynamicSAT](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.CP.2025.34)
and [one-shot solver feedback](https://proceedings.iclr.cc/paper_files/paper/2026/hash/a04c50c0bd6937760a3b89ee10010c96-Abstract-Conference.html).

## Training workspace

Use one dedicated directory per machine. On ai01 use
`/opt1/msharpe/bsat-ai`. On ai02 the data volume is mounted at
`/opt`, so use `/opt/msharpe/bsat-ai`. Preserve `keep/` for models,
source snapshots, logs and manifests. Use `scratch/` for environments,
builds, caches, temporary files and regenerated examples. Give each GPU
periodic idle time even when cool, pause early when hot, and require a
temperature check before starting or resuming training.

See the [historical competition archive](../docs/BENCHMARKING.md#historical-competition-archive)
for compressed inputs on ai02 and the reserved 2026 evaluation set.

## Using the pilot

Run these commands from `competition/c`. All inference uses embedded float or int8
arrays. Building and running BSAT requires no GPU, Python or model download.

```sh
make -j6 all
bin/bsat --list-profiles
bin/bsat --profile structured --no-factor --show-profile
bin/bsat --profile timed --show-profile --features example.cnf
bin/bsat --profile coloring --ai-reuse example.cnf
bin/bsat --profile online --stats example.cnf
bin/bsat --profile assignment --stats example.cnf
bin/bsat --profile neural --no-ai-order example.cnf
bin/bsat --profile adaptive --ai-rank example.cnf
bin/bsat --profile general --no-general-retain example.cnf
bin/bsat --profile general-hybrid --stats example.cnf
make test-ai
```

| Profile | Changes from competition defaults |
| --- | --- |
| `competition`, `default` | None. All learning is off. |
| `structured` | Explicit factoring and conflict-counted stable restarts |
| `coloring` | Disable probing and symmetry, enable random bursts and conflict-counted stable restarts |
| `scheduling` | Disable alternating search modes |
| `random` | Disable alternating modes, probing and symmetry |
| `auto` | Select one of the five conventional configurations after DIMACS parsing |
| `timed` | Select from the same five options using a policy fitted to CPU time |
| `race` | Select among the five fixed profiles with a network trained on competition timings |
| `hybrid` | Use race with assignment cover and walk, partial-state phase advice and adaptive walk budgets |
| `assignment` | Combine the timed selector with assignment cover and assignment walk |
| `scaled` | Select from the same five options using larger training formulas and absolute time differences |
| `online` | Start with coloring without bursts, then choose once after 128 learned clauses |
| `general` | Distilled phase, priority and retention advice with confidence thresholds |
| `general-hybrid` | Use solver rewards to select a subset of general advice or abstain |
| `horizon` | Reconsider branching from search statistics every 8,192 learns after the first 1,024 |
| `horizon-heap` | Use heap branching after 1,024 learned clauses or an explicit `--heap-after N` |
| `stall` | Predict a stall and optionally change branching for one window after at least 9,216 learns |
| `heap-policy` | Use the same 1,024-clause prefix with up to one learned change lasting 8,192 conflicts |
| `neural` | Seed phases and variable priorities from the graph network |
| `adaptive` | Choose whether to use short randomized bursts at eligible focused restarts |

Use `--ai-phase`, `--ai-order`, `--ai-bandit`, `--ai-rank` or `--ai-reuse`
independently, or prefix a name with `no-` to disable it. Only one clause
ranker can be active. Choose `--ai-rank` for recent use or `--ai-reuse`
for predicted use in the next interval. An explicit burst switch
overrides the adaptive profile. The last named profile wins. Inspect
`auto`, `timed` or `scaled` with an input file to see the chosen profile. Proof restrictions
take precedence. These are CLI presets. The public library ABI is unchanged.

For a single CNF, `--profile online` keeps the trail, learned clauses and
proof stream. It skips inference if search ends early. Use `--stats` to see
the 12 scaled features in `c prefix` and the action in `c continuation`. The final
summary reports `off` if the threshold was never reached. Use
`--continuation learned` (the default) or force one of these actions.

| Action | Effect on the rest of search |
| --- | --- |
| `keep` | Continue unchanged |
| `vsids` | Switch to VSIDS and stop alternating modes |
| `lrb` | Start recency-weighted VSIDS with a fresh conflict history |
| `bursts` | Enable short randomized bursts at eligible restarts |
| `reuse` | Enable the future-use clause ranker |

Use `--continuation guarded` to run the same model only when all 12
features lie within their individual training minima and maxima. A value
outside that range produces `c prefix-outside-training-range` and `keep`.
The evaluation CSV records this as `abstain`. The range check is a
heuristic and cannot detect every unfamiliar combination.

The policy skips actions that conflict with explicit options. A conflicting
forced action is an error. Nonfinite scores or a failed LRB allocation
leave the search unchanged. Multi-query and parallel modes are excluded.

### Assignment searches

Use `bin/bsat --profile assignment --stats input.cnf` for the tested
combination. It is equivalent to `--profile timed --assignment-cover
--assignment-walk`. BSAT tries an inferred exact cover, then a walk, then
ordinary solving under the selected profile. Both searches are off by
default and can be enabled independently with any profile. The corresponding
`--no-assignment-cover` and `--no-assignment-walk` switches cancel them.

`--assignment-walk` tries a
min-conflicts search before ordinary preprocessing. A positive clause
represents a row of choices. Binary implications through auxiliary
variables reveal which choices exclude each other. The walk starts
greedily and repairs a conflicting row at a time. It checks the complete
assignment against the input before returning SAT and never infers UNSAT.
The solver resumes its normal path if the trial fails or does not apply.

`--assignment-cover` uses the same binary exclusions to infer two groups
of mutually exclusive choices per option. With exactly two groups per
row on average, it tries to cover every row and group once. It branches
on the smallest remaining column and reshuffles ties after 2,048 plus
four times the row count in search nodes. Only a checked SAT witness
ends the solve. See [preprocessing](../docs/PREPROCESSING.md#binary-linked-choices).

Both searches simplify the input under the root assignments in private
storage. Positive rows must be disjoint. Other clauses must be binary
or Horn (at most one positive literal). A walk alone requires a mixed
binary implication. Cover also accepts direct pairwise exclusions.
Wider Horn rules are checked during auxiliary reconstruction.
It skips assumptions, LRAT and conflict- or decision-limited solves.
The caps in `src/assignment_walk.c` include 350,000 variables, 8,192 rows,
128 choices per row, four million directed exclusions, 50,000 moves and
a shared 32 million work limit. Use `--stats` to inspect cover nodes,
walk moves and outcomes. `fallback` includes inputs that failed the
eligibility checks.

### Competition trials

See [competition experiments](COMPETITION.md) for the historical audit,
training and evaluation splits, GPU commands, and paired measurements.
`--profile race` and `--profile hybrid` are experimental. Use
`--no-ai-partial`, `--no-adaptive-walk`, `--no-assignment-cover` or
`--no-assignment-walk` to isolate changes in hybrid. The independent
`--watch-cache` experiment can be added to any profile.

## Reproducing training

Use `ai/host ai01 status` or `ai/host ai02 status` to see disk usage and GPU
temperature. Run the following sequence for either host. The same commands
work after cleaning. SSH must already have a trusted host key.

```sh
ai/host ai01 setup
ai/host ai01 verify
ai/host ai01 collect
ai/host ai01 train
```

* `setup` installs pinned PyTorch and NumPy in a disposable virtual environment.
  `verify` tests the uploaded source on CPU. `collect` builds a fresh solver
  and generates deterministic CPU search traces. `train` uses GPU 0 on that
  host. Supply the same checkout to both steps.
* ai01 trains the profile policy and clause scorer on the 3080 Ti. ai02
  trains the graph model on the 3090. Run both independently. Keep the
  terminal connected until completion, including the final cooling period.
* A GPU job checks temperature at startup and between batches every five
  seconds. It synchronizes pending CUDA work and idles at least two minutes
  after ten minutes of work, at 78°C, and at job end. Startup and resumption
  require at most 65°C. While warm, it checks every 15 seconds for up to
  15 more minutes. A missing sensor or failed cooldown ends the job. These
  are application settings. The scripts leave GPU clocks, power and fans alone.
* The timestamped `keep/*-train/` directory holds the checkpoint, manifest,
  log, and exported `graph.h` or `selector.h`. New runs also save a source
  archive. The embedded pilot headers and manifests live in `ai/models/`.
  To promote a new checkpoint, copy its header and manifest into that
  directory, renaming the manifest to `graph.json` or `selector.json`.
  Refresh the PyTorch references in `test_ai.py` or `tests/test_feedback.c`, verify C parity
  and repeat the paired evaluation. GPU reductions can vary across runs.
* **Reclaim space** with `ai/host ai01 clean` or `ai/host ai02 clean`.
  The command deletes just that workspace's `scratch/`, including the
  virtual environment, caches, builds and raw data. A workspace marker and
  exclusive job lock protect cleanup. Save any hand-edited files in `keep/`.
  No background services are installed.

For the second round, use `measure` instead of `collect` and `fit` instead of
`train` on each host. The two rounds write separate raw files. The 3080 Ti
exports `timed.h` and the 3090 exports `reuse.h`. Their manifests record the
SHA-256 of the training data. The header and manifest naming convention is
the same as for the first round.

For `scaled`, retain the ai01 measurements from `ai/host ai01 measure`.
Run `ai/host ai01 scale` and `ai/host ai02 scale` on the same checkout.
Then run `ai/host ai01 fit-scale`. The launcher copies the ai02 timing
records under the job lock, stages them in a local temporary directory
and removes that copy on exit. The merged data lives in ai01 scratch.
Use `keep/*-fit-scale/` for the checkpoint, exported header, log and manifest.

For the continuation policy, run `ai/host ai01 prefix` and
`ai/host ai02 prefix`. Both run eight generators with seeds 1 and 2, a
0.4 s CPU limit per action and binary proof logging. Keep a formula and
seed only when all actions reached identical prefix features. Train with
`ai/host ai01 fit-online` on indices 0–119. The checkpoint contains both
the search model and a control trained on the original ten formula features.
Only the search model ships in `online.h`. To replay on ai02 indices 120–239,
copy that run's `weights.pt` into a local temporary directory and pass
its absolute path as `BSAT_MODEL_DIR` to `ai/host ai02 score-online`.
Replay looks up forced-action costs. It does not time inference or validate
UNSAT proofs. Some generators can repeat the same structure in a new order.

## What the models learn

The continuation model reads two size features and ten measurements
of decisions, propagations, clause lengths, LBD, glue, restarts, trail
coverage, work and minimization. See `ai_continue` for scaling. Both
continuation networks have a 12-unit tanh hidden layer. Each output
predicts the difference between mean log cost within a matched block
and that action's log cost. Cost is CPU PAR-2 plus 2 ms.

The selector uses ten features from the original clauses. In order they
encode log variable count, log clause count, log clause density, proportions
of unit, binary, ternary and wider-than-six clauses, positive literal fraction,
Horn fraction, and log mean squared width. See `src/profiles.c` for scaling.
`--features` prints them and exits. `--training-trace` also emits search data
as DIMACS comments and can produce large output.

The pilot uses 180 formulas each from uniform and planted 3-SAT, graph
coloring and timetabling. The selector adds 60 queens and 60 Latin square
formulas. Each action gets a 4,000-conflict budget. The work proxy counts
propagations plus five times decisions plus twenty times conflicts. Relative
log costs yield rewards from zero to −4, with −5 for a timeout. Omit rows
where all actions time out. Train a 12-unit tanh policy on expected reward,
entropy and regression to centered rewards. This is a one-step contextual
bandit. It does not optimize end-to-end wall time directly.

The graph network sends four learned values per clause to positive and
negative occurrence channels. A shared 12-unit layer predicts phase from
checked SAT assignments and priority from normalized final VSIDS activity.
Only live unassigned variables receive hints. Phase saving and the existing
branching heuristics take over immediately. Skip the pass above one million
variables or four million input entries, counting clause separators, or if
the graph buffer cannot be allocated.

The online UCB1 policy compares plain and eight-decision burst windows using
glue clauses earned per unit of solver work. The clause ranker predicts recent
use from log width, LBD and activity. Recent use is a proxy for future value.
Ranking affects the activity tie-break within an LBD group only after lock,
core and protection checks. None of these predictors can assert a literal,
add a constraint or declare a result.

## Pilot evaluation

Run locally with the repository corpora and external Kissat and drat-trim
binaries. Set `KISSAT` and `CHECKER` to their paths. The timing includes
process launch, parsing, inference, search and proof production. Witness and
proof checks run separately. A timeout costs twice the wall-clock limit.

```sh
python3 -B ai/evaluate.py --kissat "$KISSAT" --checker "$CHECKER" --out /tmp/generated.jsonl
python3 -B ai/evaluate.py --kissat "$KISSAT" --checker "$CHECKER" --competition --seconds 4 --jobs 4 --out /tmp/profiles.jsonl
python3 -B ai/evaluate.py --kissat "$KISSAT" --checker "$CHECKER" --competition --controls --seconds 4 --jobs 5 --out /tmp/controls.jsonl
```

[Per-run results](pilot.csv) give wall seconds or `timeout`. Generated rows
use the generator index. Competition rows use a zero-based index into each
SHA-verified pack sorted by filename. We used solver revision `8c6f076`,
Kissat 4.0.4 and seeds 1 and 2. Conventional alternatives and single graph
heads ran in a separate control pass with five workers versus four in the
main comparison. Small timing differences can reflect machine load.

The one-second synthetic holdout contains ten formulas each for pigeonhole,
constrained vertex cover and not-all-equal SAT. Every BSAT configuration
solved 60/60 runs. Kissat solved 58/60. The harder pilot uses 15 competition
formulas selected for graph, placement and scheduling tasks. Each solved
run has a checked model or DRAT proof.

For a startup check, we limited the 247,375-variable timetable at
`satcomp-validation` index 2 to one decision with `--preprocess-budget 0`.
Across seven interleaved runs per mode on macOS, median wall time and
peak RSS were 88 ms and 83 MiB for competition, 89 ms and 91 MiB for
auto, and 116 ms and 104 MiB for neural. The graph pass guided 243,947
variables. These measurements include loading the formula.

| Four-second competition pilot | Solved runs / 30 | Mean PAR-2 (s) |
| --- | ---: | ---: |
| Competition baseline | 11 | 5.375 |
| Structured | 10 | 5.807 |
| Coloring | 13 | 5.170 |
| Scheduling | 10 | 5.523 |
| Random | 12 | 5.178 |
| Auto | 13 | 5.168 |
| Neural | 10 | 5.592 |
| Adaptive | 11 | 5.434 |
| AI phase alone | 11 | 5.408 |
| AI order alone | 11 | 5.411 |
| AI rank alone | 12 | 5.266 |
| Kissat | 7 | 6.487 |

Auto chose coloring on every competition formula. Both solved the same 13
runs. Their two additional solves over baseline came from one path-planning
formula, `mrpp_4x4_12_12`, under both seeds. This sample shows no advantage
from learned selection over the best fixed configuration. The two graph
heads together lost one run. Keep learning opt-in.

The pilots cover AI-1 through AI-9. AI-10 remains open at competition scale.
See the follow-up below for larger instances, measured costs and longer
cutoffs. Reserve a new untouched set for the full evaluation.

## Second round

The models in solver revision `5e07d13` are optional. Training used 100 larger
formulas in each of eight families. Uniform and planted 3-SAT, coloring,
timetabling, queens and Latin squares are joined by exact cover with triples
and balanced graph partitioning. The two new commands for each host are

```sh
ai/host ai01 measure
ai/host ai01 fit
ai/host ai02 measure
ai/host ai02 fit
```

* **Timed selector.** We measured the five fixed profiles on seeds 1 and 2
  with proof writing and a 0.35 s solver CPU limit. Each worker had one
  child and recorded both child CPU time and elapsed wall time. The objective
  uses mean CPU cost with a 0.70 s penalty for unknown. It downweights near
  ties and ignores all-timeout rows. Feature normalization is folded into
  the exported first layer. Leaving out each family in turn gave a mean
  cost of 0.116 s, compared with 0.129 s for competition and 0.103 s for
  random. A second fit to the same data produced an identical C header.
* **Future clause use.** The dedicated diagnostic training build samples
  about 1 in 16 eligible candidates before deletion. It retains the sample
  until the next reduction to observe propagation, analysis or conflict use.
  Incomplete intervals contribute no label. Of 121,748 completed observations,
  7.8% recorded use. Logistic regression uses log width, log LBD, log activity
  and the solver's recent-use counter. With timetabling and queens held out,
  mean squared probability error was 0.0701 versus 0.0714 for the training
  base rate. The exported model was refit to all observations. Ordinary
  builds have no sampling fields and do not force retention.

### Transfer to new families

Each run used a one-second wall limit with DRAT production. The five
families were independent sets, agent routing, signed exactly-one constraints,
sum-free partitions and hypergraph two-coloring. Each host handled 16
formulas per family. The repeat swapped hosts, used seeds 3 and 4 in place
of 1 and 2, and added the remaining fixed profiles and a no-probing control.

| Mode | [First run](results/transfer.csv) | [Repeat](results/replicate.csv) |
| --- | ---: | ---: |
| Competition | 302/320 | 299/320 |
| Auto | 288/320 | 287/320 |
| Timed | 304/320 | 302/320 |
| Rank | 302/320 | 299/320 |
| Reuse | 301/320 | 301/320 |
| Coloring | 289/320 | 287/320 |
| Random | 302/320 | 296/320 |
| Scheduling | — | 302/320 |
| Structured | — | 303/320 |

Both extra solves for timed in the first run came from one independent-set
formula. On the repeat it gained three runs on three formulas. The fixed
structured profile did better overall in the repeat. Keep all options
available for experiments. To repeat on both hosts, set `DRAT_TRIM_DIR`
to the absolute local directory containing `drat-trim.c`. Run
`ai/host ai01 transfer` and `ai/host ai02 transfer`, then replace `transfer`
with `replicate`. The verified logs are in `keep/*-transfer/results.jsonl`
and `keep/*-replicate/results.jsonl`.

### Longer competition tests

All counts refer to formula and seed pairs. The CSV files record elapsed
wall seconds or timeout. A blank verified field means no arm answered for
that pair. Independent checking of witnesses and proofs is outside the
timeout. Jobs shared a development machine, so near-cutoff timing and
small differences between passes should be treated as approximate.

The [extended comparison](results/extended.csv) used 12 seconds and seeds
1, 2 and 3. We kept the first pilot's two motion-planning cases separate
from the 16 additional cases.

| Configuration | Additional cases | Repeated cases | Total | Mean PAR-2 |
| --- | ---: | ---: | ---: | ---: |
| Competition | 27/48 | 3/6 | 30/54 | 11.054 s |
| Coloring | 30/48 | 6/6 | 36/54 | 9.098 s |
| Rank | 27/48 | 3/6 | 30/54 | 10.980 s |
| Kissat | 16/48 | 6/6 | 22/54 | 15.844 s |

A [separate pass](results/feedback.csv) over the same 54 pairs repeated
the baseline alongside the new models. Both learned improvements came
entirely from a single timetable, multiseed index 51. Timed picked coloring
on 11 formulas, scheduling and random on three each, and competition on one.

| Mode | Solved | Mean PAR-2 |
| --- | ---: | ---: |
| Competition | 30/54 | 11.089 s |
| Random | 32/54 | 10.379 s |
| Timed | 32/54 | 10.588 s |
| Reuse | 33/54 | 10.277 s |

The [switch experiment](results/ablation.csv) tested just the two
formulas where coloring gained runs. In these columns, `only-probing`
means change probing alone by disabling it, and `except-probing` means
turn it back on in coloring. On the motion-planning case, disabling probing
alone gave 3/3 and restoring it lost all three. On the timetable case,
disabling probing alone gave 1/3. Coloring without bursts solved all six
pairs and averaged 4.99 s versus 7.33 s with bursts. Selection of those
cases makes this an exploratory result.

On [12 other timetables](results/timetables.csv) at 20 seconds, coloring
and Kissat each solved 4/24, competition 3/24, coloring plus reuse 1/24
and reuse alone 0/24. This follow-up does not support general adoption of
the learned ranker.

Kissat solved the [two consistent misses](results/misses.csv), block
packing and graceful graph labeling, on both seeds. None of the nine BSAT
arms did. A [48-configuration screen](results/screen.csv) used seed 1 on
Linux with one host per input. Nothing solved the block puzzle on ai01.
Four configurations solved graph labeling on ai02. Three used `--lrb`.
In a [paired repeat](results/lrb.csv) on ai02, `--lrb` solved seeds 1 and
4 of six while competition solved none. The same flag timed out on the
development machine for seeds 1 through 3. This result is sensitive to the
environment and seed.

### Choosing after 128 learned clauses

The [CPU replay](results/online-replay.csv) used 733 matched training
decisions on ai01 and 785 separate decisions on ai02. The search model
solved 632/785. The formula-only model and fixed LRB each solved 633.
Leaving search unchanged solved 598. The five actions together covered
655 decisions. Replay sums CPU PAR-2 in seconds and excludes early solves.

Live trials below include early solves, inference and proof production.
Every answer passed a model or DRAT check. Counts are formula and seed
pairs. All `online` results in this section use `--continuation learned`.

| Configuration | [New generated cases](results/online.csv) | [Repeated competition formulas](results/online-pinned.csv) |
| --- | ---: | ---: |
| Competition | 303/320 | 18/34 |
| Coloring | 290/320 | 22/34 |
| Timed | 304/320 | — |
| Online | 295/320 | 20/34 |
| Keep | 292/320 | 22/34 |
| LRB after prefix | 293/320 | 20/34 |
| VSIDS after prefix | 296/320 | — |
| Kissat | — | 14/34 |

* **Generated.** Five transfer families, indices 32–63, two seeds and a
  one-second wall limit. Online made 99 decisions. Its eight losses to
  competition all came from independent sets. Even choosing the best
  of the five measured actions per run would cover only 299 pairs.
* **Starting options.** On [32 more independent sets](results/starts.csv)
  with two seeds, online solved 53/64. Restoring probing gave 56, symmetry
  alone gave 52 and both gave 56. Also restoring the default restart
  settings gave 58 versus 57 for competition and timed. One extra solve
  took 0.994 s with action `keep`. The apparent lead is within timing noise.
* **Competition.** Seeds 4 and 5 on 17 extended formulas with a 12 s
  limit. We omitted a89ca16 index 56 due to proof-checking cost. Online
  beat Kissat on ten runs and lost four. All ten wins finished before
  inference. The two wins over default BSAT also occurred with `keep`.
  Switching to VSIDS lost both seeds of timetable multiseed 51 against
  `keep`. This sample gives no evidence that the network beat the fixed
  alternatives. Several tools shared the development machine.

To repeat the two Linux tests, set `DRAT_TRIM_DIR` and run
`ai/host HOST online-test` and `ai/host HOST starts` on each host. Combine
the two logs per test with `ai/paired.py` and expect 320 and 64 pairs.

### When to leave search unchanged

On the 17 repeated competition formulas, 14 of 34 runs ended before a
decision. All 20 remaining prefixes had at least one feature outside
the training range in a replay stopped after 129 conflicts. The optional
guard uses extrema from the same 733 training records as the network.

* On [four selected formulas with fresh seeds](results/guard-pinned.csv),
  guarded, keep and Kissat solved 4/8 each. Unrestricted online solved 3/8.
  Guarded preserved both timetable solves in about 5.1 s each and missed
  a graph labeling solve that online finished in 11.96 s. Kissat alone
  solved the block puzzle on both seeds.
* On [five generated families](results/guard.csv), guarded abstained 20
  times, ran the model 73 times and never reached a decision 227 times.
  It solved 300/320, compared with 301 for online, 297 for keep, 303 for
  competition and 305 for timed. The guard lost two runs on independent
  set 123 and gained one near the cutoff. Leave it optional. Use
  `ai/host HOST guard` on both machines for indices 96–127.

### Does learned selection beat a fixed profile?

The [first batch](results/controls.csv) and [repeat](results/controls-repeat.csv)
each used 160 fresh generated formulas, two seeds, a one-second wall limit,
six workers and Kissat 4.0.4. Each family contributed 32 formulas per batch.
These are short generated tests. The competition results above use separate
inputs and cutoffs.

| Solver | Seeds 1 and 2 | Seeds 3 and 4 | Total | Mean PAR-2 |
| --- | ---: | ---: | ---: | ---: |
| Competition | 296 | 306 | 602/640 | 0.1639 s |
| Structured | 295 | 308 | 603/640 | 0.1649 s |
| Scheduling | 302 | 307 | 609/640 | 0.1501 s |
| Timed | 302 | 307 | 609/640 | 0.1512 s |
| Kissat | 290 | 307 | 597/640 | 0.1764 s |

Timed and scheduling solved exactly the same runs. All 12 extra solves
over Kissat came from seven independent-set formulas in the first batch.
Timed selected scheduling for all 128 independent-set runs. The repeat
changed both formulas and seeds, so their effects cannot be separated.
The results favor testing scheduling directly on this family. Keep the
competition defaults and require a gain over fixed profiles before adding
further decisions to the model. Future training should include larger
examples with search statistics representative of the target workloads.

Run from `competition/c` with the same external checker and Kissat binaries.

```sh
python3 -B ai/generalize.py --start 128 --count 32 --seeds 1 2 --kissat "$KISSAT" --checker "$CHECKER" --out /tmp/controls.jsonl
python3 -B ai/generalize.py --start 160 --count 32 --seeds 3 4 --kissat "$KISSAT" --checker "$CHECKER" --out /tmp/repeat.jsonl
python3 -B ai/paired.py --expected 640 --by-family --reference kissat /tmp/controls.jsonl /tmp/repeat.jsonl
```

### Larger training formulas

The `scaled` selector keeps the ten inputs and 12 hidden units of `timed`.
It adds 400 examples to the original 800. The new examples include lesson
scheduling, Latin square completion, disjoint rook placements, grid
routing and independent sets. The largest training formula had 207,796
variables. Each fixed profile ran with seeds 1 and 2 and a 1.5 s CPU
limit. Training checks SAT models and answer consistency. Independent
UNSAT proof checking is part of the live evaluation.

The [cross-host comparison](results/scaled-training.csv) uses both seeds
for each formula. Each fold tests the larger examples from one host
after fitting on the original data and the other host's larger examples.
The five choice columns count formulas. Scores look up measured costs
and omit inference. The original policy was refit with its original seed
and data. Expanded changes only the dataset. Scaled also weights the
loss by the difference in seconds between the slowest and fastest mean
CPU PAR-2 on each formula, giving little weight to near-ties.

| Policy | Solved runs | Mean CPU PAR-2 |
| --- | ---: | ---: |
| Timed | 665/800 | 0.713 s |
| Expanded | 651/800 | 0.752 s |
| Scaled | 662/800 | 0.724 s |
| Best fixed by PAR-2 (competition) | 656/800 | 0.750 s |

The final scaled model fits all 1,200 training examples. These folds guided
model development. Use separate formulas to judge performance.

### Live selector comparison

Each entry below gives solved formula and seed pairs, then mean wall
PAR-2 in seconds. On [80 fresh larger formulas](results/scaled.csv) the
two selectors chose differently on 36 formulas but solved exactly the
same pairs as fixed coloring. On [17 repeated competition inputs](results/scaled-pinned.csv)
scaled missed four pairs that coloring solved. Two were a89ca16 index 93,
where scaled chose structured and timed chose scheduling. Keep scaled
experimental. The additional data did not improve on timed in these tests.

| Setting | Larger, 2 s, seeds 3 and 4 | Competition, 12 s, seeds 8 and 9 |
| --- | ---: | ---: |
| Competition | 144/160, 0.578 | 18/34, 11.429 |
| Structured | 140/160, 0.748 | 17/34, 12.609 |
| Coloring | 146/160, 0.531 | 22/34, 9.402 |
| Scheduling | 135/160, 0.767 | 17/34, 12.374 |
| Random | 138/160, 0.723 | 20/34, 10.507 |
| Timed | 146/160, 0.528 | 20/34, 10.563 |
| Scaled | 146/160, 0.538 | 18/34, 11.878 |
| Kissat 4.0.4 | 147/160, 0.499 | 13/34, 16.138 |

For the generated sample use `python3 -B ai/generalize.py --scaled --start 80
--count 16 --jobs 7 --seconds 2 --seeds 3 4 --kissat "$KISSAT" --checker
"$CHECKER" --out /tmp/scaled.jsonl`. Larger experiments use separate worker
processes for generation and checking. Timings include solver startup,
inference, preprocessing and proof production. Local builds and tests
shared the development machine during parts of these runs.

### Assignment profile results

Two [held-out batches](results/assignment-cover.csv) used 160 generated
formulas with two seeds each, seven workers and a 2 s wall limit. Each
timeout costs 4 s in PAR-2. All returned models and refutations passed
independent checks. The `combined` column used the explicit switches
equivalent to `--profile assignment`.

| Configuration | Batch 1 | Batch 2 | Overall | Mean PAR-2 |
| --- | ---: | ---: | ---: | ---: |
| Competition | 136/160 | 139/160 | 275/320 | 0.744 s |
| Timed | 137/160 | 143/160 | 280/320 | 0.704 s |
| Timed with walk | 143/160 | 144/160 | 287/320 | 0.529 s |
| Timed with cover | 154/160 | 157/160 | 311/320 | 0.278 s |
| Assignment | 160/160 | 158/160 | 318/320 | 0.100 s |
| Kissat 4.0.4 | 145/160 | 141/160 | 286/320 | 0.625 s |

All 31 additional solves over timed with walk came from Latin grids,
across 16 distinct formulas. There were no losses. Mean PAR-2 fell by
81.0% (95% paired bootstrap interval 69.2% to 88.4%, resampling formulas
within families). Cover produced 60 verified models on 64 grid runs.
Ordinary search solved two more. Every configuration timed out on both
seeds of grid 145. The walk supplied all 128 lesson and rook models.
The `combined-selected` column identifies the successful search,
`fallback` indicates ordinary solving and `unreported` indicates missing
final stats. Kissat was faster on traffic, averaging 99 ms versus 148 ms.

A [separate check](results/assignment-timetable.csv) used 24 generated
timetables with shuffled variable IDs and no planted solution. Each
teacher and class has one lesson per slot. Cover found checked models on
46/48 runs, compared with 15/48 for timed with walk and 20/48 for Kissat.
All configurations timed out on both seeds of timetable 166. Local test
builds overlapped this check, so treat its timings as exploratory.

A seed sensitivity check on the two missed formulas used seeds 17–48
and one CPU second per run. The assignment profile found a verified
cover on grid 145 in 1/32 runs on ai01 and timetable 166 in 11/32 runs
on ai02. These selected repeats are excluded from the benchmark totals.

These gains apply to specific encodings. All 12 competition inputs in
[the timetable experiment](results/timetables.csv) have root assignments
and mixed clauses wider than two literals. A short eligibility check with
`--profile assignment --stats` reported zero cover nodes and zero walk
moves on all 12. The generated results establish no competition-wide gain.

On [those 12 competition timetables](results/timetable-bursts.csv), the
timed selector picked coloring on every input. With seeds 15 and 16,
a 20 s limit and 12 workers, assignment solved 3/24 through ordinary
search. Disabling random bursts solved 0/24. Kissat solved 2/24. One
formula switched winners between seeds. This small, timeout-heavy sample
supports retaining the existing settings. It cannot establish a lead
over Kissat. Compare within this run because earlier trials used fewer
workers and different seeds.

To reproduce, run `python3 -B ai/generalize.py --cover --jobs 7 --seconds 2
--kissat "$KISSAT" --checker "$CHECKER"` with each row of options.

| Batch | Additional options |
| --- | --- |
| 1 | `--start 128 --count 16 --seeds 9 10 --out /tmp/c1.jsonl` |
| 2 | `--start 144 --count 16 --seeds 11 12 --out /tmp/c2.jsonl` |
| Timetables | `--timetable --start 160 --count 24 --seeds 13 14 --out /tmp/t.jsonl` |

Run `python3 -B ai/paired.py --reference timed-walk --interval combined
--by-family --expected 320 /tmp/c1.jsonl /tmp/c2.jsonl`. For timetables,
use `--expected 48 /tmp/t.jsonl` in place of the batch count and files.

### Assignment walk results

The [two fresh batches](results/assignment.csv) cover 160 formulas with two
seeds each, a 2 s wall limit and seven workers. The walk reduced time on
both batches while preserving the exact set of solved pairs for each BSAT
baseline. Compare `timed` to `timed-walk` to isolate the effect of the walk.
The latter used `--profile timed --assignment-walk`.

| Mode | Solved | Mean PAR-2 |
| --- | ---: | ---: |
| Competition | 282/320 | 0.615 s |
| Competition with walk | 282/320 | 0.575 s |
| Coloring | 285/320 | 0.597 s |
| Timed | 285/320 | 0.578 s |
| Timed with walk | 285/320 | 0.543 s |
| Kissat 4.0.4 | 282/320 | 0.636 s |

Timed with the walk cut mean PAR-2 by 6.1% versus timed alone. The
95% bootstrap interval was 3.0% to 10.3% for this generator mix. The
report draws 10,000 samples of formulas within each family, keeping
seeds and solver results paired. It does not measure machine variability.

* Lesson scheduling fell from 77 ms to 19 ms per run and rook placement
  from 126 ms to 7 ms. The walk found 62/64 and 64/64 witnesses respectively.
* Latin grids accounted for all 35 timeouts of timed with the walk.
  The walk did not produce a witness on any Latin grid. Only one of the
  17 repeated competition formulas passed the initial structural checks.
  No competition-wide improvement is established.
* In the walk columns, `solved` means the walk supplied a verified model.
  `fallback` means ordinary solving completed. `unreported` means no
  final walk status was available before the external cutoff.

A [development recheck](results/assignment-recheck.csv) repeated indices
80–95 with seeds 3 and 4. Timed with the walk solved 150/160 compared
with 146/160 for both timed and Kissat. All four gains over timed came
from the two formulas that motivated the change, lessons 90 and rooks 84.
Keep this sample separate from the fresh batches.

To reproduce, run `python3 -B ai/generalize.py --assignment --count 16
--jobs 7 --seconds 2 --kissat "$KISSAT" --checker "$CHECKER"` with
`--start 96 --seeds 5 6 --out /tmp/w1.jsonl` and again with
`--start 112 --seeds 7 8 --out /tmp/w2.jsonl`. Compare with
`python3 -B ai/paired.py --expected 320 --reference timed --interval
timed-walk --by-family /tmp/w1.jsonl /tmp/w2.jsonl`.

### Reproduction

Pass `--checker "$CHECKER" --kissat "$KISSAT" --out FILE.jsonl` to
`python3 -B ai/evaluate.py` with one row's options. Each command requires
a separate output file. The pinned inputs must be installed locally.

| Output | Options |
| --- | --- |
| Scaled | `--scaled --seconds 12 --jobs 8 --seeds 8 9` |
| Guard | `--guard --seconds 12 --jobs 4 --seeds 6 7` |
| Online | `--online --seconds 12 --jobs 6 --seeds 4 5` |
| Extended | `--extended --seconds 12 --jobs 9 --seeds 1 2 3` |
| Feedback | `--extended --feedback --seconds 12 --jobs 9 --seeds 1 2 3` |
| Switches | `--ablate --seconds 15 --jobs 2 --seeds 1 2 3` |
| Timetables | `--timetables --seconds 20 --jobs 6` |
| Timetable random bursts | `--timetable-bursts --seconds 20 --jobs 12 --seeds 15 16` |
| Misses | `--misses --seconds 12 --jobs 2` |

Use `python3 -B ai/paired.py --expected 54 --csv summary.csv FILE.jsonl`
for either 18-formula run. Use `--reference keep --expected 8` for the
guard follow-up and `--expected 34` for online or scaled. The report rejects missing arms, duplicates
and conflicting answers. For the two-host experiments, pass both hosts'
JSONL files for one experiment and use `--expected 320`. The last two
columns in the text report count distinct formulas with a net increase
or decrease in solved seeds relative to the reference.

For an exploratory screen use `python3 -B ai/explore.py input.cnf --checker
"$CHECKER" --out screen.jsonl`. To run it remotely, set `DRAT_TRIM_DIR`
as above and `BSAT_INSTANCE_DIR` to the absolute directory containing
`input.cnf`, then use `ai/host ai02 explore`. Only use development data
for choosing new configurations. Keep the final test set separate.
