# Choice variables in focused search

Commit `99699da` builds the sequential source archive with SHA-256
`aa772dee5c9b0ea7d487520534351e0d897cc70f1d3c1a46a8240d3a66a1c9c3`.
The control is the [previous scheduling package](SCHEDULING.md) from
`6d58d6e`. Both use the same single-threaded adaptive wrapper.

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
