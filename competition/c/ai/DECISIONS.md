# Does neural guidance help during search?

**Pause neural work on this decision policy.** Neither independent panel
met the acceptance criteria. The simplest phase intervention solved
more runs and had a lower mean penalty than the network on both panels.
Keep it experimental. The competition default is unchanged.

The three [measurement archives](results/) cover 51,968 solver launches,
including 26,910 checked SAT answers, 13,203 checked UNSAT answers and
11,855 timeouts. This conclusion applies to the tested focused search
interventions and short generated problems.

## Decision rule fixed before fitting

Continue investing in this intervention only if the single neural choice
cuts mean wall PAR-2 by at least 2% against **both** default BSAT and
a deterministic rule, with the lower endpoint of each paired 95%
bootstrap interval above zero and no decrease in solved runs. Require
a gain over the linear model to justify the hidden layer. Leave the
competition default alone. Treat repeat inference as exploratory.

The [design](decision_data.py) freezes the seeds, limits, profiles and
splits. Measure each training action on both seeds from the same state.
Use four actions at the first eligible focused decision after 32 conflicts.
Keep the solver's choice, change only the variable, invert only the phase,
or take an early root restart. The fixed rule uses watch counts and recent
LBD. Fit a linear model and a hidden-layer model on paired elapsed costs.
The replay of individual choices excludes the cost of scoring. Charge
inference in the independent end-to-end test.

## M1. Where to intervene

The earlier [mixed data](DIVERSE.md) provides default runs for two seeds
per training formula. Select a formula if either run timed out or finished
with at least 32 conflicts. This identifies places worth looking. A timeout
alone does not prove that search reached the decision point.

| Family | Selected / available | Fraction of default PAR-2 on selected inputs |
|---|---:|---:|
| uniform | 1,188 / 1,750 | 99.1% |
| planted | 607 / 750 | 97.8% |
| weak | 41 / 750 | 20.0% |
| balanced | 196 / 750 | 66.6% |
| coloring | 359 / 1,750 | 26.3% |
| timetable | 1,575 / 1,750 | 99.2% |
| school | 3 / 750 | 2.1% |
| packing | 141 / 1,750 | 66.3% |

Exclude weak and school. Take up to 600 per remaining family in archive
order. Reserve every fifth for validation within family. This leaves
1,998 training and 498 validation inputs. Use new seeds and an 85 ms
timeout per action. Test on 800 new formulas with no difficulty filter,
100 per retained family plus 100 each of NAE and Latin squares. Use two
fresh seeds and 200 ms per run. Count a timeout as twice the limit.
Resample formulas within each family, keeping seeds and modes together.

## M2–M5. Search decisions

The [hook](../src/decision.c) runs at a propagation fixpoint in focused
VMTF mode. It requires a nonempty decision trail. It stays off under
assumptions, retained learned clauses, LRAT, proof journals, random
phase or disabled phase saving or restarts. All profiles are opt-in.
Start with `bin/bsat --profile decision-net --stats input.cnf`.

* **M2** records 16 features at decision time. They include live formula
  size and density, trail and decision depth, decisions and propagations
  per conflict, recent versus slow LBD, conflicts since the restart counter reset,
  relative trail growth and best coverage. The remaining features compare
  activity, watch counts, polarity and the fraction of free candidates.
  IDs are recorded for verification and excluded from learning.
* **M3** compares the queue head with the most watched of up to four
  other eligible variables found in the next 64 queue slots. A switch
  uses the other variable's normal phase. Neither candidate is removed
  from the queue.
* **M4** inverts the saved phase of the original pick for this decision.
* **M5** can restart early at the root and reset recent restart counters.
  Normal restart checks still run. The repeat variant scores up to eight
  points spaced by at least 256 conflicts. Later scores use the same
  model trained at the first point, so this tests transfer along the trail.

All choices preserve the solver's normal propagation and proof machinery.
The fixed rule restarts on elevated recent LBD and a shrinking trail,
otherwise preferring a more watched variable or the phase that satisfies
more watched literals when the corresponding imbalance exceeds 0.25.
The [implementation](../src/decision.c) defines the exact thresholds.

### What the models learned

The [training archive](results/decision-collect.jsonl.gz) contains 19,968
launches, 5,474 checked SAT answers, 5,706 checked UNSAT answers and 8,788
timeouts. Of 4,992 formula–seed pairs, 1,222 never logged the point and 42
logged an incomplete set before timeout. Fit only the 3,728 complete
four-way matches. The validator requires the same two variable IDs,
conflict and decision counters, and features across all four actions.
Auxiliary variable IDs may exceed the DIMACS header after preprocessing.

The [trainer](decision_train.py) fits a linear scorer and a network with
24 ReLU units. Each emits four scores. The loss is expected wall PAR-2
under the softmax action probabilities, shifted by the lowest cost per
state. Normalization uses training examples only. Both fits use full
batches, the same seed, and the best validation checkpoint at five-epoch
intervals. Inference uses the top score in C. The [fit record](results/decision.json)
includes validation logits and the digest of the training archive.

| Matched states | Keep (ms) | Branch (ms) | Flip (ms) | Restart (ms) | Hindsight best (ms) |
|---|---:|---:|---:|---:|---:|
| 2,976 training | 100.671 | 100.780 | 100.549 | 100.747 | 95.817 |
| 752 validation | 96.120 | 96.719 | 96.807 | 96.639 | 92.477 |

Only 36 validation states changed solve status across actions. Even a
perfect retrospective choice would save 3.79% on these measured states.
Timing noise inflates that estimate. The linear scorer reached 96.606 ms
and the network 96.456 ms before paying for inference.

## M6. Independent evaluation

The [first test](results/decision-test.jsonl.gz) comprises 16,000 launches.
Returned answers included 10,588 checked SAT models and 3,215 checked
UNSAT proofs. The other 2,197 runs timed out. Each configuration had
1,600 runs. Count a formula once if either seed solved it. Gains and
losses are per seed against default. Mean PAR-2 includes startup, parsing,
inference, statistics output, search and certificate output. The two
hosts check models and DRAT proofs outside the timing window.

| Profile | Formulas / 800 | Runs / 1,600 | Gains | Losses | Mean PAR-2 (ms) |
|---|---:|---:|---:|---:|---:|
| default | 695 | 1,376 | 0 | 0 | 72.562 |
| decision-hold | 697 | 1,378 | 2 | 0 | 72.316 |
| decision-branch | 697 | 1,374 | 6 | 8 | 72.909 |
| decision-phase | 702 | 1,386 | 21 | 11 | 71.085 |
| decision-restart | 700 | 1,381 | 9 | 4 | 71.664 |
| decision-rule | 697 | 1,378 | 3 | 1 | 72.359 |
| decision-linear | 699 | 1,383 | 10 | 3 | 71.577 |
| decision-net | 699 | 1,382 | 12 | 6 | 71.705 |
| decision-repeat | 698 | 1,380 | 15 | 11 | 72.130 |
| Kissat | 702 | 1,385 | 29 | 20 | 76.870 |

The neural policy reduced PAR-2 by 1.18% against default (95% interval
−0.87% to 3.20%) and 0.90% against the fixed rule (−1.11% to 2.84%).
It trailed the linear policy by 0.18%. Repeat inference saved an estimated
0.60% against default (−1.69% to 2.86%). Intervals use 2,000 paired
bootstrap draws with no adjustment for multiple comparisons.

Of 578 eligible states, the neural policy kept 180 decisions, flipped 380
phases, changed eight variables and restarted ten times. Replaying the
chosen actions against hold on matched prefixes attributed 0.972 seconds
of aggregate savings to flips and under 0.002 seconds combined to variable
changes and restarts. These are retrospective diagnostics. Actual end-to-end
timings in the table include the cost of scoring. Even the hold control
finished two extra runs despite matching search counters on jointly
completed runs. Near the cutoff, small timing differences change solve counts.

Kissat completed three more runs than decision-net and had a higher mean
penalty. The two metrics measure different things. These very short,
generated workloads cannot establish a ranking on competition data.

### Replication

After seeing the first result, we repeated the comparison on 800 more
fresh formulas with the same family mix, seeds 541 and 547, and a 400 ms
limit. We kept all weights, controls and thresholds frozen. The
[replication](results/decision-replicate.jsonl.gz) adds 16,000 launches,
10,848 verified SAT models, 4,282 verified UNSAT proofs and 870 timeouts.

| Profile | Formulas / 800 | Runs / 1,600 | Gains | Losses | Mean PAR-2 (ms) |
|---|---:|---:|---:|---:|---:|
| default | 762 | 1,517 | 0 | 0 | 77.532 |
| decision-hold | 762 | 1,517 | 0 | 0 | 77.537 |
| decision-branch | 762 | 1,518 | 3 | 2 | 76.714 |
| decision-phase | 765 | 1,523 | 9 | 3 | 75.084 |
| decision-restart | 763 | 1,521 | 4 | 0 | 75.928 |
| decision-rule | 762 | 1,517 | 2 | 2 | 77.489 |
| decision-linear | 763 | 1,520 | 4 | 1 | 76.497 |
| decision-net | 764 | 1,521 | 5 | 1 | 76.147 |
| decision-repeat | 762 | 1,515 | 6 | 8 | 77.510 |
| Kissat | 742 | 1,461 | 4 | 60 | 101.320 |

The network saved 1.79% against default (−0.20% to 4.22%) and 1.73%
against the rule (−0.82% to 4.53%). Repeated use saved 0.03% against
default (−3.42% to 3.39%). A single forced flip saved 3.16% (0.16% to
6.31%) after saving 2.04% (−0.52% to 4.48%) on the first panel. The
network flipped 447 phases among 618 eligible states. The direct
network-versus-flip intervals include zero on both panels. The flip
is a candidate for a longer independent comparison, with particular
attention to regressions and the sensitivity to the conflict threshold.

## Reproduce

Run from competition/c. The committed archives support CPU-only replay.

```sh
python3 -B ai/decision_data.py
python3 -B ai/decision_report.py
python3 -B ai/decision_eval.py
```

The first command rebuilds the eligibility list from the pinned mixed
workload archives. The second checks all action pairs and reports
the training and validation opportunity. The third checks the fresh
panel, compares C choices with independent scoring and applies the
decision rule. Model checking and proof verification happen during
collection.

For new timings, use a separate checkout, preserve the original mixed
archives and move the three decision JSONL archives outside the checkout.
Set up the [two hosts](TRAINING.md#start-from-empty-training-workspaces).
Use the two pinned source downloads from [LONG.md](LONG.md) for
drat-trim and Kissat. Each host stores source and binary identities
and measurements under keep. Generated inputs and proofs use scratch.

```sh
set -eu
d=${BSAT_DATA_DIR:?}
measure_decisions() {
    action=$1
    ai/host ai01 "$action" >"$d/$action-ai01.log" 2>&1 &
    pid=$!
    ai/host ai02 "$action" >"$d/$action-ai02.log" 2>&1
    wait "$pid"
    ai/diverse_fetch "$action"
}
measure_decisions decision-collect
python3 -B ai/decision_report.py
ai/host ai02 decision-fit
```

The fit also works directly from the shipped timing data. Copy decision.h,
decision.pt and decision.json from the printed keep directory into
ai/models, ai/checkpoints and ai/results. Update the paths and digests
in ai/checkpoints/sources.json. After the managed cooldown, run
`make -j8 test test-ai`, `ai/host ai01 weights` and
`measure_decisions decision-test` followed by
`measure_decisions decision-replicate` in the same shell. Run the replay
commands again. Training results depend on the measured timings.
