# Heap timing and a learned exception

The previous [long-search experiment](HORIZON.md) found that switching to
VSIDS heap branching after 1,024 learned clauses beat the first neural policy
on generated problems. This study tests the timing, the role of restart
trail reuse and whether one learned change can improve that fixed rule.
Everything is opt-in. BSAT still uses ordinary competition settings by default.

```sh
bin/bsat --profile horizon-heap --heap-after 0 --stats input.cnf
bin/bsat --profile horizon-heap --heap-after 1024 --stats input.cnf
bin/bsat --profile heap-policy --stats input.cnf
```

## Behavior

`--heap-after N` requires an active `horizon-heap` profile. It accepts an
unsigned 32-bit count of learned clauses, including zero for immediate heap
branching. The default is 1,024. Only variable ordering and the priority
comparison used to keep restart prefixes change. The normal alternation of
focused and stable phases, restart schedules and proof rules continue.
Ordinary focused search uses a move-to-front queue. Stable search already
uses the heap. Disabling alternation would change other heuristics too.

`heap-policy` uses the 1,024-clause prefix and permits **one** exception to
heap branching. After 1,024, 9,216, 17,408 or 25,600 learned clauses it may
choose ordinary alternation, force the queue or enable short random bursts
during focused restarts. An exception lasts 8,192 learned clauses at most.
At the next checkpoint the solver returns to heap for the rest of the run.
The controller changes variable selection and restart priority comparisons only.
Explicit branching overrides, a separate burst policy, the bandit or disabled
alternation disable the controller. `--no-random-bursts` vetoes bursts alone.
Use `--show-profile` for the effective settings.

The embedded model runs in native C on the CPU. It has no model-file,
Python, network or GPU runtime requirement. `--training-trace` prints the
checkpoint, action ID and three predicted improvements over heap. The
action IDs are 0 for ordinary alternation, 1 for heap, 2 for queue and 3 for
bursts. The prediction columns correspond to 0, 2 and 3. Forced heap
windows after a departure report zero scores. Window counters count
selections, including a checkpoint exactly at the conflict cap.

## Training

The collection attempted 2,880 generated formulas (indices 2000–2479) plus
69 bounded competition development cases. A seeded checkpoint per formula
selected one of the four possible decision points. For every reached state,
four independent runs replayed the same heap history and tried each action
for one window. They then continued on heap for another window to capture
delayed effects. Each comparison checks the counters, trail checksum and
features of the shared prefix. The longest run allowed 41,984 conflicts.
Cases solved before the checkpoint were excluded.

The 1,129 matched states included 723 in stable mode. On 176 states some
actions solved within the budget and others missed. The training data uses
checked SAT witnesses and consistent UNSAT answers. Training UNSAT reports
were not independently proof-checked. All evaluation trials below requested
certificates and independently checked every reported answer.

The RTX 3090 trained three 18–12–3 tanh networks on bootstrap samples of 897
states. The remaining 232 states (index modulo five equals four) served as
validation. Each network estimates improvement over heap. The target is
+1 or −1 for an exclusive solve and zero for two misses. For two solves it
is the log ratio of remaining work, adding 100 to each cost and clipping
the result to ±1. The gate requires two votes, mean predicted gain at least
0.05 and formula dimensions within the training envelope. All other cases
fall back to heap. Validation selected heap 200 times, ordinary alternation
once, queue 19 times and bursts 12 times. Mean reward was −0.00071, close
to the heap reference of zero.

## Generated evaluation

Each formula uses seeds 1 and 13. Every method receives the same cap of
33,792 conflicts, with run order shuffled within each formula and seed.
Each experiment uses new indices across seven families (uniform, planted,
four-color, timetable, triples, partition and NAE). The NAE family was
withheld from this model. A run is one formula and seed. Unique formulas
count a formula once if either seed solved. Work is propagations plus five
times decisions plus twenty times conflicts, including runs reaching the cap.
A work decrease does not necessarily imply an elapsed-time improvement.

### Does the prefix matter?

[Switch timing data](results/heap-delay.csv) covers 280 formulas on ai01,
indices 11000–11039. The immediate switch finished the most runs in this sweep.
The scores vary little among nearby delays and do not identify a unique optimum.

| Learned clauses before heap | Solved / 560 | Unique / 280 | Work, millions | Decisions per conflict |
| --- | ---: | ---: | ---: | ---: |
| Default alternation | 488 | 248 | 481.4 | 1.52 |
| 0 | 499 | 252 | 442.6 | 1.29 |
| 256 | 497 | 251 | 453.3 | 1.29 |
| 1,024 | 495 | 252 | 459.6 | 1.30 |
| 4,096 | 498 | 250 | 464.5 | 1.32 |
| 9,216 | 494 | 251 | 470.6 | 1.36 |

### Does the benefit depend on preserving a restart prefix?

[Restart comparison](results/heap-restart.csv) crosses three branching
choices with the ordinary restart policy and `--no-reuse-trail`. It uses
indices 13000–13039 on ai01. The latter option backtracks to the root on
restart in these single-query trials. The gain persists in that setting.

| Branching | Reuse on, solved / 560 | Reuse off, solved / 560 | Decisions per conflict, on / off |
| --- | ---: | ---: | ---: |
| Default | 471 | 471 | 1.57 / 1.57 |
| Immediate heap | 484 | 480 | 1.28 / 1.42 |
| Heap after 1,024 | 480 | 480 | 1.28 / 1.43 |

This is evidence for a branching effect independent of prefix retention.
Heap runs used fewer decisions per conflict but slightly more propagations
per conflict. Reuse helped reduce decision counts further. These aggregates
do not establish which individual variable choices were better.

### Does the network improve the fixed rule?

[Separate test data](results/heap-check.csv) covers 560 formulas, indices
12000–12079. ai01 ran the even indices and ai02 ran the odd indices.
The learned policy gained five runs and lost four against the delayed heap.
The policy solved 481 formulas on both seeds and 14 on just one seed.
The fixed delay solved 479 on both and 17 on just one. That explains why
the policy gained one run yet covered one fewer distinct formula.
All nine differing outcomes were in uniform or planted 3-SAT. Most of
the improvement over default is already available from fixed heap branching.

| Profile | Runs / 1,120 | Unique / 560 | SAT | UNSAT | Work, millions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Default | 945 | 480 | 528 | 417 | 1,128.0 |
| Immediate heap | 974 | 495 | 527 | 447 | 1,067.2 |
| Heap after 1,024 | 975 | 496 | 530 | 445 | 1,043.6 |
| Heap policy | 976 | 495 | 531 | 445 | 1,041.5 |

The controller reached a checkpoint on 658 runs. It departed on 120 runs,
choosing alternation seven times, queue 73 times and bursts 40 times.
Across the other 1,000 runs its status, work, decisions, conflicts and
restarts matched the fixed delayed heap exactly. Controller CPU time was
0.0051% of solver process CPU on runs reaching a checkpoint.

## Timed competition screen

[Competition trial data](results/heap-competition.csv) covers 99 previously
used development test formulas with two new seeds, 29 and 47. Each solver
had four wall seconds per formula and seed. Ten formulas ran concurrently
on the Mac, with solver order shuffled within a formula. Time includes
launch, parsing, inference, search and certificate writing. All reported
SAT witnesses and UNSAT proofs passed independent checks outside the limit.
PAR2 averages elapsed seconds with eight seconds per timeout. Lower is better.

| Method | Solved / 198 | Unique / 99 | Seed 29 | Seed 47 | SAT | UNSAT | PAR2 s | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Default BSAT | 39 | 21 | 20 | 19 | 13 | 26 | 6.634 | 1,100 |
| Immediate heap | 42 | 24 | 22 | 20 | 17 | 25 | 6.551 | 1,140 |
| Heap after 1,024 | 46 | 25 | 24 | 22 | 21 | 25 | 6.473 | 1,079 |
| Heap policy | 44 | 23 | 22 | 22 | 18 | 26 | 6.513 | 1,038 |
| Kissat 4.0.4 | 27 | 17 | 13 | 14 | 12 | 15 | 7.049 | 846 |

Fixed delayed heap had 23 exclusive solves against Kissat and missed four
runs that Kissat solved. It gained nine and lost two against default BSAT.
The net improvement over default came from eight additional SAT answers
and one fewer UNSAT answer. It solved 21 formulas on both seeds and four
more on one seed, for 46 runs across 25 formulas.

Compared with delayed heap the learned policy gained one UNSAT answer and
lost three SAT answers. It selected a change on four of 44 completed runs.
Externally killed processes have no final controller telemetry. Decisions
made on those runs cannot be inferred from the missing counters.

The observed PAR2 improvement of fixed delayed heap over default was
2.44%. A paired bootstrap over formulas within each manifest, retaining
both seeds, gave a 95% interval of −0.71% to +5.81%. The improvement over
Kissat was 8.17% with an interval of +2.26% to +14.41%. These intervals
describe sampling variation on this particular short screen. The cases
were used in earlier work and the cutoff is far shorter than a competition
run. Keep the current default. Fixed delayed heap is the candidate to
compare on fresh, longer, single-core trials before promoting any change.

## Reproduction

Run from `competition/c` with the [training workspace](README.md#training-workspace)
set up. The training data uses the pinned development split. Set
`DRAT_TRIM_DIR` to the directory containing drat-trim.c for remote checks.
Set `CHECKER` and `KISSAT` to the local binaries for the timed test.
Each host serializes jobs under its workspace lock.

```sh
export BSAT_DATA_DIR="$(mktemp -d)"
python3 ai/general_inputs.py "$BSAT_DATA_DIR"
ai/host ai02 heap-collect
ai/host ai02 heap-fit
# FIT_RUN is the keep/...-heap-fit path printed by the launcher.
scp "ai02.homeip.net:/opt/msharpe/bsat-ai/$FIT_RUN/heap.h" ai/models/
make -j6 all
BSAT_AI_CHECKER="$CHECKER" make test-ai
ai/host ai01 heap-delay
ai/host ai01 heap-restart
ai/host ai01 heap-check
ai/host ai02 heap-check
python3 ai/general_eval.py --heap --seconds 4 --jobs 10 --solver bin/bsat \
    --checker "$CHECKER" --kissat "$KISSAT" "$BSAT_DATA_DIR/timed.csv"
```

The launcher saves generated trials in `results.csv` in each printed run
directory. For `heap-check`, pass both hosts' CSVs to the report script.
To recheck the committed results directly, use the following commands.

```sh
python3 ai/heap_report.py heap-delay ai/results/heap-delay.csv
python3 ai/heap_report.py heap-restart ai/results/heap-restart.csv
python3 ai/heap_report.py heap-check ai/results/heap-check.csv
python3 ai/heap_report.py competition ai/results/heap-competition.csv
```

The report checks case, seed and mode coverage, consistent answers, host
assignment, work counts, at most one intervention and equality of search
counters on untreated generated runs. CSV labels `heap@N` correspond to
`--profile horizon-heap --heap-after N`. The suffix `-reset` adds
`--no-reuse-trail`. The `keep` column counts ordinary alternation windows.

The collector requires the special `BSAT_TRAIN_HORIZON` build. The production
binary ignores replay plans. Model-dependent regression vectors correspond
to the committed header. GPU retraining may produce slightly different weights.
Checkpoints, compressed state records, source snapshots and logs remain in
`keep/`. Workspace cleanup can reclaim `scratch/` without deleting those files.

| Host | UTC run directory under keep |
| --- | --- |
| ai02 | `20261219T025401Z-heap-collect` |
| ai02 | `20261219T025627Z-heap-fit` |
| ai01 | `20261219T025458Z-heap-delay` |
| ai01 | `20261219T025831Z-heap-restart` |
| ai01 | `20261219T025703Z-heap-check` |
| ai02 | `20261219T025832Z-heap-check` |

The switch timing sweep used solver sources at `0226ab5`. Evaluation of
the learned profile used solver sources at `b4822f4`. The exported header
SHA-256 is `8884872a68a82d8ee0ba23b5f74362ae87e444baf91e172e01e7d7e74c86fab0`.
The timed solver SHA-256 is
`0608e86a1d27cacab929cfceafa95bc02eb1947b7198b44f13770f6c182583bd`.
