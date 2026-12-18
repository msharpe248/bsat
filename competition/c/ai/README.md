# Optional learning for BSAT

The current competition CLI remains the baseline. A profile bundles option
defaults. Explicit flags win in either order. Learned advice may influence
search and preprocessing choices only. Propagation, result checks and proof
obligations remain with BSAT. Train offline, run inference in C on the CPU.

## Roadmap and acceptance criteria

1. **AI-1** Give conventional and experimental configurations names, expose
   their settings and test override precedence.
2. **AI-2** Extract formula features once and collect search statistics.
3. **AI-3** Generate repeatable multi-profile runs, group instances by family
   before splitting and keep raw data disposable.
4. **AI-4** Learn a profile selector. Compare against every fixed profile,
   including the existing CLI, charging the full cost of inference.
5. **AI-5** Explore restart policies online with a bandit that accounts for
   search effort.
6. **AI-6** Predict initial phases with a literal and clause graph network.
7. **AI-7** Evaluate a separate variable priority head and ablate each head.
8. **AI-8** Rank eligible learned clauses and select preprocessing settings.
   Keep the existing protection and proof checks.
9. **AI-9** Train a policy with solver feedback. Start with one action per
   formula before considering repeated decisions.
10. **AI-10** Validate with unseen families, multiple seeds, independent SAT
    model checks and UNSAT proof checks. Compare solved counts, PAR-2, memory
    and inference overhead against BSAT and Kissat. Require a separate full
    competition-scale evaluation before proposing any default change.

Research starting points include
[NeuroBack](https://proceedings.iclr.cc/paper_files/paper/2024/file/2f27964513a28d034530bfdd117ea31d-Paper-Conference.pdf),
[GraSS](https://arxiv.org/abs/2405.11024),
[DynamicSAT](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.CP.2025.34)
and [one-shot solver feedback](https://proceedings.iclr.cc/paper_files/paper/2026/hash/a04c50c0bd6937760a3b89ee10010c96-Abstract-Conference.html).

## Training workspace

Use one dedicated directory per machine. On ai01 use
`/opt1/msharpe/bsat-ai`. On ai02 the data volume is mounted at
`/opt`, so use `/opt/msharpe/bsat-ai`. Preserve `keep/` for models,
source snapshots, logs and manifests. Use `scratch/` for environments,
builds, caches, temporary files and regenerated examples. Give each GPU
periodic idle time even when cool, pause early when hot, and require a
temperature check before starting or resuming training.

## Using the pilot

Run these commands from `competition/c`. All inference uses embedded float
arrays. Building and running BSAT requires no GPU, Python or model download.

```sh
make -j6 all
bin/bsat --list-profiles
bin/bsat --profile structured --no-factor --show-profile
bin/bsat --profile auto --show-profile --features example.cnf
bin/bsat --profile neural --no-ai-order example.cnf
bin/bsat --profile adaptive --ai-rank example.cnf
make test-ai
```

| Profile | Changes from competition defaults |
| --- | --- |
| `competition`, `default` | None. All learning is off. |
| `structured` | Explicit factoring and conflict-counted stable restarts |
| `coloring` | Disable probing and symmetry, enable random bursts and conflict-counted stable restarts |
| `scheduling` | Disable alternating search modes |
| `random` | Disable alternating modes, probing and symmetry |
| `auto` | Select one of the five conventional configurations after DIMACS parsing |
| `neural` | Seed phases and variable priorities from the graph network |
| `adaptive` | Choose whether to use short randomized bursts at eligible focused restarts |

Use `--ai-phase`, `--ai-order`, `--ai-bandit` or `--ai-rank` independently,
or prefix the name with `no-` to disable it. An explicit burst switch
overrides the adaptive profile. The last named profile wins. Inspect
`auto` with an input file to see the chosen profile. Proof restrictions
take precedence. These are CLI presets. The public library ABI is unchanged.

## Reproducing training

Use `ai/host ai01 status` or `ai/host ai02 status` to see disk usage and GPU
temperature. Run the following sequence for either host. The same commands
work after cleaning. SSH must already have a trusted host key.

```sh
ai/host ai01 setup
ai/host ai01 verify
ai/host ai01 collect
ai/host ai01 train
```

* `setup` installs pinned PyTorch and NumPy in a disposable virtual environment.
  `verify` tests the uploaded source on CPU. `collect` builds a fresh solver
  and generates deterministic CPU search traces. `train` uses GPU 0 on that
  host. Supply the same checkout to both steps.
* ai01 trains the profile policy and clause scorer on the 3080 Ti. ai02
  trains the graph model on the 3090. Run both independently. Keep the
  terminal connected until completion, including the final cooling period.
* A GPU job checks temperature at startup and between batches every five
  seconds. It synchronizes pending CUDA work and idles at least two minutes
  after ten minutes of work, at 78°C, and at job end. Startup and resumption
  require at most 65°C. While warm, it checks every 15 seconds for up to
  15 more minutes. A missing sensor or failed cooldown ends the job. These
  are application settings. The scripts leave GPU clocks, power and fans alone.
* The timestamped `keep/*-train/` directory holds the checkpoint, manifest,
  log, and exported `graph.h` or `selector.h`. New runs also save a source
  archive. The embedded pilot headers and manifests live in `ai/models/`.
  To promote a new checkpoint, copy its header and manifest into that
  directory, renaming the manifest to `graph.json` or `selector.json`.
  Regenerate the PyTorch reference values in `test_ai.py`, verify C parity
  and repeat the paired evaluation. GPU reductions can vary across runs.
* **Reclaim space** with `ai/host ai01 clean` or `ai/host ai02 clean`.
  The command deletes just that workspace's `scratch/`, including the
  virtual environment, caches, builds and raw data. A workspace marker and
  exclusive job lock protect cleanup. Save any hand-edited files in `keep/`.
  No background services are installed.

## What the models learn

The selector uses ten features from the original clauses. In order they
encode log variable count, log clause count, log clause density, proportions
of unit, binary, ternary and wider-than-six clauses, positive literal fraction,
Horn fraction, and log mean squared width. See `src/profiles.c` for scaling.
`--features` prints them and exits. `--training-trace` also emits search data
as DIMACS comments and can produce large output.

The pilot uses 180 formulas each from uniform and planted 3-SAT, graph
coloring and timetabling. The selector adds 60 queens and 60 Latin square
formulas. Each action gets a 4,000-conflict budget. The work proxy counts
propagations plus five times decisions plus twenty times conflicts. Relative
log costs yield rewards from zero to −4, with −5 for a timeout. Omit rows
where all actions time out. Train a 12-unit tanh policy on expected reward,
entropy and regression to centered rewards. This is a one-step contextual
bandit. It does not optimize end-to-end wall time directly.

The graph network sends four learned values per clause to positive and
negative occurrence channels. A shared 12-unit layer predicts phase from
checked SAT assignments and priority from normalized final VSIDS activity.
Only live unassigned variables receive hints. Phase saving and the existing
branching heuristics take over immediately. Skip the pass above one million
variables or four million input entries, counting clause separators, or if
the graph buffer cannot be allocated.

The online UCB1 policy compares plain and eight-decision burst windows using
glue clauses earned per unit of solver work. The clause ranker predicts recent
use from log width, LBD and activity. Recent use is a proxy for future value.
Ranking affects the activity tie-break within an LBD group only after lock,
core and protection checks. None of these predictors can assert a literal,
add a constraint or declare a result.
