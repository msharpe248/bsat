# Branching during long searches

Both profiles begin with the ordinary competition configuration. Defaults
are unchanged. The model is embedded in BSAT and runs in C on the CPU.
There is no Python preprocessor, GPU dependency or external model file.

```sh
bin/bsat --profile horizon --stats input.cnf
bin/bsat --profile horizon --no-random-bursts --stats input.cnf
bin/bsat --profile horizon-heap --stats input.cnf
```

## What changes

After 1,024 learned clauses, then every 8,192 more, `horizon` chooses how
to pick variables for the next window. The four choices are ordinary
alternation, VSIDS heap, move-to-front queue, and ordinary alternation with
short random bursts at eligible focused restarts. Both data structures stay
current. A switch preserves the trail, clauses, proof stream and restart
schedule. `horizon-heap` is a fixed control that always selects the heap at
the same checkpoints. Stable and focused mode switches continue as usual.

Explicit branching overrides, disabled alternation, an explicit burst policy
or the existing bandit disable the new controller. `--no-random-bursts`
vetoes just the burst action. The controller skips assumption queries and
learned database reuse. `--show-profile` reports the effective setting.
The `Horizon windows` statistic counts selections and reports controller
CPU seconds. A selection at the conflict cap may have no subsequent
decisions. `--training-trace` adds checkpoint, action ID (0 through 3 in the
order above) and estimated gains for the three changes.

## Data and training

Collection split 2,880 generated formulas and 69 bounded development cases
between ai01 and ai02. Each formula received one randomized checkpoint and
a fixed seed. Earlier windows used a shared randomized sequence. For the
target window all four actions ran from the same prefix, checked by matching
work, decisions, propagations, restarts, a trail checksum and all 18 features.
The maximum conflict budget was 33,792, versus 384 in the original general
collection. Cases solved before the checkpoint were excluded.

| Learned clauses at the decision | Matched states |
| ---: | ---: |
| 1,024 | 687 |
| 9,216 | 287 |
| 17,408 | 97 |
| 25,600 | 85 |

Of 1,156 matched states, 728 were in stable mode. On 176 states at least one
action solved and one hit the cap. SAT training models were independently
checked. Training UNSAT outcomes were checked for agreement across actions
and against known development labels where available. Both evaluation
experiments below independently checked every reported model and proof.

The features in `src/advice.c` use formula size, search age, window deltas
for decisions, propagation, learned width, glue, restarts and work, averages
for LBD and trail depth, best and current trail fractions, mode and previous
action. Each prediction uses only the state before taking the action.

The target compares each intervention with ordinary search over the next
8,192 conflicts. An exclusive solve scores +1 or −1 and two misses score
zero. For two solves, use the log ratio of remaining work after adding 100
to each cost, clipped to ±1. Work is propagations plus five times decisions
plus twenty times conflicts, excluding the shared prefix.

Three 18–12–3 tanh networks trained on bootstrap samples of 935 states on
the RTX 3090. The other 221 states (index modulo five equals four) were
reserved for validation. At runtime the mean predicted gain must reach
0.05 and at least two members must rank that action first. Nonfinite inputs
and formula sizes outside the observed log-size ranges plus 0.02 padding
cause abstention. Standardized features are clipped at ±4.

The validation mean gain was +0.0586 for the ensemble, +0.0747 for heap,
−0.0799 for queue and +0.0130 for bursts. The best action picked in hindsight
would have scored +0.1621. These are window rewards, not speedups.

## Hard generated cases

[Raw results](results/horizon-generated.csv) cover 560 new formulas at indices
10000–10079, each with seeds 1 and 13. Each run has a 33,792-conflict cap.
The same host runs all methods for a formula, in shuffled order. NAE was
withheld as a family. The others are fresh instances of training families.

| Mode | Solved runs / 1,120 | Unique formulas / 560 | SAT | UNSAT | Gains / losses vs default |
| --- | ---: | ---: | ---: | ---: | ---: |
| default | 943 | 481 | 511 | 432 | — |
| horizon | 963 | 491 | 512 | 451 | 28 / 8 |
| horizon-heap | 978 | 498 | 522 | 456 | 46 / 11 |

| Family | Default | Horizon | Fixed heap |
| --- | ---: | ---: | ---: |
| Uniform | 108 | 118 | 118 |
| Planted | 152 | 150 | 153 |
| Four-color | 147 | 152 | 152 |
| Timetabling | 104 | 110 | 114 |
| Exact cover with triples | 120 | 121 | 128 |
| Partition | 154 | 154 | 154 |
| NAE | 158 | 158 | 159 |

Among the 677 runs reaching a checkpoint, horizon selected a change on
558 runs and used 0.005% of their process CPU for decisions. The learned
policy solved ten runs missed by the fixed control, but lost 25 in return.
The fixed control led on both hosts. These counts compare equal conflict
budgets. They do not imply equal elapsed time.

## Competition screen

[Raw results](results/horizon-competition.csv) cover the same pinned 99
development test formulas used for the general experiment. The cutoff is
now four wall seconds, one run per formula with seed 1. The four modes ran
in shuffled order on each formula, eight formulas concurrently on the Mac.
Process start, parsing, inference, search and certificate writing count
against the deadline. Verification is separate. PAR2 averages elapsed
seconds, charging eight seconds per timeout. Smaller values are better.

| Mode | Solved / 99 | SAT | UNSAT | PAR2 s | Peak RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Default BSAT | 23 | 10 | 13 | 6.397 | 1,276 |
| Horizon | 22 | 9 | 13 | 6.456 | 1,279 |
| Fixed heap | 24 | 11 | 13 | 6.432 | 1,278 |
| Kissat 4.0.4 | 14 | 6 | 8 | 7.041 | 869 |

The fixed heap gained two answers and lost one compared with default BSAT.
Its solved runs took 36.77 seconds in total, versus 25.29 for default.
Saving one eight-second timeout penalty did not offset that difference.
The learned controller gained one answer and lost two. Its measured advice
time on completed runs reaching a checkpoint was 0.0007% of process CPU.
It chose at least one change on only five of the 22 completed runs.
Counters are missing for externally killed processes.

The paired 95% bootstrap intervals for PAR2 reduction versus default were
−4.66% to +2.01% for the learned controller and −3.97% to +2.52% for fixed
heap. Both include zero. The one-seed screen supports keeping the competition
defaults. A follow-up should test the heap switch over more seeds and longer
limits, then learn when to depart from that stronger control using fresh data.

## Reproduction

Use the setup, keep/scratch layout and cleanup commands in
[the workspace guide](README.md#training-workspace). Run from `competition/c`.
The scripts need the pinned development corpora for collection, a directory
containing drat-trim.c for remote proof checks and local Kissat and checker
binaries for the timed test.

```sh
export BSAT_DATA_DIR="$(mktemp -d)"
python3 ai/general_inputs.py "$BSAT_DATA_DIR"
ai/host ai01 h-collect
ai/host ai02 h-collect
scp ai01.homeip.net:/opt1/msharpe/bsat-ai/scratch/ai01.jsonl "$BSAT_DATA_DIR/"
ai/host ai02 h-fit
# Set FIT_RUN to the keep/...-h-fit path printed above.
scp "ai02.homeip.net:/opt/msharpe/bsat-ai/$FIT_RUN/horizon.h" ai/models/
make -j6 all
BSAT_AI_CHECKER="$CHECKER" make test-ai
export DRAT_TRIM_DIR="$CHECKER_SOURCE_DIR"
ai/host ai01 h-check
ai/host ai02 h-check
# CHECK1 and CHECK2 are the respective keep/...-h-check paths.
scp "ai01.homeip.net:/opt1/msharpe/bsat-ai/$CHECK1/results.csv" "$BSAT_DATA_DIR/ai01.csv"
scp "ai02.homeip.net:/opt/msharpe/bsat-ai/$CHECK2/results.csv" "$BSAT_DATA_DIR/ai02.csv"
python3 ai/general_eval.py --horizon --seconds 4 --kissat "$KISSAT" --checker "$CHECKER" "$BSAT_DATA_DIR/timed.csv"
python3 ai/horizon_report.py "$BSAT_DATA_DIR/timed.csv" "$BSAT_DATA_DIR/ai01.csv" "$BSAT_DATA_DIR/ai02.csv"
```

To audit the saved data without running any solvers, use
`python3 ai/horizon_report.py ai/results/horizon-competition.csv ai/results/horizon-generated.csv`.
The report rejects missing or duplicate pairings and conflicting answers.
The collector builds with `BSAT_TRAIN_HORIZON`. Only that build consumes the
replay plan. Training uses the GPU cooling guard. Source archives, compressed
states, logs, the PyTorch checkpoint and the exported header stay under keep.
Model-dependent test vectors refer to the checked-in weights.

Both collection runs have UTC ID `20261219T024458Z-h-collect`. The ai02 fit
is `20261219T024617Z-h-fit`. Evaluation IDs are `20261219T024747Z-h-check`
on ai01 and `20261219T024822Z-h-check` on ai02. Solver sources match
`a405ccc`. The timed binary SHA-256 is
`4359e7e6d80eef2eabee1917117ce0dd47842cda1372f899dc92824ad3afd2ff`.
