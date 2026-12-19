# Phase choices, branching and restarts on historical competition inputs

**Keep default BSAT and pause training on the current decision policy.**
The [earlier phase-flip gain](DECISIONS.md#replication) did not carry
over consistently. None of the new settings improved solved formula
counts over default. Watch-tight is useful for reducing watch storage.
The three timed experiments cover 1,884 launches, including 546 checked
SAT models, 273 checked UNSAT proofs and 1,065 timeouts.

## Five seconds on 144 formulas

The [short panel](results/study-classic.jsonl.gz) uses all 144 historical
development formulas at seed 557. Each BSAT configuration solved the
same 41 SAT and 22 UNSAT cases. The time penalty includes twice the limit
for a timeout. Positive reductions favor the experimental mode.

| Mode | Solved | Mean PAR-2 (s) | Reduction vs default, 95% interval |
|---|---:|---:|---:|
| Default | 63 | 5.7817 | — |
| Early restart | 63 | 5.7844 | −0.05% [−0.23, 0.07] |
| Alternative variable | 63 | 5.7982 | −0.29% [−0.63, −0.01] |
| One phase flip | 63 | 5.8090 | −0.47% [−1.41, 0.39] |
| Learned decision | 63 | 5.8315 | −0.86% [−1.70, −0.17] |
| Kissat | 50 | 6.7333 | −16.46% [−22.86, −10.70] |

Kissat solved 41 SAT and nine UNSAT cases. Default BSAT solved 17 that
Kissat missed and lost four to Kissat. The lead is concentrated. Removing
the six mchess and six tseitingrid formulas after seeing the results
leaves 51 solves for BSAT and 50 for Kissat. The four Kissat-only cases
were two block puzzles, one FRB problem and one grid problem. This sample
cannot establish a full competition ranking.

All four interventions reached the same first decision on 92 inputs.
Only 14 of these finished. The minimum trigger was 32 conflicts, but the
median actual trigger was 1,211. Focused mode, an eligible decision and
an alternative variable must all be available. The network kept 48
choices, flipped 42 signs, restarted twice and never changed the variable.
Its PAR-2 was 0.39% higher than a fixed flip, with an interval compatible
with a tie. The measurements include stats and intervention logging.

## Thirty seconds on two different subsets

The first panel selected 18 formulas in 18 families before measuring
outcomes, one per pinned core. We used seeds 563 and 569. A formula
counts once if either seed solved it. A run counts each seed separately.

| Mode | Formulas / 18 | Runs / 36 | Mean PAR-2 (s) |
|---|---:|---:|---:|
| Default | 9 | 17 | 33.7880 |
| One phase flip | 8 | 16 | 35.3371 |
| Kissat | 9 | 17 | 33.5335 |

The forced flip lost one FRB run and gained none. Estimated PAR-2
reduction was −4.58% [−15.62, 0.77]. Default and Kissat traded three
runs each. Default alone solved two mchess runs and one FRB run. Kissat
alone solved both seeds on one block puzzle and one school
timetabling run. The sample gives little precision for a solver ranking.

The [second panel](results/study-extended.jsonl.gz) was added after the
five-second comparison to check the neural decision at a longer budget.
It used ai02, two new seeds (587 and 593) and one formula per family.
Rotate the size rank by family and advance one rank if it overlaps the
first long panel. Both longer panels reuse formulas in the short test.

| Mode | Formulas / 24 | Runs / 48 | Mean PAR-2 (s) |
|---|---:|---:|---:|
| Default | 11 | 22 | 33.6052 |
| Compute features and keep choice | 11 | 22 | 33.6072 |
| One phase flip | 11 | 22 | 33.6341 |
| Learned decision | 11 | 22 | 33.7109 |

The network reached 34 decisions, kept 18 and flipped 16. All four
modes solved the same runs. The network's estimated reduction against
default was −0.31% [−1.20, 0.03] and against keeping the original
choice was −0.31% [−1.19, 0.03]. Neither supports spending more
training time on this intervention.

## Phase saving and memory

The [four-second panel](results/study-phases.jsonl.gz) alternates size
ranks by family, taking three inputs from each of 24 families, with seeds
571 and 577. Every mode solved 33 of 72 distinct formulas.

| Mode | Runs / 144 | Gains | Losses | Mean PAR-2 (s) | Reduction vs default, 95% interval |
|---|---:|---:|---:|---:|---:|
| Default | 63 | 0 | 0 | 4.6284 | — |
| One saved flip | 63 | 2 | 2 | 4.6233 | 0.11% [−0.29, 0.55] |
| Transient flip | 64 | 2 | 1 | 4.5936 | 0.75% [−0.15, 1.95] |
| Sparse flips | 63 | 2 | 2 | 4.6389 | −0.23% [−1.93, 1.44] |
| Watch-tight | 63 | 0 | 0 | 4.6299 | −0.03% [−0.15, 0.05] |

The transient flip changed which seed solved one FRB case and solved
a gripper case on both seeds instead of one. Its one extra run and
uncertain time savings give little reason to change defaults. Sparse
flips traded one FRB formula for a scheduling formula. Of the 95 runs
that flipped a sign, 84 flipped at least twice and five reached four flips.

Watch-tight reduced the largest observed peak RSS from 250.0 to 236.3 MiB,
with a median paired reduction of 0.00%. The substantial savings in
watch capacity apply to one data structure. Overall memory depends
on the input and on which stage sets the peak.

## What the profiles do

Use `bin/bsat --profile NAME --stats input.cnf`. The original
[decision profiles](DECISIONS.md) share a focused search trigger.
`decision-hold` computes the features and preserves the choice.
`decision-branch` takes the most watched of up to four eligible alternatives,
`decision-restart` returns to the root, and `decision-net` selects among
keep, branch, flip and restart using the existing C model.

* `decision-phase` flips once and lets phase saving record the new value.
* `phase-transient` flips the same decision and immediately restores the
  prior saved value for that variable. Later propagations save normally.
* `phase-sparse` permits up to four saved flips. Each later opportunity
  waits for at least eight times the conflicts at the previous flip.
* `watch-tight` changes allocation and cache behavior. See the
  [six-way fixed-work comparison](STUDY.md#tighter-growth-and-cache-behavior).

## Protocol and replay

These are exploratory comparisons on the [historical sample](STUDY.md).
They reuse development inputs, leave the 2026 holdout untouched and
use no additional training. Keep formula, seed and core matched, shuffle
profile order and time through certificate output. Check SAT models on
the input and UNSAT proofs with DRAT-trim outside the solver clock.
The audit checks all expected rows, agreement on answers and the recorded
first conflict count, decision count and variable pair when actions occur.

Intervals use 10,000 paired bootstrap draws, keeping each formula's seeds
together. Resample within families on the short panels and across formulas
on the two 30 s panels, which have one formula per family. There is no
multiple-comparison correction. The [build inventory](results/study-builds.json)
records each host's source and executable digests. Compare within a panel.

```sh
for stage in classic phases extended; do
    python3 -B ai/study_report.py "$stage"
done
python3 -B ai/study_report.py audit
```

For new timings, set up the [managed hosts](TRAINING.md#start-from-empty-training-workspaces)
and the [historical pack](STUDY.md#reproduction) plus the two
[pinned dependencies](LONG.md). From competition/c run the following in
a fresh data directory containing baseline, kissat.tar.gz and drat-trim.c.

```sh
set -eu
d=${BSAT_DATA_DIR:?}
for stage in classic phases extended; do
    hosts="ai01 ai02"
    if [ "$stage" = extended ]; then hosts=ai02; fi
    for host in $hosts; do
        root=/opt/msharpe/bsat-ai
        if [ "$host" = ai01 ]; then root=/opt1/msharpe/bsat-ai; fi
        log="$d/$stage-$host.log"
        ai/host "$host" "study-$stage" >"$log" 2>&1
        run=$(grep -E "^keep/[0-9]{8}T[0-9]{6}Z-study-$stage$" "$log")
        ssh "$host.homeip.net" "cd $root/$run && cat core-*.jsonl" >"$d/$stage-$host.jsonl"
    done
    python3 -B ai/study_report.py "$stage" "$d/$stage"-ai0?.jsonl
done
```
