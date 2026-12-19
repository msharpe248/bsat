# Training for measured solving time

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
