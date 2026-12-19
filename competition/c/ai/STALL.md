# Learning when to leave delayed heap

Keep the existing competition defaults. Compare the new profile with the
fixed 1,024-clause switch under equal budgets. An intervention can use only
the solver's existing actions and may last one 8,192-clause window. After
that the controller must return to heap for the rest of the solve.

## Milestones and evaluation plan

1. Collect 8,000 delayed-heap trajectories across four-coloring, timetabling,
   exact cover by triples and uniform formulas. Reserve indices selected
   by a remainder of four modulo five for validation, including every window of
   each reserved formula.
2. Estimate the probability of a stall. Define it as the heap control
   failing to finish within two more windows (16,384 learned clauses).
   Report Brier score against predicting the training stall frequency.
3. Compare ordinary alternation, queue and bursts for one window followed
   by heap for one window. Predict their gains and abstain under uncertainty.
4. Train directly against fixed delayed heap. Give an exclusive solve
   +1 or −1, two misses zero, and two solves the clipped log ratio of
   remaining work, as in [the earlier study](HEAP.md).
5. Compare a shared predictor with family-specific teachers on held-out
   formulas. Family labels are available only during offline experiments.
6. Distill advice into an optional CPU-only C profile. Check numerical
   agreement, fallback, overrides, bounded duration and proof handling.
7. Evaluate on fresh generated formulas including unseen families, then
   run longer single-core trials on a separate competition sample with
   default BSAT, fixed delayed heap and Kissat. Report verified answers,
   distinct formulas, costs and the uncertainty of paired differences.

## Collection

Run `ai/host ai01 stall-collect` and `ai/host ai02 stall-collect` from
`competition/c`. The training-only build replays the existing branch choices.
Indices 20000–21999 go to ai01 when the remainder modulo eight is below
three and to ai02 otherwise. The seed and checkpoint come from the family
and index. Checkpoints range from 9,216 to 58,368 learned clauses. The
longest continuation ends at 74,752 conflicts. Each matched alternative must
agree with the control at every preceding checkpoint on counters, trail
checksum and all 18 features. The collector checks SAT witnesses and
rejects contradictory results. Training UNSAT reports lack independent
proof checks. Evaluation requires a verified certificate for either answer.

Each host writes `stall-HOST.jsonl.gz` under its timestamped `keep/` run
and in `scratch/` for training. The recorded history always follows heap.
Only the current and previous observations can enter the model. Subsequent
observations and solve costs provide training labels.
