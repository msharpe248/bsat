# General CPU advice experiment

All advice is opt-in. The existing competition configuration is the control.
GPUs train offline under the workspace lock and cooling policy. The solver
must run locally in C with embedded parameters and no runtime model files.

1. Generate 10,000 instances per family in general_corpus.py. Supplement with
   bounded inputs from competition.TRAIN. Hold out NAE, grouped cover and
   blocked queens from this experiment, plus competition.TEST.
2. Capture search decisions, conflicts, backjumps, reuse, restarts, timing
   and checked SAT witnesses. Mask unavailable labels.
3. Train a signed variable/clause message passing teacher on ai02.
4. Share features across phase, branching priority and retention predictions.
5. Learn when to deploy guidance from paired solver rewards.
6. Distill on ai01 and measure CPU cost, targeting below 5% overhead.
7. Abstain on low confidence and retain clause eligibility and proof checks.
8. Compare default, neural, hybrid, specialist and Kissat under equal limits.
   Report verified solves, SAT/UNSAT breakdown, PAR2, memory and inference time.

## Local use

```sh
make -j6 all
bin/bsat --profile general --stats input.cnf
bin/bsat --profile general-hybrid --stats input.cnf
bin/bsat --profile general --no-general-retain --show-profile
bin/bsat --general-order --stats input.cnf
```

The independent switches are `--general-phase`, `--general-order` and
`--general-retain`. Each has a `--no-` form. Explicit disables apply in either
argument order. The hybrid can suppress more heads. It never re-enables a
disabled one. The older `neural` and `hybrid` profiles remain available.
Avoid competing predictors for the same head. The CLI rejects those conflicts.

## Training and interpretation

The generator uses fixed family and index seeds. It covers uniform and planted
3-SAT, coloring, timetabling, matching, layered routing, independent set,
gate equivalence, exact cover and distance labeling. Indices 0–9499 train
the network and 9500–9999 select checkpoints. Another 69 small development
cases fit the input limits of general_inputs.py. The audit checked offsets
and unique hashes after sorting clauses and their literals. This does not
identify every symmetry or variable renaming.

The 384-conflict collection produced 37,401 checked models, 39,963 UNSAT
reports and 22,705 capped runs. Training masks phase labels in the last two
groups. Training UNSAT reports were not independently certified. A variable's
priority target indicates above-mean participation in analyzed learned clauses.
The retention target is its fraction of sampled learned clauses with recent use.
This is a proxy for usefulness, with no direct prediction of future clause use.
Variables with no relevant observations have zero loss for that head.

`--training-trace` emits DIMACS comments. Decisions include the first 64
and every 32nd thereafter. Backjumps include old and target level, learned
width, LBD and up to 32 variables. Credit samples take every eighth unlocked
entry outside the short and core sets, before the used counter decays. Restart
events record cumulative conflicts, decisions, retained level and CPU time.
Checkpoints sample search mode and time every 32 analyzed conflicts.
The compressed event archive lives in scratch. The corresponding manifest
in keep contains family, index, result, digest, counts, split, offset and length.

The audited collection contained 4,713,212 sampled decisions, 12,254,799
backjumps, 337,408 restarts and 500,719 credit samples. Among 13,469 restarts
with eight adjacent conflicts on both sides and no intervening restart,
mean LBD fell from 8.68 to 5.30. This observation cannot establish causality.
The sampled intervals cover about 62.27 seconds in focused mode and only
0.03 seconds in stable mode. Training has little evidence about long searches.

The 10,755-parameter teacher performs two rounds of signed variable-to-clause
and clause-to-variable messages with width 32. The student learns from 16
sampled variables per formula, using both labels and soft teacher predictions.
It takes eight signed occurrence and neighborhood statistics through a
16-unit ReLU layer. The input-major linear layers store 176 int8 coefficients
and 38 float scales and biases. Accumulation is floating point. Clang on
arm64 emitted four-lane vector multiply-add instructions in the release
configuration. No architecture-specific intrinsic is required.

| Sampled validation cross-entropy, lower is better | Phase | Priority | Retention |
| --- | ---: | ---: | ---: |
| Teacher | .44089 | .45182 | .58906 |
| Float student | .46026 | .46761 | .59794 |
| Int8 weights | .46007 | .46799 | .59755 |

The largest observed logit change from quantization was .184. These metrics
use the 80,000 sampled validation rows. Teacher epoch logs include every
variable, so the two averages have different weighting.

The student runs once after preprocessing, skipping assigned or eliminated
variables. Phase requires absolute logit at least .85 and phase saving.
Priority requires a positive logit of at least .55. Retention discards scores
below .30 in magnitude, clips the rest to ±2, then averages over up to 32
literals per eligible clause and requires magnitude .30 again. Only the
activity tie-break within an LBD group changes. Existing eligibility, locks,
protection and proof rules remain in force. Input caps are 500,000 variables
and four million stored literals including separators.

The contextual bandit compares the control, phase, order and all three heads.
It observes each action on the same 7,989 training inputs under seed 13 and a
1,500-conflict cap. Reward is ±1 for an exclusive solve, zero for two misses,
or the clipped log ratio of smoothed work on two solves. Work counts
propagations plus five times decisions plus twenty times conflicts. Add 100
to both work counts before taking the ratio. The policy pays .015 for taking
an action. An entropy-regularized policy gradient sums over the four measured
returns. The resulting 10–16–4 selector abstains below a .30 logit margin,
above 16,000 variables or above 170,000 stored literals including separators.
On training it selected baseline 6,397 times and priority 1,592 times.
Selection alone does not imply any variable passes its gate.

## Reproduce from competition/c

Use the [workspace setup and cleanup commands](README.md#training-workspace).
Both hosts keep checkpoints and source snapshots under `keep/`. Intermediate
graphs, event archives, virtual environments and the teacher export are
disposable. Jobs acquire the workspace lock. Each GPU job observes temperature
and rests for at least two minutes on exit, including on training errors.

```sh
export BSAT_DATA_DIR="$(mktemp -d)"
python3 ai/general_inputs.py "$BSAT_DATA_DIR"
ai/host ai02 n-collect
ai/host ai02 n-audit
ai/host ai02 n-teacher
scp ai02.homeip.net:/opt/msharpe/bsat-ai/scratch/general/student.npz "$BSAT_DATA_DIR/"
ai/host ai01 n-distill
# Use the keep/<run> directory printed by each training command.
scp "ai01.homeip.net:/opt1/msharpe/bsat-ai/$DISTILL_RUN/general.h" ai/models/
ai/host ai02 n-policy
scp "ai02.homeip.net:/opt/msharpe/bsat-ai/$POLICY_RUN/general_policy.h" ai/models/
make -j6 all
BSAT_AI_CHECKER="$CHECKER" make test-ai
DRAT_TRIM_DIR="$CHECKER_SOURCE_DIR" ai/host ai01 n-validate
python3 ai/general_eval.py --checker "$CHECKER" --kissat "$KISSAT" "$BSAT_DATA_DIR/trials.csv"
python3 ai/general_report.py "$BSAT_DATA_DIR/trials.csv"
```

The saved runs on ai02 are `20261219T022921Z-n-collect`,
`20261219T023010Z-n-teacher`, `20261219T023251Z-n-policy` and
`20261219T023555Z-n-audit`. On ai01 they are
`20261219T023053Z-n-distill` and `20261219T023703Z-n-validate`.
Run IDs use UTC. Sampling seeds are fixed. CUDA scatter reductions may vary
slightly across runs. The embedded headers and regression vectors pin the
exact weights tested here. Regenerating weights requires updating those
vectors from the new model.

## Validation under a fixed conflict cap

On ai01, the 5,000 generated validation formulas used seed 13, a budget of
1,500 conflicts per run, SAT witness checks and independent DRAT checks.
These formulas contributed to checkpoint selection. They measure performance
on familiar families. They are separate from the timed test below.

| Profile | SAT | UNSAT | Solved | Gains / losses vs default | Runs applying advice |
| --- | ---: | ---: | ---: | ---: | ---: |
| default | 2,108 | 2,404 | 4,512 | — | 0 |
| general | 2,100 | 2,416 | 4,516 | 20 / 16 | 3,472 |
| general-hybrid | 2,106 | 2,417 | 4,523 | 13 / 2 | 428 |

Every hybrid gain came from uniform 3-SAT. Both losses were planted 3-SAT.
Mean work reward before the training deployment cost was −.0410 for general
and +.0058 for general-hybrid. More solves under a fixed conflict budget can
coexist with higher work on cases that both modes solve.
