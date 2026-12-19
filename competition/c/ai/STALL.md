# Learning when to leave delayed heap

**Keep the competition defaults.** The model recognized stalls on new
formulas. Its choice of intervention lost three generated runs and gained
one competition run versus fixed delayed heap. Default BSAT led on the
60-second competition sample.

Use `bin/bsat --profile stall --stats input.cnf` for local CPU inference.
The profile switches to heap at 1,024 learned clauses. It can choose one
alternative for one 8,192-clause window. After that it returns to heap for
the rest of the solve.

## Milestones and evaluation plan

1. Collect 8,000 delayed-heap trajectories across four-coloring, timetabling,
   exact cover by triples and uniform formulas. Reserve indices with
   `index % 5 == 4` for validation, including every window of each formula.
2. Estimate the probability of a stall. Define it as the heap control
   failing to finish within two more windows (16,384 learned clauses).
   Report Brier score against predicting the training stall frequency.
3. Compare ordinary alternation, queue and bursts for one window followed
   by heap for one window. Predict their gains and abstain under uncertainty.
4. Train directly against fixed delayed heap. Give an exclusive solve
   +1 or −1, two misses zero, and two solves the clipped log ratio of
   remaining work, as in [the earlier study](HEAP.md).
5. Compare a shared predictor with family-specific teachers on held-out
   formulas. Family labels are available only during offline experiments.
6. Distill advice into an optional CPU-only C profile. Check numerical
   agreement, fallback, overrides, bounded duration and proof handling.
7. Evaluate on fresh generated formulas including unseen families, then
   run longer single-core trials on a separate competition sample with
   default BSAT, fixed delayed heap and Kissat. Report verified answers,
   distinct formulas, costs and the uncertainty of paired differences.

## Collection

Run `ai/host ai01 stall-collect` and `ai/host ai02 stall-collect` from
`competition/c`. The training-only build replays the existing branch choices.
Indices 20000–21999 go to ai01 when the remainder modulo eight is below
three and to ai02 otherwise. The seed and checkpoint come from the family
and index. Checkpoints range from 9,216 to 58,368 learned clauses. The
longest continuation ends at 74,752 conflicts. Each matched alternative must
agree with the control at every preceding checkpoint on counters, trail
checksum and all 18 features. The collector checks SAT witnesses and
rejects contradictory results. Training UNSAT reports lack independent
proof checks. Evaluation requires a verified certificate for either answer.

Each host writes `stall-HOST.jsonl.gz` under its timestamped `keep/` run
and in `scratch/` for training. The recorded history always follows heap.
Only the current and previous observations can enter the model. Subsequent
observations and solve costs provide training labels.

## Fitting and deployment

Copy both compressed shards into one absolute local directory specified by
`BSAT_DATA_DIR`. Run `python3 -B ai/stall_data.py "$BSAT_DATA_DIR"` to
audit them, then `ai/host ai02 stall-fit`. The fit uses the existing GPU
temperature and cooldown guard. Preserve `stall.pt`, `stall.h`,
`predictions.csv` and the log from the printed run directory. Copy the
header into `ai/models/`, place predictions alongside the shards, build
with `make all` and run `python3 -B ai/stall_parity.py "$BSAT_DATA_DIR"`
to compare the release C implementation with reserved student predictions.

All models see 15 current search features from [horizon](HORIZON.md) and
11 changes from the previous window (features 3–13, zero-based). They
predict a stall logit and gains for alternation, queue and bursts. One
48-unit shared teacher and four 24-unit specialists train for 100 updates
on their respective data. The 16-unit student trains for 140 updates using
half observed targets and one quarter from each relevant teacher. The
risk target uses probabilities. Training standardization uses no validation
rows. Standardized inputs are clipped to ±4.

The controller considers a single departure from heap only at the seven
trained checkpoints. The predicted stall probability must reach 50% and
the best predicted gain must reach 0.05. Invalid features and formula sizes
outside the observed training range with a factor of two padding cause
abstention. The original branching overrides apply. `--no-random-bursts`
vetoes bursts. `--stats` prints checkpoint, chosen action (0 alternation,
1 heap, 2 queue, 3 bursts), whether scoring was possible, the raw stall
logit and the three gains. These lines flush before search resumes.

## Training results

Both collections ran under `keep/20261219T034010Z-stall-collect`. They
produced 2,311 matched checkpoints. In 277 comparisons at least one
action solved and another hit the cap. The fit on the RTX 3090 is in
`keep/20261219T034550Z-stall-fit` on ai02. The training split contained
6,059 labeled windows and 1,859 matched checkpoints. The validation split
contained 1,525 windows and 452 matches. The student has 500 parameters.
Maximum absolute C versus GPU error was below 0.000001 across the 6,100
outputs computed from identical reserved feature vectors.

| Predictor | Brier score | Interventions / 452 | Mean gain vs heap | Positive / negative |
| --- | ---: | ---: | ---: | ---: |
| Training stall frequency | 0.19693 | — | — | — |
| Shared teacher | 0.09666 | 115 | −0.00135 | 6 / 6 |
| Teacher given family | 0.09801 | 93 | −0.00160 | 7 / 6 |
| Distilled student | 0.10109 | 73 | +0.00503 | 6 / 4 |

Lower Brier scores mean more accurate stall probabilities. The small gain
is a window reward, not a percentage speedup. Only ten student decisions
had a nonzero reward. On timetabling its mean reward was −0.01197, on
uniform formulas +0.01887. The family teachers gave no overall improvement
over the shared teacher. Choosing the best action in hindsight would give
+0.04630. Always choosing alternation, queue or bursts gave −0.05677,
−0.10718 and −0.06208 respectively.

## Evaluation design

The fresh evaluation uses two seeds per formula. The generated test uses
indices 23000–23079 in seven families, seeds 1 and 13 and a 74,752-conflict
limit. The [competition inputs](../benchmark_results/satcomp-stall.json)
include nine SAT and nine UNSAT formulas from 2023–2024, selected by name
and compressed size before timing. The pinned 60-second runs use seeds 137
and 193. This sample measures transfer on a small selection of formulas.
It does not establish full competition performance.

## Fresh generated evaluation

The [3,360 matched trials](results/stall-generated.csv) cover 560 formulas.
Every SAT witness and UNSAT proof passed independent checks. The Mac
release binary at `da1c8fb` had SHA-256
`ea8fc603fb51de42cec96a003ccc2e8a1cfa15b6c076ad790d3d74460471a909`.
Each mode had 1,120 trials. Both seeds count toward runs, while coverage
counts a formula once if either seed solved it.

| Mode | Runs | Formulas | Both seeds | SAT | UNSAT | Work, millions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Default | 991 | 499 | 492 | 519 | 472 | 1,881.9 |
| Delayed heap | 1,008 | 508 | 500 | 520 | 488 | 1,708.8 |
| Stall | 1,005 | 509 | 496 | 518 | 487 | 1,717.8 |

The student changed 116 runs. Against delayed heap, queue gained one
and lost four, alternation gained one and lost one, and bursts gained
two and lost two. Those are observational groups chosen by the network.
The comparison does not say which other action would have worked in each
state. On every run without an intervention, status, work, conflicts,
decisions, propagations, restarts, learned literals and glue counts
matched delayed heap. Work is propagations plus five times decisions plus
twenty times conflicts. Measured controller time was 0.0037% of aggregate
solver CPU time on runs reaching the initial switch.

To separate detection from intervention, we replayed the [first eligible
checkpoint](results/stall-risk.csv) on all 286 runs where the control
passed 9,216 conflicts. The target comes from the uninterrupted fixed
control at 25,600 conflicts. It stalled 197 times. Brier score was 0.11291
against 0.21550 for the training frequency. The 247 runs from training
families scored 0.10393 versus 0.19771. The other 39 runs (planted,
partition and NAE) scored 0.16982 versus 0.32816. The detector transferred
better than the choice of intervention.

Recheck the committed data with these commands. To generate new files
at unused paths, pass `--checker /path/to/drat-trim` to the first command
and `--replay` to the second. Search paths can vary across platforms,
so replay with the solver build used for the original comparison.

```sh
python3 -B ai/stall_check.py ai/results/stall-generated.csv
python3 -B ai/stall_risk.py ai/results/stall-generated.csv ai/results/stall-risk.csv
```

## Fresh competition evaluation

All 144 trials completed. Independent checks verified 42 SAT witnesses
and 34 UNSAT proofs. The remaining 68 trials timed out. Each mode had
36 trials on 18 formulas. Mean PAR-2 charges elapsed seconds for a solve
and 120 seconds per timeout. Lower is better.

| Mode | Runs | Formulas | Both seeds | SAT | UNSAT | Mean PAR-2 | Peak RSS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Default BSAT | 23 | 12 | 11 | 13 | 10 | 47.23 s | 304 MiB |
| Delayed heap | 20 | 11 | 9 | 10 | 10 | 54.82 s | 304 MiB |
| Stall | 21 | 12 | 9 | 11 | 10 | 51.59 s | 304 MiB |
| Kissat 4.0.4 | 12 | 6 | 6 | 8 | 4 | 82.49 s | 173 MiB |

Of the 36 stall runs, 18 reached a prediction checkpoint. Nine were
within the model's size bounds and eight changed branching. Six selected
bursts and two selected queue. On `mdp-28-14-sat`, the controller chose
bursts at 17,408 learns on both seeds. Seed 137 solved in 3.75 seconds
while seed 193 timed out. All other modes timed out on both seeds.
The other seven interventions were timeouts under both stall and fixed heap.

Stall reduced PAR-2 by 5.88% versus fixed heap (paired 95% interval
−0.03% to +17.08%). Excluding that single MDP formula changes the estimate
to −0.01%. Compared with default, stall increased PAR-2 by 9.25%.
Intervals use 10,000 bootstrap resamples of formulas within year and
verdict with both seeds kept together. They describe this small sample.

Default solved both seeds of `SC23_Timetable_C_477` and one additional
seed of `brent_51_0.28` that both heap profiles missed. Both formulas
were outside the student's size bounds, so stall followed fixed heap.
This accounts for the three losses to default. A useful next test would
measure when to retain the ordinary competition configuration before
the initial heap switch. Keep these now-observed cases out of a new
confirmation sample.

### Reproduction and artifacts

Use the [same hash-pinned source dependencies](LONG.md#reproduction) and
the same hosts as the 30-second comparison. The source for the timed solver
is `da1c8fb`. The benchmark includes input parsing, inference and proof
output in the wall limit. Verification is separate. Workers run concurrently
on distinct physical cores. Each formula stays on one core across seeds and
modes. Order is shuffled within each formula and seed.

```sh
python3 scripts/fetch_corpora.py fetch satcomp-stall
# Set BSAT_DATA_DIR to the absolute directory with kissat.tar.gz and drat-trim.c.
ai/host ai01 stall-long
ai/host ai02 stall-long
python3 -B ai/long_report.py --stall --cases ai/results/stall-long.jsonl
```

For a new run, copy the per-core JSONL files and `machine.json` from
each host into separate directories. Use those directories in place of
the committed JSONL and add `--save` with a new output filename. The two
original runs are in `keep/20261219T034720Z-stall-long` on ai01 and
`keep/20261219T034755Z-stall-long` on ai02. The first two records in the
[merged results](results/stall-long.jsonl) contain binary hashes, host
models, CPU topology, seeds, cutoff and input manifest hash. Each stall
event contains the learned-clause count, action and whether the model
scored that window. Timeouts have no final aggregate counters.

The archived training inputs and exported student can be identified by
their SHA-256 digests.

| Artifact | SHA-256 |
| --- | --- |
| ai01 collection | `644aab24663590890e6dc6628e2abf2b33aba22e959799ffccd9a38355dfbab2` |
| ai02 collection | `f2996dca596c2c403663272600933455e02b92d521c732c0e42631d28c9a19a6` |
| Embedded header | `df1a087290ff113ce76106002db1589c08d4886baf90602108a8ad05ad345762` |
