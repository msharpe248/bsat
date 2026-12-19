# Rebuild the BSAT models

These are reproduction instructions for the [archived learning experiments](README.md). Active training ended on 19 December 2026.

Run commands from `competition/c` on the controlling machine. A fresh checkout
contains all [C weight headers](models/) and the [training checkpoints](checkpoints/).
`make -j6 all` builds the CPU solver directly. Python, PyTorch, GPU access and
the original datasets are only needed for training or model auditing.

## Check the shipped weights without retraining

Run `make -j6 test-ai` locally. The [source manifest](checkpoints/sources.json)
records the original managed host, run-relative source path and SHA-256
digests of the committed files. To audit the full inventory and digests
with the Python standard library alone, run
`python3 -B ai/test_ai.py Tests.test_shipped_weights`.

With CPU PyTorch installed, run
`python3 -B ai/checkpoint_verify.py`, or use `ai/host ai02 weights` after setup.
It loads the checkpoint files with `weights_only=True` on CPU, checks the
learned parameters against each C array (including general's quantization),
and checks the offline teacher for finite tensors. The original online export
was supplemented with training bounds. Those bounds are in the header and
are computed by online.export_bounds during new fits.

Each checkpoint has the same stem as its deployed header. The additional
teacher.pt is the offline general teacher. Original files were retrieved
from the training hosts, matching headers to the deployed parameters.
The original backbone run emitted only C floats. Its backbone.pt recovers
all three state dictionaries from those 360 values in parameter order.
Future runs save that checkpoint directly. To repeat the recovery, run
`python3 -B ai/checkpoint_verify.py recover-backbone /tmp/recovered.pt`.
Compare tensors because serialization metadata can differ. The checkpoints
supply model parameters. Resuming the original optimizer state would
require separate snapshots.

## Start from empty training workspaces

Use a separate checkout to rebuild. Keep the shipped headers as bootstrap
inputs for compiling the instrumented solver. Fitting initializes new
models. The two backbone specialists fine-tune the freshly trained pooled
network. Timed labels, CUDA reductions and changes to the solver can change
the fitted parameters. Use the committed files for the exact release.

The launcher expects SSH access to ai01 and ai02, a Linux C toolchain,
Python with venv, CUDA-capable NVIDIA drivers and nvidia-smi. See the
[workspace instructions](README.md#reproducing-training) for managed paths,
temperature limits, cooldowns and cleanup. Each action prints a timestamped
keep directory or saves one under the host root. Record those paths. Run
one job per host and let its cooldown finish. Preserve scratch until every
dependent fit is complete.

```sh
set -e
export BSAT_DATA_DIR="$(mktemp -d)"
make -j6 all shared
python3 -B ai/test_backbone.py
for h in ai01 ai02; do
    ai/host "$h" setup
    ai/host "$h" verify
done
```

### Synthetic pilots and feedback

```sh
for h in ai01 ai02; do
    ai/host "$h" collect
    ai/host "$h" train
    ai/host "$h" measure
    ai/host "$h" fit
    ai/host "$h" scale
    ai/host "$h" prefix
done
ai/host ai01 fit-scale
ai/host ai01 fit-online
python3 -B ai/partial.py "$BSAT_DATA_DIR/partial.jsonl"
ai/host ai02 fit-partial
```

| Fit | ai01 export | ai02 export |
|---|---|---|
| train | selector | graph |
| fit | timed | reuse |
| fit-scale | scaled from both shards and ai01 timed data | |
| fit-online | online, including the undeployed static control in the checkpoint | |
| fit-partial | | partial |

The checkpoint filename in these runs is weights.pt. Rename it to the
export stem when staging the result. Also keep manifest.json as STEM.json.

### Local search

Generate the planted formulas, decision snapshots, matched rollouts and
128-flip outcomes on CPU. Use the first 2,048 formulas for training and
the remaining 512 for testing. The GPU job fits three small networks in
one guarded session. Preserve walk.pt, walk.h and walk.json in checkpoints,
models and results respectively.

```sh
python3 -B ai/walk_data.py "$BSAT_DATA_DIR/walk.jsonl.gz"
ai/host ai02 walk-fit
```

### Distillation and training on solving time

After staging the new `ai/models/walk.h`, distill the training split into
a 2 KiB table. It is a deterministic export with no separate checkpoint.

```sh
python3 -B ai/walk_table.py "$BSAT_DATA_DIR/walk.jsonl.gz" ai/walk_table.h
make -j6 all
```

For the selector, the committed cost manifest and timing archive supply
all features and labels. To measure fresh labels after changing any walk,
follow [the timing procedure](RUNTIME.md#reproduce) through the cost stage
before fitting. The managed job initializes a new network on ai02 and
applies the usual GPU cooldown.

```sh
ai/host ai02 runtime-fit
```

Copy runtime.h, runtime.pt and runtime.json from the printed keep directory
into ai/models, ai/checkpoints and ai/results respectively. Update the
checkpoint source manifest for the staged files. Run `make -j6 all test-ai`
before the independent runtime stage.

### Mixed workloads

The [mixed workload procedure](DIVERSE.md#reproducing-the-experiment)
covers generating the 10,000-example pilot, collecting the 4,000 extra
training examples and checking transfer. To rebuild the selector from
the two committed timing archives, run `ai/host ai02 diverse-fit`.
The job fits both networks from scratch and selects on validation.
Stage diverse.h, diverse.pt and diverse.json under ai/models,
ai/checkpoints and ai/results, then update the source manifest.
The fixed diverse-rules control has no weights.

### In-search decision policies

Follow [the decision experiment](DECISIONS.md#reproduce) to regenerate
the measured labels. With the shipped archives, run
`ai/host ai02 decision-fit` to initialize and train both the linear
and ReLU models. The two models share one checkpoint and header.
Stage decision.h, decision.pt and decision.json under ai/models,
ai/checkpoints and ai/results, then update the source manifest.

### Structural profile selection

Generate four synthetic classes and train a classifier on 1,280 examples.
The 320 remaining examples measure structure recognition. Solver speed
requires a separate comparison against rule-based selection. Keep router.pt,
router.h and router.json.

```sh
python3 -B ai/route_data.py "$BSAT_DATA_DIR/route.json"
ai/host ai01 router-fit
```

### Backbone phase models

```sh
python3 -B ai/backbone_data.py "$BSAT_DATA_DIR/backbone.jsonl.gz"
ai/host ai02 backbone-fit
```

This trains pooled, planted and list-coloring models in one run. Keep
backbone.pt, backbone.h, metrics.json and reference.json. For the two
JSON files use the backbone- prefix under ai/results. The [study](STUDY.md)
describes exact labeling and parity checks.

### Development corpus and policy models

Use only the pinned training indices from ai/competition.py. See
[corpus setup](../docs/BENCHMARKING.md) for cache and verification details.
The reserved 2026 inputs are unnecessary.

```sh
python3 scripts/fetch_corpora.py fetch satcomp-a89ca16
python3 scripts/fetch_corpora.py fetch satcomp-validation
python3 -B ai/competition.py measure "$BSAT_DATA_DIR/race.jsonl"
ai/host ai01 fit-race
python3 -B ai/general_inputs.py "$BSAT_DATA_DIR"
ai/host ai02 n-collect
ai/host ai02 n-audit
ai/host ai02 n-teacher
scp ai02.homeip.net:/opt/msharpe/bsat-ai/scratch/general/student.npz "$BSAT_DATA_DIR/"
ai/host ai01 n-distill
ai/host ai02 n-policy
ai/host ai01 h-collect
ai/host ai02 h-collect
scp ai01.homeip.net:/opt1/msharpe/bsat-ai/scratch/ai01.jsonl "$BSAT_DATA_DIR/"
ai/host ai02 h-fit
ai/host ai02 heap-collect
ai/host ai02 heap-fit
```

| Action | Header | Original checkpoint |
|---|---|---|
| fit-race | race.h | weights.pt |
| n-teacher | Offline only | teacher.pt |
| n-distill | general.h | student.pt |
| n-policy | general_policy.h | policy.pt |
| h-fit | horizon.h | horizon.pt |
| heap-fit | heap.h | heap.pt |

See [competition](COMPETITION.md), [general](GENERAL.md),
[horizon](HORIZON.md) and [heap](HEAP.md) for data splits and controls.

### Distilled stall policy

```sh
ai/host ai01 stall-collect
ai/host ai02 stall-collect
scp ai01.homeip.net:/opt1/msharpe/bsat-ai/scratch/stall-ai01.jsonl.gz "$BSAT_DATA_DIR/"
scp ai02.homeip.net:/opt/msharpe/bsat-ai/scratch/stall-ai02.jsonl.gz "$BSAT_DATA_DIR/"
python3 -B ai/stall_data.py "$BSAT_DATA_DIR"
ai/host ai02 stall-fit
```

Preserve stall.pt (student and teachers), stall.h and predictions.csv.
Follow the [stall parity procedure](STALL.md#fitting-and-deployment).

## Stage and validate a new fit

Use the exact keep path from the job, never a wildcard over earlier runs.
For example, set RUN to the printed keep/...-backbone-fit path.

```sh
src="ai02.homeip.net:/opt/msharpe/bsat-ai/${RUN:?set RUN}"
scp "$src/backbone.h" ai/models/
scp "$src/backbone.pt" ai/checkpoints/
scp "$src/reference.json" ai/results/backbone-reference.json
scp "$src/metrics.json" ai/results/backbone-metrics.json
make -j6 all
ai/host ai02 weights
python3 -B ai/backbone_check.py
```

For ai01 substitute ai01.homeip.net and /opt1/msharpe/bsat-ai. Stage
headers and checkpoints together. After checking tensor parity, record the
host and source path in ai/checkpoints/sources.json and replace the
corresponding digests with the output of
`shasum -a 256 ai/models/backbone.h ai/checkpoints/backbone.pt` for
this example. Reference assertions in ai/test_ai.py
and tests/test_feedback.c are specific to the shipped fits. Regenerate
reference predictions from the new training model before changing those
assertions. Run `make test-ai` and matched, proof-checked development
comparisons before promoting a new fit.
