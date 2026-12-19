# Training for measured solving time

**Keep the competition default.** For known satisfiable triples,
`--profile witness` remains a good first choice. Try `--profile walk-table`
for the compact learned flip policy or `--profile walk-time` for the
time-trained selector. All inference runs locally in C.

## End-to-end results

The [independent panel](results/study-runtime.json) contains 72 new
generated formulas, 18 per family. Each formula ran with three seeds
(443, 449, 457) and a one-second wall limit per mode. Mean PAR-2 includes
two seconds per timeout. All 1,728 launches used the Linux hosts.
We checked returned models against the original CNF and checked UNSAT
proofs separately. A formula counts as solved if any seed solved it.

| Mode | Formulas / 72 | Runs / 216 | Mean PAR-2 (ms) |
|---|---:|---:|---:|
| Default BSAT | 63 | 187 | 327.0 |
| Kissat | 58 | 173 | 441.0 |
| witness | 70 | 210 | 66.1 |
| walk-short | 70 | 210 | 67.1 |
| walk-future | 70 | 210 | 67.2 |
| walk-vector | 70 | 210 | 66.9 |
| walk-table | 70 | 210 | 65.8 |
| walk-time | 70 | 210 | 65.9 |

The 23 extra solved runs over default came from the planted family.
The conventional walk already solved all of them. Each walk finished
189 SAT and 21 UNSAT runs. These short synthetic trials give limited
evidence about competition workloads.

* The table reduced PAR-2 by 2.10% relative to the full rollout network
  (95% interval 0.78% to 14.97%). Its estimated advantage over witness
  was 0.43% (−0.37% to 4.95%).
* The selector chose witness for 45 formulas and the table for 27.
  Its reduction against witness was 0.19% (−0.55% to 2.84%) and against
  the table was −0.23% (−3.07% to 0.51%). Neither comparison establishes
  an advantage. The audit checks for a consistent choice across seeds
  and compares walk counters with the chosen action when both finish.

These exploratory intervals use 10,000 paired bootstrap draws of formulas
within families, keeping all seeds together. There is no adjustment for
multiple comparisons. See the [observations](results/study-runtime.jsonl.gz)
and [build identifiers](results/study-builds.json).

## Where CPU time went

A separate [local probe](results/runtime-probe.json) compared the previous
build (7b54252) with the new build (6d776c0) on Apple silicon. Each mode
ran on ten planted formulas with three seeds. All 180 runs returned
checked models directly from the walk. The preprocessing counter includes
walk setup, scoring, updates and solution checks. It measures more than
network inference alone. These calls are separate from the study audit.

| Mode | Total flips | Total CPU (ms) | Median ns per flip |
|---|---:|---:|---:|
| Previous walk-future | 958,891 | 214.9 | 225.8 |
| walk-future | 958,891 | 167.5 | 175.0 |
| walk-vector | 958,891 | 166.2 | 173.4 |
| walk-table | 1,106,728 | 120.6 | 110.6 |
| Previous witness | 1,173,881 | 168.5 | 145.7 |
| witness | 1,173,881 | 122.9 | 106.3 |

The layout change saved 22% of the old full network's total walk CPU.
The table took more flips and still saved 44% against that same build.
The gap in end-to-end time is smaller because process startup, parsing,
CDCL fallback and timeout penalties also count.

## What the papers trained on

The data source depends on what the model is supposed to predict.

* [Yolcu and Póczos, NeurIPS 2019, experiments](https://proceedings.neurips.cc/paper_files/paper/2019/file/12e59a33dea1bf0630f46edfe13d6ea2-Paper.pdf)
  generated random 3-SAT and SAT encodings of clique, vertex cover,
  coloring and dominating set on random graphs. Their local search
  heuristics specialize in particular problem distributions.
* [NeuroBack, ICLR 2024, section 5](https://proceedings.iclr.cc/paper_files/paper/2024/file/2f27964513a28d034530bfdd117ea31d-Paper-Conference.pdf)
  built DataBack from CNFgen, SATLIB, model counting competitions in
  2020–2022 and random SAT competition tracks in 2004–2021. CadiBack
  supplied forced-variable labels. For fine-tuning they used SAT
  competition main-track formulas from 2004–2021.
* [GraSS, section 4.2](https://arxiv.org/pdf/2405.11024)
  ran a portfolio on a filtered subset of 2,088 SAT Competition 2022
  Anniversary Track instances. The other dataset was proprietary and
  contained 78,727 logic equivalence checks from 30 industrial circuits.
  These counts describe datasets before training and test splits.
* [Tönshoff et al., ICLR 2026, sections 2.4 and 3](https://proceedings.iclr.cc/paper_files/paper/2026/file/a04c50c0bd6937760a3b89ee10010c96-Paper-Conference.pdf)
  used solver feedback on generated problems. Their examples include
  20,000 uniform 200-variable 3-SAT instances at density 4.26 and 20,000
  three-coloring instances on 300-vertex random graphs. They report
  instability when using CPU time directly because of timing noise.
* [DynamicSAT, CP 2025](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.CP.2025.34)
  tunes settings during search using a multi-armed bandit. The 2024
  competition benchmark is an evaluation source.

## What the published improvements measure

The experiments above and the [focused search test](DECISIONS.md) address
whether the learned choice earns its cost in BSAT. They use different
solvers, models, inputs and budgets from the published experiments.

* [NeuroBack, section 6](https://proceedings.iclr.cc/paper_files/paper/2024/file/2f27964513a28d034530bfdd117ea31d-Paper-Conference.pdf)
  sets initial phases in Kissat with a 5,000 s solving limit. Of 800 inputs,
  CPU prediction succeeded on 661. The remaining 139 fell back to baseline
  and were excluded from this comparison. Among the 308 inferred inputs
  from 2022, solved counts rose from 193 to 203. Among the 353 from 2023,
  they rose from 198 to 204. The figures of 43 and 40 in the
  [supplement, section 1](https://proceedings.iclr.cc/paper_files/paper/2024/file/2f27964513a28d034530bfdd117ea31d-Supplementary-Conference.pdf)
  compare timing wins. The net additional solves were 10 and 6. Mean
  inference time was 1.7 s on successful inferences. Our
  [backbone experiment](STUDY.md#backbone-experiment) tested a related
  idea with different training and a different model.
* [GraSS, tables 2 and 4](https://arxiv.org/pdf/2405.11024) selects one of
  seven solvers. On the competition sample, solver time averaged 220.251 s
  versus 250.902 s for the best fixed solver. Feature extraction from CNF
  averaged 33.862 s separately. Charging that cost once gives 254.113 s.
  On industrial equivalence checks the analogous estimate is 341.549 +
  1.232 = 342.781 s, still below 382.783 s for the best fixed solver.
  These sums illustrate the cost of uncached features. A timed end-to-end
  test would also account for inference, data reuse and time limits.
* [Yolcu and Póczos, section 7.1](https://proceedings.neurips.cc/paper_files/paper/2019/file/12e59a33dea1bf0630f46edfe13d6ea2-Paper.pdf)
  reduced the number of local search steps on matched distributions.
  The authors explicitly report that their implementation took much
  longer than WalkSAT.
* [Tönshoff et al., table 1](https://proceedings.iclr.cc/paper_files/paper/2026/file/a04c50c0bd6937760a3b89ee10010c96-Paper-Conference.pdf)
  include inference. On 89 satisfiable generated 400-variable random
  3-SAT cases, mean Glucose time fell from 598.35 to 186.70 s. On the
  111 unsatisfiable cases, March made fewer decisions while time changed
  from 27.49 to 27.51 s. The benefit depends on the solver and workload.

A positive result on a specific distribution is plausible. For BSAT, a
new model should beat an equally informed cheap control on fresh inputs,
including parsing, features, inference and proof output in the budget.
See the [decision rule](DECISIONS.md#decision-rule-fixed-before-fitting).

## Implementation

BSAT uses its own generated triples for this experiment. None of the
above data or the released competition holdout enters the fit.

* The walk reads triples from the arena. Its temporary index stores
  occurrences contiguously, in clause order, with one byte for each
  clause's true-literal count. The ordinary witness walk uses this layout
  too, so it receives the same setup savings as the neural modes.
* `walk-vector` transposes the first layer of the existing rollout network
  once per solve. Hidden units can execute in parallel. The learned
  parameters and feature order are unchanged.
* `walk-table` approximates the same network's adjustment to a flip's
  sampling weight. On the 2,048 original training formulas, group
  predictions by clauses broken, clauses newly exposed and occurrence
  imbalance. Average the clipped log adjustment in each bin, add eight
  neutral observations for smoothing and export 1,024 fixed-point
  multipliers. The table uses 2 KiB. It eliminates the opposite-polarity
  scan, dense network and exponential per candidate. Its decisions can
  differ from the full network.
* `walk-short` caps the conventional witness walk at eight flips per
  variable before CDCL fallback.
* `walk-time` scores five choices once in C using the original 3-CNF.
  Its eight inputs describe size, density, polarity imbalance, pure and
  tied variables, and the distribution of true literal counts under a
  majority assignment. It selects default, witness, walk-short, walk-vector
  or walk-table. Unsupported inputs fall back to the default. No GPU,
  Python or checkpoint file is needed during solving.

## Timing objective

The [cost panel](results/study-cost.json) contains 216 generated problems
from four distributions. Planted clauses contain one, two or three true
literals under a hidden assignment, with relative weights 3:3:1. Weak
planting uses 4:4:1. Balanced planting chooses one or two equally often.
Uniform clauses use independent random signs. Each group spans six
sizes with varying densities. See [runtime_pack.py](runtime_pack.py).

Run all five choices on each training formula at two seeds on one pinned
CPU core. Randomize mode order per formula and seed. Repeat each process
three times. Measure elapsed wall time including startup, input parsing,
inference, search, output and proof production. A timeout at 250 ms costs
500 ms. Check answers separately on every launch. Take the median of three
times at each seed, then average the two medians per action. The
[2,160 timing records](results/study-cost.jsonl.gz) retain all 6,480 launches.

For each formula the loss is the sum of each action's measured cost
multiplied by its softmax probability. Subtracting the cheapest cost in
that row shifts the loss by a constant and preserves the gradient.
Train on 168 formulas. Every five epochs, evaluate the highest-scoring
choice on the other 48. Keep the lowest validation PAR-2. The
[fit record](results/runtime.json) includes the source digest, ordered
actions, split, epoch and CPU parity example. The network predicts a
choice once. The individual flip network stays frozen.

## Reproduce

From competition/c, replay the archived results without a GPU.

```sh
python3 -B ai/runtime_probe.py ai/results/runtime-probe.json
python3 -B ai/study_report.py cost
python3 -B ai/study_report.py runtime
python3 -B ai/study_report.py audit
```

For new local measurements, build 7b54252 in a separate checkout using
the same compiler and release flags. Build the current solver with
`make -j6 all` and pass the old executable and a new output path to
`python3 -B ai/runtime_probe.py /path/to/old/bsat /tmp/new-probe.json`.

To regenerate timings, use a separate checkout and the [managed host
setup](TRAINING.md#start-from-empty-training-workspaces). Use the two
`curl` commands in [LONG.md](LONG.md) for the pinned Kissat and drat-trim
sources. Only those dependencies and the generated panels are required.

```sh
set -e
d=${BSAT_DATA_DIR:?}
python3 -B ai/runtime_pack.py "$d"
for stage in cost runtime; do
    cmp "$d/$stage/manifest.json" "ai/results/study-$stage.json"
done

measure_stage() {
    stage=$1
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
}
measure_stage cost
```

To use the new labels in that checkout, move the shipped archive aside
first. The save script validates the entire schedule and refuses to
overwrite a file.

```sh
mv ai/results/study-cost.jsonl.gz "$d/original-cost.jsonl.gz"
python3 -B ai/study_save.py cost "$d/cost-ai01.jsonl" "$d/cost-ai02.jsonl"
```

[Fit and stage the selector](TRAINING.md#distillation-and-training-on-solving-time)
before running `measure_stage runtime` in the same shell. Preserve each
host's machine.json, source.tar.gz digest and keep directory name alongside
any new archives. Timing noise and machine differences can change the
learned choices.
