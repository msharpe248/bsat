# CDCL search

Follow `solve_internal_account_impl` in [solver.c](../src/solver.c) after
[preprocessing](PREPROCESSING.md). At each step BSAT propagates to a fixed
point, analyzes a conflict if one occurs, or picks another decision. A root
conflict proves UNSAT. Before returning SAT, BSAT reconstructs eliminated
variables and checks the original formula and assumptions.

## Bounded circuit check

After 4,096 conflicts the CLI tries [circuit.c](../src/circuit.c) once. It
groups short clauses by highest variable. Each group must leave its output
free or allow at most one value for each pattern of up to three earlier
variables. A pattern that permits neither output eliminates that assignment.
The check evaluates all free inputs in batches of 2,048 assignments and
tests any longer clauses directly. Only an empty set of surviving assignments
proves UNSAT. A survivor or an unsupported formula resumes CDCL.

Limits are 32 free inputs, 4,096 variables, 100,000 input words and 256
literals across longer clauses. Enumeration can be expensive near the input
limit. Use `--no-circuit` to disable it. Proof modes, assumption queries,
retained learning, zero preprocessing budget and explicit decision or
conflict limits bypass it. Only worker zero tries it in parallel search.
Library defaults leave it off.

## Propagation and reasons

[Watch lists](../src/watch.c) put binary implications first. A tagged binary
watch supplies the other literal directly. For a longer clause, a true blocker
avoids loading the clause. Otherwise the solver looks for a replacement watch,
scanning from its saved position and wrapping around. If none is available,
the remaining watch determines whether the clause propagates or conflicts.

During search the literal cache lets the solver test both kinds of watch
for satisfaction before dispatch. Only long-clause blocker hits count as
skips. A retained watch needs copying only after a previous watch moved.
The fast loop charges visits once per list and counts replacement scans
by the distance traveled in each range. On conflict it charges the prefix
through the conflicting watch. Work-limited propagation keeps its
per-inspection checks. `--watch-cache` also prefetches the next queued
literal's watch list.

Keep these invariants when changing the hot loop.

- Preserve the unread tail of a watch list when propagation stops early.
  A conflict can interrupt traversal before a later watch is processed.
- The authoritative variable values and the literal-indexed `lit_values`
  cache must agree while the cache is live. Resynchronize after code that
  updates assignments with the cache disabled, including portfolio imports.
- An active long-clause reason keeps its implied literal first. This lets
  `clause_locked` test one variable. Never delete or strengthen a locked
  reason. Implicit binary reasons must also be visible to conflict analysis.

## Learning and backtracking

First-UIP analysis resolves the conflict backwards through reasons until
one literal remains at the highest conflicting level. BSAT minimizes the
clause using a bounded, binary-aware traversal, block-level shrinking and
[binary resolution](../src/minimize.c). For example, `a ∨ b ∨ R` and
`a ∨ ¬b` imply `a ∨ R`. Keep the asserting literal `a`. If a redundancy
check exhausts its budget, retain the unproved literal.

Search chooses the second watch and computes the jump level after
minimization. Other callers of `solver_analyze` can request the earlier
level by passing an output pointer. With `--accounting --stats`,
`Analyzed literals` and `Final literals` measure learned clause lengths
summed before and after all three stages. `Shrink inspections` includes
reason checks made while trying to collapse a block. Subtract shrink
and binary counts from minimization totals to isolate the recursive pass
when binary closure is disabled.

With `--level-minimize`, BSAT retains the earliest remaining literal at
each decision level during recursive minimization after block shrinking.
Earlier assignments on that level cannot reach another earlier source
in the clause. Keeping a literal is conservative. It frees part of the
shared inspection budget for the remaining levels, so the final learned
clause can change. Binary resolution still runs. `Level skips` counts
avoided checks on literals with a reason. The switch defaults to off
and has no effect with `--no-shrink`, `--no-minimize` or LRAT.

The optional `--binary-closure` pass extends binary resolution for clauses
of at most 30 literals and LBD at most 6. Given `a ∨ x` and `¬x ∨ ¬b`,
falsifying `a` forces `b` false. The solver can therefore drop `b` from
`a ∨ b ∨ R`. It first follows implications from the asserting literal.
Each additional root must remain in the clause so a cycle can never
remove its own premise. The queue holds 64 signed literals. At most 256
additional watch inspections come from the remaining binary minimization
budget. Statistics report these checks and their removals separately.
Use `--selective-closure` to restrict traversal to clauses with at least
11 literals, measured before direct resolution. Shorter clauses retain
direct resolution. `Closure skipped` counts eligible clauses sent to
direct resolution by this size test. `Closure calls` counts traversals.
The last of `--binary-closure`, `--selective-closure` and
`--no-binary-closure` selects full, selective or disabled operation.
Disabling minimization or binary minimization disables this extension.
LRAT retains direct resolution because its hints record one binary reason
per removal. Text and binary DRAT support the extension. The
[competition comparisons](CONVENTIONAL.md#binary-closure-in-conflict-analysis)
show why this remains opt-in.

Chronological backtracking separates a literal's **logical level** from its
position on the trail. An implication inherits the highest level among all
its antecedents, including unwatched ones. For a long unit clause, the
triggering watch supplies a lower bound. The current decision level is
an upper bound. When they coincide, propagation can skip all unwatched
level reads. A late trigger at a lower logical level still requires a
scan until the upper bound is reached or the tail ends. Both propagation
paths use this rule. Replacement inspections still count in full.

If the ordinary backjump would skip more than `--chrono-levels` levels,
BSAT keeps the preceding decision level. The learned assertion keeps
its logical jump level. A unit remains a root fact.

The optional `--chrono-mode focused` or `--chrono-mode stable` permits
this shorter backtrack only in the named mode. The other mode jumps
to the assertion level. The default is `both`. Mode changes affect
only the next backtrack decision. The solver keeps the same rules for
reason levels and watch repair throughout the solve. With alternation
off, the initial mode is focused. An explicit mode prevents the
competition search profiles from disabling chronological backtracking.
`--no-chrono` still disables it in both modes. See the
[ATCO order comparison](CONVENTIONAL.md#chronological-backtracking-by-search-mode).

This makes a simple trail truncation unsafe. During backtracking, filter the
suffix by logical level, preserve order, repair trail positions and repropagate
the retained suffix. Invalidate saved phase prefixes if their contents moved.
Normalize the conflict to its actual highest level and repair long-clause
watches before analysis. [test_chrono.c](../tests/test_chrono.c) exercises
these interactions.

## Decisions and restarts

By default BSAT alternates modes on a growing work schedule. Literal block
distance (LBD) counts distinct non-root levels represented in a clause.

| Mode | Decision order | Phase and restart policy |
|---|---|---|
| Focused | [Variable move-to-front](../src/vmtf.c) queue | Saved polarity, fast and slow LBD averages, priority-based trail reuse |
| Stable | VSIDS activity on an indexed 4-ary heap | Target polarity and reluctant doubling restarts |

For school timetables, `--profile timetable-search` combines
`--stable-conflicts` with `--reuse-rank`. It uses the standard search
engine. The separate `timetable` profile attempts a repair before CDCL.
Explicit negative switches override either setting in any order.
In [paired timetable tests](CONVENTIONAL.md#signed-symmetry-and-reuse-ranking),
`--stable-conflicts` alone performed best. Keep the combined profile
for experiments.

During symmetry detection, `--row-order` gives each variable in the first
128 detected exact-one rows a single priority bump. The pass visits rows
of length 4 through 64 in increasing order, so wider rows tend to lead
the focused queue. VSIDS receives the width as an activity bonus. The
`Row priorities` statistic counts variables. This flag works independently
of `--signed-rows` and requires the same preprocessing conditions.

With `--decision-guard`, a focused run of 32 decisions without a
conflict or restart switches to VSIDS for subsequent decisions until
either event. The phase and restart rules stay unchanged. The counter
`Guarded decisions` measures actual heap decisions under the override.
The guard is off by default. It requires alternating search and skips
assumptions, retained queries and other decision controllers. Explicit
branching choices disable it. The last enabled option wins among this
guard, `--adaptive-branch` and `--periodic-branch`.

With `--uip-bonus`, VSIDS awards one extra activity increment to
the asserting variable of a minimized learned clause with at most 16
literals and LBD at most four. This keeps the queue order intact and
can influence a later stable phase. Pure VMTF and LRB skip the bonus.
`UIP bonuses` counts these increments. The option defaults to off.

Focused search [preserves relative queue order](CONVENTIONAL.md#sorting-the-focused-queue)
when moving a batch of conflict variables to the front.

The default first switch counts preprocessing work. With
`--profile search-clock`, the first million work ticks start just before
the main search loop. The following intervals retain the default 50%
growth up to 100 million ticks. With `--profile paired-modes`, focused
search starts with 1,000 conflicts and adds 1,000 per return to focused
search up to 64,000. Each stable phase receives the preceding focused
phase's measured work, including any overshoot before the restart check.
Both profiles require alternation and restarts. They leave the restart
triggers within each phase unchanged.

For resource-constrained project scheduling, try the experimental
`--profile project-scheduling`. It is shorthand for
`--profile paired-modes --binary-cover --stable-conflicts --selective-closure`.
It combines the paired phase schedule with binary preprocessing, counts
stable restart intervals in conflicts, and follows binary implications
on longer learned clauses. Use `--no-binary-cover`, `--no-stable-conflicts`
or `--no-binary-closure` to remove a component, or `--binary-closure` to
include shorter learned clauses. Explicit flags take precedence in either
order. This profile must be requested by name. The existing `scheduling`
profile still disables alternation. See the
[held-out comparison](CONVENTIONAL.md#held-out-j30-results) for the
impact of individual options. The profile did not add solves on
[other competition schedules](CONVENTIONAL.md#scheduling-transfer-to-other-families)
or [synthetic job shops](CONVENTIONAL.md#generated-job-shops).
On those order-encoded job shops, default BSAT with
`--preprocess-budget=0` saved time while retaining periodic simplification.
See the [startup comparison](CONVENTIONAL.md#job-shop-preprocessing-costs).

### Adaptive branching

`--adaptive-branch` samples VSIDS and VMTF for 512 learned clauses
each. It uses the order with the smaller product of work ticks and
summed LBD for the next 3,072 learned clauses. Ties favor VSIDS. Probe
order reverses on each new pair. Each sample starts at the current
work counter, excluding startup preprocessing from the comparison.
Restart triggers and phase selection still use the normal modes.
The two win counts in `--stats` count completed sample pairs.

Use `--adaptive-branch --no-alternating` to keep both orders available
while using focused restarts throughout. With adaptive branching off,
`--no-alternating` still uses the fixed order. Explicit `--vsids`,
`--vmtf` or `--lrb` take precedence over `--adaptive-branch` in either
CLI order. Horizon, continuation and decision controllers,
assumption queries and retained learning bypass the experiment.
Use `--no-adaptive-branch` to turn it off. The default stays off.
The [focused restart comparison](CONVENTIONAL.md#adaptive-branching-with-focused-restarts)
shows how much the effect varies across inputs.

For a control, use `--periodic-branch`. It runs the same paired
probes but always holds the first order, which alternates between
pairs. Over two complete cycles each order therefore receives 4,096
learned clauses. The counts in `--stats` report holds. If both adaptive
and periodic flags are supplied the last enabled controller wins.
Explicit branching choices take precedence over either controller.

### Separating stable-phase behavior

Two independent controls isolate the effects of changing phases.
`--stable-saved-phases` skips the stable target override and uses the
normal focused polarity choice. `--stable-focused-restarts` applies
the configured focused restart trigger during stable phases too,
instead of the reluctant countdown. It leaves the stable restart
level at zero. Neither changes the mode clock, phase update schedule
or variable order. Both default to off and require stable phases to
have any effect. See the [Gripper comparison](CONVENTIONAL.md#stable-restart-triggers-and-polarity-on-gripper-10u)
for the isolated and combined effects.

### Restart triggers

Focused search restarts when the fast LBD average rises above the slow
average by the configured margin. A surge in trail length can postpone the
restart. A mode switch also triggers a restart, so `--no-restarts` disables
these scheduled switches too.

Two opt-in controls isolate restart behavior. `--random-bursts` samples
variables for up to eight decisions following a focused VMTF restart,
starting after 512 conflicts and spacing bursts at least 512 conflicts apart.
Each decision tries at most 16 samples before using normal queue order.
The chosen variable still uses the usual phase policy. A mode switch ends
a burst. `--stable-conflicts` counts conflicts for the stable reluctant
doubling interval. The default counts restart checks. The exact-cover
trial always counts conflicts.

The optional `--deep-restarts` delays a due stable restart while the
decision level is at least 1,024 and fewer than 1,024 conflicts have
occurred since the last restart or mode switch. Both thresholds use
the base reluctant interval. The countdown stays due. At the next
consistent propagation point, a shallower trail or enough conflicts
lets the restart proceed. A mode switch still takes priority. The
`Deep restart delays` statistic counts postponed checks, including
repeated checks during the same interval.

`--adaptive-restarts` adds an early exit. After at least 32 conflicts
in this interval it allows a due restart when fast LBD exceeds slow
LBD by the focused trigger margin (10% by default). The test reuses
the existing exponential averages. With `--focused-averages`, stable
conflicts cannot refresh them, so protection follows the fixed rule.
`Restart releases` counts these early exits. The last enabled option
among `--deep-restarts` and `--adaptive-restarts` wins.

Both guards apply only to the default stable countdown. They have no
effect on focused triggers, `--stable-conflicts`, exact-cover trials
or `--stable-focused-restarts`. Both default to off. Use the
corresponding `--no-` option to disable either. See the
[work comparison](CONVENTIONAL.md#delaying-restarts-on-deep-trails).

Move variables involved in the same conflict as a batch, oldest first. This
preserves their previous relative priority regardless of graph traversal
order. When a variable becomes unassigned, make it reachable by the queue
scan again. After any restart finish pending propagation before deciding.
[Certified queries](INCREMENTAL.md#certified-queries) can keep an assumption
prefix across restarts.

## Phases and walks

Level-zero rephasing cycles through best trail, walk, positive, best trail,
walk and negative. Refresh the stable target array when saved polarities
change during rephasing. Otherwise the next decision can restore a stale
target. The bounded ProbSAT walk weights choices by `(1 + break)^(-2.3)`.
A promising partial assignment can guide later decisions.

With `--row-phases`, the two uniform resets choose one positive saved
polarity per disjoint positive input clause of length 4 through 8. The
others in each selected clause become negative. This heuristic uses a
separate seeded random stream and imposes no assignments. It requires
phase saving, no assumptions or retained queries, at most 4,096 variables
and at most 200,000 input entries including clause terminators.
`Row phases` counts selected clauses across resets.

### Reflected choice sequences

`--mirror-choices` tries a bounded SAT model search before ordinary
preprocessing. [The implementation](../src/mirror.c) reads positive
clauses in input order. For every negative triple, the three row
indices must satisfy `i + j + d = k` for a single positive offset `d`
and zero-based `i < j < k`. Variables joined by a triple receive the
same color label. Shared variables use their last row, and the trial
skips the prefix containing shared choices.

For a sequence of `n` rows the trial equates matching colors at row
indices summing to `n - d`. These extra equations belong only to a
private solver capped at 350,000 conflicts. The main solver accepts
only a complete model that satisfies all original clauses and root
values. A failed trial resumes ordinary search with no new clauses.
`Mirror pairs`, `Mirror conflicts` and `Mirror model` report the trial
separately from the main search. Total elapsed time includes both.

The option targets 16–512 rows of width 2–8, at most 4,096 variables
and 300,000 input entries. It requires at least three negative triples
per row on average. It skips assumptions, retained queries, journals,
LRAT, root assignments, disabled preprocessing and queries with
decision or conflict limits. A time limit applies to both searches.
See [the Schur comparison](CONVENTIONAL.md#signed-choices-and-schur).

`--relaxed-mirror` replaces strict equalities with a shared exception
variable for both directions of every matching color in a row pair.
A [sequential counter](../src/pb_enc.c) permits one exception per
16 linked row pairs, rounded up. For 75 pairs the limit is five.
`Mirror mismatches` counts row pairs differing on a shared color in
an accepted model. This can be smaller than the number of true
exception variables. The counter and exceptions remain private.

`--partial-mirror` leaves the innermost eighth of the row pairs free,
rounded up. All remaining pairs keep the strict equalities. The
private solver uses no extra variables for this variant. With 75
row pairs it leaves ten free. `Mirror limit` reports the number of
omitted pairs or the exception budget for the last trial.

These switches are independent. If several are enabled, BSAT tries
strict, partial and relaxed reflection in that order, stopping at the
first verified model. Each trial has its own 350,000-conflict cap.
`Mirror conflicts` totals the private searches. `Partial conflicts`
and `Relaxed conflicts` report each alternative separately, and
`Mirror pairs` counts the last trial's linked variable pairs.

### Periodic local search

The optional periodic [WalkSAT search](../src/local_search.c) uses its own
assignment and respects root facts. A Fenwick tree selects an unsatisfied
clause by rank in logarithmic time while preserving clause order for a given
random draw. The walk's `break_count` represents clauses
broken minus clauses made by a flip. Update all affected neighbors when a
clause gains or loses its sole true literal. A failed walk preserves the
CDCL trail. `--ls-save-phases` can retain improved polarity hints.

A successful walk installs a complete model. Update values, levels and trail
positions together, clear arena and binary reasons, invalidate cached prefixes
and set `qhead == trail_size`. The [transfer test](../tests/test_model_transfer.c)
checks metadata as well as the assignment.

## Reduction and garbage collection

For inputs of at most 100,000 words with no binary or shorter clauses,
collection uses a fixed cost of 12 words per clause header, including on
release builds. This keeps the collection trigger and search schedule
consistent when diagnostic counters change the record size. Actual memory
usage and relocation still use the physical record layout.

Keep units, binaries, low-LBD clauses and active reasons. Recent use gives
middle-tier clauses temporary protection. With default settings the two LBD
thresholds start at 2 and 6. On formulas with at least 300 variables and
1,000 usage samples they adapt to the median and 90th percentile, bounded
to 2–3 and 5–8. The remaining candidates compete on LBD and activity.

With `--age-glue`, nonbinary clauses at or below the first threshold
enter the same ranking as other candidates once unlocked and out of
use credit. This includes new clauses without credit. With
`--no-protect-used`, only the lock check applies to these clauses.
The retention fraction applies to the expanded pool, so even when
all low-LBD clauses survive they can displace higher-LBD clauses.
`Glue candidates` counts entries into ranking, including repeat entries
across reductions. `Glue deleted` counts actual deletions from that group.
The option is off by default.

The opt-in `--conflict-retention` gives a learned clause that directly
caused a conflict one reduction of protection when its updated LBD is
above six and at most `--max-lbd` and it has at most 16 literals.
Reason clauses alone do not qualify. It requires used-clause protection
and consumes the credit even for a locked clause. `Conflict retentions`
counts extra exemptions from ranking. The credit uses the reserved value
three in the existing two-bit use field. See the [comparison with
the UIP bonus](CONVENTIONAL.md#search-policies-on-141-separate-inputs).

With `--reuse-rank`, a candidate whose activity exceeds the current
clause bump gets a two-point LBD discount in the sorting key. Repeated
use during conflict analysis can cross this threshold. The stored LBD,
maximum LBD cutoff, protection checks and retention fraction stay
unchanged. The short-clause tie breaker still uses the original excess
length. `Reuse promotions` counts discounted candidates across reductions,
including those that still get deleted. This option defaults to off.

The optional `--short-clauses` tie-breaker favors shorter learned clauses
at equal LBD. It ranks by LBD first, then by the number of literals
beyond the LBD (clamped to 0–15), then by activity. The 28-bit LBD and
four-bit length penalty fit in the existing sort key. The maximum LBD
cutoff still applies to the original LBD. Protection rules and the
number of candidates kept before that cutoff are unchanged. For
the [UNSAT comparison](CONVENTIONAL.md#learned-clauses-on-unsat-searches)
we also tested `--short-clauses --reduce-fraction=.25 --reduce-increment=25`.
Use the flags together to reproduce that experiment.

[Portable sorting](../src/reduction_sort.c) fixes the order at ties. Even a
single tie at the retention cutoff can change later propagation and search.
Mark deletions, then sweep watches in a batch.

The [arena](../include/arena.h) stores literals immediately after a 16-byte
release header. Diagnostic counters enlarge the header. Use the layout
helpers to traverse records and preserve four-byte alignment. Grow variable
arrays geometrically and resize watch storage with them. Pointers into
resizable arrays must be reacquired after growth.

Arena references can move. During garbage collection copy
live records and full headers into fresh storage before writing forwarding
references into old headers. Poll budgets during the copy and just before
commit. After forwarding starts, finish remapping references, watches and
reasons before releasing the old arena. See [copy budgets](../tests/test_gc_budget.c)
and [forwarding](../tests/test_gc_forwarding.c).

## Parallel search

`-j N` uses the [threaded portfolio](../src/portfolio.c) for ordinary
decision queries without proof output. Worker zero can transform the formula
and only imports clauses. Other workers use diversified profiles restricted
to sharing consequences of the permanent input over original variables.
Satisfiability-preserving transformations alone cannot justify sharing.

Units have a dedicated broadcast ring. The clause ring carries binaries and
short learned clauses (up to eight literals and LBD at most three for longer
clauses). Workers import at level zero and stop cooperatively after a winner.
The time limit is wall time, while conflict and decision caps apply per worker.
`--portfolio SEC` selects a separate sequential strategy that can start a
fresh alternating search after a focused CPU slice.

## Counting distinct decision levels

For trails below decision level 256, BSAT counts the distinct levels of
a learned clause with four 64-bit masks. Deeper trails use the original
mark and clear loops. Both paths skip root and excluded assumption
levels. Regression tests cover boundaries at 64, 128, 192 and 256 and
verify that repeated literals at one level contribute only once.

The [fixed-work measurements](../benchmark_results/cdcl/lbd.json.gz)
compare this change with the previous counting loop on 25 wide inputs
that reached 30,000 conflicts within five CPU seconds on both hosts in
the earlier queue benchmark's first baseline trial. Each host ran three
interleaved repetitions of both builds on each input. The geometric
mean of the per-input median CPU ratios gives savings of 0.41% on ai01
(14 of 25 faster) and 0.82% on ai02 (20 of 25 faster). All 300 runs
reached the cap. Counts of decisions, conflicts and propagations and
proof prefix digests agreed per host and formula. The small timings
measure throughput only.

Replay with `python3 -B ai/lbd_bench.py report`. For fresh runs use
`python3 -B ai/lbd_bench.py ai01` or substitute ai02 in a clean Linux
study build with `bin/bsat`, `checker` and the wide input pack.
