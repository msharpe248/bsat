# Learning from mixed SAT workloads

**Keep both profiles opt-in.** Use `bin/bsat --profile diverse --stats input.cnf`
for the time-trained selector and `--profile diverse-rules` for its
hand-written control. Both run entirely in C on the local CPU. The
network reduced the mean time penalty relative to the previous router.
The fixed control had a small numerical lead over the network. The
difference is within the timing uncertainty.

## Independent end-to-end comparison

The [confirmation archive](results/diverse-confirm.jsonl.gz) covers
100 fresh problems per family, seeds 487 and 491, seven modes and a
300 ms limit. Each timeout costs 600 ms. A formula counts once if
either seed solved it. Gains and losses are paired runs against
router-rules. This comparison includes inference and all other startup
costs. It measures short synthetic problems. The competition holdout
was untouched.

| Mode | Formulas / 1,000 | Runs / 2,000 | Gains | Losses | Mean PAR-2 (ms) |
|---|---:|---:|---:|---:|---:|
| default | 930 | 1,848 | 1 | 29 | 71.999 |
| router-rules | 940 | 1,876 | 0 | 0 | 53.323 |
| random | 950 | 1,890 | 29 | 15 | 56.439 |
| assignment | 949 | 1,887 | 26 | 15 | 60.213 |
| diverse-rules | 953 | 1,901 | 27 | 2 | 44.455 |
| diverse | 952 | 1,899 | 27 | 4 | 45.080 |
| Kissat | 926 | 1,823 | 17 | 70 | 80.394 |

The network reduced PAR-2 by 15.46% against router-rules (95% interval
9.94% to 20.78%) and 37.39% against default (32.06% to 42.75%). Its
reduction against diverse-rules was −1.41% (−5.06% to 1.19%). Intervals
use 2,000 paired bootstrap draws of formulas within each family, keeping
both seeds together. These exploratory comparisons have no adjustment
for multiple tests.

* Against Kissat, diverse gained 81 runs and lost five. Planted triples
  supplied 58 of those gains. The result depends strongly on workload mix.
* Both losses against diverse-rules came from packing. On all 100 packing
  problems the network chose assignment. Its mean penalty was 25.95 ms
  there, versus 11.93 ms for the fixed control. On Latin squares the
  network took 7.73 ms versus 15.71 ms for the control.
* The C selector chose random on 708 formulas, router-rules on 100 and
  assignment on 192. Every recorded choice agreed with offline replay.
  The validator compares conflict, decision and propagation counts against
  the chosen strategy whenever both finish.

Across all three archives, 126,000 solver calls produced 82,564 checked
models, 28,478 checked proofs and 14,958 timeouts. These observations are
separate from the historical [competition study](STUDY_RESULTS.md).

## Dataset

The [generator](diverse.py) reconstructs each DIMACS file by family and
index. The pilot has 1,000 distinct formulas per family. For uniform,
planted, weakly planted and balanced triples, graph coloring, timetabling,
school scheduling and strip packing, indices 0–749 train the model,
750–874 select checkpoints and 875–999 measure performance on new
examples. All 2,000 not-all-equal and Latin square completion formulas
are reserved for transfer testing. This separation applies to these fits.
Earlier BSAT experiments have used some of these problem types.

The first measurements on the training split showed little remaining
choice among strategies on planted triples. To study more difficult
decisions we added indices 1000–1999 for uniform SAT, coloring, timetabling
and packing. All 4,000 additions are training examples. Confirmation uses
indices 2000–2099 from all ten families. It doubles the wall limit, changes
both seeds and runs the C selector directly.

| Partition | Formulas | Role |
|---|---:|---|
| Pilot training | 6,000 | First fit |
| Additional training | 4,000 | Second fit together with pilot training |
| Validation | 1,000 | Select checkpoint and fit |
| Test | 1,000 | Replay on seen families |
| Transfer | 2,000 | Replay on two unseen families |
| Confirmation | 1,000 | End-to-end comparison on fresh inputs |

All solver calls on one formula stay together. Each archive includes the
raw DIMACS digest and a normalized digest ignoring literal order, clause
order and repeated clauses. The verifier checks for collisions across
partitions. Renaming variables or encoding the same problem differently
can still give distinct digests. Run `python3 -B ai/diverse.py` to regenerate
all 15,000 inputs in memory and verify the three manifest digests.

## Measurement and training

The [collector](diverse_collect.py) pins all observations for each
formula to one CPU core and shuffles profile order per formula and seed.
It measures default BSAT, router-rules, random and assignment with seeds
467 and 479 at 150 ms each. This yields 80,000 pilot launches and 32,000
additional launches. Each timing includes startup, parsing, search and
proof or model output. The harness checks every completed SAT model
against the original input and every UNSAT proof with drat-trim outside
the timed interval. Timeouts cost twice the limit. Separate feature
extraction calls and discarded runs are excluded from the totals.

On empty inputs, over 65,536 variables or over 12 million input words,
the two profiles fall back to the competition default. The input word
count includes one terminator per clause.

The [trainer](diverse_train.py) uses the ten existing C formula features.
They summarize size, clause widths and polarity. No family label, timing,
host or seed is available to the model during inference. A 16-unit ReLU
layer feeds four action scores. The loss is expected PAR-2 under the
softmax scores, using the two-seed mean for each choice and subtracting
each formula's best cost as a constant. Each family has equal total
weight even after expansion. Both fits use the same initialization and
optimizer settings. We select the lowest validation PAR-2 of the hard
choices every ten epochs, then choose between the two fits on validation.

The fixed control uses router-rules for all-triple formulas above 250
variables or formulas with units and over 90% binary clauses. It selects
random elsewhere. We chose this rule after looking at pilot training
results. This control tests whether simple structure already captures
the advantage of a learned policy.

## How much could routing help?

Among 6,000 pilot training formulas, 560 had a seed on which one strategy
finished and another timed out. The best fixed strategy was router-rules.
A hindsight selector choosing the lowest mean penalty across both seeds
per formula would save at most 17.03% on this sample. The hand-written
control already recovered much of that gap. These figures describe the
training split and exclude the cost of selecting a strategy.

| Training strategy | Solved / 12,000 | Mean PAR-2 (ms) |
|---|---:|---:|
| default | 10,210 | 57.866 |
| router-rules | 10,876 | 36.499 |
| random | 10,687 | 47.583 |
| assignment | 10,355 | 53.009 |
| diverse-rules replay | 11,036 | 32.188 |

The [pilot archive](results/diverse-collect.jsonl.gz) includes 57,744
checked SAT models, 13,700 checked UNSAT proofs and 8,556 timeouts.
An initial attempt hit a race between timeout delivery and collecting
the solver's exit status. We discarded those partial measurements,
fixed the Linux timer handling and repeated the full pilot.

## What did 4,000 more examples buy?

The [expansion archive](results/diverse-expand.jsonl.gz) contains 14,794
checked SAT models, 11,680 checked UNSAT proofs and 5,526 timeouts. A
strategy solved a seed that another missed on 253 of these formulas.

The [fit record](results/diverse.json) keeps both policies and their
validation metrics. The 10,000-example fit at epoch 140 narrowly edged
the 6,000-example fit at epoch 160 on validation, 36.339 versus 36.340 ms
mean PAR-2. Only one of the 1,000 validation choices changed. On all
3,000 test and transfer formulas the two models made identical choices.
Further scaling this same training distribution has low priority.

Each column below replays the chosen action's two measured runs per
formula. It excludes selector overhead. The test covers eight familiar
families, while transfer covers the two families excluded from both fits.

| Strategy | Test solved / 2,000 | Test PAR-2 (ms) | Transfer solved / 4,000 | Transfer PAR-2 (ms) |
|---|---:|---:|---:|---:|
| default | 1,694 | 58.177 | 3,783 | 32.660 |
| router-rules | 1,800 | 38.016 | 3,770 | 32.344 |
| random | 1,773 | 49.357 | 3,895 | 21.747 |
| assignment | 1,732 | 52.503 | 3,894 | 21.954 |
| diverse-rules | 1,838 | 33.216 | 3,890 | 25.085 |
| diverse, either fit | 1,837 | 33.451 | 3,895 | 21.814 |

On the test split the network gained 50 runs over router-rules and
lost 13. Both new profiles solved at least one seed on 925 of the 1,000
test formulas. On transfer, using random throughout matched the network's
solve count and had a slightly lower penalty.

## Reproducing the experiment

From competition/c, use the [managed host setup](TRAINING.md#start-from-empty-training-workspaces)
and the two pinned `curl` commands in [LONG.md](LONG.md) for drat-trim
and Kissat. There is no need to download competition formulas. Use a
separate checkout for fresh timings. Archive the existing result files
outside the checkout first. The fetch script refuses to overwrite them.

```sh
set -eu
d=${BSAT_DATA_DIR:?}
measure_diverse() {
    action=$1
    ai/host ai01 "$action" >"$d/$action-ai01.log" 2>&1 &
    pid=$!
    ai/host ai02 "$action" >"$d/$action-ai02.log" 2>&1
    wait "$pid"
    ai/diverse_fetch "$action"
}
measure_diverse diverse-collect
measure_diverse diverse-expand
python3 -B ai/diverse_report.py
```

The report checks the two schedules, manifests, split membership,
answers, timings and counters. A replay checks archived observations.
Model and proof verification occurs during collection. The hosts retain
source snapshots, binary digests and per-core observations under keep.
Temporary formulas and certificates live under scratch.

To train from the shipped timing archives or after the above collection,
run `ai/host ai02 diverse-fit`. Stage diverse.h, diverse.pt and diverse.json
from the printed keep directory under ai/models, ai/checkpoints and
ai/results. Record the source path and new digests in the checkpoint
manifest. The JSON contains both fits' weights for offline replay. The
selected network is compiled into the solver. Run `make -j6 all test-ai`
before collecting the separate confirmation set.

```sh
python3 -B ai/diverse_eval.py
measure_diverse diverse-confirm
python3 -B ai/diverse_eval.py confirm
```

To replay the committed results only, run the following commands.

```sh
python3 -B ai/diverse_report.py
python3 -B ai/diverse_eval.py
python3 -B ai/diverse_eval.py confirm
```

Timing and training variation can change the selected model
in a fresh run.
