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
