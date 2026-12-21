# Conventional search on historical competition inputs

Use the competition default for mixed inputs. At [180 seconds per
formula](#three-minute-comparison-on-unseen-inputs) all solvers covered
the same ten of 18 new inputs. In the
[separate 23-family comparison](#separate-23-family-comparison) it
solved 62 of 138 six-second runs against 60 for the experimental
mixed selector and 41 for Kissat. At [120 seconds](#two-minute-comparison)
the three BSAT settings tied on solved runs. On the
[three-seed comparison](#three-seed-comparison) BSAT solved 74 of 138
runs and Kissat solved 62. Two families that BSAT handled before
search accounted for the entire margin.
[Group-cover](#battleship-and-school-timetables)
recovered two missed Battleship runs. [Packing-vsids](#packing-with-vsids)
cut mean solve time by 83.7% on two block puzzles. The
[independent watch panel](#independent-watch-validation) gave no
additional solves. On [Grid](#binary-alternatives-on-grid), pair-resolution
matched Kissat's eight solves in 12 runs and improved on default by two.
[Signed choices](#signed-choices-and-schur) recovered eight timeouts
across pigeonholes and clique coloring. We also tested
[automatic selection on 39 families](#automatic-selection-on-39-families)
and confirmed four gains on [disjoint inputs](#signed-choices-on-disjoint-inputs).
[Color alignment](#color-alignment-and-row-order) added three queen
coloring solves across two seeds.
[Automatic symmetry on 565 formulas](#automatic-symmetry-on-565-formulas)
added 26 solves over default at three seconds. Pigeonhole formulas
accounted for 24 of those gains. On the [five Kissat wins](#five-kissat-wins)
from the first run, `row-search` solved 45 of 66 repeated trials and
`row-mixed` solved 47. Both are opt-in profiles.
[Stopping stalled walks](#when-a-choice-walk-stalls) recovered all
three repeated connm misses across four seeds.
The [relations profile](#relations-on-the-other-55-families) improved
coverage mainly on pigeonhole formulas and cut solve time on finite orders.
Strict reflection found checked models on three Schur inputs.
[Allowing mismatches](#imperfect-reflection) added no further solves.
The [automatic competition profile](#automatic-competition-profile)
uses one launch command across families. It added two solves over default
on [97 additional inputs](#97-additional-inputs).
At [60 seconds on one input per family](#one-input-per-family-at-60-seconds)
automatic and reflection each solved 30 of 53 against 26 for Kissat.
[Repeated factoring](#factoring-the-replacements) improved solve time
on one logistics input across six seeds at a cost in verification time.
Each comparison below uses its own inputs and budget.

## Where Kissat won

Run `python3 -B scripts/competition_gaps.py` from competition/c. This joins
the verified [short comparisons](../ai/CLASSIC.md) to an earlier 90 s
experiment. The columns use different seeds and builds. These are
development cases selected after seeing the misses.

| Historical index | Family | Kissat-only runs | Default / Kissat seconds at 90 s, seed 227 |
|---:|---|---|---|
| 6 | Block puzzle | 5 s | 82.82 / 3.40 |
| 9 | Block puzzle | 5 s, both 30 s seeds | 46.37 / 3.16 |
| 36 | FRB | 5 s | 8.40 / 38.73 |
| 47 | Grid | 5 s | 12.79 / 2.77 |
| 115 | School timetable | One 30 s seed | Both timed out |

On arm64 macOS we profiled BSAT at 4c96113 with `--seed=557 --stats
--accounting -t 5 --binary-proof --proof FILE` and the pinned Kissat
with `--seed=557 --statistics --time=15 INPUT FILE`. These diagnostic
CPU counters explain what to investigate. They are outside the verified
wall-clock results. Reproduce using the indexed [manifest](../ai/results/study-baseline.json)
and the [pinned Kissat source](../ai/LONG.md). A conflict cap would
disable automatic dense factoring.

* The two block puzzles reached 306,195 and 214,698 conflicts in BSAT.
  Kissat finished at 120,590 and 67,441. Both solvers substituted about
  1,230 and 3,410 variables respectively. BSAT hit the 1,024 fresh-variable
  factoring cap on both. Kissat introduced 885 and 2,608. On case 9,
  BSAT spent 0.49 CPU seconds in initial subsumption alone.
* On the grid BSAT eliminated 260 variables. Kissat reported 64,799
  eliminations including extension variables. BSAT spent 2.26 of its
  five CPU seconds in propagation. The counters cover different searches.
* The FRB outcome reversed locally and in the 90 s run. The school
  timetable is also sensitive to seed and budget. Keep multiple seeds
  together and distinguish solved formulas from solved runs.

These observations motivate testing watch maintenance, learned-clause
retention and simplification separately. They do not identify a cause
by themselves.

## Opt-in profiles

Use `bin/bsat --profile NAME --stats input.cnf`. These profiles leave
the competition policy unchanged. They use conventional search on CPU.

* `fused-stable` sets `--vsids-rounding=fused --stable-conflicts`. The
  [rounding switch](COMPILERS.md) controls the initial variable decay
  calculation. The second switch counts stable restart intervals in conflicts.
* `diversify` tracks the longest assignment trail observed at a conflict.
  After 4,096 conflicts without a new maximum, the next eligible focused
  restart backtracks to the root and allows four seeded random decision
  attempts. Learned clauses survive. The wait doubles after each such restart
  up to 65,536 conflicts. See `Stall restarts` under `--stats`. Disabling
  restarts or alternation, selecting a branching heuristic explicitly,
  or setting the random burst switch disables this policy. It also stays
  off for assumptions, learned-clause reuse, LRAT and proof journals.
* [`specialists`](#automatic-specialist-selection) chooses a conventional
  profile after reading DIMACS. [`factored`](#pcmax-scheduling) sets
  `--factor`. [`packing-sweep`](#second-placement-order) uses two
  deterministic placement orders before the packing-vsids fallback.
* `packing-vsids` adds `--no-alternating --no-phase-saving --var-decay=.70`
  to `packing-static`. To restore individual settings use `--alternating`,
  `--phase-saving`, `--var-decay=.95` or `--inprocess`. Explicit switches
  take precedence on either side of `--profile`.
* `packing-static` combines the existing packing search and its extended
  binary equivalence budget with `--no-inprocess`. This skips passes
  gated on inprocessing, including some initial simplifications.
  `--inprocess` restores the regular packing configuration and
  `--equiv-budget` still overrides the budget. Only ordinary solver
  reasoning can refute the input after a failed packing attempt.
* `group-cover` tries to cover positive clauses by selecting one variable
  per column. Each positive clause must have the same width (4 to 96)
  and each variable must stay in one column. Other clauses must be
  negative binary exclusions. The bounded search swaps one choice at
  a time and increases the weight of uncovered rows. It checks the
  entire original input before accepting a model, including exclusions
  across columns. A mismatch or four failed attempts of up to 2,048
  moves each returns control to ordinary solving. This path cannot
  declare UNSAT. The `Group cover` statistic reports moves and outcome.
* `watch-local` enables watch caching and skips prefetching the next
  long clause if its blocker is already true. During learned clause
  reduction, use the two watched literals of each dropped clause to
  identify lists to clean. Keep list order stable. Relocation already
  rebuilds the lists. A large batch or failed temporary allocation falls
  back to the full sweep. `--no-watch-cache` isolates selective cleanup.
* `mode-tiers` tracks separate histograms of learned clause reuse in
  focused and stable search. After at least 1,000 uses it updates the
  active mode's median and 90th percentile LBD cutoffs and halves its
  counts. The upper limit on temporary protection rises from 8 to 16
  in stable search. The permanent tier still caps at 3. Binary clauses
  and active reasons stay protected. `--no-protect-used` or a nonstandard
  `--glue-lbd` disables the policy.
* `eager-prep` allows up to 2, 4 and then 8 extra resolvents per eliminated
  variable across successive rounds, advancing the existing schedule by
  one round. LRAT keeps the original schedule. The factoring variable
  cap rises from 1,024 to 4,096 where factoring already applies.
  `--factor-max-variables` overrides the cap. `--no-inprocess` disables
  early elimination. `--no-elim` controls only standalone elimination.

## Fixed-work watch comparison

On arm64 macOS, the [108 measurements](../benchmark_results/cdcl/watch-local.csv)
use the same nine cases as the long study, seed 601, three shuffled
rounds and up to 20,000 conflicts. All settings agreed per formula on
return status, model and proof digests, decision, propagation, conflict,
reduction and deletion counts. This is a parity check. Hitting the
conflict limit leaves the answer unknown.

| Setting | Propagation CPU (s) | Reduction CPU (s) | Search CPU (s) |
|---|---:|---:|---:|
| Default | 3.277 | 0.138 | 9.680 |
| Existing watch cache | 3.243 | 0.139 | 9.634 |
| Selective cleanup alone | 3.310 | 0.079 | 9.672 |
| Watch-local | 3.245 | 0.078 | 9.576 |

Each column sums per-formula medians. Inclusive phases overlap. Reduction
CPU time fell 43.5% with watch-local. Overall search CPU time fell 1.1%.
The cache-only control was close on propagation time. Accounting overhead,
background activity and measurement noise can affect these small differences.

```sh
python3 -B scripts/watch_local.py benchmark_results/cdcl/watch-local.csv
make -j8 all
python3 -B scripts/watch_local.py "$BSAT_DATA_DIR/new.csv" --collect "$BSAT_DATA_DIR/baseline"
```

### Watch stores and capacity

The hot propagation loop defers writing the second watch until it
knows whether a replacement exists. On unit and conflict exits it
skips copying a watch already in its destination. Selective cleanup
marks one bit per literal, reducing the temporary buffer from one byte
per variable to one per four variables, rounded up including index zero.

The [135 measurements](../benchmark_results/cdcl/watch-stores.csv)
repeat the fixed-work protocol with a reference executable from before
these changes (solver sources at 24ff19a). All runs reached the
20,000-conflict cap. Proof prefixes and recorded counters matched per
formula across builds and modes. These are unfinished proof prefixes.

| Build and settings | Propagation CPU (s) | Search CPU (s) | Watch capacity (MiB) | Total capacity (MiB) |
|---|---:|---:|---:|---:|
| Reference default | 3.356 | 9.696 | 99.48 | 280.21 |
| Revised default | 3.347 | 9.674 | 99.48 | 280.21 |
| Reference watch-local | 3.315 | 9.571 | 99.48 | 280.21 |
| Revised watch-local | 3.350 | 9.617 | 99.48 | 280.21 |
| Revised watch-local with `--compact-watches` | 3.343 | 9.615 | 87.42 | 268.15 |

Search CPU shifted by less than 0.5% in opposite directions for the two
build comparisons. There is no clear speedup. Compact growth reduced
summed watch capacity by 12.1% and total owned capacity by 4.3%.
Index 47 used 5.3% more watch space. The capacity columns sum the
per-formula median final allocations, excluding temporary buffers.
They do not measure peak RSS.

Replay with `python3 -B scripts/watch_local.py benchmark_results/cdcl/watch-stores.csv`.
To repeat, add `--reference /path/to/previous/bsat` to the collection
command above and choose an unused output path.

### Propagation throughput

The search loop tests the blocker before distinguishing binary and long
watches, skips copies until compaction opens a gap, and charges visits by
the length of the consumed prefix. See [Propagation and reasons](SEARCH.md#propagation-and-reasons)
for the accounting rules. The optional `--watch-cache` switch prefetches
the next queued list.

The [ai01](../benchmark_results/cdcl/propagation-ai01.csv.gz) and
[ai02](../benchmark_results/cdcl/propagation-ai02.csv.gz) runs compare
GCC 15.2 native builds at 686143b and the same tree with the solver loop
from dcdf571. Four workers ran on CPUs 1–4. The [arm64 Mac](../benchmark_results/cdcl/propagation-mac.csv.gz)
used a single worker and the final build at a6342a7 against 686143b.
Each formula rotated through three orders so each
configuration ran first, second and last once. Times sum the per-input
medians of the inclusive propagation CPU timer. Throughput divides the
same propagation count by those times.

| Panel | Host | Before (s) | Revised (s) | Revised with prefetch (s) | Throughput vs before, off / on |
|---|---|---:|---:|---:|---:|
| Nine search cases | ai01 | 5.946 | 5.969 | 5.920 | 1.00× / 1.00× |
| Nine search cases | ai02 | 10.676 | 10.563 | 10.373 | 1.01× / 1.03× |
| Nine search cases | Mac | 3.537 | 3.514 | 3.496 | 1.01× / 1.01× |
| Three job shops | ai01 | 3.637 | 3.264 | 3.078 | 1.11× / 1.18× |
| Three job shops | ai02 | 3.246 | 2.948 | 2.577 | 1.10× / 1.26× |
| Three job shops | Mac | 1.964 | 1.785 | 1.697 | 1.10× / 1.16× |

The nine cases above used seed 601 and 20,000 conflicts. Job shops 4,
6 and 7 used `--work-preprocess`, seed 1561 and 12,000 conflicts. Only
project 7 finished. The other eleven cases compare unfinished proof
prefixes. Status, proof and model digests and seven work counters matched
per input within each host, including literal inspections. Prefetching
helped all three job shops on all three machines. The other panel was mixed,
including a slowdown on timetabling on both Linux hosts. Keep prefetching
optional.

#### Complete scheduling solves

The [ai01](../benchmark_results/cdcl/propagation-full-ai01.csv.gz) and
[ai02](../benchmark_results/cdcl/propagation-full-ai02.csv.gz) replays used
GCC 15.2 native builds, projects 4, 6 and 7, and seeds 1561–1566. Each
seed ran on a separate core with rotating solver order. BSAT used
`--work-preprocess` throughout. The revised build at a6342a7 includes the
SCC proof fix. All 144 refutations matched the corresponding
[verified proof digest](../ai/results/study-shop-ai02.jsonl.gz) for that
solver. All BSAT search counters recorded in that study matched too.

| Host | Before (s) | Revised (s) | Revised with prefetch (s) | Kissat 4.0.4 (s) |
|---|---:|---:|---:|---:|
| ai01 | 13.706 | 13.053 | 11.378 | 10.261 |
| ai02 | 7.831 | 7.224 | 6.381 | 5.828 |

These are mean wall times including input and proof output, with phase
timers off and no competition cutoff. The revised build beat the previous
one on 30/36 runs. With prefetch it won 35/36, reducing mean time by
17.0% on ai01 and 18.5% on ai02. It beat Kissat on 5/36 runs, four on
project 6. Kissat remained faster on average on each project and host.
Use `--work-preprocess --watch-cache` for this encoding. The six seeds
per project are repeated measures on three inputs.

Replay the tables from `competition/c` with the commands below. For fresh
measurements, the input directory contains `baseline/` and `jobshop/`
with the compressed files from their respective study manifests. Supply
the paths to the old and new executables and the pinned Kissat build.
The full replay requires Linux CPUs 1–6 and checks existing proof hashes,
so use the same builds and input packs.

```sh
python3 -B scripts/propagation.py benchmark_results/cdcl/propagation-mac.csv.gz
for host in ai01 ai02; do
    python3 -B scripts/propagation.py "benchmark_results/cdcl/propagation-$host.csv.gz"
    python3 -B scripts/propagation.py --full "benchmark_results/cdcl/propagation-full-$host.csv.gz"
done
python3 -B scripts/propagation.py phases.csv.gz --collect "$INPUTS" "$BEFORE" "$AFTER" --cores 1 2 3 4
python3 -B scripts/propagation.py solves.csv.gz --full --collect "$INPUTS" "$BEFORE" "$AFTER" --kissat "$KISSAT"
```

#### Skipping redundant level reads

The [reason level check](SEARCH.md#learning-and-backtracking) at 0db2607
stops reading unwatched antecedent levels once the maximum is known.
Against f018479, the same phase comparison with prefetch off gave these
sums of per-input median propagation CPU seconds.

| Host | Nine cases before | After | Three job shops before | After |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/cdcl/levels-ai01.csv.gz) | 5.896 | 5.885 | 3.346 | 3.225 |
| [ai02](../benchmark_results/cdcl/levels-ai02.csv.gz) | 10.595 | 10.516 | 2.968 | 2.945 |

To check whole-process costs without phase timers, each host ran all
144 baseline inputs twice per build with seed 601 and a 5,000-conflict
cap. The second pass reversed the order within each pair. Six workers
used CPUs 1–6. Wall time includes startup, parsing and binary proof
output. The totals sum the two-run mean for each input.

| Host | Before (s) | After (s) | Faster after |
|---|---:|---:|---:|
| [ai01](../benchmark_results/cdcl/levels-broad-ai01.csv.gz) | 94.671 | 94.085 | 71/144 |
| [ai02](../benchmark_results/cdcl/levels-broad-ai02.csv.gz) | 84.015 | 83.864 | 76/144 |

Both builds and hosts agreed on all model and proof digests and all
seven work counters. Each pass finished 32 SAT and 11 UNSAT cases. The
other 101 reached the cap. The small time differences varied with run
order and reversed on the second ai02 pass. There is no clear overall
speedup. The change preserves search and avoids unnecessary reads.
Prefetch settings are unchanged.

```sh
for host in ai01 ai02; do
    python3 -B scripts/propagation.py "benchmark_results/cdcl/levels-$host.csv.gz"
    python3 -B scripts/propagation.py --broad "benchmark_results/cdcl/levels-broad-$host.csv.gz"
done
python3 -B scripts/propagation.py broad.csv.gz --broad --collect "$INPUTS" "$BEFORE" "$AFTER" --cores 1 2 3 4 5 6
```

#### Reusing sorted decision levels

Block shrinking already orders nonasserting literals by decreasing
decision level. Counting adjacent levels and taking the second literal
as the backtrack target saved a scan but added no consistent speedup.
Keep ordinary LBD scoring. Both Linux hosts ran the same 144-case
protocol above on cores 0–7, toggling the experiment within one build
(`c27e75a`). All model and proof digests and seven work counters
matched. Total wall time rose from 110.77 to 112.19 seconds on ai01
and 90.17 to 91.00 seconds on ai02. The experimental switch was removed.

Replay with `python3 -B scripts/propagation.py --broad --ordered-lbd
benchmark_results/cdcl/ordered-lbd-ai01.csv.gz` and likewise for ai02.
For a new timing run use the experiment build and append
`--collect INPUTS bin/bsat bin/bsat --cores 0 1 2 3 4 5 6 7` with a
new archive path.

## Subsumption cost

The subsumption pass uses a variable signature and clause size to reject
candidates before loading the clause header. Grouping these fields
reduces the candidate record from 32 to 24 bytes on arm64 macOS.
This internal implementation change applies to all profiles. The sort
order, work accounting and clause transformations are unchanged.

The [local measurements](../benchmark_results/cdcl/subsume.csv.gz) compare
the release build at dd057b4 with this change on all 144 pinned inputs.
Use four workers, a 300-conflict cap and three shuffled repetitions per
formula and build. During collection the 864 runs agreed within each
formula on exit status, model, proof digest, subsumption count and
search counters. A total of 684 launches hit the cap.

| Inclusive CPU time | Before (s) | After (s) | Reduction | Lower on |
|---|---:|---:|---:|---:|
| Initial subsumption | 8.466 | 6.833 | 19.28% | 134 / 144 |
| Preprocessing | 39.593 | 38.064 | 3.86% | 111 / 144 |
| Search | 42.724 | 41.256 | 3.44% | 109 / 144 |

The totals sum per-input medians. Early search emphasizes preprocessing.
The long Linux comparison used the earlier layout in every BSAT mode.
It cannot measure this optimization's end-to-end benefit.

```sh
python3 -B scripts/compare_subsumption.py benchmark_results/cdcl/subsume.csv.gz
# For fresh timings, build dd057b4 and the updated code with the same compiler.
python3 -B scripts/compare_subsumption.py "$BSAT_DATA_DIR/new.csv.gz" --collect \
    "$BSAT_DATA_DIR/baseline" /path/to/old/bsat bin/bsat
```

### Complete solves with the new layout

The [16 additional runs](../benchmark_results/cdcl/complete.csv) on arm64
macOS compare the same builds on indices 6, 9, 36 and 47, seeds 601 and
607. Run four workers, one per input, with a 180 s wall limit per solver.
Alternate build order between seeds. Use default settings with
`--stats --binary-proof --proof FILE --seed=N INPUT`. The CSV preserves
execution order within each pair, wall seconds, CPU seconds and peak RSS
in KiB. The checker runs outside the measured time. All four SAT models
passed input validation. Each of the six UNSAT pairs had byte-identical
proofs by SHA-256 and we checked one copy per pair with DRAT-trim.

Total solver wall time fell from 198.50 to 197.32 seconds, a 0.59%
reduction. The updated layout was faster on six of eight pairs. With
only four formulas, treat this as a check on the size of the effect.

## Three-minute comparison

**Keep the competition policy.** Watch-local is the leading candidate
for independent validation. Mode-tiers lost a solved run. Eager-prep
increased the average penalty.

The [90 Linux runs](../ai/results/study-cdcl.jsonl.gz) cover two seeds
(601 and 607) per formula. Each group of five solvers used one pinned
CPU in shuffled order. The sample deliberately includes the five misses
above plus Battleship (4), clique coloring (15), gripper (48) and job
scheduling (59). These are development results. Neither the earlier
five-second lead nor this result predicts a full competition ranking.

| Solver | Formulas / 9 | Runs / 18 | SAT | UNSAT | Mean PAR-2 (s) | Peak MiB |
|---|---:|---:|---:|---:|---:|---:|
| Default | 6 | 12 | 6 | 6 | 143.30 | 344.3 |
| Watch-local | 6 | 12 | 6 | 6 | 141.49 | 344.2 |
| Mode-tiers | 6 | 11 | 5 | 6 | 156.90 | 341.8 |
| Eager-prep | 6 | 12 | 6 | 6 | 147.89 | 367.9 |
| Kissat | 8 | 16 | 10 | 6 | 56.37 | 176.8 |

A formula counts once if either seed solves it. A timeout costs 360 s.
Wall time includes proof generation. Outside that budget, we validated
33 SAT models against the original inputs and 30 UNSAT proofs with
DRAT-trim. There were 27 timeouts. BSAT's CLI emitted statistics and
Kissat ran in quiet mode.

* Kissat alone solved both seeds on Battleship and the school timetable.
  Clique coloring timed out everywhere. Default caught up on both block
  puzzles but needed 46.7–92.2 s against 2.9–4.0 s. Default beat Kissat
  on both FRB seeds. The short-panel misses were sensitive to budget.
* Watch-local matched all 12 completed searches on recorded counters.
  It was faster on nine pairs. Median wall time saving on those 12
  completions was 3.26%. Including timeouts, the mean PAR-2 reduction
  was 1.26% [0.18, 5.07]. Test more families and seeds before promotion.
* Mode-tiers improved three of four block puzzle runs but timed out on
  job scheduling seed 601, which default solved in 87.2 s. Its overall
  PAR-2 reduction was −9.49% [−58.76, 5.11].
* Eager-prep introduced 1,543 and 4,096 factoring variables on the puzzles.
  It reduced conflicts on all four puzzle runs, sped up both seeds on
  index 6 and slowed both on index 9. Its overall PAR-2 reduction was
  −3.21% [−19.27, 2.11]. The experiment combines two changes. It cannot
  attribute the effect to either alone.

Intervals are exploratory 95% bootstrap intervals from 10,000 draws of
whole formulas with seeds paired. There is no multiple-test adjustment.
The solver code matches 2e76f68. The later candidate-layout optimization
was measured separately above. [Host build digests](../ai/results/study-builds.json)
record the actual binaries, checkers and source snapshots.

### Reproduction

```sh
python3 -B ai/study_report.py cdcl
python3 -B ai/study_report.py audit
```

For fresh measurements, follow the [historical pack instructions](../ai/STUDY.md#reproduction)
and use the [pinned dependencies](../ai/LONG.md). With BSAT_DATA_DIR set,
run `ai/host ai01 study-cdcl` and `ai/host ai02 study-cdcl` on the managed
CPU hosts. Retrieve each printed keep directory's core-*.jsonl files into
separate local directories. Run `python3 -B ai/study_report.py cdcl ai01/core-*.jsonl ai02/core-*.jsonl`.
The archive replay checks the plan, timings, counters and verdict agreement.
Certificate verification happens during collection.

## Independent watch validation

The [fresh panel](../ai/results/study-fresh.jsonl.gz) has three new
size ranks in each of 23 historical families. We removed baseline
formulas before sampling and skipped block puzzles previously studied
for packing. The test checks digest disjointness with baseline, focus
and final. Run `ai/study_pack.py` with split `fresh` as for baseline,
then use `study-fresh` on each host and `python3 -B ai/study_report.py fresh`
to replay the archive.

At 12 seconds on seeds 613 and 617 all three modes solved the same
33 of 69 formulas and 66 of 138 runs (44 SAT, 22 UNSAT per mode).
All completed pairs agreed on the recorded search counters.

| Mode | Mean PAR-2 (s) | Reduction vs default, 95% interval | Median saving on completions |
|---|---:|---:|---:|
| Default | 12.9707 | — | — |
| Selective cleanup alone | 12.9740 | −0.03% [−0.10, 0.02] | −0.19% |
| Watch-local | 12.9617 | 0.07% [0.01, 0.14] | 0.27% |

Sampling whole formulas within family keeps both seeds together.
Watch-local improved the mean by nine milliseconds per run. The small
gain and unchanged coverage warrant keeping it opt-in. The comparison
with selective cleanup includes both caching and the prefetch change.

## Battleship and school timetables

The [repair study](../ai/results/study-repair.jsonl.gz) pairs the four
satisfiable Battleship formulas and all six SC23 school timetables on
seeds 601 and 607 with a 60 s wall limit. Each group used one pinned
core with shuffled solver order. This is a targeted development panel.

| Family | Default solves | Selected options | Option solves | Kissat solves |
|---|---:|---|---:|---:|
| Battleship | 6/8 | `--profile group-cover` | 8/8 | 8/8 |
| School | 4/12 | `--stable-conflicts` | 2/12 | 5/12 |

All eight Battleship models came from group-cover and passed independent
verification. On index 4 it took 353 and 193 moves, about 4 ms each
including process startup. Kissat took 52.44 and 6.93 seconds. Default
timed out twice. These numbers concern satisfiable cases only.

The school inputs have a different structure from the disjoint choice
rows handled by `--profile timetable`. Counting conflicts for stable
restarts sped up both runs on 119, lost both on 116 and missed 115
twice. Keep the default schedule for this family. The combined average
would obscure those two losses. Replay with `python3 -B ai/study_report.py repair`
or use `study-repair` with the baseline pack on both hosts.

### Longer school comparison

The [180 s follow-up](../ai/results/study-school.jsonl.gz) keeps seeds
601 and 607 on the original miss (115) and the regression (116). All
three modes ran on separate pinned cores on the same Linux host per
formula and seed. We swapped hosts across seeds.

| Index | Seed | Default (s) | Stable conflicts (s) | Kissat (s) |
|---|---:|---:|---:|---:|
| 115 | 601 | Timeout | Timeout | 28.76 |
| 115 | 607 | Timeout | Timeout | 55.08 |
| 116 | 601 | 39.12 | 74.76 | Timeout |
| 116 | 607 | 42.26 | 76.63 | 30.77 |

On 116 the longer budget recovered both solves lost at 60 s. Each
default run used 487,872 conflicts and each alternative used 841,556.
On 115 the original gap persisted. Use `study-school` with the baseline
pack on both hosts and `python3 -B ai/study_report.py school` to replay.

An additional arm64 macOS check on 115 with seed 601 and a 60 s budget
found a verified model in 18.15 s with `--stable-conflicts` (416,271
conflicts). Default timed out and Kissat took 15.26 s. The local check
used the same input digest and proof-producing options. It is outside
the Linux archive. The [compiler comparison](COMPILERS.md) reproduced
the difference on Linux and traced it to floating-point rounding in
the VSIDS decay update.

## Block puzzle proofs

The [block study](../ai/results/study-block.jsonl.gz) revisits the 5×10
and 9×9 puzzles (6 and 9) with seeds 641 and 643, a 150 s wall limit,
and binary proofs. All 16 runs finished and DRAT-trim verified every
proof. The solver column gives the **mean per run** including proof
generation. Proof volume and checker time are **totals over four runs**.
Checking ran separately with a 900 s limit per proof.

| Mode | Mean solve (s) | Total proof MiB | Total check (s) | Peak solver MiB |
|---|---:|---:|---:|---:|
| Default | 61.39 | 1,408.52 | 223.44 | 122.1 |
| Packing | 65.33 | 899.93 | 849.90 | 90.9 |
| Packing-static | 29.80 | 745.36 | 121.75 | 90.8 |
| Kissat | 3.13 | 86.39 | 46.47 | 29.4 |

Use `--profile packing-static` to reproduce the measured combination
`--profile packing --no-inprocess`. It beat default on each run with
51.5% lower mean solve time and 47.1% less proof data. Total propagations
fell from 797 million to 315 million. The original packing profile solved
both runs on 9 a few seconds faster than packing-static but spent over
300 seconds checking each proof. Proof size alone can mislead.

Kissat still solved these two puzzles about 9.5 times faster than the
best BSAT configuration in that comparison by mean solve time. This small development
panel does not establish a general packing policy. Each formula and
seed used the same host for all solvers. BSAT modes ran concurrently
on separate pinned cores rotated across seeds. Kissat shared a seventh
core across its two puzzles. The two hosts swapped puzzles across seeds.
Use `study-block` with the baseline pack on both hosts and replay with
`python3 -B ai/study_report.py block`.

## Signed choices and Schur

Use [`--signed-choices`](PREPROCESSING.md) to test additional signed
swaps in pigeonhole and clique-coloring formulas. For additive
color sequences, [`--mirror-choices`](SEARCH.md#reflected-choice-sequences)
tries a private SAT search. Both options default to off.

### Wider signed swaps

The 12-second comparison used every clqcolor, fclqcolor, php, rphp,
clqcl, clique and php_sudoku entry across baseline, fresh, wide and final.
Cases alternated between ai01 and ai02 with seed 1941. Each solver
ran on the same pinned core as its comparisons. PAR2 charges twice
the limit for a timeout.

| Setting | Solved / 49 | Mean PAR2 (s) |
|---|---:|---:|
| Default | 24 | 12.405 |
| `--signed-rows` | 25 | 11.959 |
| `--signed-choices` | 32 | 8.958 |
| Kissat 4.0.4 | 15 | 17.142 |

Signed choices retained all default solves and gained eight. At
30 seconds we repeated **only those gains**, on both machines with
seeds 1943 and 1944. Signed choices proved all 16 runs UNSAT in
0.48–12.60 seconds. Default solved none. Kissat solved fresh 9 twice.
The narrower exact-row pass already handles fresh 9.

- On the four pigeonholes (baseline 80 and 81, fresh 36 and wide 24),
  every repeated run finished with zero search conflicts. Cross-row
  exclusions were sufficient once the solver accepted nonexclusive rows.
- On clqcolor (baseline 14 and 15 and wide 2), the pass certified
  36, 55 and 28 additional exclusions respectively. Each case still
  needed search after preprocessing.

This measures a specific group of encodings. It does not estimate the
effect of enabling signed choices across a mixed competition workload.

### Automatic selection on 39 families

The initial selector at `92bc2ec` looked for repeated rows with equal
exclusion counts. It did not require mixed signs. We tested all 331
distinct inputs across baseline, fresh, wide and final at five seconds
and seed 1961, alternating hosts. The earlier seven-family panel was
part of this set. The other 282 inputs covered 32 additional families.

| Initial comparison | Earlier 49 | Other 282 | Total / 331 | Mean PAR2 (s) |
|---|---:|---:|---:|---:|
| Default | 24 | 115 | 139 | 6.021 |
| Forced signed choices | 31 | 114 | 145 | 5.864 |
| Initial selector | 31 | 114 | 145 | 5.865 |
| Kissat 4.0.4 | 13 | 80 | 93 | 7.345 |

The selector gained seven solves but lost final 25 (`mexam`). All 145
completed automatic runs matched the output digests and work counters
of their corresponding controls, 21 forced and 124 default. This
comparison alone cannot count activations on wall timeouts.

A separate macOS diagnostic ran the same inputs with a 0.25-second
CPU limit. It retried 22 early stops at four seconds, retaining the
last measurement. Five inputs still stopped without a selection or
recorded search progress. The initial version selected 27 of the
earlier 49 and eight of the other 282, all with verified swaps.
The additional activations were six exam schedules and two `mulsol`
inputs. All eight had uniform choice rows. The revised selector at
`2474d8d` requires mixed signs. Repeating this diagnostic recorded
26 selections on the earlier panel and zero on the additional inputs.
The difference on the earlier panel was a uniform clique instance.

The 12-second `recheck` panel contains only the seven gains and one
loss. On ai01 at seed 1961 and ai02 at seed 1974 the revised selector
solved all 16 runs, default solved two and Kissat solved none.
On final 25 the selector stayed off. The default and automatic runs
had identical proof digests and conflict counts within each pair.
On ai01 the timings were 4.70 and 5.08 seconds, close enough to change
the five-second result without a search change.

The full `revised` comparison repeated all 331 inputs with the same
host assignments, seed and five-second limit. We scheduled the two
longest proof checks early and reran both BSAT settings. Each pair
shared a core. Kissat and forced signed choices ran only in the initial
four-way comparison on this full set.

| Revised comparison | Earlier 49 | Other 282 | Total / 331 | Mean PAR2 (s) |
|---|---:|---:|---:|---:|
| Default | 24 | 114 | 138 | 6.031 |
| `--auto-choices` | 31 | 114 | 145 | 5.859 |

The revised selector kept every default solve. The same four pigeonholes
and three clique-coloring cases accounted for all seven gains. Both
settings timed out on final 25. All 145 automatic solves matched the
output digests and search counters of their controls, 128 against the
paired default and 17 against the archived forced runs.

Keep automatic selection opt-in. Even within those two families, some
inputs took longer. Wide 25 rose from 0.06 to 0.66 seconds and baseline
83 from 0.13 to 0.91 seconds. We used this set to refine the selector,
so we checked transfer separately.

### Signed choices on disjoint inputs

The `transfer` comparison used 123 additional historical formulas in
32 filename groups, selected by size before timing. Their competition
IDs and file digests are disjoint from the earlier study packs. This
is a targeted sample of combinatorial encodings. It includes new
instances of known families. We ran seed 1981 at five seconds, with
all four modes on the same pinned core per formula.

| Setting | Solved / 123 | Gains over default | Losses | Mean PAR2 (s) |
|---|---:|---:|---:|---:|
| Default | 47 | 0 | 0 | 6.447 |
| Forced signed choices | 51 | 4 | 0 | 6.136 |
| `--auto-choices` | 51 | 4 | 0 | 6.137 |
| Kissat 4.0.4 | 29 | 1 | 19 | 7.912 |

The selector gained one pigeonhole (1), two functional pigeonholes
(13 and 14) and one clique coloring (18). All four were checked
refutations. Automatic and forced signed choices solved the same
inputs. All completed automatic runs matched the output digests and
work counters of the corresponding control, 12 forced and 39 default.

A separate CPU-limited diagnostic recorded 23 activations and 17
instances with verified swaps. The four `color` and two `connm` activations
produced no swaps. The additional wins still come from pigeonholes and
clique coloring. Keep automatic selection opt-in for mixed workloads.

At 12 seconds we repeated just the four gains on both hosts with
seeds 1983 and 1984. Automatic selection solved all eight runs in
0.034–2.058 seconds. Default and Kissat timed out on all eight.

### Color alignment and row order

Try [`--color-choices`](PREPROCESSING.md) for direct graph-coloring
encodings. The five-second comparison used all eight `color` and
`queen` cases from `transfer`, plus all ten remaining eligible
historical `.col.` inputs under the 2 MiB compressed size limit.
Each formula ran on both machines, at seed 1991 on ai01 and 1992 on
ai02. The 36 runs cover **18 distinct formulas**.

| Setting | Earlier 8 × 2 | Additional 10 × 2 | Total / 36 | Mean PAR2 (s) |
|---|---:|---:|---:|---:|
| Default | 8 | 2 | 10 | 7.591 |
| `--color-choices` | 10 | 6 | 16 | 5.860 |
| Kissat 4.0.4 | 4 | 2 | 6 | 8.423 |

All six gains came from three queen problems, transfer 47 and coloring
5 and 6. The new pass proved them UNSAT without search conflicts on
both machines. It retained every default solve. None of the other
encodings contributed a new solve. The proof cost can be substantial.
A local binary proof on transfer 47 was about 135 MiB.

To isolate sensitivity to input order, we also tested **five of those
formulas** with a signed variable permutation and a clause shuffle.
Each host used a different permutation (2001 or 2002) and the same
solver seeds as above. We selected these five queen problems after
observing their color symmetries. They include the three gains and
transfer 45 and 46. These repetitions measure robustness on known
inputs.

| Shuffled comparison | Solved / 10 |
|---|---:|
| Default | 0 |
| Color swaps in input order | 1 |
| Color swaps with clique priority | 10 |
| Kissat 4.0.4 | 1 |

The two color builds both solved 16 of the original 36 runs. Clique
priority made the difference after shuffling. Every reordered proof
finished with zero search conflicts in 0.116–0.958 seconds of solver
time. The ordering heuristic uses exclusion edges as hints. The solver
checks each proposed swap against the live formula before using it.

### Automatic symmetry on 565 formulas

Use `--auto-symmetry` to try [signed choices and matching proofs](PREPROCESSING.md)
together. Keep it optional for mixed workloads. The improvement here
comes mostly from one class of problems.

We froze [565 historical inputs](../ai/results/study-combined.json)
across 60 filename groups before comparing solvers. The inputs are
disjoint from prior study packs by ID, filename and digest. We sampled
by compressed size up to 2 MiB, taking up to ten per group and all
remaining eligible `php`, `fphp` and `rphp` inputs. This deliberately
favors pigeonhole problems. Both Linux runs used seed 2021 and three
wall seconds per solver. Even indices ran on ai01 and odd ones on ai02.
Timeouts cost six seconds in mean PAR-2.

| Run | Setting | Solved | Mean PAR-2 (s) | Gains / losses vs same-run default |
|---|---|---:|---:|---:|
| Four-way (`29f333d`) | Default | 266 | 3.296 | — |
| | `--auto-choices` | 279 | 3.201 | 13 / 0 |
| | `--auto-symmetry` | 281 | 3.188 | 15 / 0 |
| | Kissat 4.0.4 | 203 | 3.935 | 5 / 68 |
| Early matching (`c1f74a4`) | Default | 266 | 3.293 | — |
| | `--auto-symmetry` | 292 | 3.024 | 26 / 0 |

In the four-way run, automatic symmetry retained all signed-choice
solves. Kissat alone solved five cases against automatic symmetry
(Grid, FRB, Van der Waerden, VLSAT and STRIPS). The second run repeated
only the default and automatic symmetry. It checked the compatibility
masks before support enumeration and recovered 11 more pigeonholes.
All 11 used 32–59 columns and took under 0.1 seconds each to solve
with binary proof output. The solver produced 26 matching proofs
without a search conflict, including two cases default already solved.

Of the 26 gains over default, 12 were ordinary pigeonholes, 12 were
functional pigeonholes and one used signed swaps on clique coloring.
The remaining SAT gain was X9 index 492, with no swaps or matching
witness. We repeated the four modes at seeds 2021–2028 on both hosts
using the early build. Only automatic symmetry at 2021 solved it on
either host, at 83,919 conflicts. Treat this as a seed-sensitive gain.

The early run produced 229 UNSAT proofs across both modes. DRAT-trim
verified 218. The [experimental checker](PROOFS.md#experimental-matching-certificate-checker)
verified the 11 large matching proofs, taking 0.47–13.35 seconds each.
We regenerated cases 17, 15 and 67 locally, matched the archived proof
digests and checked all three with DRAT-trim. Proof checking is outside
the solver budget. On a separate local 48-column proof for case 22,
DRAT-trim took 523 seconds and the restricted checker took 2.64 seconds.

### Five Kissat wins

The [combined comparison](#automatic-symmetry-on-565-formulas) left
five formulas that only Kissat solved. We used these five to develop
two [optional profiles](PREPROCESSING.md#automatic-row-search).
They select passes from clause structure alone. The three-second
limit includes input and proof output. Both Linux machines repeated
seeds 2021–2028 on the SAT cases. Grid used seed 2021 on each host
because of the cost of checking its proofs.

| Formula | Runs | Default | `row-search` | `row-mixed` | Kissat 4.0.4 |
|---|---:|---:|---:|---:|---:|
| Grid 174 | 2 | 0 | 2 | 2 | 2 |
| FRB 275 | 16 | 1 | 16 | 16 | 2 |
| Van der Waerden 291 | 16 | 6 | 6 | 9 | 4 |
| VLSAT 324 | 16 | 0 | 16 | 16 | 16 |
| STRIPS 521 | 16 | 5 | 5 | 4 | 2 |
| Total solved | 66 | 12 | 45 | 47 | 26 |
| Mean PAR-2 (s) | | 5.231 | 2.543 | 2.600 | 4.335 |

Both profiles and Kissat solved all five distinct formulas across
seeds. At the original seed alone, `row-mixed` and Kissat each solved
nine of ten runs. The former missed STRIPS on ai01 and the latter
missed FRB on ai01. Default missed all ten. These are selected misses
and give no estimate of general competition performance.

* **Grid** used the existing pair-resolution pass. Both profiles
  derived 55,871 checked clauses and proved UNSAT without CDCL conflicts.
* **FRB** reached a complete disjoint support. Previously the solver
  discarded it. Keeping forced last choices as well as decisions and
  checking the original formula yielded 16 models without conflicts.
* **VLSAT** has 1,186,888 clauses. It exceeded the assignment walk's
  input limit and uses direct exclusions without mixed binary links.
  The direct walk accepted all 16 models after original-input checks.
* **Van der Waerden and STRIPS** used ordinary search or the mixed
  fallback. On these two, results depend on the seed.

Across the five formulas, `row-mixed` gained 41 runs over default and
lost six. `row-search` gained 34 and lost one. On the 39 runs both
profiles solved, `row-search` took 29.60 seconds in total against
41.05 for `row-mixed`. This helps explain its lower mean PAR-2.

The initial repeat (`misses`) gave 13 solves to default, 12 to stable
conflict restarts and 27 to Kissat. The first `row-search` comparison
(`recovery`) gave 45 solves against 12 default and 23 Kissat.
On the other 45 formulas in these families (`neighbors`, seeds 2029
and 2030), `row-search` gained five runs with no losses over default.
It solved 23/90 runs on 13 distinct formulas, default 18 on ten and
Kissat 15 on eight. Both Grid 179 runs and both FRB 274 runs improved,
as did VLSAT 325 on ai01.

A separate comparison on 291 and 521 (`remaining`) extended the seeds
through 2036 on each host. The existing `mixed` profile solved 24/64,
random phases 20, default 16, binary cover alone 14 and Kissat 14.
On the eight added seeds per host, `mixed` solved 10/32 against
four for default. This motivated testing the mixed fallback. The
table above uses only the final four-way comparison (`fallback`).

#### Transfer beyond the five cases

The final `outside` comparison excluded all five development formulas.
Both hosts ran the other 45 formulas from those families and the
middle manifest entry from each of the other 55 groups. These are
previously benchmarked inputs with new seeds (2031 and 2032).

| Mode | Same families / 90 | Other groups / 110 | Solved / 200 | Distinct / 100 | Mean PAR-2 (s) |
|---|---:|---:|---:|---:|---:|
| Default | 20 | 52 | 72 | 38 | 4.009 |
| `row-search` | 24 | 51 | 75 | 40 | 3.899 |
| `row-mixed` | 22 | 51 | 73 | 38 | 3.918 |
| Kissat 4.0.4 | 15 | 38 | 53 | 28 | 4.530 |

Prefer `--profile row-search` for similar structured inputs. It repeated
the gains on Grid 179 and FRB 274 on both machines. It lost Hanoi 455
on ai02, where default finished in 2.94 seconds. The mixed fallback
gained six runs and lost five, including both VLSAT 329 runs. Keep
the competition default for general use. Neither profile improved
coverage on the 55 other groups.

### Relations on the other 55 families

The [relations profile](PREPROCESSING.md#relations-profile) is worth
trying for guarded assignments and finite orders. The following tests
used all 515 formulas outside the five families above from the same
historical pack. These inputs have been benchmarked before. The
middle formula from each family and three additional guarded instances
helped develop the changes. Each formula ran on one Linux host with
a two-second wall limit per mode. PAR-2 charges four seconds for a timeout.

| Seed | Setting | Solved / 515 | Outside php, fphp and rphp / 438 | Mean PAR-2 (s) |
|---|---|---:|---:|---:|
| 2053 | Default | 243 | 213 | 2.172 |
| 2053 | `--auto-symmetry` | 270 | 216 | 1.974 |
| 2053 | `relations` | 288 | 218 | 1.834 |
| 2053 | Kissat 4.0.4 | 191 | 167 | 2.574 |
| 2065 | Default | 245 | 215 | 2.166 |
| 2065 | `relations --fast-input` | 288 | 218 | 1.825 |
| 2065 | Kissat 4.0.4 | 192 | 168 | 2.565 |
| 2068 | Default | 245 | 215 | 2.165 |
| 2068 | `relations --fast-input` | 289 | 219 | 1.820 |
| 2068 | Kissat 4.0.4 | 192 | 168 | 2.573 |

The first run retained every default solve and added 12 php, 12 fphp
and 16 rphp solves. The other five came from fclqcolor (two),
cliquecolouring, rbsat and fpga_routing. Compared with automatic
symmetry alone the profile added 18 solves with no losses. On the
243 shared solves it took 32.68 seconds against 30.57 for default.

The second run swapped machines and added fast input and recognition
of padded orders. It repeated 44 of the 45 gains. Default solved sgen 209
while the profile timed out. The profile took 29.52 seconds on 244 shared solves versus
35.40 for default. Outside pigeonholes and orders the difference was
smaller at 28.78 versus 29.86 seconds on 204 shared solves.

The final run restored the original host assignment and used the
timer adjustment below. It retained all 245 default solves. The same
44 gains over default appeared in all three comparisons. Of those,
40 were pigeonholes. The other four were fclqcolor 78 and 79,
cliquecolouring 88 and rbsat 354. Together the 245 shared solves took
30.34 seconds for the profile versus 34.90 for default. Excluding
pigeonholes and orders, the profile was slightly slower on the 205
shared solves (29.51 versus 29.06 seconds). Keep the profile opt-in.

On the final seed the profile solved 102 formulas that Kissat missed,
and Kissat solved five the profile missed. Three of those five
(`connm` 150, 151 and 152) were exclusive to Kissat in all three
head-to-head comparisons. These motivated the
[choice walk comparison](#when-a-choice-walk-stalls).
The short wall limits and reuse of these formulas
limit what the results say about future competitions.

#### Predecessor clauses and search timing

The first build shortened predecessor clauses on just one of the ten
`gt-` formulas. Nine reserved unused variable numbers. After allowing
those gaps, all ten solved with zero conflicts and checked DRAT proofs
on both hosts. At three seconds per run (seeds 2063 and 2064),
`relations` took 0.279 seconds total versus 9.104 for default across
20 runs. Kissat solved 19. Both BSAT settings used the ordinary reader.

One slowdown illustrates why the profile stays optional. On combined
index 208 (sgen), automatic symmetry found no signed swaps but increased
startup work from 141,575 to 157,553 at seed 2053. The first mode
switch counts that work. Conflicts rose from 5,007 to 103,676.

To isolate the effect, run index 208 with `--stats --binary-proof --proof FILE`
and `--seed=N` for N from 2053 through 2065 on build `d77af5d`. Compare
`--profile default` and `--profile search-clock`, each with and without
`--auto-symmetry`. On the Mac all 52 runs produced valid models.
With default timing the extra pass reduced conflicts on four seeds
and raised them on nine (533,664 total without it, 883,859 with it).
Starting the first interval after preprocessing restored identical proof
streams, models and conflicts within each seed pair, but still cost
769,777 conflicts. This one formula gives no reason to change the
default clock.

The current profile uses a narrower adjustment. `--isolate-colors`
offsets only the unsuccessful color check on the first mode timer.
In the two-second `color-clock` comparison on all ten sgen inputs,
ai01 used seeds 2065 and 2066, ai02 used 2053 and 2067. Both versions
of `relations` used fast input. Without the offset (`coupled`) BSAT
solved four of 40 runs. With it, BSAT matched all seven default solves
with identical conflict counts, models and proof streams. This recovered
index 209 at seeds 2065, 2066 and 2067. Kissat solved five.

#### DIMACS input costs

`--fast-input` is independent of the profile. It decodes short decimal
literals directly and falls back to the regular tokenizer on long tokens,
buffer boundaries and unusual separators. For each formula the benchmark
loads an uncompressed file into fresh solvers in both orders, checks
the original literal arrays including clause separators, and averages
the two process CPU times for each reader. It includes clause insertion
and excludes decompression, solver creation, verification and search.

| Host | Regular (s) | Fast (s) | Reduction |
|---|---:|---:|---:|
| Mac | 6.072 | 3.008 | 50.5% |
| ai01 | 8.877 | 4.921 | 44.6% |
| ai02 | 11.306 | 6.299 | 44.3% |

All 515 formulas loaded faster on each host. End-to-end savings were
smaller. On the middle formula from each family on both hosts (three
seconds, seeds 2061 and 2062), the readers solved the same 53 of 110
runs with identical proof and model digests and work counters. Their
shared solves took 12.786 and 12.596 seconds respectively. Adding
`relations` to the fast reader solved 57, with all four gains in the
pigeonhole groups. Kissat solved 39.

### When a choice walk stalls

On the three repeated `connm` misses above, the default choice walk
ran for two million moves before CDCL got a turn at seed 2068.
[`--adaptive-choice-walk`](PREPROCESSING.md#model-searches) ends a
dense walk after 16,384 moves without a new best if the best
assignment still violates at least two tuples. The `relations` profile now enables this rule.
The standalone switch and the profile both retained every default
solve in the two-second comparisons below.

| Configuration | Original connm / 40 | Three misses / 12 | Other connm / 58 | noL / 22 |
|---|---:|---:|---:|---:|
| Default | 5 | 1 | 5 | 13 |
| `--no-choice-walk` | 16 | 12 | 12 | 1 |
| `--adaptive-choice-walk` | 16 | 12 | 12 | 13 |
| `--profile relations --fast-input` | 16 | 12 | 12 | 13 |
| Kissat 4.0.4 | 16 | 12 | 13 | 0 |

The 12 runs on the three misses are included in the 40 original runs. The original
ten formulas ran with seeds 2068–2071. Two machines each ran two seeds.
The other 29 connm and 11 noL formulas ran with seeds 2072 and 2073,
one per host. These formulas are disjoint from the original combined,
transfer and coloring packs.
The noL cases include
[previously tested walk controls](BENCHMARKING.md). Every completed
run returned a checked SAT model. On the 28 completed adaptive runs
where the cutoff fired, disabling the walk produced identical output
digests and CDCL work counters. Skipping it entirely lost 12 noL runs.
This is why the cutoff is selective.

At ten seconds on the ten original formulas (seeds 2076 and 2077),
default solved nine of 20 runs, the profile ten and Kissat ten.
All three solved every run on indices 150–152. Across those six
runs, default spent 13.71 seconds, the profile 1.16 and Kissat 3.11.
Index 149 accounted for the one extra solve over default.
All three solvers timed out on indices 153–157. These results show
that much of the two-second gap was startup cost.

### One configuration for mixed inputs

Each entry gets the same launch flags on every input. BSAT can still
inspect the clauses after parsing and choose a search path. We ran
one fixed configuration on 46 historical inputs from 23 families on
both Linux hosts. Only the seed varied by host (2074 and 2075).
The four-second wall limit included binary proof output.

| Configuration | SAT runs | UNSAT runs | Solved / 92 | Distinct / 46 | Mean PAR-2 (s) |
|---|---:|---:|---:|---:|---:|
| Default | 24 | 12 | 36 | 18 | 4.920 |
| `--profile relations --fast-input` | 24 | 22 | 46 | 23 | 4.055 |
| Kissat 4.0.4 | 24 | 6 | 30 | 15 | 5.479 |

The profile kept all default solves and added five formulas on each
host, one each from clqcolor, Grid and php plus two from rphp. Of
the 46 completed runs, 38 used the ordinary route, four used direct
walk and four used pair resolution. The ordinary route still includes
the profile's optional checks. The profile and parser were tested
together here. This is a short comparison on previously used inputs,
so the competition default remains unchanged.

### Automatic competition profile

Use one invocation for every formula, including inputs from unknown
families. The [selector](PREPROCESSING.md#automatic-competition-profile)
uses clause structure. Add `--show-profile --features` to inspect its
choice without solving.

```sh
bin/bsat --profile competition-auto --stats input.cnf
```

We compared the automatic profile against the BSAT default,
`--profile relations --fast-input` and Kissat 4.0.4. Each cell
shows **solved runs (mean PAR-2 in seconds)**. The timer covers process
startup, reading, search and binary proof output. A timeout costs twice
the wall limit. We checked every completed SAT model against the input
and every UNSAT proof with DRAT-trim outside the timer.

| Inputs and wall limit | Default | Relations | Auto | Packing sweep | Kissat |
|---|---:|---:|---:|---:|---:|
| 28 new, 30 s | 14 (30.443) | 15 (28.244) | 15 (28.238) | — | 13 (33.716) |
| 46 historical × 2, 4 s | 37 (4.877) | 47 (4.010) | 47 (4.009) | — | 30 (5.479) |
| 13 packing, 8 s | 0 (16.000) | 0 (16.000) | 4 (11.121) | 4 (11.120) | 8 (8.138) |
| Same 13 reordered, 8 s | 2 (14.294) | 2 (14.266) | 2 (14.330) | 0 (16.000) | 9 (8.103) |

The [new sample](../ai/results/study-entry.json) contains one input per
selected name prefix. We excluded previously recorded inputs by identifier
and name. For 20 historical prefixes outside the main tracks we took
the middle eligible input by compressed size up to 2 MiB. For eight
reserved prefixes we took the first eligible GBD identifier up to 4 MiB,
250,000 variables and one million clauses. This small sample tests new
instances of familiar encodings. It does not estimate competition scores.

On the new inputs the automatic profile and `relations` solved the same
15 formulas. Both added `rbsat` over default, taking about 1.9 seconds
against 23.6 for Kissat. Both solved two UNSAT cases that timed out in
Kissat, `tseitingrid` and `chnl`. The default solved those two as well.
The selector chose the default route for half of the 28 inputs.

We alternated the new inputs between the two Linux hosts at seed 2081.
Both hosts ran all 46 historical inputs from 23 families at seeds 2082
and 2083 respectively. Each host used eight pinned workers. The packing
test reused 13 development puzzles on macOS with four workers, seed 2084.
We repeated those puzzles with permuted variables, literals and clauses
while preserving polarity and the solver seed. We included
`--profile packing-sweep --fast-input` as a fifth configuration on both
versions. Each input used a rotating order. Other local work ran during
the macOS comparison.

On the historical inputs, auto and `relations` each solved 24 distinct
formulas, 23 of them on both hosts. They gained the same five over
default on each host. These were one clique coloring, one Grid, one php
and two rphp inputs. Both missed the UNSAT Battleship case that Kissat
solved on both hosts.

**Packing is sensitive to input order.** The standalone sweep and the
automatic route both found four models on the original puzzles. After
reordering, standalone sweep solved none. Keeping the ordinary CDCL
settings after a failed sweep recovered both default solves. Kissat
still solved more puzzles in each order, particularly UNSAT cases.
Keep the automatic profile opt-in. The extra packing solves come from
development cases, and we saw no additional solves over `relations` on
either mixed sample.

The Linux runs used `ad7da64`. The packing runs used `ec068f1`,
which changes only the automatic packing fallback. We compared routes
and effective profile settings on both builds. They matched on all
74 mixed inputs. Renaming variables and permuting clauses and literals
without sign flips preserved route choice on all 87 inputs.

Replay the archived results from `competition/c` with these commands.

```sh
d=benchmark_results/cdcl
python3 -B scripts/entry_work.py entry "$d"/entry-fresh-ai0[12].jsonl.gz
python3 -B scripts/entry_work.py wide "$d"/entry-wide-ai0[12].jsonl.gz
python3 -B scripts/entry_work.py focus "$d"/entry-focus-mac.jsonl.gz
python3 -B scripts/entry_work.py reordered "$d"/entry-reordered-mac.jsonl.gz
```

To collect again, run `python3 -B ai/study_pack.py entry` and
`python3 -B ai/study_pack.py wide` from the pinned mirror root with
the scripts and [manifest](../ai/results/study-entry.json) in place.
Use the [focus pack](../ai/FOCUS.md) for packing. Replace the archive
arguments above with one new output path and append
`--host 1 --collect PACK_ROOT bin/bsat DRAT_TRIM KISSAT`. Use host 2
for the other Linux run and omit `--host` on macOS. PACK_ROOT contains
the input subdirectories `entry`, `wide` or `focus`.

### 97 additional inputs

We tested the automatic profile from `6f621a4` on a
[disjoint sample](../ai/results/study-transfer97.json) at 15 seconds
per run. All four commands used seed 2091 and wrote binary proofs.
The two Linux hosts split the inputs by index with eight pinned workers
each. All completed models and proofs passed independent checks.

| Configuration | SAT | UNSAT | Solved / 97 | Mean PAR-2 (s) |
|---|---:|---:|---:|---:|
| Default | 24 | 25 | 49 | 15.506 |
| Relations with fast input | 26 | 26 | 52 | 14.726 |
| Automatic | 26 | 25 | 51 | 14.887 |
| Kissat 4.0.4 | 27 | 20 | 47 | 16.419 |

Automatic kept all the default solves and added Grid and rbsat.
Both gains also appeared with relations. The default route handled
54 inputs, relations 35, group cover six, pair resolution one and
direct walk one. No packing puzzle was selected. The [packing](#recovering-packing-layouts)
and [square cover](#square-cover-on-battleship) development gains
therefore need separate evidence on new instances.

Automatic solved eight cases that timed out with Kissat, seven of them
UNSAT. Three came from Tseitin grids and two from Urquhart. Kissat
solved four that timed out with automatic, one each from Schur,
Van der Waerden, atco and logistics. This sample favors automatic over
default and gives no evidence of an advantage over relations.

The only difference in solved sets between the two opt-in profiles was
Van der Waerden index 54. Relations took 14.38 seconds. Automatic selected
relations but timed out. A [separate macOS replay](../benchmark_results/cdcl/transfer97-recheck.jsonl.gz)
at 45 seconds ran relations first, then automatic. Both finished in
about 8.5 seconds, with 471,663 conflicts, 2,107,321,922 literal
inspections and the same proof digest as the Linux relations solve.
This is consistent with timing variation. The table retains the timeout.

We selected up to three inputs per eligible prefix from 35 groups
after excluding previously recorded names and identifiers. We used
compressed size strata up to 2 MiB, breaking ties by GBD identifier.
The 81 historical inputs exclude the main tracks. The 16 reserved
inputs also satisfy the 250,000 variable and one million clause caps.
This is one short run per input from a size-limited sample.

Replay with `python3 -B scripts/entry_work.py transfer97 benchmark_results/cdcl/transfer97-ai0[12].jsonl.gz`.
Build the pack and collect as above using `transfer97` in place of
`entry`. To repeat the boundary case, run the same two configurations
on index 54 with the same seed and allow 45 seconds each.

### Kissat controls on the three losses

On macOS, Kissat 4.0.4 reproduced the Schur, ATCO and logistics
solves at seed 2091. We then switched off one option per run and
allowed slightly more conflicts than each original solve. All runs
wrote binary proofs. We verified every model and checked every UNSAT
proof with DRAT-trim. The entries below count conflicts. A dash means
the run reached the cap without an answer.

| Option set to zero | Schur 42 | ATCO 75 | Logistics 78 |
|---|---:|---:|---:|
| Conflict cap | 100,000 | 50,000 | 330,000 |
| None | 88,562 | 36,835 | 285,147 |
| randec | — | 38,352 | — |
| phase | — | 28,709 | 318,216 |
| chrono | 88,562 | 33,024 | — |
| stable | — | — | — |
| eliminate | — | 22,211 | 207,158 |
| vivify | 36,966 | 38,641 | — |
| rephase | — | 46,245 | — |
| factor | — | 19,042 | — |

Turning off stable search lost all three solves at these budgets.
Random decisions and factoring mattered on the original Schur and
logistics paths. ATCO still solved with either disabled. Several
interventions reduced conflicts. These comparisons measure sensitivity
at a single seed and do not separate the effect of a technique from
the change in search path it induces.

Replay with `python3 -B scripts/loss_controls.py benchmark_results/cdcl/loss-controls.jsonl.gz`
and use the counter order in `scripts/schur_work.py`. For collection,
use a new archive and append `--collect PACK_ROOT KISSAT DRAT_TRIM`
with the `transfer97` pack under PACK_ROOT.

### Longer runs and competition search

We ran the same four commands used on the [97 inputs](#97-additional-inputs)
for 40 seconds on both Linux machines. We included all 27 inputs that
at least one command solved at seed 2091 and for which at least one
command took over 0.5 seconds, counting timeouts. At seeds 2101 and
2102, the automatic and fast relations profiles each solved 52 of 54
attempts. Default solved 51 and Kissat 4.0.4 solved 41. The mean
PAR-2 scores in seconds were 8.084, 8.195, 10.910 and 25.357 respectively.
Kissat was faster on both ATCO 75 and logistics 78 on both machines.
Only Kissat solved Schur 42, on the second machine.

We then compared the [new rules](PREPROCESSING.md#competition-search-profile)
in `bcefbe1` with `competition-auto` and Kissat. The first panel includes
all ten inputs from the 97 where the search settings changed. It includes
the three inputs used to tune the rules. The other panels reuse the
same [24 additional inputs](../ai/results/study-confirm.json).
Each cell reports solved attempts and mean PAR-2 in seconds. A timeout
costs twice the limit. The Linux rows count two attempts per input.

| Panel | Seeds | Limit | Attempts per command | Automatic | Search | Kissat |
|---|---|---:|---:|---:|---:|---:|
| Ten changed inputs, Linux | 2103, 2104 | 40 s | 20 | 6 / 61.416 | 8 / 50.633 | 6 / 59.013 |
| Additional inputs, Linux | 2105, 2106 | 20 s | 48 | 11 / 31.930 | 15 / 28.941 | 7 / 34.799 |
| Additional inputs, macOS | 2105 | 20 s | 24 | 6 / 31.246 | 7 / 29.179 | 4 / 34.104 |
| Additional inputs, macOS | 1 | 20 s | 24 | 5 / 32.512 | 7 / 29.381 | 6 / 31.976 |

On the original three losses, search solved Schur 42 in 0.20 and 1.16
seconds, ATCO 75 in 7.95 and 7.24, and logistics 78 in 8.62 and 7.36.
It beat automatic on all six runs. Kissat was still faster on ATCO.
The two extra solves came from Schur 43 and ATCO 74 at seed 2104.

On the additional inputs, search retained all 22 automatic solves and
added seven across three Schur instances (indices 9, 12 and 14).
Counting each input once if solved in any of the four attempts,
search solved eight distinct inputs, automatic and Kissat seven each.
Only search solved index 12. On the 12 common ATCO solves, elapsed time summed to 94.6 seconds for
search and 71.2 for automatic. The eight logistics solves took 12.7
and 11.0 seconds respectively. Both profiles timed out on HCP and
rbsat. Keep the new profile opt-in. Prioritize the reflection rule
alone for broader testing. To isolate it, run
`--profile competition-search --chrono --factor-max-variables=1024`.

We selected the additional inputs before timing. From the historical
archive outside the main tracks, we excluded previously studied IDs
and names, then sorted by compressed size up to 2 MiB and ID within
each of six filename prefixes. We took the midpoints of up to ten
equal-sized groups per prefix. Of 47 candidates, all 24 that activated
a rule entered the panel. These were ten Schur, eight ATCO, two
logistics, two HCP, two rbsat and no MRPP. The samples favor the
structures under study. Repeated attempts on one input are correlated.

Linux used eight pinned workers per host and GCC 15.2. macOS used six
unpinned workers. Linux host 1 used the first seed in each pair.
Proof writing counted against wall time. Original model checks and
DRAT-trim verification ran after timing. Each completed answer passed.

Replay from `competition/c` with the following commands.

```sh
d=benchmark_results/cdcl
for panel in extended changed confirm-linux; do
    python3 -B scripts/entry_work.py "$panel" "$d"/"$panel"-ai0[12].jsonl.gz
done
for panel in confirm confirm-default; do
    python3 -B scripts/entry_work.py "$panel" "$d"/"$panel"-mac.jsonl.gz
done
```

Build `transfer97` and `confirm` as [above](#automatic-competition-profile).
For a fresh run, give one unused output path and append
`--collect PACK_ROOT bin/bsat DRAT_TRIM KISSAT` with `--host 1` or
`--host 2` on Linux. Use `3f5d16f` for the extended BSAT executable.
For the search comparisons append `--audit PACK_ROOT bin/bsat` to replay
the routing and check which inputs activate a rule without solving.

### Backtracking and factoring controls

On macOS at `9be3cb8`, we compared one change at a time with
`competition-auto`. Six workers ran seeds 2111 and 2112 with 24 seconds
per attempt, including binary proof writing. We checked every answer.
The table gives mean PAR-2 in seconds. Both seeds finished unless marked.

| Input | Usual settings | 300-level threshold | Nonchronological only |
|---|---:|---:|---:|
| ATCO transfer97 75 | 9.387 | 11.099 | 4.033 |
| ATCO confirm 4 | 9.644 | 9.277 | 9.939 |
| ATCO confirm 5 | 4.306 | 3.693 | 5.146 |
| ATCO confirm 6 | 3.192 | 4.858 | 6.118 |

At each seed, startup work stayed constant within each row. Ordinary jumps cut
conflicts from 204,320 to 41,500 over both runs on 75, while raising
them from 50,132 to 73,170 on 6. The intermediate threshold lost on
both. Mixed signs account for 52.1% and 55.1% of binary clauses on
5 and 6, versus 66.5% and 70.1% on 75 and 4. A simple majority treats
all four the same. The majority rule screens out other structures
such as the HCP inputs in the confirm pack.

| Logistics input | 1,024 factoring variables | 512 | 2,048 |
|---|---:|---:|---:|
| transfer97 78 | 11.937 | 48.000 (two timeouts) | 5.420 |
| confirm 18 | 0.668 | 0.562 | 0.780 |
| confirm 19 | 1.189 | 1.174 | 1.601 |

On 78, doubling the cap increased startup inspections by 13%, but cut
search inspections by 61% and total proof size from 144 to 68 MB. On
18 and 19 startup already outweighed search. They have over 64 binary
clauses per variable, versus about 60 on 78. Testing an upper bound
on density can limit the cost of scanning shared neighbors. These
differences motivated the bounds and cannot validate them.

Replay with `python3 -B scripts/tuning_work.py benchmark_results/cdcl/tuning-mac.jsonl.gz`.
Use a new output path with `--collect PACK_ROOT bin/bsat DRAT_TRIM` to
repeat. The runner needs the `transfer97` and `confirm` packs.
Counter totals cover completed attempts only.

At `34fe667` we repeated the four ATCO comparisons with four workers,
renaming variables and permuting clauses and literals without changing
signs. The permutation seed is the solver seed plus 10,000. Both
`competition-search` and `competition-selective` selected ordinary jumps
and produced identical work counters and models at each seed. This
solved all eight runs, while automatic timed out on 75 at seed 2111.
On 5 the comparison reversed. Ordinary jumps averaged 7.70 seconds
versus 11.44 for automatic. On 6 the averages were 6.85 and 6.92.
The regressions on the original order do not hold across permutations.
Replay with `python3 -B scripts/tuning_work.py benchmark_results/cdcl/reordered-mac.jsonl.gz --panel reordered`.

### Reflection across 53 families

At `9be3cb8` we ran three fixed commands on the union of `transfer97`,
`confirm`, `entry` and `wide`. The 195 inputs have distinct names, GBD
identifiers and checksums. Linux hosts split the inputs with eight
pinned workers each, seed 1 and 12 seconds per command. Timers included
proof writing. We checked completed models and DRAT proofs separately.

| Command | SAT | UNSAT | Solved / 195 | Mean PAR-2 (s) |
|---|---:|---:|---:|---:|
| `--profile competition-auto` | 55 | 42 | 97 | 12.610 |
| `--profile competition-reflect` | 57 | 42 | 99 | 12.339 |
| Kissat 4.0.4 | 51 | 27 | 78 | 15.005 |

Reflection retained all automatic solves. The option was enabled on
17 inputs. Three returned checked mirror models. Schur transfer97 42
fell from 4.90 to 0.13 seconds. Both additional solves, confirm 9 and
14, were known from earlier studies. Across the other 178 inputs, the
two BSAT commands produced identical work counters, model hashes and
proof hashes on every common solve. Against Kissat, reflection gained
25 and lost four, including both logistics transfer97 77 and 78.
Most of the advantage over Kissat already existed in automatic routing.
This is a regression check on earlier samples at one short limit.

To replay, run
`python3 -B scripts/reflect_work.py benchmark_results/cdcl/reflect-ai0[12].jsonl.gz`.
For collection supply a new archive and append
`--host 1 --collect PACK_ROOT bin/bsat DRAT_TRIM KISSAT` or use host 2.
Build all four packs as described [above](#automatic-competition-profile).

### Binary signs on ATCO

Five inputs from `confirm` and [`refine`](../ai/results/study-refine.json)
would switch back to chronological search if we required three fifths
of their binary clauses to have mixed signs. We compared both actions
at seeds 2115 and 2116 on macOS, with five workers and 24 seconds per
run. Each row has ten paired runs. All completed models passed checks.

| Input order | Chronological solved | Ordinary jumps solved | Chronological PAR-2 (s) | Ordinary jumps PAR-2 (s) |
|---|---:|---:|---:|---:|
| Original | 10 | 10 | 7.021 | 9.708 |
| Renamed and reordered | 7 | 8 | 21.037 | 19.553 |

The tighter threshold improved the original order on four of five
inputs. On reordered refine 14 it lost a solve. Keep the majority test
experimental. A more restrictive threshold lacks consistent support.
Replay with the following loop, adding `--collect PACK_ROOT bin/bsat DRAT_TRIM`
and a new archive for a fresh run.

```sh
for panel in signs signs-shuffled; do
    python3 -B scripts/tuning_work.py "benchmark_results/cdcl/$panel-mac.jsonl.gz" --panel "$panel"
done
```

### Fresh inputs for reflection and selective routing

We held out all 31 remaining historical Schur, ATCO and logistics
inputs outside the main tracks with compressed size at most 4 MiB.
The [manifest](../ai/results/study-refine.json) contains 14 Schur,
11 ATCO and six logistics formulas. We excluded earlier IDs, names and
hashes. Related variants within a family can still be very similar.
We selected these families to measure the rules, so the results do
not estimate an overall competition score.

Each Linux host ran all 31 inputs at 15 seconds, seed 1 on ai01 and
2113 on ai02. The macOS comparison used seed 1 at 12 seconds. All
runs used BSAT `34fe667` or Kissat 4.0.4. We used eight pinned workers
per Linux host and six unpinned workers on macOS. The wall clock included
reading and proof writing. We checked models and proofs after timing.
Table cells show solved attempts and mean PAR-2 in seconds.

| Sample | Automatic | Reflect | Search | Selective | Kissat |
|---|---:|---:|---:|---:|---:|
| Linux, 62 attempts | 19 / 22.055 | — | 24 / 19.800 | 24 / 19.773 | 19 / 22.075 |
| macOS, 31 attempts | 11 / 16.619 | 14 / 14.431 | — | — | 11 / 16.764 |

On macOS, the private solver found checked models for Schur indices
2, 4 and 6. Reflection retained every automatic solve. On Linux the
combined profiles each solved 14 distinct inputs across the two runs,
versus 11 for automatic and 11 for Kissat. All five net additional
attempts came from Schur. ATCO gained two and lost two. On the eight
common ATCO solves selective took 38.8 seconds versus 30.7 for automatic.

Search and selective differed only on logistics 27–29. The density
bound preserved the usual cap on those three. Both profiles solved
27 on both hosts and timed out on 28 and 29. Kissat proved 29 UNSAT on
both hosts and on macOS. This is a useful target for further work.

Use `competition-reflect` as the next candidate for longer runs.
The added backtracking and factoring rules have no consistent
advantage on the additional sample. Keep the default unchanged.

To reproduce, build the `refine` pack with `ai/study_pack.py` as
[above](#automatic-competition-profile). Replay from `competition/c`.

```sh
d=benchmark_results/cdcl
python3 -B scripts/entry_work.py refine "$d"/refine-ai0[12].jsonl.gz
python3 -B scripts/reflect_work.py "$d"/reflect-mac.jsonl.gz --host 0
```

Append `--audit PACK_ROOT bin/bsat` to the first command to compare
settings on every input. For collection use one new archive and append
`--collect PACK_ROOT bin/bsat DRAT_TRIM KISSAT`. Choose `--host 1` or
`--host 2` on Linux and keep `--host 0` for the local run.

### Reflection at 90 seconds

We reran every input on which the 12-second checks enabled reflection.
This subset spans 29 Schur instances and one scheduling instance
(`wide` 22). The Linux hosts split the 30 inputs, with eight pinned
workers each, seed 1 and BSAT `6ac3576`. Wall time included input and
binary proof writing. We verified completed models and proofs separately.

| Command | SAT | UNSAT | Solved / 30 | Mean PAR-2 (s) |
|---|---:|---:|---:|---:|
| `competition-auto` | 2 | 1 | 3 | 165.711 |
| `competition-reflect` | 6 | 1 | 7 | 139.836 |
| Kissat 4.0.4 | 3 | 1 | 4 | 158.502 |

Reflection retained every solve from the other two commands. It added
`confirm` 9 and 14 and `refine` 3 and 4 over automatic. All six of its
SAT models came from the private trial. On the scheduling input the
structural check rejected the trial and ordinary search proved UNSAT.
The 23 remaining inputs timed out under all three commands.

The inputs that solved changed across machines. For instance,
`refine` 2 finished with reflection in the earlier macOS run and
timed out here, while `refine` 3 went the other way. Use this as a
longer test of the enabled subset. It covers one seed and gives no
estimate of a full-length competition score.

Replay with `python3 -B scripts/reflect_work.py --long benchmark_results/cdcl/long-ai0[12].jsonl.gz`.
To recollect, follow the [53-family instructions](#reflection-across-53-families)
with `--long` and include the `refine` pack.

### One input per family at 60 seconds

We picked the lexicographically smallest GBD identifier per family
from the 226 formulas in `transfer97`, `confirm`, `entry`, `wide` and
`refine`. These are previously studied inputs. Each family contributes
one formula regardless of how often it occurs in the five packs.

We ran BSAT `09614af` and Kissat 4.0.4 with GCC 15.2 on two Linux hosts,
seed 2125, eight pinned workers per host and 60 wall seconds per run.
Commands on a formula shared the same host and core. Times include
proof writing. Model and DRAT checks ran outside the limit.
Each timeout contributes 120 seconds to mean PAR-2.

| Command | SAT | UNSAT | Solved / 53 | Mean PAR-2 (s) |
|---|---:|---:|---:|---:|
| `competition-auto` | 17 | 13 | 30 | 53.826 |
| `competition-reflect` | 17 | 13 | 30 | 53.656 |
| Automatic with `--chrono-mode=focused` | 16 | 13 | 29 | 55.450 |
| Kissat | 17 | 9 | 26 | 64.778 |

Automatic and reflection solved the same formulas. They shared 25
solves with Kissat, adding five UNSAT proofs on `entry` 24,
`transfer97` 60 and `wide` 18, 31 and 42. Only Kissat proved
`confirm` 13 UNSAT, in 59.14 seconds. This Schur formula was the
only family representative on which BSAT enabled reflection.
Focused-only backtracking lost the Gripper solve on `transfer97` 50.

Separately, on all 13 Schur inputs in `refine`, reflection found
checked models on 4 and 6. Focused-only and Kissat solved 6.
Automatic solved none. These extra inputs test the reflection rule
and are excluded from the 53-family score. The comparison covers
one seed and one representative per family. It cannot establish
a competition-wide advantage.

Replay with `python3 -B scripts/reflect_work.py --broad benchmark_results/cdcl/broad-ai0[12].jsonl.gz`.
For collection follow the [earlier instructions](#reflection-across-53-families)
with `--broad` and add the `refine` pack.

### Chronological backtracking by search mode

We compared `competition-auto` with three explicit overrides on eight
ATCO inputs. The sample contains `transfer97` 75, `confirm` 4–6 and
`refine` 14, 15, 18 and 23. BSAT `c08bc38` ran on macOS using eight
unpinned workers, a 24-second wall limit and seeds 1 and 2122.
Each seed ran the original CNF and a copy with variables renamed and
literals and clauses permuted, preserving signs. The permutation seed
was the solve seed plus 10,000. Every completed model passed a check
against the formula supplied to that run. The first original-order
panel overlapped separate proof checks. Treat small timing differences
with caution.

| Chronological backtracking | Original solves / 16 | Reordered solves / 16 | Solves / 32 | Mean PAR-2 (s) |
|---|---:|---:|---:|---:|
| Both modes, default | 16 | 11 | 27 | 15.260 |
| Disabled | 16 | 14 | 30 | 14.179 |
| Focused only | 16 | 14 | 30 | 13.822 |
| Stable only | 16 | 12 | 28 | 15.095 |

Focused-only retained all automatic solves. Its three gains came from
reordered inputs. Ordinary jumps throughout also gained three. The
usual policy was fastest on the original order, averaging 7.966 seconds
against 9.995 for focused-only. The two orders are related samples.
Keep the [mode option](SEARCH.md#learning-and-backtracking) experimental.

To replay from `competition/c`, use the commands below. For collection
use one new path per panel and append `--collect PACK_ROOT bin/bsat DRAT_TRIM`.

```sh
for panel in phase phase-shuffled repeat repeat-shuffled; do
    python3 -B scripts/tuning_work.py "benchmark_results/cdcl/$panel-mac.jsonl.gz" --panel "$panel"
done
```

### Focused-only backtracking on additional inputs

We compared automatic with the same command plus
`--chrono-mode=focused`. The macOS sample contains the other 14
ATCO inputs from `transfer97`, `confirm` and `refine`. It used the
same seeds, ordering changes, worker count and 24-second wall limit
as the [eight-input sample](#chronological-backtracking-by-search-mode).
The BSAT build included the factoring options from `937c28d` with
both switches off.

| Input order | Automatic solves / 28 | Focused solves / 28 | Automatic PAR-2 (s) | Focused PAR-2 (s) |
|---|---:|---:|---:|---:|
| Original | 9 | 8 | 34.161 | 34.937 |
| Reordered | 9 | 8 | 34.913 | 35.727 |

Focused-only gained no solves and lost `transfer97` 74 at seed 1
in the original order and 73 at seed 2122 after shuffling. Across
both ATCO samples its three gains and two losses leave one extra
solve in 88 attempts. Seeds and permutations reuse the same 22
formulas, so this is weak evidence for a general change.

The [60-second comparison](#one-input-per-family-at-60-seconds)
also found a regression on Gripper. We repeated all three Gripper
inputs on ai01 with six pinned workers using the same Linux build,
60-second wall limit and seeds 2125 and 2126. Automatic solved all
six attempts. Focused-only solved five. On `transfer97` 50 with seed
2125 automatic took 31.38 seconds on ai02 and 29.39 on ai01.
Focused-only timed out on both hosts. With seed 2126 on ai01 the
times were 3.90 and 9.82 seconds respectively. All completed models
and proofs passed their checks. Keep the normal backtracking policy.

For collection, use a new path and append
`--collect PACK_ROOT bin/bsat DRAT_TRIM`. Gripper uses Linux cores 0–5.

```sh
d=benchmark_results/cdcl
python3 -B scripts/tuning_work.py "$d/focus-mac.jsonl.gz" --panel focus
python3 -B scripts/tuning_work.py "$d/focus-shuffled-mac.jsonl.gz" --panel focus-shuffled
python3 -B scripts/tuning_work.py "$d/gripper-ai01.jsonl.gz" --panel gripper
```

### Logistics at a fixed conflict budget

On `refine` 29, a formula with 512,715 binary clauses out of 513,601,
we gave each command 350,000 conflicts on macOS and wrote binary
proofs. DRAT-trim verified all three completed proofs. A dash means
the solver exhausted its budget. The last column counts new factoring
variables on the two runs. The two implementations count their own
transformations, so the counts describe the scale of each pass.

| Configuration | Conflicts at seed 1 | Conflicts at seed 2113 | Factoring variables |
|---|---:|---:|---:|
| Kissat 4.0.4 | 294,985 | — | 8,509 / 8,524 |
| Disable factoring | — | — | 0 / 0 |
| Disable elimination | 269,569 | 212,092 | 8,008 / 7,969 |
| Disable vivification | — | — | 8,580 / 8,560 |
| Disable stable mode | — | — | 8,540 / 8,526 |
| BSAT, skip factoring | — | — | 0 / 0 |
| BSAT, 1,024 limit | — | — | 1,024 / 1,024 |
| BSAT, 2,048 limit | — | — | 2,048 / 2,048 |
| BSAT, 4,096 limit | — | — | 3,179 / 3,179 |

Kissat needed several interacting search choices to recover its seed 1
solve at this budget. Turning off elimination improved both runs. Raising
BSAT's cap alone left it short even when the pass stopped before the
cap. At seed 1 propagation counts rose from 63.6 million at the usual
cap to 74.1 million at the largest cap. The [selection comparison](#which-clauses-to-factor)
tests which groups to replace at fixed budgets.

Run `python3 -B scripts/logistics_work.py benchmark_results/cdcl/logistics-controls.jsonl.gz`
to replay. For collection use a new path and append
`--collect PACK_ROOT bin/bsat DRAT_TRIM KISSAT` with the `refine` pack.
At `c08bc38` the conflict cap bypasses automatic dispatch and automatic
factoring. The BSAT runs enable factoring explicitly for each positive
cap. The output label `auto` uses the usual 1,024 limit.

### Which clauses to factor

We tested two [optional changes](PREPROCESSING.md) to the clause
groups chosen at the same budget. Degree ordering starts with literals
having many occurrences. Refinement can trade columns for more rows
when the net clause saving increases. Neither changes the default.

The macOS comparison used the factoring code in `937c28d`, four
unpinned workers, seeds 1 and 2126, `competition-auto`, a limit of
1,024 new variables and 24 wall seconds including proof output.
It covers six logistics inputs (`transfer97` 78, `confirm` 18–19,
`refine` 27–29) and three rbsat inputs (`transfer97` 40 and
`confirm` 22–23). Each formula contributes two attempts per mode.
Models and UNSAT proofs were checked separately.

| Selection | Solved / 18 | Mean PAR-2 (s) | Net clauses removed on `refine` 29 |
|---|---:|---:|---:|
| Current | 8 | 28.404 | 202,989 |
| Degree | 6 | 32.451 | 174,890 |
| Refine | 8 | 27.769 | 369,269 |
| Both | 6 | 32.426 | 376,616 |

On `transfer97` 78, refinement cut the total conflicts across both
proofs from 1,459,090 to 865,351 and proof output from 135.8 to
67.9 MB. Both modes with degree ordering lost both solves here.
All four modes timed out on `refine` 28 and 29 and the rbsat inputs.

The last column comes from separate runs capped at 350,000 conflicts.
These use explicit `--factor` on the two hard UNSAT inputs since a
conflict cap bypasses automatic factoring. On `refine` 29 the extra
compression came at a cost of 75.6 million factoring ticks versus
51.9 million. Raising the ceiling to 4,096 increased propagations
with refinement from 63–64 million to 97–100 million. None of these
settings reached a proof on this formula.

On `transfer97` 78 only refinement at the 4,096 ceiling produced
proofs within 350,000 conflicts (192,010 and 291,265). We repeated
the conflict tests after renaming variables and permuting clauses
and literals with seed plus 10,000. All 32 reordered runs reached
the cap. Refinement at the higher ceiling removed over 258,000
net clauses on each reordered copy of 78, slightly more than the
256,791 removed on the original. Net clause savings alone give
little guidance for automatic selection here.

Replay the three archives from `competition/c`. To collect, use a
new output path and append `--collect PACK_ROOT bin/bsat DRAT_TRIM`.

```sh
d=benchmark_results/cdcl
python3 -B scripts/factor_selection.py "$d/selection-timed.jsonl.gz"
python3 -B scripts/factor_selection.py --fixed "$d/selection-fixed.jsonl.gz"
python3 -B scripts/factor_selection.py --fixed --shuffled "$d/selection-permuted.jsonl.gz"
```

### Search and proof output on Schur and logistics

We compared BSAT `de0ed34` and Kissat 4.0.4 on two shared misses
and a logistics control. Linux runs used GCC 15.2 on ai01 (seed 1)
and ai02 (seed 2125). The two hosts ran opposite command orders.
Each case stayed on one core per host. Both solvers wrote binary
DRAT. We used each command's own time limit, which counts CPU time
for BSAT and elapsed time for Kissat. Reported seconds are wall time
including proof output. We checked models and DRAT proofs separately.

| Input | Limit (s) | Automatic | Wider vivification | Kissat |
|---|---:|---:|---:|---:|
| Schur `confirm` 13 | 90 | — / — | — / — | 80.77 / 60.28 |
| Logistics `refine` 29 | 30 | — / — | — / — | 6.90 / 5.05 |
| Logistics `transfer97` 78 | 30 | 23.47 / 11.71 | 14.21 / 11.11 | 6.53 / 7.21 |

A dash means no proof within the limit. On Schur, Kissat finished
after 2.42 and 2.20 million conflicts. Automatic reached 2.60 and
3.42 million conflicts without finishing. On logistics 29 Kissat
finished in 295,000 and 206,000 conflicts. Automatic continued past
1.2 million on both. Search efficiency matters on both inputs.

#### Clause width on Schur

On macOS we capped each run at 700,000 conflicts. Kissat completed
up to two additional conflicts. These are **partial traces** on Schur.
Mean width counts literal occurrences in all DRAT additions divided
by the number of additions, excluding deletions. It includes
simplification steps. A change to a pass can change the search path
as well as the clauses produced at any given conflict.

| Setting | BSAT mean width, seeds 1 / 2125 | Kissat mean width, seeds 1 / 2125 |
|---|---:|---:|
| Baseline | 35.80 / 33.31 | 26.95 / 26.07 |
| Disable shrinking | 36.60 / 36.50 | 30.62 / 30.58 |
| Disable minimization including shrinking | 64.18 / 62.06 | 54.47 / 54.83 |

Kissat added about 728,000 clauses per run against BSAT's 712,000,
but wrote 65–67 MB against 85–91 MB. Turning off Kissat's factoring,
elimination or vivification separately kept mean width below 28.
BSAT's `--vivify-used` gave mixed results (33.29 / 36.75).
`--no-inprocess` reduced width to 27.13 / 27.27 and
`--no-alternating` to 30.01 / 29.45. All six 90-second macOS runs
with automatic and those last two overrides timed out. Shorter
clauses alone did not recover the proof.

The fixed-conflict logistics controls use explicit `--factor` because
the cap disables automatic selection. Explicit factoring also selects
the restricted periodic simplification path. Use the timed controls
to evaluate the actual competition profile.

#### Factoring the replacements

The `large` control uses `--factor-max-variables=8192` and
`--factor-budget=250000000` with `competition-auto`. The `repeat`
command adds `--factor-repeat` within those same limits.
On `refine` 29 the second pass raised the number of new variables
from 3,179 to 7,472, still short of Kissat's 8,509 and 8,432.
Neither BSAT command proved UNSAT. On `transfer97` 78 the number
rose from 2,414 to 5,545. These are the results on 78, with paired
values in ai01 / ai02 order.

| Command | Solve (s) | Conflicts | Proof (MB) | DRAT-trim (s) |
|---|---:|---:|---:|---:|
| Automatic | 23.47 / 11.71 | 796,119 / 648,126 | 72.5 / 60.4 | 86.75 / 47.68 |
| Large | 10.73 / 9.92 | 434,328 / 490,279 | 39.5 / 46.0 | 94.39 / 61.75 |
| Repeat | 6.19 / 6.94 | 229,708 / 221,168 | 27.4 / 27.4 | 111.81 / 93.44 |
| Kissat | 6.53 / 7.21 | 341,843 / 369,542 | 27.8 / 30.1 | 44.66 / 51.89 |

Four additional seeds (2126–2129) ran on ai02, one pinned core per
command and seed, with the two commands alternating core positions.
Repeat won all four on solve time, averaging 6.87 seconds against
9.13 for Large. Mean conflicts fell from 426,054 to 233,521. Mean
DRAT-trim time rose from 135.10 to 179.82 seconds. The checks
overlapped on the host. Across all six seeds, Repeat solved faster
and wrote fewer bytes every time, but every proof took longer to
verify. This result is specific to one input.

#### Eight additional historical inputs

The [proofgap pack](../ai/results/study-proofgap.json) adds six
Tseitin grids and two larger logistics inputs. Their names and GBD
identifiers were absent from the tracked text files under
`competition/c` at `e3946d1`. Both hosts ran all eight. Automatic
and `--vivify-used` solved eight each per host. Kissat solved three
per host. All five differences came from the grids at 15 seconds.
BSAT proved all six without search conflicts. At 30 seconds both
solvers found models for the two logistics cases and Kissat was
faster on both. Neither larger case used a second factoring pass
to introduce extra variables. These results give no general estimate
of the new options' benefit. Keep both opt-in.

Rebuild `proofgap`, `confirm`, `refine` and `transfer97` with
`ai/study_pack.py`. Replay from `competition/c` using the loop below.
To recollect use a new path and append
`--collect PACK_ROOT bin/bsat DRAT_TRIM KISSAT`. The `mac` panel
uses the conflict cap. The `schur` panel runs the 90-second macOS
controls. The two Linux panels and `extra` use cores 0–7.
A status of 0 means a partial trace, 10 a checked model and 20
a verified proof.

```sh
for p in mac schur ai01 ai02 extra; do
    python3 -B scripts/proof_gap.py --panel "$p" "benchmark_results/cdcl/proof-gap-$p.jsonl.gz"
done
```

### Retention, branching and restarts on the three UNSAT inputs

The solver at `c6f9814` keeps `competition-auto` unchanged. We tested
every combination of three overrides. `age` lets unused nonbinary glue
clauses compete for retention (`--age-glue`). `queue` uses VMTF in both
modes (`--vmtf`). `restart` applies the focused restart trigger during
stable search (`--stable-focused-restarts`).

**Fixed work.** On macOS the same 700,000-conflict controls as above
reproduced the four baseline trace hashes on Schur 13 and logistics 29.
All 52 runs reached the cap. The table shows Schur at seeds 1 / 2125.
Width here counts literals per learned clause, excluding simplification
steps. Work is BSAT's internal search counter in millions.

| Setting | Mean learned width | Restarts | Work |
|---|---:|---:|---:|
| Automatic | 36.2 / 33.7 | 796 / 1,217 | 1,799 / 1,792 |
| Age | 34.8 / 36.2 | 1,272 / 888 | 1,596 / 1,642 |
| Queue | 31.3 / 30.6 | 2,304 / 2,982 | 1,915 / 1,932 |
| Restart | 28.5 / 28.4 | 59,155 / 59,465 | 2,249 / 2,212 |
| All three | 26.2 / 25.8 | 62,009 / 59,997 | 2,148 / 2,160 |
| Age and retain 20% | 35.8 / 31.4 | 882 / 1,101 | 1,434 / 1,329 |

Shorter learned clauses came with more restarts and higher work for
the queue and restart overrides. At the usual 50% retention fraction,
Age alone ranked low-LBD clauses 442,149 / 411,114 times and deleted
none. Ranking them still changes how many other clauses survive.
At 20%, Age deleted 8,578 / 9,367 low-LBD clauses. The fixed panel
also includes 20% alone, variable decay 0.99 and 0.80, and stable
restart intervals counted in conflicts.

**Timed runs.** Each Linux host used eight concurrent workers on cores
0–7 with GCC 15.2. We rotated core assignments between inputs and
reversed them between hosts. Each worker wrote binary DRAT and checked
completed proofs with DRAT-trim on its own core. Checks overlapped
and took 65–119 seconds, excluded from solve times. The table shows
wall seconds on logistics 78 for ai01 (seed 1) and ai02 (seed 2125).
A dash means the 30 CPU second limit expired.

| Setting | ai01 | ai02 |
|---|---:|---:|
| Automatic | 22.92 | 13.23 |
| Age | 16.03 | 15.24 |
| Queue | — | 18.02 |
| Age + queue | 29.39 | 19.75 |
| Restart | — | 18.65 |
| Age + restart | 28.61 | 19.19 |
| Queue + restart | — | — |
| All three | — | 22.96 |

All eight commands timed out on Schur 13 at 90 seconds and logistics
29 at 30 seconds on both hosts. A follow-up crossed Age on/off with
50% and 20% retention using seeds 1 and 2 on ai01 and 2125 and 2126
on ai02. On logistics 29 all four commands included the larger
repeated factoring pass described above. All 32 runs timed out.
Relative to 50% without Age, 20% with Age processed 31–35% more
conflicts on Schur and 8–17% more on logistics 29. The latter had
zero glue deletions. Faster conflict processing has yet to close
either proof gap. Keep the overrides experimental.

Replay from `competition/c` or append `--collect PACK_ROOT bin/bsat DRAT_TRIM`
with a new output path to collect a panel. Use the `confirm`, `refine`
and `transfer97` packs from the previous comparison.

```sh
d=benchmark_results/cdcl
for p in mac ai01 ai02; do
    python3 -B scripts/unsat_search.py --panel "$p" "$d/unsat-matrix-$p.jsonl.gz"
done
for p in ai01 ai02; do
    python3 -B scripts/unsat_search.py --panel "$p" --tight "$d/unsat-tight-$p.jsonl.gz"
done
```

### Clause shrinking after the cleanup fix

The [macOS replay](../benchmark_results/cdcl/shrink-replay-mac.jsonl.gz)
used build `b869845`, seeds 1 and 2125 and a 700,000-conflict cap on
Schur 13 and logistics 29 and 78. As in the earlier macOS matrix,
logistics 29 explicitly enabled factoring. All four overlapping baseline
runs reproduced the earlier search counters and binary DRAT hashes.
On all six input/seed pairs, adding `--level-minimize` preserved every
recorded counter and the trace hash. All twelve runs reached the cap
without a verdict. The hashes compare partial traces only. With four
concurrent workers, the small timing differences do not justify a
default change.

Replay with `python3 -B scripts/proof_gap.py --panel shrink benchmark_results/cdcl/shrink-replay-mac.jsonl.gz`.
To collect again use a fresh archive path and append
`--collect PACK_ROOT bin/bsat DRAT_TRIM KISSAT`. The shared interface
accepts a Kissat path but this panel runs BSAT only.

### Clause quality and binary closure

The [matched comparison](../benchmark_results/cdcl/quality-mac.jsonl.gz)
used 700,000 conflicts per run, seeds 1 and 2125, competition-auto
and Kissat 4.0.4. BSAT used explicit factoring on logistics 29 as in
the earlier matrix. All six BSAT trace hashes matched the cleanup
replay with accounting off. Each pair below follows seed order.

| Input | BSAT final width | BSAT mean LBD | UIP blocks collapsed | BSAT DRAT width | Kissat DRAT width |
|---|---:|---:|---:|---:|---:|
| Schur 13 | 36.20 / 33.69 | 18.21 / 17.28 | 34% / 37% | 35.80 / 33.31 | 26.95 / 26.07 |
| Logistics 29 | 19.18 / 20.51 | 14.22 / 15.21 | 72% / 70% | 16.20 / 17.27 | 10.49 / 9.91 |
| Logistics 78 | 21.94 / 21.70 | 15.78 / 15.58 | 71% / 71% | 20.86 / 20.64 | 11.30 / 11.41 |

Final width and literal block distance (LBD) are means after minimization.
The collapse rate counts successful replacements per attempted block.
DRAT width counts literals per proof addition, including preprocessing.
Kissat finished both logistics inputs on both seeds. The other eight
runs reached the cap, so their widths describe partial traces. Different
search lengths and preprocessing prevent attributing the gap to a single
minimization step.

BSAT exhausted the minimization budget zero times. The
[binary closure trial](../benchmark_results/cdcl/quality-trial.jsonl.gz)
raised binary removals from 24,651 to 39,207 across 4.2 million
conflicts per configuration. Final width fell in three of six pairs.
All six trials reached the cap.

The [competition sample](../benchmark_results/cdcl/quality-suite.jsonl.gz)
used the first input in each of 24 baseline families, seed 211, a
two-second solver limit and accounting off. Closure solved 15 and
default solved 14. Concurrent jobs shared the machine, and elapsed
time could exceed the solver budget. Only Gripper 48 changed outcome.
In a [fixed-cap replay](../benchmark_results/cdcl/quality-gripper.jsonl.gz)
on seeds 211–216, both modes solved all six. Closure used fewer
conflicts twice and more in total (869,452 versus 839,504).
Keep binary closure opt-in.

The [factoring trial](../benchmark_results/cdcl/quality-factoring.jsonl.gz)
explicitly enabled the larger repeated pass described above. On
logistics 78, BSAT finished after 290,079 / 320,759 conflicts versus
341,843 / 369,542 for Kissat. Checking took 88 / 99 seconds for BSAT
versus 47 / 50 seconds for Kissat under concurrent load. Adding closure
changed BSAT to 314,499 / 303,055 conflicts. On logistics 29, closure
reduced mean final width in both pairs, but all four runs reached
the cap. The repeat configuration changes both the budget and the
number of passes, so these runs cannot isolate the second pass.

The [expanded factoring sample](../benchmark_results/cdcl/quality-expanded.jsonl.gz)
solved the same 14 of 24 as default in a separate timed batch. Across
the six panels, DRAT-trim verified all 29 UNSAT proofs and the streaming
model checker validated all 34 SAT answers. The remaining 47 traces
are incomplete. The timed sample is too small for a profile change.

Replay from `competition/c`. To collect again, supply fresh archive
paths and append `--collect ROOT bin/bsat DRAT_TRIM KISSAT`. ROOT
contains the confirm, refine and transfer97 packs for comparison,
trial and factoring, or baseline for the other panels.

```sh
d=benchmark_results/cdcl
python3 -B scripts/clause_quality.py "$d/quality-mac.jsonl.gz"
for p in trial factoring suite expanded gripper; do
    python3 -B scripts/clause_quality.py --panel "$p" "$d/quality-$p.jsonl.gz"
done
```

### Where the learned width gap appears

The [width panel](../benchmark_results/cdcl/quality-width.jsonl.gz)
uses the solvers' own counts before and after minimization. BSAT divides
analyzed and final literals by analyzed clauses. Kissat 4.0.4 with
METRICS divides literals_deduced and literals_learned by clauses_learned.
These are aggregate ratios. The solvers can learn different numbers of
clauses per conflict. At the 200,000-conflict cap Kissat exceeded the
limit by one on two runs. Pairs follow seed order 1 / 2125.

| Input and mode | Before | After | Literals removed |
|---|---:|---:|---:|
| Schur 13, BSAT | 49.51 / 45.49 | 36.36 / 32.57 | 26.6% / 28.4% |
| Schur 13, no inprocessing | 36.86 / 35.92 | 24.85 / 24.13 | 32.6% / 32.8% |
| Schur 13, Kissat | 34.50 / 32.98 | 22.09 / 21.39 | 36.0% / 35.1% |
| Logistics 29, BSAT | 40.21 / 39.48 | 22.11 / 21.42 | 45.0% / 45.7% |
| Logistics 29, explicit factoring | 31.30 / 33.25 | 18.53 / 20.18 | 40.8% / 39.3% |
| Logistics 29, repeated factoring | 33.00 / 33.52 | 18.80 / 19.32 | 43.0% / 42.4% |
| Logistics 29, Kissat | 32.03 / 34.83 | 14.96 / 15.50 | 53.3% / 55.5% |

Here plain BSAT uses competition-auto without forcing factoring on
logistics. The conflict limit suppresses automatic factoring. Schur's
gap is already present before minimization. Disabling inprocessing
narrows it substantially. The [individual controls](../benchmark_results/cdcl/quality-passes.jsonl.gz)
for startup budget, congruence, probing and subsumption did not reproduce
that change consistently. On logistics, repeated factoring brings the
initial width close to Kissat's, but BSAT removes a smaller fraction.
Different search paths prevent attributing this to the minimizer alone.

On logistics, disabling probing gave mean final width 17.79 on both
seeds at 200,000 conflicts, with identical trace hashes. At
[700,000 conflicts](../benchmark_results/cdcl/quality-probe.jsonl.gz)
the traces diverged. Width reached 20.11 / 20.13 versus 22.42 / 22.33
with probing. Combining repeated factoring and disabled probing yielded
20.21 / 20.73. All 38 runs stopped without a verdict. Keep defaults
unchanged.

Replay from `competition/c` with the following commands. Collection
uses the same arguments as the previous comparison and requires a
metrics-enabled Kissat for the width panel.

```sh
for p in width passes probe; do
    python3 -B scripts/clause_quality.py --panel "$p" "benchmark_results/cdcl/quality-$p.jsonl.gz"
done
```

### Separating UIP and recursive removals on logistics 29

The [stage comparison](../benchmark_results/cdcl/quality-stages.jsonl.gz)
reproduced all four overlapping trace hashes from the width panel.
At the 200,000-conflict cap, the means below count literals per learned
clause on seeds 1 / 2125. BSAT uses explicit repeated factoring.

| Solver | Before | UIP removals | Recursive removals | After |
|---|---:|---:|---:|---:|
| BSAT | 33.00 / 33.52 | 11.48 / 11.57 | 2.71 / 2.63 | 18.80 / 19.32 |
| Kissat | 32.03 / 34.83 | 15.55 / 17.04 | 1.51 / 2.29 | 14.96 / 15.50 |

Kissat includes recursive fallback in `literals_shrunken`. Subtract
`literals_minshrunken` to count block removals. Add that fallback
to `literals_minimized` for the recursive column. Learned units can
bypass the deduction counter in Kissat's failed-literal path. The
report shows the residual separately (seven literals for Kissat on
2125 and one with minimization disabled on seed 1). BSAT's separate
binary pass removed under 0.002 literals per clause.

The difference is concentrated in block removals. Aggregate counts
cannot distinguish more opportunities from more successful collapses
on comparable blocks. Turning off shrinking increased final width to
70.46 / 67.18 for BSAT and 60.17 / 64.70 for Kissat. The incoming
widths changed too, so these controls measure different search paths.

### Schur 13 pass combinations

The [11 combinations](../benchmark_results/cdcl/quality-interactions.jsonl.gz)
complete the four-switch experiment with the earlier plain and single
controls. Disabling startup preprocessing, congruence, probing and
subsumption together gave final widths 30.56 / 31.20. Disabling
inprocessing entirely gave 24.85 / 24.13. The four switches leave
other periodic work enabled, including variable elimination.

Disabling startup preprocessing and subsumption together gave
30.20 / 30.60 on the original seeds. The [holdout](../benchmark_results/cdcl/quality-holdout.jsonl.gz)
used seeds 2–5 at the same conflict cap. Mean final widths were
33.17 for plain, 32.21 without startup preprocessing, 33.32 without
subsumption, 31.93 without both and 24.45 without inprocessing.
The pair improved on plain on three seeds and beat both individual
controls on none. These runs do not identify a single responsible pass.

All 54 new runs reached the cap without a verdict. Replay with the
same packs and metrics-enabled reference as the width panel.

```sh
for p in stages interactions holdout; do
    python3 -B scripts/clause_quality.py --panel "$p" "benchmark_results/cdcl/quality-$p.jsonl.gz"
done
```

### Block opportunities and variable elimination

The [six-seed comparison](../benchmark_results/cdcl/block-diagnostics.jsonl.gz)
uses seeds 1, 2125 and 2–5 at 200,000 conflicts. All 22 controls that
overlap the width, passes and holdout panels reproduced the earlier
binary DRAT trace hashes. The dedicated blocks build keeps the release
binary-reason path. The general diagnostic build changes that path and
did not reproduce the controls.

For each attempted block of k literals, replacing it with one UIP
could remove at most k minus one literals. Summing those bounds gives
capacity, including blocks that cannot legally collapse. On logistics 29
the following values are means of six per-run measurements.

| Solver | Capacity per clause | Removed per clause | Successful attempts | Capacity used |
|---|---:|---:|---:|---:|
| BSAT repeated factoring | 19.24 | 11.48 | 72.92% | 59.66% |
| Kissat | 20.66 | 15.60 | 82.44% | 75.60% |

Kissat used a larger share of capacity on every seed. Over 99.9% of
BSAT's unused capacity came from blocks stopped at a lower-level
dependency marked nonremovable or failing a redundancy check without
an abort. This measures potential block savings before recursive
fallback. It does not establish that those literals could safely be
removed or that both solvers encountered comparable dependencies.

On Schur 13, the switches skip only the indicated non-LRAT bounded
variable elimination (BVE) call. Follow-up subsumption and component
decomposition remain enabled. Other preprocessing settings stay fixed.

| BVE enabled | Variables eliminated | Mean final width |
|---|---:|---:|
| Startup and periodic | 118 | 33.60 |
| Startup only | 118 | 33.60 |
| Periodic only | 118 | 29.98 |
| Neither | 0 | 23.25 |

Skipping periodic BVE alone preserved all six trace hashes. With
startup BVE disabled, periodic BVE still eliminated 118 variables.
The [700,000-conflict check](../benchmark_results/cdcl/block-long.jsonl.gz)
with both disabled produced widths 26.23 / 26.86 against the earlier
36.20 / 33.69. All 56 runs reached their caps without a verdict.
Keep the switches experimental.

Replay from `competition/c` with the commands below. For collection
build `make MODE=blocks bin/bsat_blocks`. In a separate copy of Kissat
4.0.4 apply [the metrics patch](../scripts/kissat-blocks.patch) with
`patch -p1`, configure with `./configure --metrics` and run `make`.
Use fresh archive paths and append
`--collect ROOT bin/bsat_blocks DRAT_TRIM KISSAT` with the confirm and
refine packs under ROOT.

```sh
d=benchmark_results/cdcl
python3 -B scripts/block_diagnostics.py "$d/block-diagnostics.jsonl.gz"
python3 -B scripts/block_diagnostics.py --long "$d/block-long.jsonl.gz"
```

### Lower-level dependencies and selective elimination

The [detail runs](../benchmark_results/cdcl/block-detail.jsonl.gz) used
a 200,000-conflict limit. The 18 overlapping controls reproduced their
earlier trace hashes. All 60 runs reached the cap.

On logistics 29 with repeated factoring, classify each failed UIP
block by the first rejected lower-level antecedent. Weight a block of
k literals by k minus one, as above. Across six seeds, 61.98% of the
non-aborted lower-level rejection weight came from an antecedent with
no recorded reason, 20.43% from a failed traversal after the immediate
checks, 9.85% from cached failures, and 7.74% from an absent level bit.
The code checks the cache first, then the reason,
then the level bit before traversing dependencies. The level mask can alias
levels 64 apart. A cache hit does not identify the original cause.
A decision has no implication reason to resolve against, so these
figures do not establish that a larger traversal budget would help.

The blocks-only flag `--preserve-wide-singletons` skips a non-pure
BVE candidate if either polarity occurs once and that clause has
more than two literals. Resolving against that clause can increase
the widths of many opposite clauses. The skip count includes repeated
visits. LRAT and release builds retain the existing behavior.

| Schur inputs | Seeds | Plain mean width | Selective mean width |
|---|---|---:|---:|
| Confirm 13 | 1, 2125, 2–5 | 33.60 | 23.25 |
| Baseline 120–125 | 1, 2125 | 38.08 | 27.19 |

Every Schur pair had shorter clauses, but the rule prevented all
eliminations. The 18 selective traces exactly matched disabling BVE.
This shows no advantage over disabling BVE on these inputs.

The [transfer check](../benchmark_results/cdcl/block-transfer.jsonl.gz)
used seed 211 and the same cap on the 14 non-Schur baseline cases
solved by both earlier two-second controls. This is a selected sample.
On eight inputs the rule skipped candidates and still eliminated
variables. Both modes solved the same 11 of 14. DRAT-trim verified
eight UNSAT proofs and the model checker verified 14 SAT answers.
Ferry 30 improved from 1,200 to 559 conflicts, while MRPP 66 rose
from 30,174 to 48,877. Keep the rule experimental.

Replay with the commands below. For new collection use the blocks
build and the same collection arguments as above, adding the baseline
pack under ROOT. Neither panel invokes Kissat.

```sh
for p in detail transfer; do
    python3 -B scripts/block_diagnostics.py "--$p" "benchmark_results/cdcl/block-$p.jsonl.gz"
done
```

### Decisions behind rejected blocks on logistics 29

The [decision panel](../benchmark_results/cdcl/block-decisions.jsonl.gz)
used 200,000 conflicts and seeds 1, 2125 and 2–5. All 18 searches
reached the cap. Repeated factoring reproduced all six earlier trace
hashes and rejection counts. For every immediate lower antecedent
without a reason, its trail position matched the start of its decision
level. This confirms these were decisions in this single-query panel.

| Configuration | No reason / blocked | Auxiliary | Level present | Ternary edge |
|---|---:|---:|---:|---:|
| Plain | 74.61% | 0% | 12.27% | 0.01% |
| Explicit factoring | 65.54% | 24.02% | 13.08% | 1.62% |
| Repeated factoring | 61.98% | 47.93% | 17.31% | 1.03% |

All percentages pool block capacity across seeds. The first column
uses all lower-level rejections as its denominator. The other three
describe overlapping properties of the no-reason subset. Auxiliary
variables are above the recorded pre-factoring variable bound.
Level presence checks the original lower blocks directly, avoiding
aliases in the 64-bit level mask. Edge size refers to the reason
being resolved when the decision was encountered. No such edge was
binary. With repeated factoring, 82.69% of this weight came from a
decision level absent from the original lower blocks. There is no
implication reason to follow through that decision. Auxiliary variables account for 19.64% of all decisions with
explicit factoring and 46.09% with repeated factoring. The latter
is close to their 47.93% share of rejection weight. This compares
decision counts with capacity-weighted failures. A single decision
can persist across many conflicts, so the comparison does not
estimate a per-decision failure probability.

### Schur 13 at 120 seconds

In the [timed comparison](../benchmark_results/cdcl/block-timed.jsonl.gz),
preserving wide singletons on seed 2125 proved UNSAT in 113.28 seconds
after 3,990,571 conflicts. DRAT-trim verified the 469,612,945-byte proof
in another 71.11 seconds. The archive stores the digest and check
metadata. Plain BSAT reached the limit on both seeds, as did preservation
on seed 1. The successful run eliminated six variables after the short
panel had shown none. Four concurrent jobs shared the machine.

The first timed batch was discarded because a rebuild replaced the
executable during collection. The collector now checks the solver
digest before and after each run. The accepted timed batch used a
separate binary. The decision panel adds a total auxiliary decision
counter and reproduced all 18 of its earlier traces. A single solve
near the deadline needs replication across seeds before any default
change. Prioritize a fixed-conflict replay of seed 2125, fresh seeds
and independent proof verification.

Replay both panels using the blocks build and the collection arguments
above. The timed panel uses confirm and the decisions panel uses refine.

```sh
for p in decisions timed; do
    python3 -B scripts/block_diagnostics.py "--$p" "benchmark_results/cdcl/block-$p.jsonl.gz"
done
```

### Schur 13 with a fixed conflict limit

The [four-million-conflict comparison](../benchmark_results/cdcl/block-replay.jsonl.gz)
used the same BSAT binary as the timed experiment. All four plain
runs reached the cap. DRAT-trim verified both completed selective
proofs. Seed 2125 was selected from the earlier success. Of the three
fresh seeds, only 2127 solved.

| Seed | Plain width | Selective width | Selective conflicts | Result | Check (s) |
|---|---:|---:|---:|---|---:|
| 2125 | 38.46 | 32.30 | 3,895,436 | UNSAT | 74.99 |
| 2126 | 38.67 | 33.22 | 4,000,000 | Unknown | — |
| 2127 | 38.38 | 32.65 | 3,945,955 | UNSAT | 74.57 |
| 2128 | 37.84 | 32.98 | 4,000,000 | Unknown | — |

Seed 2125 reproduced the verdict with a different proof digest and
95,135 fewer conflicts. Checking the same input with `--show-profile
--features` showed that competition-auto selected `relations` under
the 120-second limit and `competition` under the conflict cap. The
cap bypasses specialist selection in `profile_specialist`. Compare
modes within each panel. Eight concurrent jobs shared the host, so
these timings cannot establish a speedup. No release settings changed.

Replay with `python3 -B scripts/block_diagnostics.py --replay benchmark_results/cdcl/block-replay.jsonl.gz`.
Collection uses the same confirm pack and arguments as the timed
panel. The external process timeout is 600 seconds for these longer
fixed-conflict jobs. Only the solver's conflict limit counts as a
valid incomplete run.

### Schur family at four million conflicts

The [six-input panel](../benchmark_results/cdcl/block-schur.jsonl.gz)
used the same binary and conflict cap as the Schur 13 replay. Seed
2126 was new to these six inputs in the block experiments. Only
the selective configuration solved baseline 121
(`Schur_160_5_d39.cnf.xz`). Neither mode solved baseline 120 or
122–125. Across those five matched incomplete searches, pooled
learned width fell from 42.13 to 34.17 literals and partial DRAT
output fell from 3.10 to 2.46 GB. These traces do not prove UNSAT.

The [three follow-up seeds](../benchmark_results/cdcl/block-confirm121.jsonl.gz)
test the single gain on 121. Each cell gives conflicts to a verified
SAT model or the conflict limit for an incomplete search.

| Seed | Plain | Preserve wide singletons |
|---|---:|---:|
| 2126 (initial) | 4,000,000 (unknown) | 980,817 |
| 2127 | 1,391,408 | 3,670,460 |
| 2128 | 1,403,114 | 666,455 |
| 2129 | 3,046,816 | 1,095,157 |

Both modes solved all three follow-ups. Preservation took fewer
conflicts twice but more than twice as many on seed 2127 despite
shorter clauses. The initial coverage gain did not repeat. The
streaming checker validated all seven models. Keep the selective
rule experimental. The archive contains model hashes, and the
reported DRAT byte counts on SAT rows measure search output only.

Replay from `competition/c` with the following commands. Collection
uses the earlier blocks build, the baseline pack under ROOT and
the same four collection arguments as the Schur 13 replay.

```sh
for p in schur confirm121; do
    python3 -B scripts/block_diagnostics.py "--$p" "benchmark_results/cdcl/block-$p.jsonl.gz"
done
```

### Schur 13 at the same deadline on Linux and macOS

The [Mac follow-up](../benchmark_results/cdcl/block-timed-followup.jsonl.gz)
kept the prior four-worker configuration, solver hash and 120-second
limit. Both modes stopped without an answer on seed 2126. On 2127
only preservation finished, in 117.06 seconds after 4,115,576 conflicts.
DRAT-trim verified the 498,435,511-byte proof in 76.83 seconds. This
seed also solved in the conflict-capped panel. Its timed run required
more than four million conflicts, consistent with a different search path.

The [ai01](../benchmark_results/cdcl/block-ai01.jsonl.gz) and
[ai02](../benchmark_results/cdcl/block-ai02.jsonl.gz) reruns shared seeds
2127 and 2129–2131. Each used a native GCC 15.2 blocks build, eight
workers pinned to logical CPUs 0–7, and opposite assignments within
each CPU pair across hosts. Neither mode solved any run in 120 seconds.
The table pools the four runs per row. Width is final learned literals
per analyzed clause. Trace sizes use decimal GB.

| Host | Mode | Conflicts | Width | Partial trace GB |
|---|---|---:|---:|---:|
| ai01 | Plain | 10,691,119 | 37.72 | 1.47 |
| ai01 | Preserve | 10,136,127 | 31.15 | 1.12 |
| ai02 | Plain | 13,707,906 | 38.26 | 1.93 |
| ai02 | Preserve | 12,659,475 | 32.29 | 1.46 |

Smaller traces accompanied lower conflict throughput. No Linux run
reached the conflict count of the timed Mac solve. The worker counts
and hosts differ, so this cannot isolate the cause. Keep the rule in
the diagnostic build. The standalone entry uses the release profile.

Replay from `competition/c` or append the existing collection arguments
with fresh archive paths on the appropriate hosts.

```sh
d=benchmark_results/cdcl
python3 -B scripts/block_diagnostics.py --timed-followup "$d/block-timed-followup.jsonl.gz"
for h in ai01 ai02; do
    python3 -B scripts/block_diagnostics.py --linux "$h" "$d/block-$h.jsonl.gz"
done
```

### Color certificate costs

The compact proof checks a shortage of colors and reuses the matching
refutation. It avoids rewriting the full graph for each color swap.
These measurements used binary DRAT on macOS, seed 1991, and the five
queen formulas above in their original order and with both shuffles.
Each row sums 15 sequential solves and their DRAT-trim checks. Solver
time includes proof output. Other local work ran during this comparison.

| Build and option | Total bytes | Solver seconds | Checker seconds |
|---|---:|---:|---:|
| `3e578bd` color swaps | 1,108,342,501 | 7.56 | 73.81 |
| `29f333d` compact color proof | 1,127,307 | 0.32 | 19.30 |
| `29f333d` automatic symmetry | 1,127,307 | 0.32 | 19.59 |

The two compact modes produced identical proof digests case by case.
The largest original case fell from 140,875,616 bytes to 117,871.
Proof checking still cost more than solving. Replay the archive with
`python3 -B scripts/color_proofs.py benchmark_results/cdcl/choice-proofs.jsonl.gz`.
To collect again, use a new path and add
`--collect PACK_ROOT BEFORE AFTER DRAT_TRIM` with the builds shown above.

### What mattered in the Kissat Schur solve?

Kissat 4.0.4 reached a checked model of wide 38 at **525,901 conflicts**
on both Linux hosts at seed 1829. At a 600,000-conflict limit, six other
seeds failed. Setting any one of `randec`, `phase`, `target`, `rephase`,
`eliminate`, `vivify` or `stable` to zero lost the solve at 1829.
None of those seven changes solved the other seeds. The comparison
used 1829, 1921, 1922 and 1923 on ai01 and 1829, 1924, 1931 and 1932
on ai02. The limit is checked between search steps and can be exceeded
slightly.

A [controlled replay](../benchmark_results/cdcl/schur-reset.json)
on macOS changed just the 18th phase reset in a temporary Kissat
build. All four runs followed the same schedule through 17 resets.
At conflict 484,579, the standard reset to the initial positive
polarity led to a solution 41,322 conflicts later. Inverting the
polarity, copying the best phases or running another walk all reached
the limit. The control produced the same model digest as both Linux
runs. This isolates one consequential decision on a particular search
path. It gives no evidence for a universal reset rule.

In the checked model, **70 of 75** interior row pairs had matching
colors at reflected positions. The comparison groups choices linked
by negative triples, omits the overlapping prefix, and pairs zero-based
row indices summing to 157. This pattern motivated BSAT's private
trial. The five mismatches explain why imposing a perfect reflection
would be unsafe for a general UNSAT conclusion.

To reproduce the controls, run these commands from `competition/c`.
The second command takes a clean Kissat 4.0.4 source directory, copies
it into temporary storage, builds the four-way control and checks
every returned model. The first command replays the Linux results.
To collect them, pass one new output path and add
`--host 1 --collect PACK_ROOT KISSAT`, then repeat with host 2.

```sh
python3 -B scripts/schur_work.py benchmark_results/cdcl/schur-ai0[12].jsonl.gz
python3 -B scripts/schur_trace.py PACK_ROOT KISSAT_SOURCE
```

### Reflected search on Schur

The first panel used 24 seconds per run. Each machine ran all 11
Schur formulas at seed 1829 and repeated wide 38 with seeds 1921,
1922, 1923, 1924 and 1931.

| Setting | Solved / 32 runs | Distinct inputs / 11 | Mean PAR2 (s) |
|---|---:|---:|---:|
| Default | 0 | 0 | 48.000 |
| `--mirror-choices` | 10 | 3 | 33.922 |
| Kissat 4.0.4 | 2 | 1 | 46.108 |

Both hosts reproduced the same wins. Reflected search solved baseline
120 and 121 at 1829 and wide 38 at 1923, 1924 and 1931. Kissat alone
solved wide 38 at 1829 on Linux. The BSAT trial solved that same seed
on macOS in 316,537 conflicts. Search paths can vary across builds.

The 16-second confirmation used the standard BSAT seed (1) for every
Schur formula, plus 1951 on ai01 and 1952 on ai02 for baseline 120 and
121, fresh 57, and wide 38 and 39. At seed 1 the reflected trial
solved baseline 120 and 121 on both hosts. At the additional seeds
it solved baseline 121 and wide 38 on both. That gives eight solved
runs out of 32 for reflected search, zero for default and zero for
Kissat. These are the same three distinct inputs as before. Eight
formulas remain unsolved in both panels. The option depends on
input clause order and should stay opt-in.

### Imperfect reflection

Prefer [strict reflection](SEARCH.md#reflected-choice-sequences) on this
panel. Leaving the center free or permitting a bounded number of
mismatches produced valid models with imperfect symmetry. Neither
alternative added a solve relative to strict reflection.

Each host tested all 11 Schur formulas at seed 1 and repeated baseline
120 and 121, fresh 57, and wide 38 and 39 at seed 1971 on ai01 or
1972 on ai02. The 16-second wall limit includes both the private trial
and any subsequent ordinary search. Each BSAT configuration enabled
one trial with at most 350,000 conflicts. Repeated host runs at a
shared seed are measurements of the same case.

| Setting | Solved / 32 | Distinct inputs / 11 | Mean PAR2 (s) |
|---|---:|---:|---:|
| `--mirror-choices` | 10 | 3 | 22.597 |
| `--partial-mirror` | 9 | 3 | 23.430 |
| `--relaxed-mirror` | 2 | 1 | 30.298 |
| Kissat 4.0.4 | 1 | 1 | 31.255 |

Four partial models and one relaxed model differed on one reflected
row pair. On baseline 120 at seed 1, partial reflection reduced private
conflicts from 128,597 to 53,740 on both machines. At seed 1971 it
increased them from 53,713 to 190,741. The extra freedom therefore
has variable cost. On wide 38 at seed 1972 only strict reflection
finished. Reproduce with the `reflect` panel below.

### Replaying the choice comparisons

The Linux runs used native GCC 15.2 release builds, cores 0–7, rotated
mode order and binary proof output. Each completed SAT model was checked
against its original formula. DRAT-trim checked completed UNSAT proofs
except for matching proofs above 30 colors in `early`, `families`,
`family-repeat`, `family-check` and `family-final`. Those used the [standalone checker](PROOFS.md#experimental-matching-certificate-checker).
Checking time was outside the solver's wall limit. The
[archives](../benchmark_results/cdcl/) retain the executable and output
digests. Replay the measurements from `competition/c` with

```sh
for test in matrix repeat mirror confirm reflect broad recheck revised transfer replicate colors ordered shuffle combined early x9 \
            misses recovery neighbors remaining fallback outside families family-repeat orders family-check color-clock family-final \
            walk walk-transfer fixed-profile walk-long; do
  python3 -B scripts/matrix_work.py "$test" benchmark_results/cdcl/choice-"$test"-ai0[12].jsonl.gz
done
for machine in mac ai01 ai02; do
  python3 -B scripts/input_work.py benchmark_results/cdcl/input-"$machine".jsonl.gz
done
python3 -B scripts/matrix_work.py shuffle benchmark_results/cdcl/choice-unordered-ai0[12].jsonl.gz
python3 -B scripts/matrix_work.py selection benchmark_results/cdcl/choice-selection.jsonl.gz
for version in regular activation; do
  python3 -B scripts/matrix_work.py activation benchmark_results/cdcl/choice-"$version".jsonl.gz
done
```

Build the transfer pack with `python3 -B ai/study_pack.py transfer` from
the directory containing the pinned `keep/competition` mirror. Use
`coloring` for the additional ten graphs. The `transfer` and `selection`
archives used the solver from `e185284`. The `replicate` comparison
repeated the four gains. For the input-order control use the solver
from `5991cd0` with panels `colors` and `shuffle`, storing the second
result as `unordered`. For clique priority use `d85400e` with panels
`ordered` and `shuffle`.
The `broad` and `regular` archives use the initial selector. Use the
current harness with the solver from `92bc2ec` for `broad` and
`806165d` for `regular`. To collect a local activation diagnostic,
supply one new path and `--collect PACK_ROOT bin/bsat DRAT_TRIM`.
For timed collection, replace the two archives with a new path and add
`--host 1 --collect PACK_ROOT bin/bsat DRAT_TRIM KISSAT`. Omit the
final `KISSAT` argument for the two-way `revised` and `early` panels.
Repeat on the second host with `--host 2` and a separate output path.

Build the 565-case pack with `python3 -B ai/study_pack.py combined`
from the pinned mirror directory. Use the current scripts with the
solver from `29f333d` for `combined` and `c1f74a4` for `early` and `x9`.
For `early`, `families`, `family-repeat`, `family-check` and `family-final`,
build the standalone checker and append
`--matching-checker /tmp/check-matching` to the collection command.
The `x9` seed check uses the same pack and includes Kissat.

Use the current scripts with `4778ab8` for `families`, `c580665` for
`family-repeat`, `d77af5d` for `orders` and `family-check`, and
`3fa22b7` for `color-clock` and `family-final`.
For parser timings, run `make bin/bench_input` at `c580665` and use
`python3 -B scripts/input_work.py NEW.gz --collect PACK_ROOT bin/bench_input`
with the current scripts. The Linux parser runs used core 3.

For `walk` and `walk-transfer` use solver `871e451` with the current
scripts. Build the extra historical pack with
`python3 -B ai/study_pack.py walk-controls`. The `fixed-profile`
and `walk-long` comparisons used build `c27e75a` with its experimental
scoring switch off, using the `wide` and `combined` packs respectively.
All four panels use Kissat and DRAT-trim.

For the five-miss study, use this same pack, include Kissat, and use
the current scripts with the following BSAT builds. The `misses` panel
used `ec650ee`. The `recovery`, `neighbors` and `remaining` panels used
`fec0db8`. Use `bb52d25` for `fallback` and `outside`. The archive mode
`rows` denotes `--profile row-search`, `fallback` denotes
`--profile row-mixed`, and `stable` denotes `--stable-conflicts`.

## Signed symmetry and reuse ranking

Try [`--signed-rows`](PREPROCESSING.md) on clique coloring with mixed
literal signs. It removed a persistent timeout on one formula. Keep
the default for mixed workloads. All switches below are opt-in.

### Coloring and Schur

Each row counts eight **runs**, including repeated seeds on the same
formulas. Each run had 30 seconds on one pinned Linux core. The first
panel used fresh 9, 10 and 11. The second used wide 38 and 39. Both
machines ran each formula, with seed 1921 on ai01 and 1922 on ai02.
Fresh 9 and both Schur formulas also ran with seeds 1923 and 1924
respectively on those machines.

| Family | Default | Signed swaps | Row order | Both | Kissat |
|---|---:|---:|---:|---:|---:|
| fclqcolor | 2 | 6 | 2 | 6 | 4 |

Every configuration solved both runs of 11 and timed out on 10.
On 9, signed swaps alone gave four checked UNSAT proofs in 1.46–2.85 s.
With `--row-order` they took 1.68–1.90 s. Default and row order alone
always timed out. Kissat solved twice in 22.33 and 27.64 s. The
evidence favors eliminating interchangeable choices. Changing decision
priority alone recovered no solves.

All eight Schur runs timed out for each of default, `--row-phases`,
`--random-phase`, `--profile diversify` and Kissat. These runs cannot
distinguish the phase policies.

### Tabu search on direct choices

The [SATLIB check](BENCHMARKING.md#sequential-entry-on-satlib) missed
all four `gcp-large` inputs. An experimental build with source SHA-256
`b5285ffa6c3c224e810df54619fe2a86d0b19163ea1e84090f296b2768d81408`
adds `--tabu-walk`. The archived `4d3c7723` entry predates this option.

After normal assignment initialization, the trial requires direct
walk, uniform disjoint choice rows covering every variable, and no
deferred wider constraints. For each conflicting row it evaluates the
change in conflicting pairs from each alternative. It chooses a best
allowed move, breaking ties with the solver seed. A recently abandoned
choice can return early if it improves the best conflict count seen.
The walk shares the existing work limit and termination checks.
Only a complete model checked against the original CNF can end the
solve. Otherwise ordinary search continues.

The [ai01](../benchmark_results/cdcl/tabu-ai01.json.gz) and
[ai02](../benchmark_results/cdcl/tabu-ai02.json.gz) comparisons used
the same 28 formulas. Control and trial ran serially within each pair
on one of four pinned cores at five seconds per job. Each row below
reports per-host results. All SAT models passed original-clause checks.

| Family | Inputs | Seeds | Control solved | Trial solved |
|---|---:|---|---:|---:|
| gcp-large | 4 | 1, 2149, 2150 | 0/12 | 8/12 |
| flat100-239 | 12 | 2149 | 12/12 | 12/12 |
| flat200-479 | 12 | 2149 | 12/12 | 12/12 |

The trial solved g125.18 and g250.15 on every seed. It solved g125.17
on 2149 and 2150. Neither configuration solved g250.29. The two
machines reproduced the same outcomes, so these are repeated checks
on four development cases. The option stays off by default.

For the flat families, sort the SATLIB files by SHA-256 of the UTF-8
basename and take the first 12 per family. Sort all 28 relative paths
by family and filename. Run case index `i` on CPU `i % 4`, using
`--profile competition-packing --seed=N --binary-proof --proof FILE`
with `--no-tabu-walk` and `--tabu-walk`. Run the trial first if
`i + N + host_number` is odd, with host numbers 1 and 2. Archived
records contain the input, executable, checker and source hashes.

### School timetables with ordinary backjumps

The 24-family [Linux comparison](ENTRY.md#paired-linux-regression)
identified baseline 115 as a repeatable miss for the entry. On macOS
we held the input, profile and seed 1 fixed, ran four unpinned workers
in parallel and varied two switches. The limit was 90 seconds. All
completed models passed clause checks. The binary trace sizes below
measure output cost even on SAT inputs and timeouts.

| Extra flags on competition-auto | Seconds | Conflicts | Trace MB |
|---|---:|---:|---:|
| None | 78.37 | 1,352,919 | 1,518.1 |
| `--deep-restarts` | Timeout | — | 1,723.0 |
| `--no-chrono` | 26.39 | 483,334 | 306.7 |
| Both | 15.83 | 283,758 | 144.9 |

For the follow-up we ran the six baseline school inputs on both
Linux machines. Six pinned workers ran the control and both flags on
each input on the same CPU. The order alternated by index and reversed
between hosts. The 60-second wall budget included binary proof output.
Seeds were 2141 on ai01 and 2142 on ai02.

| Index | ai01 control | ai01 both | ai02 control | ai02 both |
|---|---:|---:|---:|---:|
| 114 | Timeout | 48.02 | Timeout | 38.45 |
| 115 | Timeout | 33.27 | Timeout | 33.05 |
| 116 | 40.22 | 54.56 | 40.19 | 46.73 |
| 117 | Timeout | Timeout | Timeout | Timeout |
| 118 | Timeout | Timeout | Timeout | Timeout |
| 119 | 49.47 | 11.03 | 45.12 | 12.03 |

Each host gained two solves while retaining both control solves. Mean
PAR-2 fell from 94.95 to 64.48 seconds on ai01 and from 94.22 to
61.71 on ai02. The paired gains include the case that motivated the
experiment. Index 116 slowed down on each machine. Both machines
reported the same conflict counts for corresponding completed runs
despite different seeds.

Two other timetables from the wide pack ran on macOS in their
original order with seed 2146, four concurrent workers and 90 seconds
per job. Both settings solved 36. Solve time fell from 45.77 to 15.53
seconds, and conflicts from 879,272 to 295,400. Neither solved 37.
These eight timetables share an encoding. Keep the switches outside
the general profile until a structural selection rule has been checked
against unrelated formulas.

Replay the archived runs from `competition/c`.

```sh
for panel in screen ai01 ai02 wide; do
    python3 -B scripts/timetable_panel.py "$panel" "benchmark_results/cdcl/timetable-$panel.json.gz"
done
```

To repeat the runs, use a fresh output path and append
`--collect INPUTS SOLVER DRAT_TRIM`, where INPUTS contains GBD-named
compressed inputs from the corresponding baseline or wide pack.

### Reuse ranking and timetables

The eight-second panel covered every fresh, final and wide entry, split
alternately across hosts at seed 1901. Mean PAR2 counts each timeout
as twice the limit. Gains and losses compare each configuration with
the default on identical inputs.

| Solver | Solved / 187 | Mean PAR2 (s) | Gains | Losses |
|---|---:|---:|---:|---:|
| Default | 76 | 9.806 | 0 | 0 |
| `--reuse-rank` | 78 | 9.682 | 2 | 0 |
| Kissat | 44 | 12.411 | 2 | 34 |

The gains were final 38 (`adv_gc`) and wide 21 (`mrpp`).
The eight SC23_Timetable inputs ran separately at 30 seconds each,
with seed 1911 on ai01 and 1912 on ai02. Host and seed effects overlap.

| Setting | Solved / 16 | Mean PAR2 (s) |
|---|---:|---:|
| Default | 0 | 60.000 |
| `--reuse-rank` | 1 | 57.711 |
| `--stable-conflicts` | 4 | 50.642 |
| `--profile timetable-search` (both) | 0 | 60.000 |
| Kissat | 2 | 55.317 |

Prefer stable conflict restarts alone when trying a timetable
specialization. They solved baseline 119 and wide 36 twice each.
Combining them with reuse ranking lost all four solves.

### Longer checks

Both Linux machines reran the two earlier misses at the original
seeds, with 45 seconds per solve. Independent conflict-limited checks
of `--row-phases --seed=1921 -c 12000 --stats` on macOS recorded 157
and 158 row updates on wide 38 and 39. The phase heuristic activated
on both inputs.

| Input | Seed | Default | Optional flag | ai01 / ai02 (s) | Kissat ai01 / ai02 (s) |
|---|---:|---|---|---|---|
| fresh 9 | 1823 | Both timed out | `--signed-rows` | 1.65 / 1.62 | 33.35 / 25.38 |
| wide 38 | 1829 | Both timed out | `--row-phases` | Both timed out | 16.23 / 13.53 |

The two gains at eight seconds ran at 45 seconds on both machines
with seed 1901 and two more seeds per machine (1931 and 1933 on ai01,
1932 and 1934 on ai02). Default and reuse ranking each solved all
12 runs. Reuse ranking reduced mean time on this selected subset
from 7.74 to 6.44 seconds. It was faster in 10 pairs, but wide 21
at seed 1931 took 14.61 seconds compared with 4.44 by default.
Treat the earlier gains as short-limit results.

### Reproduction

Each Linux job used a native GCC release build, CPU pinning on cores
0–7, rotated solver order, a wall clock limit and binary proof output.
The runner checks each completed SAT model on the original input and
each UNSAT proof with DRAT-trim outside the time limit. The archives
retain solver and output digests. To replay from `competition/c` run

```sh
for test in broad school trials repeat; do
  python3 -B scripts/structure_work.py "$test" benchmark_results/cdcl/structure-"$test"-ai0[12].jsonl.gz
done
```

To collect a new archive, supply the host number and the same
[competition inputs](../ai/results/) by pack. For example, run

```sh
python3 -B scripts/structure_work.py trials trials-ai01.jsonl.gz --host 1 \
  --collect PACK_ROOT bin/bsat DRAT_TRIM KISSAT
```

## Branching and clause reuse on three Kissat misses

Keep the competition default for mixed inputs. For another instance
like school timetable 36, try `--stable-conflicts` first. It recovered
both timed runs of that formula. [Previous tests](#deep-restarts-at-60-seconds)
also show coverage losses on other formulas.

### What changes the search?

At 60,000 conflicts on timetable 36, default restarted 515 times in
stable mode. Counting conflicts toward stable restarts cut that to 16.
Decisions fell from 6.80 million to 4.39 million, including a drop from
2.20 million to 1.05 million in stable mode. Search inspections fell
from 124.7 million to 106.6 million.

On fclqcolor 9, 46,015 of 52,685 clauses discarded during reduction had
seen recent analysis use. On Schur 38 it was 45,574 of 54,103. The new
[reuse ranking](SEARCH.md#reduction-and-garbage-collection) rewards
repeated use within the usual retention quota. It cut learned-clause
scans from 17.0 to 14.8 million on coloring, but increased them from
25.2 to 27.8 million on Schur. The compact control uses
`--reduce-increment=0 --reduce-fraction=0.25`. It cut those scans to
8.8 and 17.8 million respectively. Neither strategy solved these
formulas in the 30-second comparison.

### Coverage and controls

We chose the three misses from the [30-second comparison](#thirty-seconds-per-formula)
and included all four other formulas from their families in the same
packs. Each ran on both Linux hosts at 30 seconds with accounting off,
one pinned core per input and rotated order. The original host repeated
its original seed (1823 for coloring, 1829 otherwise). The other used
1881. Results are **runs**, two per formula. The 144-input column uses a
separate macOS test at 5,000 conflicts, seed 1889. Work and decision
counts there are millions. Lower work can coincide with fewer solves.

| Setting | Solved / 144 | Decisions | Search inspections | Family runs / 14 | PAR-2 (s) |
|---|---:|---:|---:|---:|---:|
| Default | 44 | 24.38 | 1,745 | 2 | 51.52 |
| [Decision guard](SEARCH.md#decisions-and-restarts) | 42 | 22.08 | 1,699 | 2 | 51.52 |
| Reuse ranking | 42 | 24.48 | 1,736 | 4 | 46.38 |
| Compact control | 44 | 24.39 | 1,795 | 2 | 51.53 |
| Stable conflicts | 42 | 16.08 | 1,672 | 4 | 45.04 |
| Kissat 4.0.4 | — | — | — | 6 | 40.51 |

All settings solved both runs of fclqcolor 11. Stable conflicts solved
timetable 36 in 14.79 and 14.36 seconds. Reuse ranking took 24.91 and
23.05 seconds. Kissat solved that timetable once, Schur 38 once and
fclqcolor 9 twice. Each SAT model was checked on the original formula
and each UNSAT proof with DRAT-trim, outside the wall limit.

In a [90-second macOS follow-up](../benchmark_results/cdcl/gap-long.json),
default and compact BSAT both timed out on fclqcolor 9 and Schur 38.
Kissat finished in 20.30 and 11.31 seconds respectively. Six unpinned
processes ran concurrently with binary proof output and the original
seeds, 1823 for coloring and 1829 for Schur. These times belong to a
separate machine and budget.

The 30-second recheck used all five baseline inputs that changed
outcome at the conflict cap (5, 31, 34, 69 and 131) plus timetables
114, 115 and 118. Each ran with seed 1889 on ai01 and 1892 on ai02.
All six configurations finished the first five twice. Reuse ranking
alone solved 114, in 27.63 and 26.16 seconds. Kissat solved 115 once.
Everyone timed out on 118. Reuse ranking finished 12 of 16 runs,
Kissat 11 and all other configurations 10. Host and seed effects
overlap. This targeted test supports trying `--reuse-rank` on school
timetables. It provides little evidence about general workloads.

Replay the [archives](../benchmark_results/cdcl/) from `competition/c`.

```sh
d=benchmark_results/cdcl
python3 -B scripts/search_gaps.py "$d"/gap-work.jsonl.gz
python3 -B scripts/search_gaps.py --diagnostic "$d"/gap-diag.jsonl.gz
python3 -B scripts/search_gaps.py "$d"/gap-ai0[12].jsonl.gz
python3 -B scripts/search_gaps.py --recheck "$d"/gap-recheck-ai0[12].jsonl.gz
```

For collection, replace the archive arguments with a new output path
and add `--collect PACK_ROOT SOLVER CHECKER`. Use the diagnostic build
for `--diagnostic`. For either Linux comparison also pass `--host 1`
or `--host 2` and `--kissat KISSAT`. Use the release build for timing.
The diagnostic and work runs used macOS.

## Startup pass yield and learned clause minimization

### Which passes are expensive?

On 144 baseline formulas, subsumption and vivification consumed 57.4%
of startup inspections. The table counts millions of inspections. The
unchanged column includes only formulas where **every** invocation of
that pass completed without an arena edit or a new root assignment.
Two subsumption calls on a formula contribute one combined measurement.

| Startup pass | Default | On unchanged formulas | Adaptive passes |
|---|---:|---:|---:|
| Subsumption and strengthening | 1,639 | 239 | 437 |
| Vivification | 1,230 | 128 | 807 |
| Variable elimination | 637 | 8 | 650 |
| Hyper-binary resolution | 280 | 46 | 280 |

[Adaptive passes](PREPROCESSING.md#stopping-stalled-passes) stopped
subsumption 70 times and vivification 34 times across 58 inputs.
Startup work fell 32.2%. The policy can miss useful late edits. For
example, startup subsumption retired 2.50 million records, down from
3.32 million. An unchanged formula can still have new phase hints or a
matrix for search. The counters alone cannot establish the value of a
pass.

### What does minimization save?

At 5,000 conflicts, default first-UIP analysis produced 39.18 million
literals. Block shrinking removed 10.40 million in 88.45 million checks.
Recursive minimization removed 2.40 million in 103.68 million checks.
Binary resolution removed just 11,675 in 2.78 million watch visits.
Disabling it traded one Ferry solve for another and increased search
work. Disabling shrinking gained MRPP 69 at this cap but left 38.67
million literals, up from 26.36 million.

[Level minimization](SEARCH.md#learning-and-backtracking) skipped
3.90 million calls to the redundancy check on 120 formulas. Recursive
inspections fell 19.8% to 83.17 million. The saved budget can change the search. The
solver reached its minimization budget 2,894 times, down from 3,259.
Total solver inspections increased 0.3% for this option alone.

| BSAT setting | Solved / 144 | Startup | Search | Total | Minimization |
|---|---:|---:|---:|---:|---:|
| Default | 42 | 4,995 | 1,783 | 7,140 | 195 |
| Adaptive passes | 42 | 3,388 | 1,778 | 5,544 | 187 |
| No shrinking | 43 | 4,995 | 1,788 | 7,164 | 147 |
| No binary minimization | 42 | 4,995 | 1,856 | 7,205 | 177 |
| Level minimization | 42 | 4,995 | 1,817 | 7,161 | 170 |
| Both new options | 42 | 3,388 | 1,738 | 5,505 | 164 |

Counts are millions. Total includes periodic work. Minimization has
its own inspection counter outside that total. These macOS runs used
seed 1801, six workers and accounting enabled. A conflict cap disables
the CLI shortcuts. Use the wall-clock comparison below for coverage.

### Thirty seconds per formula

Each panel uses the first formula per family in manifest order. The
38 formulas from fresh and final use seed 1823. The separate 23 from
wide use seed 1829. These are historical inputs outside the development
set above. Each formula ran on one core on one of two Linux hosts,
with eight pinned workers per host, rotated order, GCC 15.2 native
builds, accounting off and Kissat 4.0.4. Model and DRAT verification
ran outside the wall limit. PAR-2 is mean time with each timeout
charged 60 seconds.

| Setting | Fresh and final solved / 38 | PAR-2 (s) | Wide solved / 23 | PAR-2 (s) |
|---|---:|---:|---:|---:|
| BSAT default | 18 | 32.146 | 13 | 27.257 |
| Adaptive passes | 18 | 32.110 | — | — |
| No shrinking | 18 | 32.136 | — | — |
| No binary minimization | 18 | 32.169 | — | — |
| Level minimization | — | — | 13 | 27.260 |
| Both new options | — | — | 13 | 27.296 |
| Kissat | 14 | 39.934 | 13 | 29.279 |

On fresh and final all four BSAT settings solved the same 18 inputs.
Default finished 12 without a conflict, including all five BSAT-only
solves (rphp, tseitingrid, lightsout, php_sudoku and clqcl). Kissat
alone solved fclqcolor. The coverage lead comes from formulas that
BSAT could finish before conflict analysis.

On wide, BSAT and Kissat tied at 13. BSAT alone solved mchess and
tseitingrid, both without conflicts. Kissat alone solved SC23_Timetable
and Schur. Level minimization alone and with adaptive passes preserved
the default solve set.

Across the two panels all seven BSAT-only solves had zero conflicts.
This leaves little evidence that conflict-driven search is ahead.

Keep both switches off by default. These two panels use one seed each
and different BSAT builds. Small time differences on a single run
are weak evidence for changing the competition profile.

Replay the [measurements](../benchmark_results/cdcl/) from `competition/c`.

```sh
d=benchmark_results/cdcl
python3 -B scripts/pass_work.py "$d"/pass-work-mac.jsonl.gz
python3 -B scripts/pass_work.py "$d"/pass-ai0[12].jsonl.gz
python3 -B scripts/pass_work.py --wide "$d"/pass-wide-ai0[12].jsonl.gz
```

To collect a new archive, replace the input paths with one unused
output path and add `--collect PACK_ROOT bin/bsat CHECKER`. Put the
hashed inputs under their manifest group names inside PACK_ROOT. For
timed panels add `--kissat KISSAT --shard 0` on the first host and
`--kissat KISSAT --shard 1` on the second. Use `--wide` for both
shards of the wide panel. The 38-input run used 3914cad. The work
and wide runs used the solver sources in 8879638.

## Search policies on 141 separate inputs

Keep the competition default for mixed inputs. The following switches
are independent and off by default. Combined enables all four.

- [`--lean-startup`](PREPROCESSING.md#smaller-initial-passes-on-large-formulas)
  reduces the initial simplification budget on large clause sets.
- [`--adaptive-restarts`](SEARCH.md#decisions-and-restarts) releases a
  protected deep trail early if recent learned clauses have worse LBD.
- [`--uip-bonus`](SEARCH.md#decisions-and-restarts) gives extra VSIDS
  credit to the asserting variable of a short low-LBD clause.
- `--conflict-retention` protects a short learned conflict clause for
  one reduction. See the [retention rules](SEARCH.md#reduction-and-garbage-collection).

### Work at 5,000 conflicts

On 144 baseline inputs at seed 1710, lean startup cut startup ticks
by 56.9% and total inspections by 39.9%. Search itself did slightly
more work and Sokoban 131 missed the cutoff. Adaptive restarts cut
decisions by 20.3% and search work by 2.6% without changing coverage.
The Mac runs used six unpinned workers. Work is summed in millions of
ticks. Total includes periodic simplification.

| Setting | Solved | Startup | Search | Total |
|---|---:|---:|---:|---:|
| Default | 42 | 4,996 | 1,726 | 7,082 |
| Lean startup | 41 | 2,153 | 1,749 | 4,254 |
| Adaptive restarts | 42 | 4,996 | 1,680 | 7,036 |
| UIP bonus | 42 | 4,996 | 1,756 | 7,111 |
| Conflict retention | 41 | 4,996 | 1,761 | 7,117 |
| Combined | 41 | 2,153 | 1,716 | 4,237 |

### Six seconds per input

The 69 fresh and 72 final inputs share no GBD identifiers with the
144 baseline or 46 wide formulas. We used these historical packs as
a separate test for this change. Each formula ran on one pinned
Linux core with mode order rotated by index. The two hosts split
the formulas by alternating index in the concatenated list. Seed 1711
ran once per input and setting. PAR-2 charges 12 seconds per timeout.

| Setting | Solved / 141 | SAT | UNSAT | PAR-2 (s) | Conflicts on 54 common solves |
|---|---:|---:|---:|---:|---:|
| Default | 55 | 25 | 30 | 7.594 | 916,415 |
| Lean startup | 55 | 25 | 30 | 7.595 | 920,696 |
| Adaptive restarts | 55 | 25 | 30 | 7.594 | 916,415 |
| UIP bonus | 57 | 26 | 31 | 7.492 | 973,395 |
| Conflict retention | 57 | 26 | 31 | 7.479 | 911,986 |
| Combined | 56 | 26 | 30 | 7.540 | 983,951 |
| Kissat 4.0.4 | 26 | 22 | 4 | 9.844 | — |

The last column counts only the 54 inputs all six BSAT settings solved.
Retention used 0.5% fewer conflicts on those. Including the additional
case finished by both default and retention, retention used 1.6% more
conflicts (1,200,407 vs 1,181,569). UIP used 5.2% more on that same
55-case comparison. Neither consistently reduced conflicts.

UIP and retention both gained final 25. UIP also gained final 65,
and retention gained fresh 26. Neither lost a default solve. Combined
gained 25 and 65 but missed final 38, which default solved in 5.76 s.
Default finished 31 cases with zero conflicts. It solved 30 inputs
Kissat missed and lost final 65 to Kissat. The short deadline and
family mix make this a poor predictor of a full competition ranking.

### Four more seeds on the cases that changed coverage

The two extra solves for UIP and retention did not hold up. On these
four selected inputs, default solved 11 of 16 runs, both individual
options solved eight each, and the combination solved six. Lean startup
and adaptive restarts finished exactly the same runs as default.

| Input | Default | UIP bonus | Retention | Combined | Kissat |
|---|---:|---:|---:|---:|---:|
| Fresh 26, J30 | 3 | 2 | 2 | 1 | 0 |
| Final 25, mexam | 4 | 4 | 3 | 4 | 0 |
| Final 38, adv_gc | 0 | 0 | 1 | 1 | 0 |
| Final 65, argumentation | 4 | 2 | 2 | 0 | 3 |

Each entry counts verified solves in four attempts at six seconds.
Seeds 1721–1722 ran on ai01 and 1723–1724 on ai02. Both seeds on a
host ran concurrently on separate cores. The selection used the first
comparison, so this measures repeatability only on those cases.

### Replaying the policy comparisons

The [runner](../scripts/search_policies.py) checks input digests during
collection and validates completed models and UNSAT proofs outside
the solver time. The main Linux screen used `6d78c1c`. The capped runs
and follow-up used `776aad0`, which includes the retention counter repair
and an earlier emission of root units in proof output. Replaying all
864 capped runs preserved search counters, answers and model output.
Use these commands from `competition/c`.

```sh
dir=benchmark_results/cdcl
python3 -B scripts/search_policies.py "$dir/search-work-mac.jsonl.gz"
python3 -B scripts/search_policies.py --timed "$dir"/search-timed-ai0?.jsonl.gz
python3 -B scripts/search_policies.py --repeat "$dir"/search-repeat-ai0?.jsonl.gz
```

To collect, use a new archive path and append
`--collect "$INPUTS" bin/bsat "$CHECKER"`. INPUTS holds the baseline,
fresh and final directories. For timed or repeat runs add
`--kissat "$KISSAT" --shard 0` on ai01 and use shard 1 on ai02.
Each uses CPUs 0–7 and writes its own archive. Replay both together.

## Delaying restarts on deep trails

The optional [`--deep-restarts`](SEARCH.md#decisions-and-restarts)
guard targets repeated decisions on long trails. On Grid 47, 433 of 474
stable restarts in a diagnostic run (seed 601, 5,000 conflicts) occurred
without an intervening conflict.
The guard gives a deep trail longer to produce conflicts before restarting.
It can also keep an unproductive branch alive.

The first comparison capped each run at 5,000 conflicts. The changes
below compare aggregate counts against default BSAT on the same inputs
and seed. The last column includes startup and periodic work.

| Pack and host | Seed | Solved, default / deep / stable conflicts | Deep decisions | Deep literal inspections |
|---|---:|---:|---:|---:|
| Baseline, ai01 | 1601 | 44 / 44 / 43 of 144 | −33.85% | −0.32% |
| Baseline, ai02 | 1602 | 42 / 42 / 42 of 144 | −33.80% | −0.50% |
| Baseline, Mac | 1601 | 42 / 42 / 43 of 144 | −34.80% | −0.79% |
| Wide, Mac | 1621 | 13 / 13 / 13 of 46 | −42.50% | −0.58% |

On each baseline run the guard activated on the same 26 formulas.
It activated on 10 of the 46 disjoint wide inputs. Both default and deep
left every affected case open at the cap. On every other input, deep and
default matched on counters, proof bytes and model output. A lower decision
count alone says little about solve time.

The Mac runs [separate the work](BENCHMARKING.md#interpret-diagnostics).
Startup consumed 70.3% of baseline ticks. Excluding startup and periodic
simplification, search work fell 2.7% on baseline and 2.1% on wide.
For school timetables alone it fell 28.9% and 27.3%, respectively.
The one wide MRPP input that triggered the guard used 50.3% more
search work. Keep the competition default for mixed workloads.

### Deep restarts at 60 seconds

Each entry reports solved runs and mean PAR-2 in seconds, charging
120 seconds per timeout. The baseline comparison selected three
families with delayed restarts (Grid, MRPP and school timetables).
The wide comparison included both inputs per family in that pack, regardless
of whether the guard activated. These are small, targeted comparisons.
Each seed ran on one host, so host and seed effects are confounded.

| Pack, host, seed | Inputs | Default | Deep | Stable conflicts | Kissat 4.0.4 |
|---|---:|---:|---:|---:|---:|
| Baseline, ai01, 1611 | 11 | 7 / 57.97 | 8 / 48.21 | 6 / 59.58 | 7 / 55.79 |
| Baseline, ai02, 1612 | 11 | 7 / 55.84 | 9 / 38.78 | 6 / 59.80 | 8 / 41.62 |
| Wide, Mac, 1623 | 6 | 5 / 28.75 | 4 / 41.87 | 4 / 42.14 | 4 / 41.37 |

Deep solved timetable 114 on both hosts (17.24 and 13.15 seconds)
and 115 on ai02 (57.51 seconds). Default timed out on all three runs.
Deep retained all 14 default solves across the two baseline runs.
On wide timetable 36, only default finished (44.65 seconds). On wide
MRPP 21, deep took 5.82 seconds against 2.17 for default. Fewer early
decisions did not consistently improve coverage.

Kissat solved baseline timetable 118 on ai01 where all BSAT modes
timed out. It finished Grid 47 in under three seconds on both hosts,
against 11–13 seconds for deep. These results support testing the
guard as a separate option. They do not establish an overall lead.

Both Linux hosts repeated the full sequence on CPU 3 (47 and 117)
after the first proof-checking allowance expired on Grid 47. Only
the repeat counts. Raising the checker allowance to 1,200 seconds
left the 60-second solver limit unchanged. Other workers had finished
by the repeat. No work counters are available for timed-out runs.

### Reproducing the restart comparisons

Replay the [archived measurements](../benchmark_results/cdcl/) from
`competition/c`. Collection uses six workers, pins each input to one
CPU on Linux (1–6) and rotates mode order by input and seed parity.
Linux runs used BSAT at `1d1b976`. Mac runs used `2a597b9` to split the
work and ran unpinned. The collector checks the compressed input hashes,
validates SAT assignments against the original clauses and checks finished
UNSAT proofs with DRAT-trim outside solver timing. An unfinished proof
prefix can show that two runs agreed up to the cutoff.

```sh
dir=benchmark_results/cdcl
for host in ai01 ai02 mac; do
  python3 -B scripts/restart_work.py "$dir/restart-work-$host.csv.gz"
done
python3 -B scripts/restart_work.py --group wide "$dir/restart-work-wide-mac.csv.gz"
for host in ai01 ai02; do
  python3 -B scripts/restart_work.py --timed "$dir/restart-timed-$host.csv.gz"
done
python3 -B scripts/restart_work.py --timed --group wide "$dir/restart-timed-wide-mac.csv.gz"

# Collect a new archive from the baseline or wide pack in INPUTS.
python3 -B scripts/restart_work.py new.csv.gz --seed 1601 --collect "$INPUTS" bin/bsat "$CHECKER"
python3 -B scripts/restart_work.py new-timed.csv.gz --timed --seed 1611 \
  --collect "$INPUTS" bin/bsat "$CHECKER" --kissat "$KISSAT"
```

## Restart and rounding screen

The [10-second screen](../ai/results/study-switch.jsonl.gz) used 18
historical formulas at seeds 733 and 739. For each formula and seed the
five modes ran in shuffled order on one pinned core. PAR-2 is the mean
wall time with each timeout charged twice the limit. A gain means the
candidate solved a run default missed. A loss means the reverse.

| Mode | Solved / 36 | Gains | Losses | PAR-2 (s) |
|---|---:|---:|---:|---:|
| Default | 20 | 0 | 0 | 10.5652 |
| Stable conflicts | 19 | 2 | 3 | 10.8779 |
| Diversify | 18 | 0 | 2 | 11.2745 |
| Fused rounding | 17 | 0 | 3 | 11.5935 |
| Fused-stable | 16 | 0 | 4 | 11.9809 |

Diversification intervened on 13 of its 18 completed runs. Only
`--stable-conflicts` recovered any misses. It gained cases 36 and 70
but lost case 36 on the other seed as well as 49 and 71. We selected
that switch as the fixed alternative alongside the adaptive policy for
the independent 60-second comparison. None justified changing the default.

## Packing with VSIDS

The [follow-up](../ai/results/study-tiles.jsonl.gz) used the same two
block puzzles and host rotation as the [first comparison](#block-puzzle-proofs),
with seeds 743 and 751 and 150 seconds per solver. We chose the settings
on these puzzles using seed 641. The four runs test repeatability on two
known formulas. They give limited evidence about other packing problems.

| Mode | Mean solve (s) | Total conflicts | Total proof MiB | Total check (s) |
|---|---:|---:|---:|---:|
| Default | 52.92 | 6,662,828 | 1,366.74 | 182.31 |
| Packing-static | 32.28 | 4,543,536 | 842.31 | 117.21 |
| Packing-vsids | 8.64 | 1,535,862 | 85.90 | 32.84 |
| Kissat | 2.92 | 396,712 | 84.83 | 41.02 |

All 16 UNSAT proofs verified. Packing-vsids cut mean solve time by 73.2%
relative to packing-static. Its proof volume came within 1.3% of Kissat's.
Kissat still finished 2.96 times faster on average. BSAT encountered
3.87 times as many conflicts and performed 1.83 times as many propagations.

### Which settings helped?

In a [separate arm64 macOS check](../benchmark_results/cdcl/packing-settings.csv)
we restored one setting at a time. Each row used `--profile packing-vsids
--seed=743 --stats --binary-proof --proof FILE` on the same two baseline
inputs with a 120-second limit. DRAT-trim verified all eight proofs.

| Override | Puzzle 6 conflicts | Puzzle 9 conflicts | Combined decisions |
|---|---:|---:|---:|
| None | 356,795 | 411,136 | 1,125,168 |
| `--alternating` | 1,348,937 | 2,397,567 | 6,573,732 |
| `--phase-saving` | 591,679 | 473,782 | 9,394,969 |
| `--var-decay=.95` | 759,485 | 2,384,088 | 3,663,929 |

Restoring alternation cost the most conflicts. Phase saving increased
decisions more than eightfold. These effects depend on the other two
settings. At 20,000 conflicts the named profile also produced identical
proof prefixes to the explicit switches on both inputs. Restoring all
three settings reproduced the packing-static prefixes.

### Other block puzzles

On the [remaining four baseline puzzles](../benchmark_results/cdcl/packing-transfer.csv)
the new profile recovered one SAT and one UNSAT result. Kissat solved
all four. The table gives wall seconds including proof generation.
We used arm64 macOS, a 60-second limit and seed 757. Each input had
one worker running the three modes sequentially in the shuffled order
from [study.py](../ai/study.py). The four workers ran concurrently
without core pinning. The [trial runner](../ai/general_eval.py) checked
each model and proof independently. These results are separate from
the pinned Linux comparison.

| Index | Puzzle | Result | Default | Packing-vsids | Kissat 4.0.4 |
|---:|---|---|---:|---:|---:|
| 7 | 5×12 s6 free3 | UNSAT | Timeout | 32.92 | 7.25 |
| 8 | 7×10 s10 free4 | UNSAT | Timeout | Timeout | 10.24 |
| 10 | 9×9 s1 free8 | SAT | Timeout | Timeout | 19.73 |
| 11 | 9×9 s8 free7 | SAT | Timeout | 0.19 | 1.76 |

The [second placement order](#second-placement-order) recovered case 10.
Case 8 remains a gap in proof search.

## Independent 60-second comparison

The [wide panel](../ai/results/study-wide.json) has two historical
inputs per family across 23 families. Their digests are disjoint from
the baseline, fresh, final and focus panels. We excluded block puzzles
because they had already informed the packing work. Each formula ran
with seed 757 in shuffled mode order on one pinned core. The limit
included proof generation. Models and proofs were checked separately.
Each timeout contributes 120 seconds to mean PAR-2.

| Mode | Solved / 46 | SAT | UNSAT | PAR-2 (s) |
|---|---:|---:|---:|---:|
| BSAT default | 24 | 15 | 9 | 59.36 |
| BSAT diversify | 24 | 15 | 9 | 58.84 |
| BSAT stable conflicts | 25 | 16 | 9 | 56.56 |
| Kissat | 20 | 14 | 6 | 69.22 |

Default and Kissat solved 19 in common. Default was faster on 10 of
those 19. Its five exclusive solves were FRB 10, mchess 18 and 19,
and tseitingrid 42 and 43. Kissat alone solved pcmax 22 in 27.90 s.
Neither finished the other 21. The numbers here are wide panel indices.

`--stable-conflicts` retained all default solves and added timetable 36
in 13.63 s. It was faster than Kissat on 9 of the 19 shared solves.
Diversify triggered stall restarts on eight completed runs and solved
the same formulas as default. None of these policies recovered pcmax 22.

### What accounts for the lead?

All three BSAT modes proved both mchess and both tseitingrid instances
UNSAT in under 0.03 seconds each with zero decisions and zero search
conflicts. In a separate arm64 macOS check on the same inputs, use
`--seed=757 --stats --binary-proof --proof FILE` with a four-second
wall limit. Default produced four verified proofs. With `--no-matching`
both mchess inputs timed out. With `--no-gauss` both tseitingrid inputs
timed out while both mchess inputs still produced verified proofs.

As a sensitivity check, removing those two families after seeing the
results leaves default and Kissat tied at 20 of 42. Stable conflicts
solved 21. The original panel used only one seed and equal family
weights. The [short screen](#restart-and-rounding-screen) had three
losses with stable conflicts, so keep it optional. The next sections
cover the repeated panel and [PCMAX 22](#pcmax-scheduling).

Replay the [checked records](../ai/results/study-wide.jsonl.gz) with
`python3 -B ai/study_report.py wide`. The [protocol](../ai/STUDY.md#conventional-search-comparisons)
covers all three panels and the archive audit.

## Three-seed comparison

The [repeat](../ai/results/study-recheck.jsonl.gz) kept the original
46 inputs, 60-second wall limit and four solver configurations. It
added 368 checked trials on the same Linux hosts. On each host the
BSAT binary matched the original build digest. Kissat and DRAT-trim
were rebuilt from the same pinned sources. Their whole-file hashes
differed, but their executable `.text` sections matched on each host.

| Mode | Seed 757 | Seed 761 | Seed 769 | Solved / 138 | Mean PAR-2 (s) | Formulas solved at least once / 46 | Solved on every seed / 46 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Default | 24 | 24 | 26 | 74 | 57.71 | 26 | 24 |
| Diversify | 24 | 25 | 25 | 74 | 57.74 | 26 | 24 |
| Stable conflicts | 25 | 24 | 25 | 74 | 57.26 | 25 | 24 |
| Kissat | 20 | 19 | 23 | 62 | 68.38 | 23 | 19 |

Default and Kissat solved 58 runs in common. Default finished faster
on 30 of those, Kissat on 28. Default alone solved 16, Kissat alone
solved four and neither solved 60. The default PAR-2 reduction was
15.61%. Repeating the original sensitivity check without mchess and
tseitingrid leaves all four configurations at 62 of 126 runs. Default
and Kissat then averaged 63.20 and 63.47 seconds of PAR-2 respectively.

The stable restart switch recovered timetable 36 on every seed, at the
cost of one run each on 10, 17 and 45. Diversify gained and lost two
runs each. Keep both optional. These are repeated observations of 46
historical inputs from 23 families. They do not predict a competition
ranking. Run `python3 -B ai/study_report.py seeds` to replay.

## PCMAX scheduling

The [local comparison](../benchmark_results/cdcl/pcmax.csv) revisited
wide case 22, the UNSAT instance solved only by Kissat on seed 757.
The existing `--factor` pass replaces repeated groups of literals with
fresh variables. At a diagnostic cap of 20,000 conflicts on seed 757
it introduced 477 variables, added 4,541 clauses and deleted 7,431.
Explicit factoring also changes which other simplifications run, so this
comparison measures the whole configuration.

| Seed | Default | Factored | Kissat | Factored conflicts | Kissat conflicts |
|---:|---:|---:|---:|---:|---:|
| 757 | Timeout | 28.30 s | 26.19 s | 1,268,248 | 1,547,665 |
| 773 | Timeout | 21.31 s | 28.59 s | 1,170,669 | 1,843,052 |

The 60-second runs used arm64 macOS with up to three concurrent workers.
All four UNSAT proofs verified. We selected factoring after a short
screen on case 22. At 15 seconds on seed 773 both BSAT configurations
timed out on wide 23 and baseline 72–77. Those cases give no evidence
for a general scheduling speedup. Use `--profile factored` or `--factor`.
Explicit `--no-factor` takes precedence.

## Square cover on Battleship

We repeated the UNSAT Battleship miss from the mixed comparison
(`wide` index 0) in the original order and with three permutations of
variables, literals and clauses. With `--profile competition-auto`,
build `8b4447e` timed out on all four at four seconds. After group
repair failed, [square covers](PREPROCESSING.md#disjoint-square-covers)
added 6,655 checked exclusions in each run. All four finished with zero
search conflicts in 7–12 ms, including binary proof output. The proofs
were 692–698 kB each and DRAT-trim took 0.78–2.39 seconds per check.
These are four orders of one development instance.

Replay with `python3 -B scripts/grid_work.py benchmark_results/cdcl/cover-squares.jsonl.gz --cover`.
To collect, use a new archive and append
`--collect ROOT BEFORE AFTER DRAT_TRIM` with the wide pack under ROOT.
The macOS run used four workers, solver seed 2082 and the permutations
below.

## Recovering packing layouts

On 13 development puzzles, the automatic profile with grid recovery
solved the same five in the original order and in each of three
permutations. The previous build (`f0185a2`) solved four, zero, one
and one respectively. That is 20 versus 6 runs at two seconds. All
20 new solves came from placement, including one puzzle that previously
timed out in every order. These are repeated measurements on 13 puzzles.
The [layout check](PREPROCESSING.md#automatic-competition-profile)
leaves the standalone sweep unchanged.

Replay with `python3 -B scripts/grid_work.py benchmark_results/cdcl/packing-grid.jsonl.gz`.
To collect, use a new archive path and append
`--collect ROOT BEFORE GRID DRAT_TRIM` with the focus pack under ROOT.
The macOS run used four workers, solver seed 2084 and permutation
seeds 7080, 8080 and 9080 plus each input index. We alternated which
build ran first and checked models against the exact input order.

## Automatic placement with two search settings

The [packaged entry](ENTRY.md#paired-linux-regression) missed the 5×12
block puzzle on both Linux machines. We compared two settings of the
same executable after that result. Both use `--profile competition-auto`,
including its grid recovery. The control keeps the regular search after
placement fails. The trial adds the fallbacks from `packing-vsids` using
`--no-inprocess --no-alternating --no-phase-saving --var-decay=.70 --equiv --equiv-budget=20000000`.
We tested the switches together. This experiment cannot determine which
one caused a change.

Each worker ran both settings on one formula in succession, alternating
the order by index. Timing included binary proof generation and
`--stats`. The runner verified every model against the input used by
that job and checked every UNSAT proof with DRAT-trim outside the
timer. Reordering shuffles variables, clauses and literals without
changing signs. The permutation seed adds the input index to the value
shown below. Zero denotes the original order.

### Six baseline puzzles at 60 seconds

| Host | Solver seed | Permutation | Control solves | Trial solves | Control PAR-2 (s) | Trial PAR-2 (s) |
|---|---:|---:|---:|---:|---:|---:|
| macOS | 1 | 0 | 4 | 5 | 53.885 | 27.456 |
| macOS | 1 | 10080 | 3 | 5 | 69.754 | 28.451 |
| ai01 | 2135 | 0 | 4 | 5 | 57.675 | 29.877 |
| ai02 | 2135 | 10080 | 2 | 5 | 80.264 | 29.521 |

The trial solved puzzles 6, 7, 9, 10 and 11 in all four runs.
Neither setting finished puzzle 8. The trial gained seven solves
without losing any on this panel. These are repeated runs of six
formulas. The Linux machines ran different orders, so compare the
two settings within each row. On ai01 the checked proof for puzzle
6 fell from 349.80 to 16.64 MB and that for 9 from 373.32 to 28.40 MB.
Puzzle 7 still took 42.85 seconds on ai01, well above the reference
solver's 10.74 seconds in the separate mixed panel.

Replay the results from `competition/c` with the following commands.

```sh
for result in benchmark_results/cdcl/packing-fallback*.json.gz; do
    python3 -B scripts/packing_fallback.py "$result"
done
```

To collect a new baseline panel, use a fresh archive name and append
`--collect BASELINE_DIR SOLVER DRAT_TRIM --seed 2135`. Add
`--permutation 10080` to test the shuffled order. The Mac used six
unpinned workers. The Linux runs restricted six workers and their
children to CPUs 0–5.

### Thirteen other packing formulas at 30 seconds

The [focus pack](../ai/results/study-focus.json) contains 13 packing
formulas with distinct compressed input hashes from the baseline six.
These are also development cases. Both hosts ran seed 2136 with seven
workers restricted to CPUs 0–6. Profile inspection on macOS confirmed
that all 19 formulas in both orders selected grid placement with either
setting.

| Host | Permutation | Control solves | Trial solves | Control PAR-2 (s) | Trial PAR-2 (s) |
|---|---:|---:|---:|---:|---:|
| ai01 | 0 | 5 | 8 | 36.998 | 26.514 |
| ai02 | 11080 | 5 | 8 | 37.054 | 26.027 |

Both settings solved the same five SAT inputs. The trial added checked
UNSAT results on indices 3, 9 and 12 in each order. Both settings missed
0, 1, 2, 5 and 6. For collection, use `--group focus --seed 2136` and
point the input directory at the named files from the focus pack.
These trials used the explicit switches on the packaged binary. They
do not test a new release or measure other families.

## Second placement order

`--profile packing-sweep` tries larger pieces first. Among equally large
placements, it tries ascending cell masks, then descending masks, then
a seeded shuffle. These searches receive 40%, 40% and 20% of the same
100 million candidate visits. A completed search can stop early.
The solver checks each proposed model against the original input.
Only the ordinary proof-producing fallback can establish UNSAT.

In the [macOS comparison](../benchmark_results/cdcl/packing-search.csv),
the second order recovered baseline puzzle 10 on seeds 757 and 773
in 0.48 and 0.50 seconds. Puzzle 11 took 0.26 and 0.27 seconds. Both
seeds found the same search path on each input, with no CDCL decisions.
The earlier packing-vsids run timed out on 10 at 60 seconds.

On UNSAT puzzle 8 the placement search exhausted its choices after
42,930 nodes. The following 140-second runs used seed 757. DRAT-trim
verified the proofs separately.

| Override to packing-sweep | Solve (s) | Conflicts | Proof MiB |
|---|---:|---:|---:|
| None | 91.11 | 2,850,815 | 173.8 |
| `--var-decay=.9` | 80.86 | 3,217,527 | 232.0 |
| `--no-restarts` | 111.37 | 4,032,304 | 442.0 |
| `--var-decay=.8 --no-restarts` | 107.20 | 4,208,516 | 452.5 |

The higher decay reduced wall time on this run but increased conflict
count, proof size and verification time. Keep 0.70 in the profile.
The two different time limits in the CSV cover separate batches of
candidate settings. Each batch ran concurrently on unpinned cores.

## Automatic specialist selection

Run `bin/bsat --profile specialists --stats input.cnf`. The `c route`
line records the choice. The [classifier](../src/profiles.c) scans
clause widths and signs. It uses no filename, label or trained model.

* Uniform positive rows, many pairwise exclusions and links between
  choices suggest packing-sweep.
* Uniform positive rows with only negative binary exclusions suggest
  group-cover. The model finder checks the column structure.
* Units, binary exclusions, positive rows, matching counts of the two
  mixed-sign ternary forms and many negative triples suggest factored.
* Sparse formulas with only units, binaries and four-literal clauses can
  select [pair-resolution](PREPROCESSING.md#binary-alternatives).
  All three widths must occur. At least one four-literal clause must have
  a negative literal. The total number of four-literal clauses must be
  at least four times the number of binary clauses.
  The total must fit 400,000 clauses and three clauses per variable.
  Explicit decision and conflict limits or retained learning skip this route.
* Other inputs keep the default. The scan also skips LRAT, disabled
  preprocessing, inputs above 250,000 variables or 10 million literal
  and separator entries, and clauses wider than 128.

The original selector had three specialized choices. The later
pair-resolution rule changed five of 190 selections on the baseline and
wide packs. It selected baseline 43, 44 and 47 plus wide 12 and 13.
All five ran without search conflicts on macOS. With seed 863, DRAT-trim
verified each of the ten proofs from automatic and explicit selection.
The two modes gave [identical proof digests](../benchmark_results/cdcl/pair-routes.json)
on each input. Both wide cases belong to the same family as the
development cases. To reproduce this check, run
`python3 -B ai/check_pair_routes.py "$BSAT_DATA_DIR" bin/bsat /path/to/drat-trim`
with the baseline and wide packs present.

The [local evaluation](../benchmark_results/cdcl/specialists.json)
used seed 787, six seconds per mode and shuffled order. All 82 input
digests differ from the baseline and wide panels. All conclusive
results passed model or proof checks. We used five concurrent workers
for the selector and four for the separate packing control.

| Inputs | Default solved | Specialists solved | Default PAR-2 | Specialists PAR-2 |
|---|---:|---:|---:|---:|
| 69 mixed | 29 | 29 | 7.033 | 7.027 |
| 13 packing | 0 | 4 | 12.000 | 8.378 |

On mixed inputs the selector kept default 60 times, chose group-cover
six times and factored three times. The solved sets were identical.
It selected packing-sweep for all 13 packing inputs. Direct runs on
those inputs solved three with packing-vsids and four with packing-sweep.
The additional success was focus index 8. Keep selection opt-in.

### Targeted Linux check

We ran [24 additional trials](../ai/results/study-picks.jsonl.gz) on
all six wide inputs where the original selector changed settings, using new
seeds 797 and 809 and a 60-second limit. The two modes shared a pinned
core per formula and seed. Each host ran one seed of each formula.

| Family and wide indices | Choice | Default solved | Specialists solved |
|---|---|---:|---:|
| Battleship 0, 1 | group-cover | 4/4 | 4/4 |
| FRB 10, 11 | group-cover | 1/4 | 1/4 |
| PCMAX 22, 23 | factored | 0/4 | 2/4 |
| Total | | 5/12 | 7/12 |

Both gains were on development case 22. The selector produced verified
UNSAT proofs in 33.17 seconds on ai01 and 28.98 seconds on ai02.
Each run introduced 477 factoring variables. The remaining outcomes
matched. Mean PAR-2 fell from 74.34 to 59.57 seconds on this targeted
subset. Its selection and seeds differ from the three-seed comparison,
so keep the scores separate.

Replay the Linux check with `python3 -B ai/study_report.py picks`.
Replay the local panel with `python3 -B ai/specialists.py benchmark_results/cdcl/specialists.json`.
To repeat the runs, pass the fresh directory, focus directory, solver,
DRAT-trim executable and a new output path to the same script. For local
PCMAX and packing diagnostics, use the [trial runner](../ai/general_eval.py)
with the manifest indices, seeds, profiles and wall limits recorded
in each CSV. The `factor` label means `--profile default --factor`.

## Conflict priorities and restart averages

Keep the default numeric activity bumps for variables found by following
reasons after conflict minimization. Previously these variables were also
queued after the conflict batch had been consumed. The next conflict
cleared the pending count before the queue could use them. The default
now skips this redundant work. The two experimental settings change only
these extra bumps. Regular conflict variables keep their usual updates.

On [18 historical inputs](../ai/results/study-reasons.jsonl.gz), each
solver had 15 seconds per run with seeds 821 and 823. Formula coverage
counts each input solved on either seed once. PAR-2 charges twice the
limit per timeout. Lower is better.

| Mode | Solved runs | Formula coverage | Mean PAR-2 (s) |
|---|---:|---:|---:|
| Default | 24/36 | 13/18 | 12.71 |
| Kissat | 23/36 | 14/18 | 13.75 |
| `--reason-bump=off` | 22/36 | 13/18 | 14.29 |
| `--reason-bump=both` | 20/36 | 12/18 | 15.33 |

Default won 13 of the 20 joint finishes. Four runs finished only with
BSAT and three only with Kissat. The estimated PAR-2 saving of 7.55%
had a bootstrap interval of −6.04% to 20.50%. The lead is uncertain.
On Grid 47, Kissat used 46–51 thousand conflicts while BSAT needed
1.50–1.81 million. On FRB 36 BSAT used fewer conflicts on both seeds.

The [restart comparison](../ai/results/study-averages.jsonl.gz) used
nine selected wide inputs, seeds 839 and 853 and a 30-second limit.
`--profile focused-averages` updates the LBD and trail averages for
Glucose restarts only in focused search. Stable restarts still use their
own countdown. Disabling alternation or restarts, or selecting Luby
restarts, disables the profile's intervention.

| Mode | Solved runs | Mean PAR-2 (s) |
|---|---:|---:|
| Default | 10/18 | 34.56 |
| Focused averages | 9/18 | 35.87 |
| `--stable-conflicts` | 10/18 | 33.79 |
| Both | 8/18 | 38.14 |

Stable conflict counting gained three runs and lost three. Excluding
stable samples lost both runs on FRB 10 and gained only one on case 16.
Keep the mixed averages for general use.

Replay with `python3 -B ai/study_report.py reasons` or substitute
`averages`. To rerun, use `ai/host ai01 study-reasons` and repeat on ai02.
Use `study-averages` for the second comparison. The managed hosts use
the baseline and wide packs respectively for these studies.

## Sorting the focused queue

BSAT sorts a conflict batch by its previous queue order before moving
the variables to the front. Insertion sort now handles batches of up to
64 variables. Larger batches use heapsort. Both methods give the same
order. The change affects the implementation of the queue only.

The [Linux timing archive](../benchmark_results/cdcl/vmtf.json.gz)
contains 720 runs. We compared cutoffs 16 and 64 on the same core, shuffled
their order within each of three repeats, and stopped at a solution or
30,000 conflicts. The table shows the geometric mean reduction in median
process CPU time per input. Negative values indicate a slowdown.

| Pack | Host and seed | All inputs | Only inputs reaching the cap | Faster at cap |
|---|---|---:|---:|---:|
| Baseline subset | ai01, 827 | 2.25% | 2.26% | 7/10 |
| Baseline subset | ai02, 829 | 0.06% | −0.72% | 7/10 |
| Wide | ai01, 827 | 0.37% | 0.98% | 21/31 |
| Wide | ai02, 829 | 0.88% | 1.15% | 26/31 |

The wide pack was separate from the 14 initial cases. Grid 47 in the
initial subset slowed by 6.9% and 16.2%. Timings varied between repeats.
The change showed a small benefit on both CPUs on the wider sample.
Conflict, decision and propagation counts, verdicts, model digests and
proof digests matched across all six trials of each host and input.
Proof prefixes at the cap establish reproducibility only. Completed
answers were checked independently during collection. These trials
measure CPU cost and cannot establish a change in solved counts.

Use `python3 -B ai/queue_bench.py report` to validate and summarize the
archive. For new measurements, use a clean Linux study build with
`bin/bsat`, `checker` and the unpacked study directory. Run
`python3 -B ai/queue_bench.py ai01 baseline` or substitute `ai02` and
`wide`. The runner builds the other cutoff in temporary storage, pins
workers on cores 1–7 and writes results to stdout and hashes to stderr.

## Binary alternatives on Grid

Use `--profile pair-resolution` to try [short deductions from binary
alternatives](PREPROCESSING.md#binary-alternatives) before search. This
was developed on baseline Grid 47. The [Linux comparison](../ai/results/study-grid.jsonl.gz)
included all six baseline Grid formulas. Each mode ran with seed 857 on
ai01 and 859 on ai02, on the same core per input and host, in shuffled
order with a six-second limit. The explicit profile was tested before
the queue cutoff and specialist selector updates.

| Mode | Solved runs | Distinct formulas | Mean PAR-2 (s) | Verified proof total (MiB) |
|---|---:|---:|---:|---:|
| Default | 6/12 | 3/6 | 6.241 | 31.95 |
| Kissat | 8/12 | 4/6 | 4.552 | 38.93 |
| Pair resolution | 8/12 | 4/6 | 4.026 | 3.50 |

Kissat and pair resolution finished the same eight runs. Pair resolution
was faster on each, with no search conflicts on 42, 43, 44 or 47. On
the two coloring cases, 45 and 46, all modes timed out on both hosts.
The small sample and shared structure limit what we can infer about
performance on other families.

| Grid 47 | Default | Kissat | Pair resolution | Kissat conflicts |
|---|---:|---:|---:|---:|
| ai01 | Timeout | 2.834 s | 0.132 s | 45,818 |
| ai02 | Timeout | 2.865 s | 0.121 s | 48,914 |

On each host the pass inserted 155,621 checked clauses and wrote a
1,561,187-byte proof. DRAT-trim verified it in about 0.19 seconds.
Checking the two Kissat proofs took 262 and 206 seconds respectively.
All checker times are separate from solver wall times and PAR-2.

Run `python3 -B ai/study_report.py grid` to replay, or run
`ai/host ai01 study-grid` and `ai/host ai02 study-grid` with the
[baseline pack](../ai/STUDY.md) to collect new measurements.

## Binary coverage and search schedules

Use `--profile paired-modes --binary-cover` to combine
[matched focused and stable work](SEARCH.md#decisions-and-restarts) with
[short implications](PREPROCESSING.md#covering-a-clause-with-binary-implications).
The settings are independent. Use `--profile binary-cover` to try the
preprocessing pass alone.

The [first schedule test](../ai/results/study-modes.jsonl.gz) used nine
wide inputs at 25 seconds, seeds 877 and 881. Default, paired modes and
Kissat each solved 12 of 18 runs, covering seven distinct inputs.
Default and paired modes finished the same runs. Both solved two J30
runs missed by Kissat, which instead solved a timetable and an FRB run.
Starting the first work interval after preprocessing (`search-clock`)
solved 11 runs. Mean PAR-2 was 22.00 seconds for default, 21.79 for
paired modes, 24.46 for search-clock and 20.49 for Kissat.

Next we tested both interventions separately and together. The
[20-second test](../ai/results/study-implications.jsonl.gz) used nine
wide inputs and seeds 887 and 907. The [12-second replication](../ai/results/study-crosscheck.jsonl.gz)
used 18 different baseline formulas and seeds 911 and 919. The two
panels have different workloads. Compare settings within each panel.

| Setting | Wide runs | Wide mean PAR-2 (s) | Baseline runs | Baseline mean PAR-2 (s) |
|---|---:|---:|---:|---:|
| Default | 15/18 | 9.03 | 22/36 | 11.16 |
| Binary cover | 14/18 | 10.43 | 22/36 | 10.87 |
| Paired modes | 15/18 | 8.23 | 23/36 | 10.46 |
| Both | 16/18 | 6.86 | 24/36 | 10.00 |
| Kissat | 14/18 | 11.97 | 28/36 | 8.23 |

* On the wide panel both settings together gained two runs on J30 16
  and lost one on FRB 10 against default. Each covered eight formulas.
  The combined PAR-2 saving was 24.07% with a 95% interval from −35.90%
  to 72.69%.
* On the baseline panel the combination gained both Gripper 49 runs and
  one MRPP 71 run and lost one on FRB 36. It covered 13 formulas against
  12 for default and 15 for Kissat. The saving versus default was 10.39%
  with a 95% interval from −7.37% to 29.38%.
* Kissat and the combination both finished 23 runs. The combination was
  faster in 19. Kissat solved both seeds on block puzzles 6 and 9 where
  all four BSAT settings timed out. The remaining exclusive wins split
  one apiece on FRB 36. See [packing with VSIDS](#packing-with-vsids)
  for the specialist approach to those puzzles.

Use `python3 -B ai/study_report.py modes`, `implications` or `crosscheck`
to replay. Intervals resample whole formulas with their seeds together.
Each formula and seed shares one pinned Linux core across all settings.
These selected samples support further testing of the combination.
The intervals include regressions, so keep it opt-in.

### J30 check

The two extra finishes against Kissat on the wide implication panel both
came from J30 16. We therefore ran all six baseline J30 formulas with
seeds 929, 937 and 941 at 45 seconds, including case 59 from the shorter
replication. This [scheduling comparison](../ai/results/study-scheduling.jsonl.gz)
uses the same combined settings and three new seeds.

| Mode | Solved runs | Distinct formulas | Mean PAR-2 (s) |
|---|---:|---:|---:|
| Default | 7/18 | 3/6 | 62.64 |
| Combined | 5/18 | 4/6 | 72.28 |
| Kissat | 4/18 | 2/6 | 74.86 |

The combined settings reached one more distinct formula than default,
but lost every seed on case 55. Default was more reliable across seeds
on this sample. There is no basis here for a scheduling-wide switch.
Replay with `python3 -B ai/study_report.py scheduling`.

## Mixed selector

Run `bin/bsat --profile mixed --stats input.cnf`. The profile uses the
[specialist rules](#automatic-specialist-selection) first. When no rule
matches, it applies paired modes and binary coverage. The fallback
prints `c route paired-modes`. Use `--features --show-profile` to see
both switches. LRAT and a zero preprocessing budget keep the default
configuration. `--no-binary-cover` disables the extra deductions.

The [matched comparison](../ai/results/study-mixed.jsonl.gz) revisited
the 18 baseline cases from the 12-second replication. We used the same
limit with new seeds 947 and 953. This is a development set. We chose
the selector after observing four block-puzzle misses on these inputs.
Each mode ran on the same core per input and seed, in shuffled order.
There were four packing-sweep runs, six group-cover runs and 26 fallback
runs for each selector. Only the fallback differed between selectors.

| Setting | Solved runs | Formulas | Mean PAR-2 (s) |
|---|---:|---:|---:|
| Default | 24/36 | 14/18 | 9.40 |
| Paired modes and binary cover | 25/36 | 14/18 | 9.19 |
| Original specialists | 29/36 | 16/18 | 6.99 |
| Mixed | 32/36 | 17/18 | 5.49 |
| Kissat | 28/36 | 16/18 | 8.30 |

All 32 completed mixed runs matched the counters of the selected control.
Mixed won six exclusive runs and lost two against Kissat. It finished
first on 17 of 26 joint finishes. Both solved all four block-puzzle runs,
although Kissat finished them faster and one mixed solve took 11.95 s.
The estimated mixed PAR-2 saving versus Kissat was 33.86%, with a
formula bootstrap interval from −9.76% to 62.18%. These data do not
establish a general advantage. Replay with `python3 -B ai/study_report.py mixed`.

### Separate 23-family comparison

**Keep default BSAT for mixed inputs.** The result on the 18 development
formulas did not carry over to the [69-formula comparison](../ai/results/study-breadth.jsonl.gz).
The fresh pack contains three formulas per family. It was used in earlier
experiments but has no overlap with the new schedule, implication and
mixed development panels. There are no block puzzles here. Every mode
ran with seeds 967 and 971 at six seconds per trial, on the same pinned
core per input and seed. Count a formula once if either seed finished.

| Setting | Solved runs | Formulas | Mean PAR-2 (s) |
|---|---:|---:|---:|
| Default | 62/138 | 32/69 | 6.80 |
| Specialists | 62/138 | 32/69 | 6.81 |
| Mixed | 60/138 | 31/69 | 6.88 |
| Kissat | 41/138 | 21/69 | 8.52 |

Both selectors invoked specialists on 18 runs and solved the same four.
On the remaining 120 runs the mixed fallback solved 56 against 58 for
default. It lost J30 26 and VanDerWaerden 67 on seed 967, with no new
solves. Default's PAR-2 saving against Kissat was 20.16% (95% interval
14.14% to 26.75%). The mixed profile's saving against default was
−1.20% (−3.02% to 0.20%). Intervals resample formulas within families,
keeping both seeds together.

The mchess and tseitingrid families accounted for 12 of default's
21-run lead over Kissat. Excluding them leaves default and specialists
at 50/126, mixed at 48/126 and Kissat at 41/126. These time limits are
short relative to competition runs. Replay with
`python3 -B ai/study_report.py breadth`.

### Two-minute comparison

The [longer comparison](../ai/results/study-endurance.jsonl.gz) used nine
formulas from nine families where at least one setting timed out at six
seconds. Each formula ran on two new seeds (977 and 983). The selection
and the new seeds limit what we can infer about the effect of time alone.
For context, on these same formulas the six-second runs gave default
and specialists 4/18, mixed 2/18 and Kissat 1/18.

| Setting | Solved runs | Formulas solved at least once | Solved on both seeds | Mean PAR-2 (s) |
|---|---:|---:|---:|---:|
| Default | 12/18 | 6/9 | 6/9 | 102.99 |
| Specialists | 12/18 | 6/9 | 6/9 | 103.13 |
| Mixed | 12/18 | 6/9 | 6/9 | 99.97 |
| Kissat | 11/18 | 6/9 | 5/9 | 108.73 |

Default and Kissat each finished first on four of the eight runs both
solved. Only BSAT solved FRB 15 and grid 19, both seeds each. Only Kissat
solved timetable 54 on both seeds and PCMAX 33 on seed 983 (114.12 s).
All solvers timed out on the other PCMAX seed and both Battleship runs.
The estimated PAR-2 saving for default over Kissat was 5.28%, with a
95% formula bootstrap interval from −123.08% to 58.96%.

Mixed solved exactly the same runs as default. It saved 2.94% in PAR-2
on this selection (95% interval 0.22% to 10.56%). Results on individual
seeds varied widely. On J30 26, mixed cut 81.92 s to 17.88 s on one seed
and increased 1.81 s to 44.20 s on the other. Keep mixed optional.
Replay with `python3 -B ai/study_report.py endurance`.

### Binary closure in conflict analysis

Run `bin/bsat --binary-closure --stats input.cnf` or add `--profile mixed`
to combine the [extended minimizer](SEARCH.md#learning-and-backtracking)
with the mixed selector. Both comparisons keep the selector route fixed
within a pair. Lower PAR-2 is better. The 95% bootstrap intervals resample
whole formulas with both seeds together.

The [20-second comparison](../ai/results/study-closure.jsonl.gz) used
seeds 991 and 997 on the nine wide inputs used to test search schedules.

| Setting | Solved runs | Formulas solved at least once | Mean PAR-2 (s) |
|---|---:|---:|---:|
| Default | 12/18 | 7/9 | 18.99 |
| Default with closure | 10/18 | 6/9 | 20.98 |
| Mixed | 9/18 | 5/9 | 23.38 |
| Mixed with closure | 13/18 | 7/9 | 16.61 |
| Kissat | 11/18 | 6/9 | 18.28 |

With default settings, closure gained one FRB run and lost three runs
on Battleship and J30. With mixed it gained four runs without a loss,
saving 28.96% in PAR-2 (5.05% to 54.60%). It added one FRB run, one
Gripper run and both seeds of J30 16. Those two J30 runs account for
the entire lead over Kissat. Kissat was faster on seven of the eleven
shared solves. The estimated saving versus Kissat was 9.18% (−40.84%
to 43.94%). The 13 completed mixed runs with closure incurred 58,852,586
extra watch inspections for 123,097 extra removals. Timeouts may lack
statistics and are included in the scores.

The [12-second repeat](../ai/results/study-closure-repeat.jsonl.gz)
used seeds 1009 and 1013 on 18 different development formulas. Keep
these scores separate because both the inputs and time limit changed.

| Setting | Solved runs | Formulas solved at least once | Solved on both seeds | Mean PAR-2 (s) |
|---|---:|---:|---:|---:|
| Default | 26/36 | 14/18 | 12/18 | 8.57 |
| Default with closure | 24/36 | 14/18 | 10/18 | 10.04 |
| Mixed | 32/36 | 16/18 | 16/18 | 5.83 |
| Mixed with closure | 31/36 | 17/18 | 14/18 | 6.55 |
| Kissat | 26/36 | 14/18 | 12/18 | 9.08 |

**Leave closure off by default.** Default lost two net solves in each
comparison. With mixed, closure gained J30 59 on seed 1013 and lost one
seed each on block puzzle 9 and FRB 36. This explains the extra distinct
formula despite one fewer solve. Each variant was faster on 15 shared
solves. The estimated PAR-2 saving for adding closure to mixed was
−12.34% (−60.68% to 14.84%). Counting only completed runs, mixed with
closure used 343,432,069 extra inspections to remove 305,645 literals.

The recurring J30 gains with mixed merit a separate test on unseen
scheduling inputs before considering a profile change. Replay the two
reports with `python3 -B ai/study_report.py closure` and
`python3 -B ai/study_report.py closure-repeat`.

### Selective closure on project scheduling

Use `--selective-closure` to keep direct binary resolution on learned
clauses of up to ten literals. On 11 earlier J30 inputs a development
trace showed that short clauses consumed 77% of extra watch inspections
for 53% of additional removals. The cutoff was chosen on these inputs.

The [fixed-conflict check](../ai/results/closure-cost.csv) used seeds
991 and 997 on those same 11 inputs, with paired modes and binary cover.
For 21 formula–seed pairs both searches reached 25,000 conflicts. The
following counts cover those 525,000 conflicts per setting. On fresh
input 26, seed 991, selective closure returned a verified SAT model at
4,212 conflicts. Exclude that pair from the work comparison.

| Extension | Extra watch inspections | Extra removals | Inspections per removal |
|---|---:|---:|---:|
| Full | 23,462,416 | 30,614 | 766 |
| Selective | 5,147,069 | 16,082 | 320 |

The cutoff saved 78.06% of extension inspections while retaining 52.53%
of the removal count. Shortening a different clause can change the
entire search, so equal conflict counts do not imply identical learned
clauses or a corresponding wall-time saving. Run
`python3 -B ai/closure_cost.py` to check the archived counters.

## Three-minute comparison on unseen inputs

The [general comparison](../ai/results/study-general.jsonl.gz) used
one new formula per family and seed 1019. The inputs are disjoint from
the [earlier packs](../ai/STUDY.md). All three solvers finished exactly
the same ten formulas, all with verified SAT models. All three timed
out on the remaining eight. This run provides no completed UNSAT proof
comparison.

| Setting | Solved | Faster than Kissat on shared solves | Mean PAR-2 (s) |
|---|---:|---:|---:|
| Default | 10/18 | 7/10 | 167.00 |
| Mixed | 10/18 | 4/10 | 168.94 |
| Kissat | 10/18 | — | 168.47 |

Default saved 0.87% in PAR-2 relative to Kissat (95% formula bootstrap
interval 0.02% to 2.96%). Several timing differences are just milliseconds.
Grid and Gripper accounted for 24.64 s of the total 26.40 s saving.
Mixed ran Gripper in 26.70 s against default's 49.99 s, but needed
123.09 s for grid against 67.97 s. One seed gives no estimate of
repeatability on either formula. Retain default for general use.
Replay with `python3 -B ai/study_report.py general`.

### Held-out J30 results

The [J30 comparison](../ai/results/study-j30.jsonl.gz) tested all seven
remaining historical encodings of three projects at 45 seconds per solver
and seed (1033 and 1039). The five experimental rows combine paired modes
and binary cover. The [project-scheduling profile](SEARCH.md#decisions-and-restarts)
adds selective closure and counts stable restarts in conflicts.

| Setting | Solved runs | Formulas solved at least once | Solved on both seeds | Mean PAR-2 (s) |
|---|---:|---:|---:|---:|
| Default | 7/14 | 5/7 | 2/7 | 59.03 |
| Paired modes and binary cover | 7/14 | 5/7 | 2/7 | 51.09 |
| With full closure | 7/14 | 5/7 | 2/7 | 58.88 |
| With selective closure | 9/14 | 5/7 | 4/7 | 41.48 |
| With conflict-based stable restarts | 7/14 | 5/7 | 2/7 | 58.77 |
| Project scheduling | 9/14 | 5/7 | 4/7 | 42.65 |
| Kissat | 6/14 | 5/7 | 1/7 | 58.99 |

**Selective closure improved repeatability on this sample.** It gained
the same two runs over the paired control with either restart setting,
without losing a run. Both gains were encodings of project `j3037_1`.
Counting stable restart intervals in conflicts changed the times but
added no solves. The profile beat Kissat on four runs Kissat missed and
missed one UNSAT run Kissat finished. Kissat was faster on three of the
five shared solves. Every setting timed out on inputs 3 and 4 on both seeds.

Use `--profile project-scheduling` for the named experiment, or add
`--no-stable-conflicts` to reproduce the lowest mean PAR-2 row. The
estimated PAR-2 saving for the named profile versus Kissat was 27.70%
(95% interval 0.00% to 37.82% resampling whole projects). With just
three projects this is preliminary evidence. Leave general routing and
the existing `scheduling` profile unchanged. Replay with
`python3 -B ai/study_report.py j30`.

## Separate proof comparison

After the general comparison produced only SAT models, we selected
[12 other inputs](../ai/results/study-proofs.json) from six families to
exercise proof generation. At 90 seconds on seed 1049 all completed
answers were UNSAT. The [verified results](../ai/results/study-proofs.jsonl.gz)
include proof sizes and checker times. Both solvers finished seven cases.
They shared five refutations and both timed out on three formulas.

| Solver | Solved | Mean PAR-2 (s) | Faster on shared solves | Shared proofs (MiB) | Checking those proofs (s) |
|---|---:|---:|---:|---:|---:|
| Default BSAT | 7/12 | 82.29 | 1/5 | 210.38 | 119.81 |
| Kissat | 7/12 | 86.18 | 4/5 | 147.70 | 118.05 |

BSAT alone solved both relativized pigeonhole inputs in under 0.01 s
each. Kissat alone finished Battleship 1 and Gripper 5 in 2.29 s and
66.14 s. Those two pairs of exclusive solves explain why BSAT had a
lower mean penalty even though Kissat was faster on four shared solves.
BSAT's estimated PAR-2 saving was 4.52% (95% interval −22.56% to 37.34%).
The five shared BSAT proofs were 42% larger in total with similar total
checking time. Checking takes place outside the solver time limit.
Replay with `python3 -B ai/study_report.py proofs`.

## Scheduling transfer to other families

The [calendar panel](../ai/results/study-calendar.json) contains five new
timetables, two course schedules and two parallel-machine inputs. At 60 s
per run on seeds 1051 and 1061, default, paired modes with binary cover
and the project-scheduling profile each timed out on all 18 runs.
Adding selective closure to paired modes with binary cover solved course
input 5 on seed 1051. Kissat solved the same input and timetable 2 on
seed 1061. All three models passed validation. The earlier J30 gains
provide little guidance on these harder inputs. Keep the profile opt-in.
Replay the [90 runs](../ai/results/study-calendar.jsonl.gz) with
`python3 -B ai/study_report.py calendar`.

## Learned clauses on UNSAT searches

The [refutation follow-up](../ai/results/study-refute.jsonl.gz) reused
nine inputs from the proof comparison, excluding three BSAT refutations
with zero search conflicts. Each setting ran on seeds 1087 and 1091
with a 30 s limit. All completed calls produced verified proofs.
The last three columns cover the same six runs for every setting.

| Setting | Solved | Mean PAR-2 (s) | Shared wall time (s) | Shared conflicts | Shared proof bytes (MB) |
|---|---:|---:|---:|---:|---:|
| Default | 6/18 | 42.28 | 41.06 | 1,615,038 | 148.11 |
| Shorter at equal LBD | 6/18 | 42.36 | 42.56 | 1,736,677 | 149.32 |
| Thinner retention | 6/18 | 42.28 | 41.03 | 2,001,757 | 162.60 |
| Both | 7/18 | 39.67 | 29.87 | 1,654,346 | 124.62 |
| VSIDS only | 7/18 | 40.41 | 48.01 | 2,099,580 | 161.27 |
| Kissat | 8/18 | 35.43 | 31.61 | — | 102.88 |

Thinner retention keeps 25% of eligible clauses and increases the
reduction interval by 25. Combining it with `--short-clauses` saved
12.4 s on the two Gripper 4 runs and cost 1.2 s across the other four
shared solves. Both this combination and VSIDS alone solved Battleship
1 only on seed 1091. Kissat solved it on both seeds. The estimated
PAR-2 saving for the combined clause changes was 6.17% against default
(95% interval −0.31% to 16.75%). These are development results.
Replay with `python3 -B ai/study_report.py refute`.

## Generated job shops

On [nine synthetic job shops](../ai/results/study-jobshop.json) with
14–18 jobs, all five settings solved the same eight projects on both
seeds within 20 seconds. All timed out on project 8. Each setting
produced four SAT models and 12 UNSAT proofs. The checker also decoded
all 20 models and verified job order, completion times and machine
capacity against the original projects.

| Setting | Mean PAR-2 (s) | Faster than Kissat on shared solves | Total proof checking (s) |
|---|---:|---:|---:|
| Default | 7.43 | 0/16 | 45.48 |
| Paired modes with binary cover | 7.64 | 1/16 | 47.01 |
| Add selective closure | 7.68 | 1/16 | 43.75 |
| Project scheduling | 7.52 | 1/16 | 44.43 |
| Kissat | 6.45 | — | 102.72 |

Kissat was faster than default BSAT on every shared solve. DRAT-trim
spent more time on Kissat proofs, which does not affect the solver
score. The scheduling options added no solves on this encoding.
Replay the [90 trials](../ai/results/study-jobshop.jsonl.gz) with
`python3 -B ai/study_report.py jobshop`.

## UNSAT sensitivity to solver seed

The [six-seed repeat](../ai/results/study-refute-repeat.jsonl.gz)
crossed the two most promising changes on three inputs selected from
the earlier results. Each setting had 30 seconds per run. Columns for
individual formulas show solves out of six and mean PAR-2 in seconds.
A timeout contributes 60 seconds.

| Setting | Battleship 1 | Clique coloring 2 | Gripper 4 | Total solved | Overall PAR-2 (s) |
|---|---:|---:|---:|---:|---:|
| Default | 0 · 60.00 | 6 · 2.45 | 6 · 21.79 | 12/18 | 28.08 |
| VSIDS only | 4 · 35.34 | 6 · 1.81 | 6 · 19.44 | 16/18 | 18.87 |
| Thinner retention with shorter clauses | 2 · 49.20 | 6 · 2.50 | 6 · 13.80 | 14/18 | 21.84 |
| All changes | 5 · 27.23 | 6 · 2.77 | 4 · 27.10 | 15/18 | 19.04 |
| Kissat | 6 · 2.63 | 6 · 0.54 | 6 · 17.43 | 18/18 | 6.87 |

VSIDS alone (`--vsids --no-alternating`) added four solves over default
and was faster on all six clique-coloring runs. Thinner retention with
shorter clauses cut Gripper's mean solve time by 37% against default.
Combining both changes added one Battleship solve over VSIDS alone but
lost two Gripper solves. The three inputs measure sensitivity to seeds
and provide limited evidence for choosing a configuration on new inputs.
Keep both settings optional. Replay with
`python3 -B ai/study_report.py refute-repeat`.

## Job-shop preprocessing costs

On the [same generated projects](../ai/results/study-jobshop-cost.jsonl.gz)
with new seeds 1181 and 1187 and a 20 s limit, all settings again solved
the same 16/18 runs. Wall time and propagations cover those 16 runs.
Proof size covers the 12 verified refutations.

| Setting | Mean PAR-2 (s) | Shared wall time (s) | Propagations (millions) | Proofs (MiB) |
|---|---:|---:|---:|---:|
| Default | 7.51 | 55.21 | 681.7 | 100.80 |
| Skip startup preprocessing | 7.02 | 46.32 | 463.5 | 86.00 |
| Also disable inprocessing | 7.45 | 54.08 | 447.1 | 31.55 |
| Kissat | 6.43 | 35.76 | — | 94.08 |

For this order encoding, `--preprocess-budget=0` reduced total solve
time by 16.1% and PAR-2 by 6.58% against default (95% interval 0.61%
to 36.35% for PAR-2). It retained periodic simplification. Adding
`--no-inprocess` beat Kissat in eight of 16 shared runs, but increased
time on project 4 from 19.94 to 31.01 s across both seeds. That cost
outweighed the extra savings on shorter runs. Test the startup budget
on independent jobs before choosing a scheduling default. Replay with
`python3 -B ai/study_report.py jobshop-cost`.

## Adaptive branching with normal phase changes

The [branching comparison](../ai/results/study-branching.jsonl.gz)
used six more seeds on the three selected proof inputs. Each run
had 30 seconds. Each input column counts verified refutations out
of six. PAR-2 includes every timeout at 60 seconds.

| Setting | Battleship 1 | Clique coloring 2 | Gripper 4 | Total | Mean PAR-2 (s) |
|---|---:|---:|---:|---:|---:|
| Default | 0 | 6 | 6 | 12/18 | 26.73 |
| Adaptive branching | 0 | 6 | 5 | 11/18 | 28.85 |
| VSIDS with normal phase changes | 2 | 6 | 1 | 9/18 | 34.78 |
| VSIDS without alternation | 4 | 6 | 5 | 15/18 | 20.63 |
| Kissat | 6 | 6 | 6 | 18/18 | 7.12 |

The controller chose VSIDS in 579 of 1,052 sample pairs on completed
runs. It lost a Gripper solve against default and added none.
Disabling phase changes while keeping VSIDS added six solves over
VSIDS with normal phase changes. Those changes also affect restarts
and phase selection, so branching order alone cannot explain the
earlier gains. Replay with `python3 -B ai/study_report.py branching`.

## Adaptive budgets on new job shops

The [budget trials](../ai/results/study-budgets.jsonl.gz) used nine new
[order-encoded projects](../ai/results/study-budgets.json) with 13, 15
and 17 jobs. At 20 seconds, each setting finished all 18 runs on two
seeds. Each produced ten verified schedules and eight checked proofs.

| Setting | Total solver time (s) | Propagations (millions) |
|---|---:|---:|
| Default | 19.40 | 264.7 |
| Adaptive preprocessing | 7.89 | 57.1 |
| Both adaptive flags | 6.72 | 47.2 |
| Zero startup budget | 6.59 | 55.3 |
| Kissat | 4.39 | — |

The [adaptive policy](PREPROCESSING.md#adaptive-startup-budget) chose
zero for 16 runs and 250,000 for two. It saved 59.32% against default
(95% interval 39.63% to 80.17%). Simply using `--preprocess-budget=0`
was faster overall on these projects. This comparison measures speed
on short runs and provides no evidence of extra solves at the cutoff.
Replay with `python3 -B ai/study_report.py budgets`.

## Adaptive options on general inputs

The [15-second check](../ai/results/study-adaptive-check.jsonl.gz)
reused the 18 general inputs with seed 1283. All five settings solved
the same eight formulas, all SAT. Ten timeouts per setting dominate
PAR-2. The budget policy kept the configured one million on all eight
completed searches. Timeouts did not provide counters.

| Setting | Total time on shared solves (s) | Mean PAR-2 (s) |
|---|---:|---:|
| Default | 6.54 | 17.03 |
| Adaptive preprocessing | 6.52 | 17.03 |
| Adaptive branching | 4.06 | 16.89 |
| Both adaptive flags | 4.06 | 16.89 |
| Kissat | 7.50 | 17.08 |

Adaptive branching saved 3.91 seconds on FRB and cost 1.37 seconds on
MRPP. The overall PAR-2 saving against default was 0.81% (95% interval
−1.34% to 4.55%). These single-seed figures give no basis for changing
the default. Replay with `python3 -B ai/study_report.py adaptive-check`.

## Adaptive branching with focused restarts

The [focused restart comparison](../ai/results/study-focused-order.jsonl.gz)
used the same three inputs with six fresh seeds and a 30 s limit.
Each input column counts verified proofs out of six.

| Setting | Battleship 1 | Clique coloring 2 | Gripper 4 | Total | Mean PAR-2 (s) |
|---|---:|---:|---:|---:|---:|
| Default | 1 | 6 | 5 | 12/18 | 27.07 |
| Adaptive branching | 0 | 6 | 6 | 12/18 | 26.62 |
| Adaptive branching without alternation | 0 | 6 | 6 | 12/18 | 24.09 |
| VSIDS without alternation | 5 | 6 | 5 | 16/18 | 18.45 |
| Kissat | 6 | 6 | 6 | 18/18 | 6.79 |

On Gripper 4, `--adaptive-branch --no-alternating` was faster than
Kissat on every seed. Its mean was 9.94 s against 17.28 s for Kissat
and 17.31 s for adaptive branching with normal phase changes. Removing
alternation reduced BSAT's total conflicts on those six runs from
3,594,064 to 1,903,197 and proof size from 371.0 to 157.7 MB.

Neither adaptive variant solved Battleship 1 on any seed. VSIDS with
alternation off again solved the most runs among the BSAT settings.
The Gripper result covers one planning formula. Test other planning
instances before using the combination as a family default. Replay
with `python3 -B ai/study_report.py focused-order`.

## Adaptive budgets on the harder job shops

The [budget repeat](../ai/results/study-budget-repeat.jsonl.gz) reused
the nine earlier projects with seeds 1321 and 1327. At 20 seconds
each setting produced four verified schedules and 12 checked proofs.
Project 8 timed out on both seeds for every setting.

| Setting | Total time on 16 shared solves (s) | Mean PAR-2 (s) |
|---|---:|---:|
| Default | 58.32 | 7.68 |
| Adaptive preprocessing | 45.75 | 6.99 |
| Both adaptive flags | 48.48 | 7.14 |
| Zero startup budget | 47.31 | 7.07 |
| Kissat | 30.98 | 6.17 |

Adaptive preprocessing chose zero on all 16 completed runs and deferred
the first periodic pass. It cut shared solve time by 21.6% and PAR-2 by
9.09% against default (95% interval 2.31% to 46.32% for PAR-2). The
1.56 s advantage over a fixed zero budget was small and reversed on
the new job shops. For this encoding `--adaptive-preprocess` is worth
testing alone. Neither policy increased coverage. Replay with
`python3 -B ai/study_report.py budget-repeat`.

## What helped on Gripper 10u

On [18 new seeds](../ai/results/study-gripper.jsonl.gz) of the same
Gripper 4 input, alternating between both variable orders during
focused search was enough to reproduce the gain. Choosing the hold
by score yielded no measurable advantage over a fixed rotation.
All runs used 30 s. PAR-2 charges 60 s for each timeout.

| Setting | Verified proofs | Mean PAR-2 (s) |
|---|---:|---:|
| Default | 17/18 | 21.46 |
| Adaptive with normal phase changes | 16/18 | 25.23 |
| Focused VSIDS | 17/18 | 20.04 |
| Focused VMTF | 18/18 | 15.02 |
| Focused adaptive | 18/18 | 11.04 |
| Focused periodic | 18/18 | 10.96 |
| Focused adaptive without trail reuse | 18/18 | 12.18 |
| Focused adaptive without rephasing | 18/18 | 10.93 |
| Kissat | 18/18 | 17.82 |

Focused adaptive finished ahead of Kissat and focused VMTF on every
seed. Against periodic switching it won nine and lost nine. Its PAR-2
saving against periodic was −0.69% (95% paired seed interval −11.38%
to 8.93%). Turning off rephasing had little effect. Discarding the
whole trail at restarts cost time on 12 seeds, but the estimated
saving from reuse also crossed zero.

On the 16 runs both adaptive configurations completed, focused search
restarted 507,882 times versus 64,232 with normal phase changes.
Conflicts fell from 10.41 to 5.01 million, learned literals from 246.9
to 88.7 million and proof size from 1,071 to 418 MB. The two settings
differ in restart behavior and decision polarity. Those totals alone
cannot separate the two effects. These intervals describe one input.
Replay with `python3 -B ai/study_report.py gripper`.

### Stable restart triggers and polarity on Gripper 10u

The [local comparison](../ai/results/study-phase-controls.jsonl.gz)
kept adaptive branching and phase changes enabled and varied two
[stable-phase controls](SEARCH.md#separating-stable-phase-behavior).
All 36 proofs verified. Each row gives the mean solver time and totals
over six seeds with a 40 s limit. The three local arm64 workers ran
without CPU affinity. Compare timings only within this table.

| Setting | Mean (s) | Restarts | Conflicts | Proof MB |
|---|---:|---:|---:|---:|
| Default reference | 16.85 | 13,329 | 4,078,598 | 414 |
| Adaptive | 13.32 | 21,599 | 3,511,786 | 356 |
| Adaptive + use saved signs | 10.01 | 33,139 | 2,803,874 | 276 |
| Adaptive + focused restart trigger | 10.46 | 228,992 | 2,408,966 | 198 |
| Adaptive + both changes | 7.87 | 184,250 | 1,821,457 | 155 |
| Focused adaptive reference | 8.02 | 190,531 | 1,941,947 | 160 |

Using saved signs in stable phases saved about 25% with either
restart policy. Adding the focused trigger saved about 21% with
either polarity rule. Its paired 95% interval with normal polarity
spanned zero (−0.68% to 35.87%). With saved signs it was 7.62% to
34.03%. Together these controls reproduced the focused result even
though stable restarts still discarded the trail. Conflicts nearly
halved and proof bytes fell 57% relative to alternating adaptive.
This points to both polarity and restart behavior on this input.
Six seeds give little precision for ranking the two fastest settings.
Replay with `python3 -B ai/study_report.py phase-controls`.

### Other Gripper inputs

All five configurations solved each of the [18 additional runs](../ai/results/study-gripper-check.jsonl.gz)
on Linux within 30 seconds. Entries are mean solver seconds over six
new seeds per input. The two Gripper 10u versions are related and all
three inputs appeared in earlier studies.

| Input | Result | Default | Focused adaptive | Focused periodic | Focused adaptive without rephasing | Kissat |
|---|---|---:|---:|---:|---:|---:|
| Shuffled Gripper 10u | UNSAT | 21.97 | 10.77 | 12.47 | 13.36 | 16.95 |
| Gripper 10 | SAT | 3.57 | 2.00 | 2.07 | 1.82 | 5.49 |
| Gripper 11 | SAT | 9.25 | 4.19 | 4.76 | 3.02 | 6.04 |

Focused adaptive beat Kissat on time on every seed and beat default
on 15 of 18. Its conflict totals fell from default's 4.07 to 1.96
million on shuffled 10u, 0.79 to 0.41 million on 10 and 1.77 to
0.78 million on 11. The gain extends to both satisfiable inputs.

Adaptive used 101.78 s in total against 115.80 s for periodic switching.
Periodic still won 11 of their 18 individual races. Disabling rephasing
helped on the two satisfiable inputs and hurt on shuffled 10u. These
results support mixing orders in focused search. The value of scoring
the orders remains uncertain, and the small set of related inputs
does not justify changing defaults. Replay with
`python3 -B ai/study_report.py gripper-check`.

## Delaying the first periodic pass

The [startup comparison](../ai/results/study-startup.jsonl.gz) used
[nine new job shops](../ai/results/study-startup.json) at 20 seconds
on two seeds. Each setting solved the same 16 runs out of 18. Ten
produced checked schedules and six produced verified proofs per setting.

| Setting | Shared solver time (s) | Mean PAR-2 (s) |
|---|---:|---:|
| Default | 24.55 | 5.81 |
| Adaptive preprocessing | 14.50 | 5.25 |
| Deferred preprocessing | 11.80 | 5.10 |
| Zero startup budget | 10.23 | 5.01 |
| Kissat | 14.00 | 5.22 |

Deferred preprocessing reduced PAR-2 by 12.19% against default and
2.85% against the earlier adaptive policy. A fixed zero budget was
faster overall. Both adaptive policies completed ten runs before any
periodic pass. The earlier policy also applied a startup budget of
250,000 on six runs where the deferred policy used zero, so the
aggregate result mixes two changes. Replay with
`python3 -B ai/study_report.py startup`.

The six runs that changed from 250,000 to zero finished in 1.21 s
combined, down from 2.74 s. On the other ten, both policies chose zero
and the later first pass cut total time from 11.76 to 10.59 s.

## Harder job shops with deferred preprocessing

On the [harder repeat](../ai/results/study-startup-repeat.jsonl.gz),
all settings again solved the same 16 of 18 runs at 20 seconds, with
four checked schedules and twelve verified refutations per setting.
Both adaptive policies chose zero startup work on all 16. This isolates
the effect of changing the timing of the first periodic pass.

| Setting | Shared solver time (s) | Mean PAR-2 (s) |
|---|---:|---:|
| Default | 53.36 | 7.41 |
| Adaptive preprocessing | 46.49 | 7.03 |
| Deferred preprocessing | 43.17 | 6.84 |
| Zero startup budget | 50.27 | 7.24 |
| Kissat | 35.70 | 6.43 |

Ten deferred runs finished before the first pass, up from six.
The other six reached the extra work limit before reaching the
conflict threshold. That also happened on all six completed runs
with a periodic pass in the new set. The delay helped here, but
these runs give no evidence that the conflict threshold improved
on a simple work limit. A fixed zero startup budget won the new set
and lost this repeat. Keep the policy opt-in. Replay with
`python3 -B ai/study_report.py startup-repeat`.

## Focused search outside Gripper

The [general transfer check](../ai/results/study-focus-transfer.jsonl.gz)
used one input each from 17 other families with two fresh seeds at
15 seconds. All nine settings solved the same 16 of 34 runs, all SAT.
The other 18 reached the limit. The table separates the time on the
16 solved runs from mean PAR-2 across all 34.

| Setting | Shared solver time (s) | Mean PAR-2 (s) |
|---|---:|---:|
| Default | 11.95 | 16.23 |
| Adaptive | 9.57 | 16.16 |
| Adaptive + saved signs | 11.98 | 16.23 |
| Adaptive + focused restart trigger | 11.15 | 16.21 |
| Adaptive + both changes | 22.17 | 16.53 |
| Focused VSIDS | 12.61 | 16.25 |
| Focused adaptive | 20.42 | 16.48 |
| Focused periodic | 28.47 | 16.72 |
| Kissat | 17.12 | 16.39 |

On FRB, periodic switching took 15.47 s over two seeds against 1.71 s
for fixed focused VSIDS. On MRPP, combining the stable-phase controls
took 13.03 s against 6.13 s for adaptive branching alone. Those two
inputs dominate total time. Only five of the 16 solved periodic runs
finished a pair of probes. The apparent Gripper advantage did not
carry over here. Replay with `python3 -B ai/study_report.py focus-transfer`.

## Work-only scheduling of the first periodic pass

The [work-only policy](PREPROCESSING.md#work-only-delay) waits until
the full work limit. Removing the conflict trigger had no observed
effect on search on the [startup pack](../ai/results/study-work-delay.jsonl.gz)
or the [harder repeat](../ai/results/study-work-repeat.jsonl.gz).
All settings solved the same 16 of 18 runs per pack at 20 s. Each
pack contains nine projects with two new solver seeds per project.

| Setting | Startup shared time (s) | Harder shared time (s) | Startup PAR-2 (s) | Harder PAR-2 (s) |
|---|---:|---:|---:|---:|
| Default | 25.52 | 51.38 | 5.86 | 7.30 |
| Zero startup budget | 10.92 | 46.59 | 5.05 | 7.03 |
| Deferred | 11.44 | 42.54 | 5.08 | 6.81 |
| Work only | 10.85 | 42.66 | 5.05 | 6.81 |
| Kissat | 12.73 | 33.30 | 5.15 | 6.29 |

Work-only and deferred matched on every collected search counter on
32/32 shared solves, excluding their two configuration parameters.
The paired 95% intervals for PAR-2 savings include zero on both packs.
Use the simpler work limit for further tests. There is no evidence
for changing the default or attributing a speed gain to removing
the conflict trigger. Timed-out searches lack final counters.

On the harder set, work-only beat Kissat in 10 of 16 shared runs.
Project 6 alone cost 18.48 s against 12.14 s. BSAT recorded 103,930
conflicts against 82,463 for Kissat there. On project 4 the counts
were closer (132,498 and 131,717), yet BSAT needed 19.84 s against
17.37 s. The two solvers can count propagation work differently.
Reported propagations alone cannot explain the time difference.
Replay with `python3 -B ai/study_report.py work-delay` and
`python3 -B ai/study_report.py work-repeat`.

### Transfer on previously solved inputs

The [second comparison](../ai/results/study-focus-search.jsonl.gz)
selected six non-Gripper inputs by earlier default time (at least
0.7 s and solved within 3 s). Each received three fresh seeds and
a 10 s limit. This set favors cases within reach of default BSAT.

| Setting | Solves | Mean PAR-2 (s) |
|---|---:|---:|
| Default | 18/18 | 1.30 |
| Adaptive | 18/18 | 1.15 |
| Adaptive + saved signs | 18/18 | 2.11 |
| Adaptive + focused restart trigger | 18/18 | 1.42 |
| Adaptive + both changes | 18/18 | 1.65 |
| Focused VSIDS | 17/18 | 3.37 |
| Focused adaptive | 18/18 | 2.20 |
| Focused periodic | 18/18 | 2.03 |
| Kissat | 18/18 | 1.28 |

Periodic switching recovered one MRPP timeout against focused VSIDS,
but on the two MRPP inputs it took 24.18 s over six seeds against
7.17 s for adaptive with normal phase changes. On grid it took
2.49 s over three seeds against 3.86 s for that same adaptive policy
and 1.20 s for Kissat. The combined stable controls helped on grid
and hurt on both MRPP inputs. The 11.60% overall PAR-2 saving for
adaptive versus default has a paired 95% interval from −2.77% to
27.52%. Keep normal phase changes for general testing and the Gripper
settings opt-in. Replay with `python3 -B ai/study_report.py focus-search`.

### Cost of periodic simplification

A [local diagnostic](../ai/results/jobshop-passes.csv) on seed 1553
measured each pass inside full periodic rounds. The work-only and
deferred runs produced byte-identical proofs within each project. All
six proofs verified. The table shows inclusive CPU seconds for the
work-only policy with accounting enabled. Times within a row overlap.

| Project | Search | Simplification | Root cleanup | Subsumption | Variable elimination | Vivification |
|---|---:|---:|---:|---:|---:|---:|
| 4 | 7.536 | 1.160 | 0.109 | 0.304 | 0.170 | 0.279 |
| 6 | 5.157 | 1.126 | 0.174 | 0.251 | 0.157 | 0.255 |
| 7 | 0.792 | 0.429 | 0.171 | 0.058 | 0.034 | 0.078 |

Periodic simplification took about 15%, 22% and 54% of search CPU
respectively. Subsumption and vivification were the two largest timed
passes on projects 4 and 6. Root cleanup dominated on 7. These timings
identify where the solver spends time. Skipping a pass may alter later
search. See the [measurement protocol](../ai/STUDY.md) for reproduction.

### Disabling BSAT passes on the harder projects

The [local follow-up](../ai/results/study-shop-passes.jsonl.gz) used
three fresh seeds on each project with accounting off, three unpinned
arm64 workers and a 20 s limit. All 36 proofs verified. Columns for
individual projects give mean solver seconds. Compare within this table.

| Setting | Project 4 | Project 6 | Project 7 | Total for nine solves (s) |
|---|---:|---:|---:|---:|
| Default | 7.32 | 5.91 | 1.14 | 43.11 |
| Work only | 6.79 | 6.08 | 0.77 | 40.95 |
| Work only + disable probing | 7.43 | 5.30 | 0.72 | 40.35 |
| Work only + disable subsumption | 7.51 | 6.10 | 0.72 | 42.99 |

Disabling probing was faster on all three project 6 seeds and reduced
total conflicts there from 180,202 to 156,899. On project 4 it raised
conflicts from 221,097 to 246,064 and cost 0.64 s per solve on average.
The flag also affects backbone extraction and sweeping. Disabling
subsumption won six of nine comparisons but increased total solve
time by 2.04 s. Neither change consistently improved on work-only.
Replay with `python3 -B ai/study_report.py shop-passes`.

## Why Kissat led on the harder job shops

The [targeted Linux comparison](../ai/results/study-shop-gap.jsonl.gz)
used six fresh seeds on three previously expensive refutations.
Each run had 20 s including proof output. Checking ran separately.
Every mode for a project and seed used the same pinned core. The
Kissat controls each changed one option from stock 4.0.4 with
statistics enabled. Each project column shows mean PAR-2 in seconds.
A timeout costs 40 s.

| Setting | Verified / 18 | Project 4 | Project 6 | Project 7 | Overall |
|---|---:|---:|---:|---:|---:|
| Default BSAT | 13 | 27.42 | 20.88 | 2.66 | 16.99 |
| Work-only BSAT | 16 | 22.80 | 12.01 | 2.02 | 12.28 |
| Kissat | 18 | 11.77 | 8.63 | 1.25 | 7.22 |
| Kissat without preprocessing | 18 | 12.73 | 9.71 | 1.30 | 7.91 |
| Kissat without factoring | 18 | 12.48 | 6.65 | 1.03 | 6.72 |
| Kissat without vivification | 18 | 11.15 | 7.05 | 1.12 | 6.44 |
| Kissat focused only | 16 | 22.81 | 8.74 | 1.37 | 10.97 |

Kissat beat work-only on all 16 joint solves. Two different effects
show up in the paired data.

| Project | Joint proofs | BSAT conflicts | Kissat conflicts | BSAT seconds | Kissat seconds |
|---|---:|---:|---:|---:|---:|
| 4 | 4 | 324,455 | 267,382 | 56.82 | 40.53 |
| 6 | 6 | 307,327 | 275,718 | 72.03 | 51.79 |
| 7 | 6 | 26,505 | 31,517 | 12.13 | 7.52 |

BSAT needed more conflicts on projects 4 and 6. On project 7 it
needed fewer yet still took longer. The [local timers](#cost-of-periodic-simplification)
showed high simplification cost on that project. They cannot allocate
the Linux time difference between individual passes and search.

Removing stable phases cost Kissat two project 4 proofs. Skipping
preprocessing raised its overall PAR-2 by about 10% but preserved
coverage. Disabling vivification beat stock Kissat on 16/18 runs,
and disabling factoring won 14/18. Copying those two passes has
little support here. Test the timing of expensive periodic passes
and preserve stable search in the scheduling baseline.

All nine timeouts occurred on ai01. Work-only solved 5/7 there and
11/11 on ai02, against 2/7 and 11/11 for default. Each seed and
project pair ran on just one host. This design compares solvers
within a pair but cannot separate host effects from seed or project
difficulty. These results concern three selected projects. Replay
with `python3 -B ai/study_report.py shop-gap`.

## Matched Linux replays of the scheduling gap

The [ai01 replay](../ai/results/study-shop-ai01.jsonl.gz) and
[ai02 replay](../ai/results/study-shop-ai02.jsonl.gz) ran the same
126 combinations of project, solver seed and configuration. Each
host used six physical cores, one per seed, with the same order
within each block. BSAT used native builds on the i7-11700KF (ai01)
and Ryzen 9 5900X (ai02). Each timeout at 20 s contributes 40 s to
mean PAR-2. The time ratio is the median of ai01 seconds divided
by ai02 seconds on shared solves only.

| Setting | ai01 solves | ai02 solves | ai01 PAR-2 (s) | ai02 PAR-2 (s) | Time ratio |
|---|---:|---:|---:|---:|---:|
| Default BSAT | 12/18 | 18/18 | 19.94 | 8.76 | 1.44 |
| Work-only BSAT | 14/18 | 18/18 | 17.01 | 7.74 | 1.60 |
| Kissat | 18/18 | 18/18 | 9.70 | 5.95 | 1.59 |
| Kissat without preprocessing | 18/18 | 18/18 | 10.42 | 6.27 | 1.63 |
| Kissat without factoring | 18/18 | 18/18 | 9.01 | 5.48 | 1.61 |
| Kissat without vivification | 18/18 | 18/18 | 8.73 | 5.30 | 1.61 |
| Kissat focused only | 12/18 | 18/18 | 18.10 | 7.13 | 1.58 |

The two hosts produced identical proof hashes and recorded search
counters on all 110 shared refutations. ai02 was faster on 109, with
a median time ratio of 1.60. All 16 timeouts occurred on ai01, 15 on
project 4 and one on project 6. All nine original timeouts completed
on ai02. Four also completed on ai01 in 17.78–19.76 s. The original
run distributed the cases across different numbers of workers per
host, so a repeat can change the result near the cutoff.

Kissat finished ahead of work-only BSAT on all 32 shared runs across
the two hosts. On ai01 the work-only policy gained three solves and
lost one against default. On ai02 it improved mean time with unchanged
coverage. Keep separate host scores for short deadlines. The ratio
across completed searches excludes the slowest timeouts and applies
only to these three projects. Replay with
`python3 -B ai/study_report.py shop-hosts` and use `shop-ai01` or
`shop-ai02` for the individual reports.

### Same binary on both hosts

The [ai01](../ai/results/study-target-ai01.jsonl.gz) and
[ai02](../ai/results/study-target-ai02.jsonl.gz) compilation controls
used default and work-only BSAT on projects 4 and 6 with seeds
1561–1563, including all seven original BSAT misses. Each host ran
six workers at 40 s. All 48 proofs verified. For each configuration
and seed, both builds and both hosts gave identical proof hashes and
recorded search counters.

| BSAT build | Shared runs | ai01 total (s) | ai02 total (s) | Median ai01 / ai02 |
|---|---:|---:|---:|---:|
| Native | 12 | 247.73 | 139.32 | 1.73 |
| x86-64-v3 | 12 | 222.40 | 130.47 | 1.77 |

The [build digests](../ai/results/study-builds.json) confirm that both
hosts ran the same x86-64-v3 executable. ai02 finished faster in all
12 comparisons with that binary. This rules out native compilation
as the sole cause. The experiment cannot isolate processor, memory,
power management or system load.

The 20 s boundary matters. Work-only on project 4, seed 1562 took
19.76 s on ai01 in the full replay and 20.48 s here, producing the
same proof. The worker mix also changed between those experiments.

On ai02 the v3 build won 12/12 races against native in the first run.
[Reversing mode order](../ai/results/study-target-reverse.jsonl.gz)
within each block left it ahead on eight of twelve, but native used
133.89 s in total against 134.71 s for v3. All 24 repeated proofs
and counters matched the first run. The timing advantage is sensitive
to run order or load. Keep native as the default and use a common
binary when measuring differences between machines. Replay with
`python3 -B ai/study_report.py shop-targets`.
