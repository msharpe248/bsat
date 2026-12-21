# BSAT CLI reference

Run `bin/bsat --help` for the options in a built executable. The CLI
starts with [default_opts](src/solver.c) and applies [command-line defaults](src/main.c).
Library callers should consult the [API contract](API_CONTRACT.md).

## Profiles

Use `--list-profiles` to see the [available profiles](ai/README.md#using-the-pilot).
`--profile NAME` sets defaults. Explicit switches take precedence in either
order. Use `--show-profile` with a DIMACS input to see the configuration
selected after parsing. Without an input it prints the requested settings.

For a competition entry, choose the launch flags once. Under the
[2026 sequential submission instructions](https://satcompetition.github.io/2026/nhr.html)
the organizers pass the input path and proof directory to `run.sh`.
[Different command-line configurations count as different entries](https://satcompetition.github.io/2026/rules.html).
Omitting `--profile` uses the competition defaults. The opt-in
[`competition-auto` profile](docs/PREPROCESSING.md#automatic-competition-profile)
uses fast input and picks a search configuration from the clauses.
Inspect the choice without solving, or run the same profile with proof output.

```sh
bin/bsat --profile competition-auto --stats --show-profile --features input.cnf
bin/bsat --profile competition-auto --binary-proof --proof proof.out input.cnf
```

Use `--profile competition-packing` to test automatic routing with the
packing VSIDS fallback. It keeps grid recovery and changes the search
settings only for recognized packing layouts on the `packing-sweep` route. See the
[paired packing experiments](docs/CONVENTIONAL.md#automatic-placement-with-two-search-settings).
The sequential wrapper selects `competition-adaptive`. It keeps the
packing rules, checks the exclusion pattern before graph coloring
search, and selects fixed VSIDS for the factored scheduling route.
Large timetable encodings can use either deeper stable restarts or
focused restarts from the root with a short burst after a stall.
Use `--[no-]diversify` to control these bursts. The second route
also uses `--choice-queue` to favor variables from positive and guarded
choices in focused search. Disable this with `--no-choice-queue`.
The separate
`--[no-]local-watches` switch limits cleanup to watch lists touched
by learned-clause deletion when the deleted set is small. Inspect
the settings with `--show-profile --features` and actual use with
`--stats`. See the [entry measurements](docs/ENTRY.md). The ordinary
CLI default and earlier competition profiles remain available.

For a graph coloring trial use `--profile direct-walk --tabu-walk`.
With `--profile competition-packing --tabu-walk`, the trial only
runs when the selector chooses direct walk and the choice rows meet
its preconditions. Use `--no-tabu-walk` to restore the standard walk.
The [coloring trial](docs/CONVENTIONAL.md#tabu-search-on-direct-choices)
is disabled in the ordinary CLI defaults.

Use `--profile competition-reflect` to add only the reflected model trial
to automatic routing. It keeps the usual backtracking and factoring settings.
See the [53-family comparison](docs/CONVENTIONAL.md#reflection-across-53-families),
[31 additional inputs](docs/CONVENTIONAL.md#fresh-inputs-for-reflection-and-selective-routing)
and [90-second check](docs/CONVENTIONAL.md#reflection-at-90-seconds).

The opt-in [`competition-search` profile](docs/PREPROCESSING.md#competition-search-profile)
adds rules for reflection, chronological backtracking and factoring.
[`competition-selective`](docs/PREPROCESSING.md#selective-competition-profile)
narrows the latter two rules using binary clause signs and density.
See the [paired comparisons](docs/CONVENTIONAL.md#longer-runs-and-competition-search)
for results by sample. Inspect the settings with
`bin/bsat --profile competition-search --show-profile --features --stats input.cnf`.

The `c route` line names the selected configuration. See the
[automatic profile results](docs/CONVENTIONAL.md#automatic-competition-profile)
for the new inputs and packing checks. The existing
`relations` profile enables its checks on every input and can additionally
select pair resolution or a direct walk. See [the mixed-input test](docs/CONVENTIONAL.md#one-configuration-for-mixed-inputs).

Use `--reason-bump=activity` (default) to raise numeric activity for
extra variables found through reasons. Use `off` to skip those extra bumps
or `both` to also move them up the variable queue. The experimental
`--profile focused-averages` excludes stable search from the focused
restart statistics. See [the comparisons](docs/CONVENTIONAL.md#conflict-priorities-and-restart-averages).

Use [`--profile search-clock` or `--profile paired-modes`](docs/SEARCH.md#decisions-and-restarts)
to change focused and stable phase lengths. Add
[`--binary-cover`](docs/PREPROCESSING.md#covering-a-clause-with-binary-implications)
to try bounded hyper-binary resolution before search.

The opt-in [`pair-resolution` profile](docs/PREPROCESSING.md#binary-alternatives)
looks for short clauses implied by both sides of a binary clause.
Use `--stats` to see how many resolvents passed the propagation check.

For guarded assignments and finite orders, try
[`--profile relations`](docs/PREPROCESSING.md#relations-profile).
This includes [`--adaptive-choice-walk`](docs/PREPROCESSING.md#model-searches)
to stop a stalled search over dense forbidden tuples. Use
`--no-adaptive-choice-walk` to restore its original budget.
Add `--fast-input` independently to speed up DIMACS parsing.
See the [55-family comparison](docs/CONVENTIONAL.md#relations-on-the-other-55-families).

For binary-linked choices, `--profile assignment` combines the timed
selector with both [assignment searches](docs/PREPROCESSING.md#binary-linked-choices).
Use `--stats` to see the cover nodes, walk moves and outcomes.

See [conventional search](docs/CONVENTIONAL.md#opt-in-profiles) for
`watch-local`, `mode-tiers`, `eager-prep`, `group-cover`, `fused-stable` and
`diversify`. For block puzzles, `packing-static` combines `packing` with
`--no-inprocess`. The `packing-vsids` profile also disables alternation
and phase saving and sets variable decay to 0.70. The `packing-sweep`
profile tries a second placement order within the same visit limit.
Use `factored` for explicit clause factoring. The CPU-only
[`specialists` selector](docs/CONVENTIONAL.md#automatic-specialist-selection)
can choose packing-sweep, group-cover, factored, pair-resolution or default after parsing.
The experimental `--profile mixed` uses the same specialist rules and
tries `--profile paired-modes --binary-cover` when none match. With LRAT
or `--preprocess-budget=0` it leaves defaults in place. Use
`--no-binary-cover` to disable the extra preprocessing on the fallback.
Use `--stats` to see `c route` and `--features --show-profile` to inspect
the options without solving.

## Feature Summary

| Feature | Default | Enable | Disable |
|---|---:|---|---|
| Alternating Focused (VMTF) / Stable (4-ary VSIDS) | ON | `--alternating` | `--no-alternating` |
| VMTF in all modes | OFF | `--vmtf` | — (`--vsids` only clears `--lrb`) |
| LRB/CHB branching | OFF | `--lrb` | `--vsids` |
| Chronological backtracking (`--chrono-levels 100`) | ON | `--chrono` | `--no-chrono` |
| Restart trail reuse | ON | `--reuse-trail` | `--no-reuse-trail` |
| Glucose EMA restarts (Focused) / Reluctant (Stable) | ON | `--glucose-restart-ema` | `--luby-restart` / `--no-restarts` |
| Phase saving | ON | `--phase-saving` | `--no-phase-saving` |
| 6-step Kissat-style target rephasing | ON | — | `--no-rephase` |
| Random phase diversification | OFF | `--random-phase` | `--no-random-phase` |
| Circular replacement watch search | ON | — | `--no-circular` |
| 3-state binary-aware clause minimization | ON | — | `--no-minimize` |
| Block-level all-UIP shrinking | ON | `--shrink` | `--no-shrink` |
| Binary-resolution minimization | ON | `--binary-minimize` | `--no-binary-minimize` |
| Dynamic LBD updates | ON | `--dynamic-lbd` | `--no-dynamic-lbd` |
| 3-tier used-clause retention | ON | `--protect-used` | `--no-protect-used` |
| On-the-fly subsumption and inprocessing subsumption | ON | — | `--no-subsumption` |
| Failed-literal probing, HBR & probing intersection | ON | — | `--no-probing` |
| [Work-based simplification rounds](docs/PREPROCESSING.md#simplification-rounds) | ON | `--inprocess` | `--no-inprocess` |
| Exact syntactic symmetry breaking (DRAT/RAT, skipped under `--lrat`) | ON | `--sym` | `--no-sym` |
| Structured Bounded Variable Addition (DRAT/RAT, skipped under `--lrat`) | ON | `--sbva` | `--no-sbva` |
| Standalone blocked clause elimination (BCE) | OFF | `--bce` | `--no-bce` |
| Standalone BVE / SCC / congruence / factoring | OFF | `--elim` / `--equiv` / `--congruence` / `--factor` | `--no-elim` (standalone BVE only) |
| Standalone WalkSAT local search hybridization | OFF | `--local-search` | — |
| [Partial-state phase advice](ai/COMPETITION.md) | OFF | `--ai-partial` | `--no-ai-partial` |
| Rephase walk extension on stalled search | OFF | `--adaptive-walk` | `--no-adaptive-walk` |
| Watch prefetch and redundant store avoidance | OFF | `--watch-cache` | `--no-watch-cache` |
| [Belief propagation for overlapping covers](docs/PREPROCESSING.md#overlapping-covers) | OFF | `--cover-bp` or `--cover-bp-deep` | `--no-cover-bp` |
| [Label tables](docs/PREPROCESSING.md#label-tables) | OFF | `--label-tables` | `--no-label-tables` |
| Inferred exact cover | OFF | `--assignment-cover` | `--no-assignment-cover` |
| Min-conflicts assignment walk | OFF | `--assignment-walk` | `--no-assignment-walk` |
| Pigeonhole matching | Automatic | — | `--no-matching` |
| Conditional support refutation | Automatic | `--support-budget N` | `--support-budget 0` |
| Initial walk on overlapping positive covers | Automatic on wide groups | `--cover-walk N` | `--cover-walk 0` |
| Weighted walk on sparse 3/4-CNF | Automatic | `--weighted-walk N` | `--weighted-walk 0` |
| Multi-core clause-sharing portfolio | 1 thread | `-j <n>` / `--threads <n>` | `-j 1` |
| Focused-then-alternating sequential portfolio | OFF | `--portfolio <sec>` | — |
| DRAT proof logging (text / binary) | OFF | `--proof <file>` / `--binary-proof` | — |
| Native LRAT proof logging (text / binary) | OFF | `--lrat <file>` / `--binary-lrat` | — |
| Core-guided Weighted Partial MaxSAT (RC2/OLL) | OFF | `--maxsat` / `.wcnf` | — |
| Native XOR-CNF (`x <lits> 0`, `x` as its own token) & Pseudo-Boolean (`.opb`) | auto / OFF | `x` lines / `--opb` / `.opb` | — |
| AllSAT / projected enumeration, Backbone & MUS | OFF | `--models` / `--project` / `--backbone` / `--mus` | — |
| Frozen-variable protection (C/Python API) | API | `bsat_freeze` / `solver_freeze` | `bsat_melt` / `solver_melt` |

---

## Option details

[Preprocessing](docs/PREPROCESSING.md) explains eligibility, budgets and
standalone passes. [Search](docs/SEARCH.md) covers CDCL, phase selection and
threaded solving. [Proof modes](docs/PROOFS.md) restrict the available passes.
Use either `--no-gauss` or `--adaptive-gauss`, and either `--congruence`
or `--no-congruence`. The CLI rejects both flags of a pair together.
Send `SIGUSR1` to the CLI for a progress report during search.

### Output & Diagnostics
```text
-h, --help                    Show help message
-v, --verbose                 Verbose runtime diagnostics (same as BSAT_VERBOSE=1)
    --debug                   Debug output (same as DEBUG_CDCL=1)
-q, --quiet                   Suppress output except result
-s, --stats                   Print statistics (default ON)
    --accounting              Report inclusive phase CPU and owned memory capacities
```

### Resource Limits & Parallelism

Proof output, multiple threads and `--portfolio` require a single decision
query. The CLI rejects these with OPB, MaxSAT, enumeration, backbone or MUS.
Multiple threads also exclude proof output and `--portfolio`. Native LRAT
excludes `--portfolio`. Use `--project` only with `--models`.

```text
-c, --conflicts <n>           Maximum conflicts (default unlimited)
-d, --decisions <n>           Maximum decisions (default unlimited)
-t, --time <sec>              CPU limit, wall time with multiple threads (default unlimited)
-j, --threads <n>             Parallel portfolio threads, 1..64 (default 1)
    --portfolio <sec>         Sequential focused slice then fresh alternating search
    --seed <n>                Deterministic per-solver random seed (default 1)
```

### Branching, Restarts & Phases
```text
--alternating / --no-alternating       Focused (VMTF) / Stable (VSIDS) alternation (default ON)
--vmtf / --lrb / --vsids               Select VMTF or LRB/CHB. --vsids only clears --lrb
--var-decay <f>                        VSIDS decay factor (default 0.95)
--vsids-rounding native|fused|split    Compiler choice (default), one rounding, or separate multiply and add
--var-inc <f>                          VSIDS initial increment (default 1.0)
--chrono / --no-chrono                 Chronological backtracking (default ON)
--chrono-levels <n>                    Backjump gap threshold (default 100)
--reuse-trail / --no-reuse-trail       Restart trail prefix reuse (default ON)
--glucose-restart                      Enable Glucose LBD restarts, keeping the EMA/AVG choice (default ON)
--glucose-restart-ema                  LBD EMA restarts (default ON)
--glucose-restart-avg                  Sliding-window LBD restarts (default OFF)
--glucose-fast-alpha <f>               Fast EMA decay (default 32/33 ≈ 0.970)
--glucose-slow-alpha <f>               Slow EMA decay (default 0.99999)
--glucose-min-conflicts <n>            Min conflicts between restarts (default 2)
--glucose-k <f>                        Threshold multiplier (default 10/11 ≈ 0.909)
--glucose-window-size <n>              AVG window size (default 50)
--luby-restart / --no-luby-restart     Luby sequence restarts (default OFF)
--luby-unit <n>                        Base Luby unit (default 100)
--restart-first <n>                    First geometric interval (default 100)
--restart-inc <f>                      Geometric multiplier (default 1.5)
--no-restarts                          Disable restarts and scheduled mode switches
--phase-saving / --no-phase-saving     Save phases across backtracks (default ON)
--random-phase / --no-random-phase     Random phase override (default OFF)
--random-prob <f>                      Random phase probability (default 0.01)
--no-rephase                           Disable target rephasing (default ON)
--rephase-interval <n>                 Conflicts between rephases (default 1000)
```

### Clause Management
```text
--max-lbd <n>                          Max LBD kept (default 30)
--glue-lbd <n>                         Glue clause LBD threshold (default 2)
--reduce-fraction <f>                  Fraction kept on reduction (default 0.5)
--reduce-interval <n>                  Initial reduction interval (default 1000)
--reduce-increment <n>                 Interval growth per reduction (default 100)
--protect-used / --no-protect-used     Tier-2 used-clause retention (default ON)
--dynamic-lbd / --no-dynamic-lbd       Refresh LBD during analysis (default ON)
--shrink / --no-shrink                 Block-level all-UIP shrinking (default ON)
--binary-minimize / --no-binary-minimize  Binary-resolution minimization (default ON)
--iterative-minimize                   Accepted for compatibility, no effect
--minimize-budget <n>                  Work cap per minimization (default 10000)
--no-minimize                          Disable clause minimization
--no-subsumption                       Disable OTFS and inprocessing subsumption
--subsume-budget <n>                   Subsumption candidate cap (default 128)
--no-circular                          Disable circular watch scanning
```

### Preprocessing and inprocessing
```text
--inprocess / --no-inprocess           Full tick-budgeted inprocessing (default ON)
--inprocess-interval <n>               Conflicts between light simplification rounds on the
                                       assumption/reuse/--factor/--local-search path
                                       (default 10000). The default one-shot pipeline is
                                       scheduled by work ticks instead
--preprocess-budget <n>                Initial work budget (default 1000000, 0 skips default passes)
--sbva / --no-sbva                     Structured BVA, proof-producing DRAT/RAT (default ON)
--no-gauss                             Skip GF(2) extraction
--adaptive-gauss                       Skip GF(2) at ≥4096 eligible clauses if ≥90% binary
--sym / --no-sym                       Exact syntactic symmetry breaking (default ON)
--no-probing                           Disable failed-literal probing
--bce / --no-bce                       Standalone BCE preprocessing (default OFF)
--elim / --no-elim                     Standalone BVE (default OFF)
--elim-max-occ <n> / --elim-grow <n>   Standalone BVE bounds (defaults 10 / 0)
--equiv / --equiv-budget <n>           Standalone SCC pass (default OFF / 1000000)
--congruence / --congruence-budget <n> Standalone congruence pass (default OFF / 100000000)
--no-congruence                        Skip automatic gate closure
--factor / --factor-budget <n>         Binary/ternary factoring (default OFF / 100000000)
--factor-max-variables <n>             Fresh-variable cap for --factor (default 1024)
--factor-min-gain <n>                  Min net clause saving for --factor (default 1)
```

### Initial checks and local search

```text
--no-matching                          Skip the pigeonhole check
--support-budget <n>                   Conditional support nodes (60000000, 0 disables)
--cover-walk <n>                       Cover flips (500000 on wide groups, 0 disables)
--weighted-walk <n>                    Weighted flips (3000000 at 1024+ clauses, 0 disables)
--local-search                         Standalone WalkSAT hybridization (default OFF)
--ls-interval <n> / --ls-max-flips <n> WalkSAT interval / flip cap (5000 / 100000)
--ls-noise <f> / --ls-save-phases      WalkSAT noise (0.5) and phase feedback (default OFF)
```

### Proofs, input and query modes

```text
--proof <file>                         Write DRAT proof to file
--binary-proof                         Use binary DRAT format
--lrat <file>                          Write native linearly checkable LRAT proof
--binary-lrat                          Use binary LRAT format (with --lrat)
--fast-input                           Read short DIMACS integers directly from the buffer
--opb                                  Parse & solve Pseudo-Boolean (.opb) input
--maxsat                               Parse & solve Weighted Partial MaxSAT (.wcnf)
--models <n|all>                       Enumerate up to n (or all) models (AllSAT)
--project <v1,v2,...>                  Project --models enumeration onto listed variables
--backbone                             Compute exact global backbone literals
--mus                                  Extract Minimal Unsatisfiable Subset (MUS)
```

### Exit Codes
`10` SAT (also `--models` / `--backbone` on satisfiable input), `20` UNSAT
(also `--mus`), `30` `s OPTIMUM FOUND` (`.wcnf`, and `.opb` with an objective),
`0` UNKNOWN / resource limit, `1` usage, input, I/O, or internal error.
