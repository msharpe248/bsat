# Choice variables in focused search

Commit `99699da` builds the sequential source archive with SHA-256
`aa772dee5c9b0ea7d487520534351e0d897cc70f1d3c1a46a8240d3a66a1c9c3`.
The control is the [previous scheduling package](SCHEDULING.md) from
`6d58d6e`. Both use the same single-threaded adaptive wrapper.

On both Linux hosts BSAT solved every case Kissat solved on the
[new timetable](#new-timetables) and [mixed](#mixed-evaluation)
samples, plus two extra cases per sample. Mean PAR-2 improved by
more than 10% on each sample and host. These are small historical
samples with short limits. The mixed wins came from existing solver
capabilities. Only the timetable comparison included the previous
package as a control.

The new [queue policy](PREPROCESSING.md#adaptive-competition-profile)
seeds both branching orders from positive clauses and wide choices
with one negative guard. It limits conflict-driven promotions in the
move-to-front queue to variables from those clauses. Other variables
remain in the queue and keep earning VSIDS activity. This lets stable
search prioritize a variable even if it never appears in a choice.
The policy changes decision order only. It infers no extra constraints.

## Development experiments

The two misses in the [earlier comparison](SCHEDULING.md#fresh-historical-comparison)
were SC22 at index 1 and SC21 at index 7. They are now development cases.
The [macOS archive](../benchmark_results/cdcl/queue-screen-macos.json.gz)
records the following experiments.

* At 30 CPU seconds, counting conflicts for stable restarts reduced
  restart counts from 2,329 to 436 on SC22 and 2,488 to 556 on SC21.
  Propagation still took 15.36 and 14.50 CPU seconds. These are
  instrumented samples from separate runs using the earlier package
  with the same diagnostic build options as in the previous study.
* Six variations of paired modes and fixed VSIDS (`paired`) timed out
  on both inputs at 60 seconds. Six initial order changes (`boost`)
  also timed out. They included reversing the initial queue, seeding
  from positive clauses with and without heap priorities, limiting
  those clauses to width 16 or greater, seeding wide mixed clauses
  and setting positive phases.
* Extending the phase walk to large instances (`walk`) solved SC21
  twice in twelve runs. Modes 1–3 used 10,000, 50,000 and 100,000
  flips with a 60-million work budget. Modes 4–6 repeated these limits
  while keeping the first stable mode. The archive excludes these
  solver changes from the packaged entry.

The Linux trials used six temporary policies. Modes 1, 2 and 3
restricted queue promotions to positive clauses of width at least
two, the union of those clauses and guarded choices, and guarded
choices alone, respectively. A guarded choice has one negative literal
and at least four positives. Modes 4–6 applied the corresponding
restriction to numeric activity bumps too. Mode 0 used the old wrapper.

On the two development cases the hosts ran all 14 jobs on separate
CPUs with a 120-second solver limit. On the eight older cases each
host ran modes 0, 2 and 5 in rotating order on one CPU per case with
a 60-second limit. All SAT results required model verification. Each
cell gives verified solves and mean PAR-2 in seconds. A timeout costs
twice the limit.

| Sample | Host | Previous | Queue filter (2) | Both filters (5) |
|---|---|---:|---:|---:|
| [Development](../benchmark_results/cdcl/queue-priority-ai01.json.gz) | ai01 | 0/2, 240.000 | 2/2, 40.639 | 2/2, 36.135 |
| [Development](../benchmark_results/cdcl/queue-priority-ai02.json.gz) | ai02 | 0/2, 240.000 | 2/2, 26.966 | 2/2, 25.568 |
| [Older](../benchmark_results/cdcl/queue-transfer-ai01.json.gz) | ai01 | 1/8, 109.745 | 4/8, 67.767 | 4/8, 67.348 |
| [Older](../benchmark_results/cdcl/queue-transfer-ai02.json.gz) | ai02 | 2/8, 101.037 | 4/8, 65.826 | 4/8, 65.318 |

Only modes 2 and 5 solved the development pair. Both also solved
both inputs on macOS at seeds 2172 and 2173. Mode 5 was slightly
faster in these small samples. We chose mode 2 to preserve VSIDS
feedback for variables outside the guessed choice structure.

## Search work

We used four macOS workers on the two development inputs and older
indices 0, 2, 6 and 7. Each run used a 5,000-conflict cap with
`--no-chrono --no-reuse-trail --diversify --local-watches --stats`.
We reversed the order of `--choice-queue` and `--no-choice-queue`
between seeds 2175 and 2176. We chose the common cap after a
12,000-conflict trial solved older index 2 at 11,965 conflicts.
The replayed model passed independent verification.

| Total over 12 runs | Disabled | Enabled |
|---|---:|---:|
| Decisions | 58,281,166 | 4,990,040 |
| Propagations | 498,194,654 | 345,041,712 |
| Restarts | 4,888 | 1,224 |
| Solver CPU (s) | 26.999 | 21.601 |

These runs reached different conflicts. They measure the cost of
reaching the cap, including startup. They do not measure the speed of
an individual propagation or predict time to a solution.

## New timetables

We excluded the earlier study, separate, holdout and fresh inputs
from the historical archive. Within each of the prefixes
`SC21_Timetable_`, `SC22_Timetable_` and `Timetable_` we sorted
the remaining files of at most four million bytes by SHA-256 of the
UTF-8 name and took the first four or all if fewer. The resulting
[eleven cases](../benchmark_results/cdcl/queue-inputs.json) have
distinct names, GBD IDs and file digests. We froze the sample and
the candidate archive before timing them.

On each machine all three solvers ran serially on one CPU per input,
rotating the order by host and input index. The hosts ran different
inputs concurrently. The 120-second limit includes proof generation.
Models and UNSAT proofs are checked outside the timer. A timeout
contributes 240 seconds to mean PAR-2. The table gives verified
solves and mean PAR-2 in seconds.

| Host | Previous BSAT | Choice queue | Kissat |
|---|---:|---:|---:|
| [ai01](../benchmark_results/cdcl/queue-evaluation-ai01.json.gz) | 1/11, 228.336 | 4/11, 173.121 | 2/11, 207.258 |
| [ai02](../benchmark_results/cdcl/queue-evaluation-ai02.json.gz) | 1/11, 223.890 | 4/11, 166.294 | 2/11, 202.816 |

Both hosts solved the same cases. All three solvers solved index 9.
The candidate and Kissat solved index 3. Only the candidate solved
8 and 10. All four were SAT. The candidate lowered mean PAR-2 by
16.5% on ai01 and 18.0% on ai02 relative to Kissat. These results
cover only this family and a single seed per input.

The same jobs appended the two development cases at indices 11 and
12. Those results are excluded above. On ai01 the candidate solved
them in 44.02 and 30.07 seconds, compared with 43.29 and 68.23 for
Kissat. On ai02 the times were 29.80 and 24.09 seconds for BSAT and
25.59 and 61.00 seconds for Kissat. The old wrapper timed out on both
machines on both inputs.

The adaptive profile selected the new queue on eight of the eleven
new inputs, seven of eight older cases and both development misses.
The other ten inputs in the previous twelve-case panel were unchanged.
On all 31 cases `--no-choice-queue` restored the control profile
settings. We measured this with `--show-profile --features`.

## Mixed evaluation

The [mixed sample](../benchmark_results/cdcl/mixed-queue-inputs.json)
uses the same historical archive, four-million-byte limit and filename
ordering. We excluded all previous panels including the eleven new
timetables. Of the eighteen prefixes from the
[preceding study](SCHEDULING.md#fresh-historical-comparison), fifteen
still had eligible cases. We took the first case from each. Names,
GBD IDs and SHA-256 digests are disjoint from the earlier manifests.

The same package and pinned Kissat ran on one CPU per case under the
same 120-second limit, reversing solver order by host and index. The
table gives verified solves and mean PAR-2 in seconds.

| Host | BSAT | Kissat | BSAT reduction in mean PAR-2 |
|---|---:|---:|---:|
| [ai01](../benchmark_results/cdcl/queue-mixed-ai01.json.gz) | 8/15, 122.930 | 6/15, 153.089 | 19.7% |
| [ai02](../benchmark_results/cdcl/queue-mixed-ai02.json.gz) | 8/15, 119.624 | 6/15, 151.324 | 20.9% |

Both solvers solved battleship, driverlog, ferry, grid, mrpp and
sortnet. Kissat was faster on grid and BSAT on sortnet. BSAT also
found a model for GracefulGraph and produced a checked UNSAT proof
for rphp on both machines. The new queue activated only on
TimetableCNFEncoding, a shared timeout. All verified verdicts agreed.

## Regression on 74 earlier inputs

We reran the wrapper at 60 seconds on the earlier 24 development,
26 mixed and 24 holdout cases. The previous BSAT and Kissat columns
reuse earlier runs on the same machines. The comparisons match
input identities, checker, CPU assignments and solver limits. Timing
variation is possible across runs. These panels include tuning data.

| Host | Previous BSAT | Choice queue | Earlier Kissat |
|---|---:|---:|---:|
| [ai01](../benchmark_results/cdcl/queue-recheck-ai01.json.gz) | 40/74, 58.552 | 44/74, 53.095 | 39/74, 61.840 |
| [ai02](../benchmark_results/cdcl/queue-recheck-ai02.json.gz) | 45/74, 52.349 | 47/74, 48.756 | 42/74, 57.622 |

Every solve from the previous BSAT run was retained on each host.
Both gained Timetable and TimetableCNFEncoding at mixed indices 5
and 6. On ai01 the candidate also gained SC21 at holdout index 2
and magicSquare at holdout index 16. The queue changed settings on
seven of 74 inputs, all timetables. The 55.34-second magicSquare
solve is close to the limit and cannot be attributed to the policy.
Mean PAR-2 was 14.1% and 15.4% below the earlier Kissat runs.

Kissat still had five exclusive solves on ai01 and two on ai02.
GracefulGraph-K05-P02 and knight_16 were the two shared gaps.

## Sensitivity to the seed

The [macOS follow-up](../benchmark_results/cdcl/queue-followup-macos.json.gz)
used the packaged executable with the adaptive profile, binary proofs,
statistics and explicit seeds. Each solved run passed the corresponding
model or proof check.

* At 120 seconds, GracefulGraph solved seven of eight seeds (2185–2192).
  The successful runs ranged from 13.67 to 111.10 seconds with median
  56.40. Seed 2190 timed out. The rphp proof verified at all eight
  seeds, with median solver time 0.016 seconds. These checks used
  four workers. They test repeatability of the two mixed wins on a
  different machine and do not constitute another paired comparison.
* At 60 seconds, both original timetable misses solved at all eight
  seeds (2177–2184) with and without diversification. Disabling it
  gave identical decision and conflict counts across seeds on each
  input. With it enabled the counts varied. The sweep provides no
  evidence of a solve-count gain from changing diversification.
* All seven new timetable cases missed by both solvers became
  development cases after evaluation. On indices 0–2 we ran the
  package settings, forced the queue and then also enabled the
  older timetable restart settings. On indices 4–7 we tried the
  package settings, chronological search with prefix reuse, deeper
  restarts and stable restarts counted in conflicts. All 25 runs
  timed out at 60 seconds. We kept the existing thresholds.

## Validation

All 94 C test programs passed. The focused queue and VMTF tests also
passed with address and undefined behavior sanitizers. On macOS the
unpacked archive passed 10,670 truth-table, model and proof checks
with seed 20260906. The same wrapper passed 507 cases with seed 2174
on each of macOS, ai01 and ai02, including 251 SAT answers and 256
UNSAT certificates. The wrapper also solved all 204 SATLIB coloring
inputs on macOS with model verification and a five-second limit.
The archive rebuilt byte-for-byte from the committed source.

## Reproduction

From `competition/c`, validate and summarize the packaged runs using
the following commands. The timetable report prints the two development
cases separately.

```sh
for host in ai01 ai02; do
    for sample in evaluation mixed; do
        python3 -B scripts/scheduling_panel.py "benchmark_results/cdcl/queue-$sample-$host.json.gz"
    done
    python3 -B scripts/scheduling_panel.py benchmark_results/cdcl --regression "$host" --panel queue
done
```

To collect a new comparison, use the directory layout in
[the scheduling guide](SCHEDULING.md#reproduction). Use the package
from `99699da` for `entry` and the package from `6d58d6e` for `base`.
Supply the input files by GBD ID. With `--panel queue` include the
eleven new inputs and indices 1 and 7 of `fresh-inputs.json`. With
`--panel mixed-queue` supply the fifteen mixed inputs and omit the
control. Run `scripts/scheduling_panel.py` by absolute path from the
working directory, with a new output filename and `--collect ai01`
or `--collect ai02`. Reserve CPUs 0 through 12 for the former panel
and 0 through 14 for the latter.
