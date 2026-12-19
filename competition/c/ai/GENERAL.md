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
