# Neural local search, routing and restarts

**Keep the competition default.** On fresh triples the conventional
`--profile witness` solved all 108 runs. Learned flip selection cut the
number of flips on planted inputs, but increased elapsed time. For
known satisfiable 3-CNF, witness remains the first profile to try.

See the [follow-up timing study](RUNTIME.md) for a faster walk layout,
a distilled lookup table and a selector trained on end-to-end time.

## Flip policies and handoff to CDCL

The [transfer panel](results/study-walk.json) contains 18 fresh planted
formulas with 1,500 to 9,000 variables, 18 smaller formulas planted with
zero expected polarity bias, and 18 uniform formulas around density 4.28.
Each ran with seeds 347 and 349. All modes had two wall seconds per run
including parsing and proof output. PAR-2 charges four seconds per timeout.
Direct solves are checked models found by the initial walk. The last
column counts all solved runs, including CDCL fallback and UNSAT proofs.

| Profile | Mean PAR-2 (s) | Direct solves | Solved / 108 |
|---|---:|---:|---:|
| witness | 0.0652 | 91 | 108 |
| walk-future | 0.0672 | 92 | 108 |
| walk-neural | 0.0687 | 88 | 108 |
| walk-patience | 0.0709 | 70 | 108 |
| walk-progress | 0.0718 | 63 | 108 |
| walk-evolved | 0.0894 | 81 | 107 |
| restart-random | 0.7796 | — | 90 |
| default | 0.8428 | — | 89 |
| Kissat | 0.8541 | — | 89 |
| restart-neural | 0.8674 | — | 88 |

[All 1,080 trials](results/study-walk.jsonl.gz) ran on CPU. The walk
profiles solved all 36 large planted runs. Default solved 18 and
Kissat solved 17. Witness used 813,123 flips and averaged 12.1 ms on
that group. Walk-neural used 747,004 flips and averaged 13.8 ms.
Walk-future used 738,911 and averaged 14.2 ms. Scoring a candidate
requires scanning both polarities and evaluating a 12-unit hidden layer.
This adds work even on runs where the number of flips falls.

### What the networks learned

The [training metrics](results/walk.json) cover 2,048 training formulas
and 512 disjoint test formulas. Multiple observations per formula are
correlated. These are snapshot accuracies, not solver success rates.

| Prediction | Test snapshots | Simple control | Network |
|---|---:|---:|---:|
| Flip toward the planted solution | 3,739 | 57.99% | 67.18% |
| Choose a lowest-cost rollout | 3,739 | 48.34% | 50.68% |
| Improve the best count in 128 flips | 3,892 | 79.52% | 82.40% |

* **M2** scores the three variables of a violated clause. Features count
  clauses broken, made true, left with one true literal or protected
  by a second true literal, plus occurrences for each polarity. The
  supervised target spreads weight over moves toward the planted model.
  Other satisfying assignments may differ from that model.
* **M4** copies the same assignment and clause counts for each alternative.
  It applies the candidate flip, then up to 23 ordinary flips on each of
  two matched random streams. The target is a softmax over negative mean
  remaining violations at temperature 1.5. The first two controls choose
  the smallest break count, averaging over ties. Both learned policies
  multiply the ordinary sampling weights by a bounded factor.
* **M3** tracks 128-flip windows. The simple prediction control expects
  progress after an improving window or at startup. In the solver,
  walk-progress hands control to CDCL after four flat windows if predicted
  improvement probability falls below 10%. Walk-patience uses 16 flat
  windows. Both allow at least eight flips per variable before handing off.
  They triggered 45 and 38 handoffs respectively.
* **M5** runs the existing pooled backbone network at CDCL restarts 1,
  4, 16 and 64. It samples half the high-confidence unassigned variables
  and updates saved and stable target signs. Restart-random uses the same
  mask procedure with independent random signs. Paths may diverge after
  the first intervention. Both modes logged interventions on 63 runs.
  The learned variant lost two solves relative to random signs.
* **M6** evolved five integer coefficients across six generations of
  twelve candidates on 24 separate formulas. The winner adds one point
  per protected clause and subtracts one per newly exposed clause.
  Clamp to ±8 and multiply the ordinary flip weight by two to the power
  of this score divided by four. On 96 fresh simulator cases the mean
  log of one plus penalized flips rose from 5.8482 to 5.8657. The
  [search history](results/walk-rule.json) includes the fixed winner
  and confirmation scores. The C rule uses no neural inference.

All experimental modes are opt-in. Predictions affect search only. A walk
must satisfy every original clause and root assignment. Its failure
cannot establish UNSAT. The benchmark separately checks SAT assignments
and verifies UNSAT proofs with DRAT-trim.

## M1. Automatic profile selection

`--profile router` reads clause widths and sign patterns, then runs an
eight-input network with twelve hidden units and four outputs. The outputs
predict default, witness, packing or timetable. A specialist needs a
compatible input shape and softmax probability of at least 0.8.
`--profile router-rules` uses the shape tests alone. Neither uses filenames
or benchmark IDs. Use `--stats` to see the selected profile.

The classifier recognized [320/320 synthetic validation cases](results/router.json).
It learned shape labels. No solver outcome labels entered this fit. The
[720 deployment trials](results/study-route.jsonl.gz) reused the 72
[focus development inputs](FOCUS.md) with seeds 353 and 359, at **two**
seconds per run. The earlier focus comparison allowed eight seconds.
The competition holdout stayed out of both the training and this panel.

| Profile | Solved / 144 | Formulas / 72 | PAR-2 (s) |
|---|---:|---:|---:|
| Default | 59 | 31 | 2.5983 |
| Neural router | 78 | 39 | 1.8491 |
| Fixed routing rules | 84 | 42 | 1.6955 |
| Specialist chosen by known family | 84 | 42 | 1.6949 |
| Kissat | 57 | 34 | 2.6849 |

The neural model selected witness on all 42 planted runs and timetable
on all 76 school runs. It selected packing only eight times in 26 runs.
The 18 abstentions included all six packing wins for the rules. The rules
matched manual selection on every input. Prefer those rules within this
mix. Neither router has independent evidence on a broad competition mix.
The next useful test would include other structured encodings that can
trigger the shape checks and measure the cost of false selections.

## Reproduction

From competition/c run `make -j6 test test-ai`. To inspect the archived
experiments and verify schedule and outcome consistency, run

```sh
python3 -B ai/study_report.py walk
python3 -B ai/study_report.py route
python3 -B ai/study_report.py audit
```

The reports compare the learned variants with their direct controls,
including the costs of parsing and inference. Paired intervals resample
formulas within each family with the two seeds kept together. They do
not correct for testing several variants. Timeouts may lack final counters.

See [training](TRAINING.md) for GPU fits, then use these CPU commands
for the snapshot controls and independent offline rule search.

```sh
python3 -B ai/walk_controls.py "$BSAT_DATA_DIR/walk.jsonl.gz"
python3 -B ai/walk_evolve.py "$BSAT_DATA_DIR/walk-rule.json"
cmp ai/results/walk-rule.json "$BSAT_DATA_DIR/walk-rule.json"
```

For a fresh timing run use the [focus setup](FOCUS.md#reproduce) through
the manifest comparison, including the pinned checker and Kissat sources.
Use an exported BSAT_DATA_DIR. Each host records a source archive and
binary identifiers. The [build manifest](results/study-builds.json)
identifies the runs used here.

```sh
set -e
d=${BSAT_DATA_DIR:?}
python3 -B ai/walk_pack.py "$d"
cmp ai/results/study-walk.json "$d/walk/manifest.json"
for stage in walk route; do
    ai/host ai01 "study-$stage" >"$d/$stage-ai01.log" 2>&1 &
    pid=$!
    ai/host ai02 "study-$stage" >"$d/$stage-ai02.log" 2>&1
    wait "$pid"
    for host in ai01 ai02; do
        root=/opt/msharpe/bsat-ai
        if [ "$host" = ai01 ]; then root=/opt1/msharpe/bsat-ai; fi
        run=$(grep -E "^keep/[0-9]{8}T[0-9]{6}Z-study-$stage$" "$d/$stage-$host.log")
        ssh "$host.homeip.net" "cd $root/$run && cat core-*.jsonl" >"$d/$stage-$host.jsonl"
    done
    python3 -B ai/study_report.py "$stage" "$d/$stage-ai01.jsonl" "$d/$stage-ai02.jsonl"
done
```
