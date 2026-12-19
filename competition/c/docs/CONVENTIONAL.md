# Conventional search on historical competition inputs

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
