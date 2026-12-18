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
