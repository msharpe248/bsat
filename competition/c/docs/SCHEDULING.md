# Scheduling and clause cleanup

The sequential entry from `6d58d6e` has SHA-256
`90fc2d128c613c50962982000700a4d178db29432001a06f92ba882bc332d985`.
The control is the [wider graph package](ENTRY.md#wider-graph-budget)
from `3220291` with hash prefix `dddd5c8a`. The CLI and library defaults
stay unchanged. The wrapper keeps `--profile competition-adaptive`.
The [profile guide](PREPROCESSING.md#adaptive-competition-profile) lists
the structural checks and explicit overrides.

The entry kept every solve from the control in the 74-case regression
and added one solve on ai01 and three on ai02. On the independent
twelve-case comparison it tied the control and trailed Kissat by two
solves on each host. Treat this as a development candidate.

## Initial Linux comparisons

Both hosts ran the existing binary with default seeds. For each input
we compared the wrapper with explicit switches on the same core, reversing
the order across hosts. Each solver had 60 seconds including proof output.
The runner verified models against the input and checked UNSAT proofs
with DRAT-trim outside the timer. A timeout contributes 120 seconds to
mean PAR-2. Trials used conventional scheduling instances from earlier
development and evaluation panels.

| Panel | Host | Control solves | Trial solves | Control mean PAR-2 (s) | Trial mean PAR-2 (s) |
|---|---|---:|---:|---:|---:|
| [Scheduling](../benchmark_results/cdcl/scheduling-pilot-ai01.json.gz) | ai01 | 1/8 | 2/8 | 111.15 | 96.99 |
| [Scheduling](../benchmark_results/cdcl/scheduling-pilot-ai02.json.gz) | ai02 | 1/8 | 3/8 | 109.32 | 87.22 |
| [Diversification](../benchmark_results/cdcl/scheduling-older-ai01.json.gz) | ai01 | 1/8 | 1/8 | 110.20 | 110.07 |
| [Diversification](../benchmark_results/cdcl/scheduling-older-ai02.json.gz) | ai02 | 1/8 | 2/8 | 109.39 | 101.75 |

The scheduling test used `--no-alternating --vsids` on three PCMAX
cases and `--no-chrono --no-reuse-trail` on five timetables. Both hosts
gained the older Timetable input from holdout 6. Both retained PCMAX
wide 22, taking 21.96 instead of 49.19 seconds on ai01 and 21.60
instead of 34.55 seconds on ai02. Only ai02 recovered PCMAX separate
20, with a checked UNSAT proof in 48.57 seconds. Baseline 73 remained
unresolved.

On eight older timetables we compared the second flag pair with and
without the existing `diversify` profile. Both arms used fast input.
Diversification restarts at the root and samples four queue decisions
when the best conflict trail has stalled, doubling the waiting interval
up to 65,536 conflicts. Both kept holdout 6. The additional SC21 solve
on ai02 took 59.55 seconds, close to the cutoff. Two of the large
inputs exceeded the earlier ten million entry limit. The revised
profile allows up to twelve million entries for the timetable scan.

## Seed sensitivity

The [isolated macOS comparison](../benchmark_results/cdcl/scheduling-seeds-macos.json.gz)
used six workers on older panel indices 0, 2, 6 and 7 with seeds 2167
and 2168. We ran the adaptive profile with binary proofs, statistics
and a 60-second solver limit. The control timed out on all eight.
The new entry and the new entry with `--no-diversify` both solved
only index 0 on both seeds. With diversification the times were
55.39 and 31.61 seconds, compared with 40.51 and 38.52 without it.
These results give no evidence of reduced seed sensitivity.

We discarded an earlier local batch after one model failed verification.
A concurrent profile audit rewrote the shared plain CNF during checking.
The original failure lacked a saved model, so the cause is uncertain.
The same configuration and seed passed both a direct replay and the
isolated run. Since `d0ec78c`, the runner takes a private copy of a
plain input for solving and checking. The Linux runs already used
separately decompressed copies.

## Propagation and learned clauses

The [macOS screen](../benchmark_results/cdcl/scheduling-screen-macos.json.gz)
used four workers and seeds 2162 and 2163 in opposite configuration
orders. Each run used `--fast-input --stats` on the separate panel.
Conflict caps were 24,000 on indices 3, 5 and 6, 12,000 on 17 and
80,000 on 14 and 20. We compared the control with
`--profile watch-local --no-watch-cache`, a temporary direct check of
the third literal on ternary clauses, and both changes together. These
short runs measure CPU cost through a fixed search prefix.

| Configuration | Total solver CPU (s) |
|---|---:|
| Control | 22.793 |
| Local watch cleanup | 22.094 |
| Ternary shortcut | 22.955 |
| Both | 22.459 |

All four matched on propagation, decision, conflict, restart, reused
level and deleted clause counts for each case and seed. The profile
adopts local cleanup on large inputs. The 3.1% CPU reduction covers
the entire run. The ternary shortcut showed no overall gain and was
discarded. Clause ranking and deletion order remain unchanged.

The same archive records a 60-second local timetable screen on six
inputs and a comparison of profile settings on 83 inputs. The latter
found 54 unchanged settings, 17 changes to local cleanup alone, ten
changes to timetable search with local cleanup and two changes to
factored branching. Both packages returned valid models on all 204
SATLIB coloring cases with a five-second limit.

## Regression on 74 historical cases

We ran the packaged wrapper at 60 seconds on the 24 development, 26
mixed and 24 additional cases from [the earlier evaluation](ENTRY.md).
The control and Kissat columns reuse earlier runs on the same hosts
with matching inputs, limits and checker. These runs took place at
different times and include inputs used for tuning. Each cell shows
verified solves and mean PAR-2 in seconds.

| Host | Previous BSAT | New BSAT | Earlier Kissat |
|---|---:|---:|---:|
| [ai01](../benchmark_results/cdcl/scheduling-recheck-ai01.json.gz) | 39/74, 59.653 | 40/74, 58.552 | 39/74, 61.840 |
| [ai02](../benchmark_results/cdcl/scheduling-recheck-ai02.json.gz) | 42/74, 55.596 | 45/74, 52.349 | 42/74, 57.622 |

On ai01 the new entry solved 16, 14 and 10 in the three groups.
On ai02 it solved 17, 16 and 12. Both gained Timetable holdout 6
(38.70 and 19.84 seconds). On ai02 it also gained SC21 holdout 2
(51.16 seconds) and PCMAX mixed 20 (49.05 seconds, verified UNSAT).
The ai01 blockpuzzle timeout persisted in both BSAT versions. Mean
PAR-2 fell 5.3% and 9.2% below the earlier Kissat measurements.

## Fresh historical comparison

We froze [twelve new inputs](../benchmark_results/cdcl/fresh-inputs.json)
in `4180589` before measuring this package. We excluded the previous
study, separate and holdout inputs. The file hashes, GBD IDs and names
do not overlap those manifests. We reused the historical archive and
four million byte size limit from the [separate panels](ENTRY.md#separate-historical-panels).
The eligible prefixes with remaining cases were GracefulGraph, Kakuro,
SC21_Timetable, SC22_Timetable, Timetable, TimetableCNFEncoding,
VanDerWaerden, battleship, driverlog, ferry, grid, j30, magicSquare,
mrpp, rook, rphp, sokoban and sortnet. We took the first twelve by
ascending SHA-256 of the UTF-8 prefix, then the first eligible member
of each by SHA-256 of its name. TimetableCNFEncoding gets priority over
the shorter Timetable prefix. These families are a limited sample.

Each host ran both BSAT wrappers and the previously pinned Kissat
executable with a 120-second limit, rotating the order and keeping all
three runs of an input on one CPU. Each solved case required a checked
model or proof. The table reports solved counts and mean PAR-2 in
seconds, counting 240 seconds for each timeout.

| Host | Previous BSAT | New BSAT | Kissat |
|---|---:|---:|---:|
| [ai01](../benchmark_results/cdcl/scheduling-fresh-ai01.json.gz) | 4/12, 163.482 | 4/12, 163.669 | 6/12, 129.576 |
| [ai02](../benchmark_results/cdcl/scheduling-fresh-ai02.json.gz) | 4/12, 161.522 | 4/12, 161.537 | 6/12, 125.376 |

All three solved grid, mrpp, magicSquare and battleship. Kissat also
solved SC21_Timetable and SC22_Timetable. The new wrapper missed both
despite activating the intended timetable settings. The target of
more solves and 10% lower mean PAR-2 than Kissat remains open. Further
experiments on these cases count as development work.

## Timetable diagnostics after evaluation

On macOS we tried 17 further configurations each on fresh indices 1
and 7 at 60 seconds, with six workers. All 34 timed out. The
[follow-up archive](../benchmark_results/cdcl/scheduling-followup-macos.json.gz)
records the common flags and each row's additional switches in
`solver`. The trials varied restart triggers, reuse, phase saving,
branching, rephasing, inprocessing and startup. We kept the package
unchanged.

We also compiled the package with `-DBSAT_SEARCH_DIAGNOSTICS` and
ran the adaptive profile with `BSAT_TRACE_SEARCH=1`, `--accounting`,
`--stats` and binary proof logging. These two runs used a 70-second
wall limit. The archive includes samples at 5, 30 and 60 CPU seconds.
At the last sample, SC22 had spent 31.19 seconds in propagation and
made 4,107 stable restarts out of 4,691 total. SC21 had spent 29.32
seconds in propagation and made 4,106 stable restarts out of 4,992.
Instrumentation adds overhead. These samples identify where to
profile further, without establishing that fewer restarts would help.

### Avoiding writes to satisfied clauses

In a [separate macOS experiment](../benchmark_results/cdcl/scheduling-writes-macos.json.gz)
we delayed writing the first watched literal until after its value
test and omitted both literal writes when it was true. Four workers
ran seeds 2170 and 2171 in opposite orders with explicit
`--no-chrono --no-reuse-trail --diversify --local-watches --fast-input
--accounting --stats`. We used the six conflict limits from the
earlier CPU screen and 18,000 conflicts on each fresh timetable.
The archived digests here cover the uncompressed files.

Total CPU fell from 77.236 to 76.993 seconds and the inclusive
propagation timer from 29.609 to 29.399 seconds. Leaving the two
literals in their original order changed the propagation count in
12 of 16 pairs and the decision count in four. The small timing
difference therefore includes changes in search work. We dropped
the experimental change.

## Reproduction

Run these commands from `competition/c`.

```sh
for panel in pilot older fresh; do
    for file in benchmark_results/cdcl/scheduling-"$panel"-ai0*.json.gz; do
        python3 -B scripts/scheduling_panel.py "$file"
    done
done
for host in ai01 ai02; do
    python3 -B scripts/scheduling_panel.py benchmark_results/cdcl --regression "$host"
done
```

To collect a panel, use a dedicated working directory with the built
control in `base/`, its archive as `base.tar.gz`, DRAT-trim as `checker`
and inputs named `<gbd>.cnf.xz`. The fresh comparison also requires
`entry/`, `entry.tar.gz` and the reference executable as `kissat`.
Run the script with a new result path, `--collect ai01` or
`--collect ai02`, and `--panel pilot`, `--panel older` or `--panel fresh`.
It uses one numbered CPU per input, serial solver runs on each CPU,
and a rotation by input index plus host number. The script checks
compressed input digests and records executable and archive hashes.
