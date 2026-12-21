# Preprocessing and inprocessing

BSAT keeps the original input for model validation and later queries. The
working clause database can change throughout a solve. The main dispatch is
in [solver.c](../src/solver.c). Each pass has its own eligibility checks, so
enabling a pass does not guarantee it will run.

## Before simplification

[DIMACS parsing](../src/dimacs.c) checks the header, literal range, clause
count and terminators. Clause insertion removes duplicate literals and skips
tautologies. An empty clause establishes a contradiction. The solver propagates
root assignments before trying any of the shortcuts below.

[The CLI](../src/main.c) tries the enabled searches in the order below.
Belief propagation, label tables and both assignment searches are opt-in.
Library defaults leave all these searches off. All require a nonzero preprocessing budget, no assumptions, no
retained learning, no certificate journal, no LRAT or elimination state, and
no explicit decision or conflict limit. Only the exact-cover trial skips DRAT. Hitting a
pass's own work limit lets the solver continue. An exhausted query deadline
or cancellation stops the query.

### Smaller initial passes on large formulas

`--lean-startup` changes the base budget of the first full simplification
round when at least 250,000 clauses remain at its entry. It uses four
ticks per clause, clamped to 4–100 million. Each pass still has its own
allowance. This is not a limit on total work. The first periodic pass can
come sooner because its scheduling uses actual startup cost.

Periodic budgets, smaller instances and LRAT keep their normal rules.
An explicit `--preprocess-budget` overrides this option in either order.
The root-based policies below may still skip startup or choose a smaller
budget. The option is off by default. Reset it with `--no-lean-startup`.
See the [work and coverage comparison](CONVENTIONAL.md#search-policies-on-141-separate-inputs).

### Stopping stalled passes

`--adaptive-passes` ends a startup subsumption or vivification pass after
a million inspections without retiring a clause. Each deletion or
strengthening resets the window at the next check, every 64 subsumption
candidates or 32 vivification candidates. Each pass starts fresh, including
the second subsumption pass after elimination. The usual budget remains
an upper bound. The policy leaves periodic rounds and LRAT unchanged.

The option defaults to off. Use `--no-adaptive-passes` to reset it. An
explicit CLI `--preprocess-budget` also disables it. With `--stats`,
`Subsumption stops` and `Vivification stops` count early exits.

### Adaptive startup budget

`--adaptive-preprocess` checks the fraction of variables assigned after
root propagation. It uses the original clause counts without rescanning
the input. The experiment applies to at least 4,096 variables with mean
clause width at most three. At 25% fixed it caps the startup budget at
250,000. At 50% fixed it sets the budget to zero and defers the first
eligible periodic simplification by eight work ticks per input word
(literals plus clause terminators), bounded to 5–32 million ticks.
Subsequent periodic passes follow the normal schedule. A budget of zero
skips the passes gated by that budget. Other explicitly enabled passes
can have separate limits.

Explicit `--preprocess-budget` wins in either argument order.
Assumption queries, retained learning, proof journals and LRAT bypass
adaptation. The solver restores the configured budget after the call.
Use `--stats` for the selected budget and delay. This option defaults
to off and `--no-adaptive-preprocess` disables it. Compare the results
on [new projects](CONVENTIONAL.md#adaptive-budgets-on-new-job-shops)
and [harder projects](CONVENTIONAL.md#adaptive-budgets-on-the-harder-job-shops)
before selecting a fixed or adaptive budget.

### Deferred preprocessing

`--deferred-preprocess` uses the same input size, width and query
guards as adaptive preprocessing. At 25% fixed or more it skips startup
simplification and uses the same initial work delay as the zero-budget
adaptive case. At the first eligible root fixpoint, it also requires
one conflict per two variables still free after root propagation,
rounded down and bounded to 1,024–8,192. After an extra 32 million
work ticks the conflict threshold no longer applies. Subsequent
periodic passes use the usual schedule.

`--stats` reports the conflict threshold, number of periodic passes
and conflict count at the first pass. A zero pass count means the
search never entered periodic simplification. The last enabled startup policy wins. Explicit `--preprocess-budget` takes
precedence. Neither policy is enabled by default. Compare the
[new job shops](CONVENTIONAL.md#delaying-the-first-periodic-pass)
and [harder repeat](CONVENTIONAL.md#harder-job-shops-with-deferred-preprocessing)
for the effect of delaying the first pass.

### Work-only delay

`--work-preprocess` keeps the deferred policy's input and query
guards and skips startup work on the same inputs. It waits for the
full work limit of 37–64 million ticks, even when conflicts accumulate
quickly. There is no conflict trigger. The reported startup delay
includes the extra 32 million ticks. This affects only the first
periodic pass. An explicit budget overrides all three policies in
either order. Use `--no-work-preprocess` to disable this experiment.

### Covering a clause with binary implications

Use `--profile binary-cover` or add `--binary-cover` to a search profile.
The [pass](../src/binary_cover.c) considers clauses with 3–64 literals.
For example, suppose a clause requires one of a, b, c or d. If a and b
each imply x, while c and d each imply y, the solver can learn (x ∨ y).
A common consequence of all choices yields a unit. Each choice also
counts as implying itself. The solver checks each candidate by reverse
unit propagation before insertion and records additions in DRAT mode.

The index uses temporary 64-bit masks for the unassigned alternatives
of one clause at a time. There is no restriction on literal signs.
The pass skips inputs above 300,000 variables and rows above 1,024
distinct targets. It stops after four million index visits or 2,048
checked additions. `--stats` reports the latter as `Binary covers`.
The eligibility restrictions above apply. `--no-binary-cover` overrides
the profile in either argument order. The default leaves the pass off.

### Binary alternatives

`--profile pair-resolution` runs [bounded hyper-resolution](../src/pair_resolution.c)
after root propagation. For a binary clause (x ∨ y), look for (¬x ∨ C)
and (¬y ∨ C) where C has two or three literals. Both alternatives
imply C. Assigning every literal of C false would force ¬x and ¬y,
contradicting the binary. The solver checks this by unit propagation
before it inserts C and records the step in a DRAT proof.

New binary and ternary clauses can trigger further deductions. The pass
uses a temporary literal occurrence index and keeps the original clauses.
It skips inputs over 400,000 clauses or one million variables. It stops
after 24 million index operations or when the table reaches three times
the original clause count. Normal solving continues with any checked
clauses if the pass finishes without a contradiction. The eligibility
rules above apply, including `--preprocess-budget=0` to disable the pass.
No filename or benchmark identifier is used.

### Predecessor clauses

`--order-reduction` tries to shorten a system of predecessor clauses
for 5–96 vertices. The pass looks for one disjoint clause per vertex
and a binary exclusion for each pair of opposite orientations.
For n vertices the header may declare between n(n−1) and n² variables.
This allows unused diagonal entries anywhere in the numbering.
To remove a vertex it tries to delete the corresponding option from
every other remaining row. In a strict order, a predecessor of the
removed vertex also precedes its successors.

The shape only suggests clauses. BSAT checks each one by reverse unit
propagation on the live formula before adding it and recording it in
the proof. If a check fails, the vertex stays available and previously
proved clauses remain valid. The pass stops proposing clauses after
24 million work units and shares the binary alternatives restrictions.
`Order reductions` counts accepted clauses.

### Column-based covers

[`--profile group-cover`](../src/group_cover.c) tries one choice per
column in equally wide positive clauses with negative binary exclusions.
The search accepts only complete models checked against the input.
See [limits and measured results](CONVENTIONAL.md#opt-in-profiles).

### Overlapping covers

[`--cover-bp`](../src/cover_bp.c) tries to choose exactly one literal
in each wide clause. It looks for four rows of the form A+B, B+C, C+D
and D+A, where each letter represents a group of choices shared by the
two rows. Selecting from A requires another selection from C. The other
possibility uses B and D. Every choice must link two such groups, occur
with the same sign in four wide clauses and belong to no other wide
clause. Binary constraints are left for the final model check.

The heuristic uses ten rounds of belief propagation to estimate how
strongly both ends favor each choice. It tries a high-scoring choice,
removes its alternatives and follows forced choices. Each attempt uses
these estimates for up to the row count divided by 15 decisions, then
branches on the smallest remaining row. The second half of the attempts
also randomizes the initial preference for each option. These scores guide
search only. A failed attempt or a candidate that fails the original
model check cannot establish UNSAT or contribute to the proof.

Only portfolio worker zero runs the trial. It skips root assignments,
more than 1,536 variables, more than 300,000 input entries or more than
768 wide rows. All wide rows must have 4–12 literals. The standard mode
has at most 256 attempts of 2,048 selections each, including forced selections.

Use `--cover-bp-deep` to run the same standard search first and extend it
when the attempt budget runs out. The extension reduces the random variation
in the scores and limits each attempt to 700 selections. Its first 64 attempts
use 24 rounds per guided decision. After six rounds they reinforce choices
with an estimated probability above 0.2 and damp the others. The remaining
192 attempts use 64 rounds without reinforcement. These limits trade time
before ordinary search for additional chances to find a model.

The last of `--cover-bp`, `--cover-bp-deep` and `--no-cover-bp` wins.
All profiles leave the feature off. The `Cover BP` statistics report guided
decisions, total selections and whether the model passed validation.

### Label tables

Use [`--label-tables`](../src/label_tables.c) for problems where all
input labels must differ and all pairwise results must also differ.
For example, in graceful graph labeling, the result on each edge is
the absolute difference between its endpoint labels. The solver discovers
the relation by propagation. It does not assume a particular arithmetic
rule, literal polarity, variable numbering or clause order.

The trial looks for 2–16 input rows and a square grid of result selectors.
Each result selector occurs in two wide rows, one for its relation and one
for its value. Rows must have width 8–32. A private solver probes the
input labels to align the choices that exclude each other across rows.
Ternary clauses can give the result directly. For indirect encodings,
short clauses linking auxiliary variables suggest pairs and a case
split to try on each pair. When the probes identify a unique result for
every pair of distinct labels, search starts with the result having the
fewest supporting pairs. Assigning labels also checks all other relations
whose endpoints now have labels.

The trial skips root assignments, more than 4,096 variables or more than
300,000 input entries including terminators. Limits are 128 million probe
work units, two million search nodes, 128 million support visits and 1,024
private conflicts to complete the first candidate. Only worker zero tries
this in a portfolio. The original solver checks the complete model. Any
incomplete or inconsistent table, failed completion or local limit returns
control to ordinary solving without writing proof steps.

### Binary-linked choices

Use `--assignment-cover` and `--assignment-walk` independently or together.
First remove satisfied clauses and false literals under the root assignment
in a private projection. Positive clauses must be disjoint. Follow binary
implications through auxiliary variables to find conflicting choices in
other rows. Cover can also use direct pairwise exclusions. The standalone
`--assignment-walk` flag requires a mixed binary clause. Use
`--profile direct-walk` to allow direct exclusions alone and raise the
input limit from 3.5 to 4.2 million entries (literals plus terminators).
The 32-million work limit and 50,000-move cap stay in place. Wider Horn constraints can
force more auxiliaries during reconstruction. This repeats until no new
value is forced, a constraint fails or the work budget runs out.

* [Assignment cover](../src/assignment_cover.c) tries to group the conflicts
  into two mutually exclusive sets per choice. If there are exactly twice
  as many inferred groups as rows, each option covers three columns, one
  for the row and one for each group. The search branches on the column
  with the fewest options left. It prefers choices that exclude fewer
  alternatives and periodically reshuffles ties.
* [Assignment walk](../src/assignment_walk.c) repairs conflicting rows
  using min-conflicts. When both options are set, it runs second if the
  cover search failed and work remains.

Both trials share a work limit. They reconstruct auxiliary values and
check every original clause before accepting SAT. Neither can infer UNSAT.
See [assignment search limits and results](../ai/README.md#assignment-searches).

### Automatic row search

`--profile row-search` enables `--support-model` and uses the original
clauses to select one extra pass. The sparse pattern of units, binary
alternatives and four-literal clauses used by the specialist selector
gets [pair resolution](#binary-alternatives). Positive choices with
direct binary exclusions and no mixed links or negative triples can
get [direct walk](#binary-linked-choices) when units or input size
put them outside the small disjoint support search. The walk checks
disjointness after root propagation. It only proposes SAT models.

`--no-support-model` and `--no-assignment-walk` override the corresponding
profile settings. `--stats` shows the additional pass as `route`.
A default route still checks complete signed support selections.
The usual preprocessing, assumption and proof restrictions apply.

`--profile row-mixed` adds the `mixed` fallback when neither extra
pass is selected. It tries binary cover and matches each stable
interval to the preceding focused interval. Disable those options
with `--no-binary-cover` and `--no-alternating`, respectively. The
latter also turns off mode alternation. Both row profiles can be
combined with `--auto-symmetry`. The [row profile comparisons](CONVENTIONAL.md#five-kissat-wins)
used each profile alone.

### Automatic competition profile

`--profile competition-auto` is a deterministic C selector. It enables
`--fast-input` before parsing and scans the original clauses once to
choose the search configuration. Only the structure of the clauses
affects the choice. No filename, family label or learned model is used.
Use `--stats` to see `c route` and add `--show-profile --features` to
inspect the effective options without solving.

| Route | Evidence used by the selector |
|---|---|
| `pair-resolution` | Units, binaries and a sparse collection of signed four-literal clauses |
| `group-cover` | Uniform positive rows with more positions than variables and only negative binary exclusions between choices |
| `direct-walk` | Positive rows with exclusions and root units or enough rows or variables to exceed the small support search |
| `factored` | Scheduling pattern with units, exclusions, positive rows, balanced mixed ternary clauses and many negative triples |
| `packing-sweep` | Uniform rows covering as many positions as variables, with binary links and many exclusions |
| `relations` | Binary links to candidate rows or a dense set of negative triples on positive choices |
| `default` | No matching pattern or a guard below applies |

The direct walk also keeps the relation checks. Group cover takes
priority over the walk on overlapping rows. The automatic packing
route checks whether implications between cells induce a rectangular
grid. Distances from two corners give coordinates. The search uses them
only after verifying every adjacency and every missing edge. It shares
the existing 100 million candidate visits between eight orientations
and two footprint orders. Other layouts keep the original sweep.
Both paths in `competition-auto` keep the caller's CDCL settings if
placement fails. The opt-in `competition-packing` profile keeps the
same routing and grid recovery. For inputs routed to `packing-sweep`,
it applies the standalone sweep's fallback settings. This disables
inprocessing, alternation and phase saving, sets variable decay to
0.70 and enables equivalence substitution with a work budget of
20 million. Explicit overrides take priority. The opt-in profile
checks the layout before changing search settings. The clause counts
can match even when a variable belongs to two cells or there are too
many resource columns to fit the masks. If recognition fails, the
solver keeps the ordinary settings. Profile inspection skips the
placement search and its cache. Reconstructing a rectangle affects
placement order only and is optional for a valid layout.
Each pass checks its own preconditions, and every model search
validates the assignment before returning SAT.

The [selector](../src/profiles.c) skips dispatch on LRAT runs, reused
learning, explicit conflict or decision limits, disabled preprocessing,
empty inputs or clauses, clauses wider than 192 literals, more than
250,000 variables or more than 10 million input entries including
terminators. The fast reader remains enabled even on the default
route. Use `--no-fast-input` to disable it. Explicit switches take
precedence in either argument order.

### Adaptive competition profile

The sequential wrapper uses `--profile competition-adaptive`. It
inherits the guarded packing settings and uses the following rules.

* A disjoint direct walk can use tabu search when every neighboring
  pair of rows forbids exactly one matching of the choices. The rows
  must cover every variable and have uniform width at least four.
  This check uses the actual exclusions and permits a different
  permutation on each edge. Widths of eight or more with at least
  64 rows get the larger work budget. Use `--no-tabu-walk` to
  disable the automatic choice. Explicit `--tabu-walk` uses the
  original uniform-row trial with its ordinary budget.
* For 65,536–500,000 variables and at most 12 million input entries,
  the profile enables local watch cleanup. A reduction that drops
  fewer clauses than variables can sweep the two watched literals
  per deletion, visiting each affected list once. After garbage
  collection the watches are already rebuilt. The usual full sweep
  remains available with `--no-local-watches`.
* The timetable scan uses the same extended limits. It requires at
  least twice as many clauses as variables, a unit, a clause of width
  at least 16 and a strict majority of mixed signs among binaries.
  With a third to half binaries and at least half ternaries it keeps
  deeper stable restarts. With a sixth to a quarter binaries and at
  least two thirds ternaries it disables restart prefix reuse and
  enables the existing stall-triggered queue burst. Both policies use
  ordinary backjumps. Explicit chronology and restart policies take
  precedence. On the second route, `--reuse-trail` skips the change
  and `--no-diversify` disables only the burst.
* The second route also enables `--choice-queue`. After preprocessing,
  it scans the original clauses in input order. A positive clause with
  at least two literals qualifies, as does a clause with one negative
  literal and at least four positive literals. Every occurrence in a
  qualifying clause, including a negative guard, seeds the variable's
  queue position and adds one to its initial activity. During conflict
  analysis only these variables move to the front of the queue. All
  variables remain eligible for decisions and VSIDS updates.
  `--no-choice-queue` disables this preference independently.

  The explicit switch requires alternating search with the default
  branching methods and skips assumptions, retained learned clauses,
  LRAT and proof journals. It uses the same 500,000-variable and
  twelve-million-entry limits. It skips clauses longer than 192 literals.
  With no qualifying clauses the ordinary queue stays active.
* Other routes keep the 250,000 variable and ten million entry limits.
  The factored scheduling route switches off mode alternation to use
  VSIDS throughout. Explicit branch selection, `--alternating`,
  `--random-bursts`, `--diversify` or `--no-factor` prevent this
  change. See the [entry guide](ENTRY.md) for the measured tradeoffs.

Use `--show-profile --features` to inspect the selector. A printed
`graph-tabu=1` requests the additional check. Only `--stats` after
solving reports whether the walk actually entered tabu search.

### Competition reflection profile

`--profile competition-reflect` applies only the first rule in the table
below to `competition-auto`. It preserves the selected base route and
uses the normal chronological backtracking and factoring settings.
The trial runs in a separate solver with a 350,000 conflict limit.
Only a checked model can finish the original solve. A contradiction or
an exhausted trial returns control to ordinary search. Use
`--stats --show-profile --features` to inspect the settings without
solving, or `--stats` to see trial conflicts and model acceptance.

### Competition search profile

`--profile competition-search` uses the same parser, routes and dispatch limits as
`competition-auto`. Three extra rules use the counts from the same
clause scan. No names, family labels or timings enter the decision.
Use `--show-profile` with `--stats` and `--features` to inspect the
base route and the effective settings on the `c search` line.

| Input structure | Change | Explicit override |
|---|---|---|
| Up to 4,096 variables and 300,000 input entries, at least 16 positive rows and at least three all-negative triples per positive row | Enable a bounded reflected model trial | `--no-mirror-choices` |
| At least 4,096 variables, at most one quarter binary clauses, at least one quarter ternary and at least one quarter longer | Disable chronological backtracking and jump to the asserting level | `--chrono` or `--chrono-levels N` |
| Automatic factoring with inprocessing, 250,001–1,500,000 clauses, at least 32 clauses per variable and at least seven eighths binary | Raise the ceiling from 1,024 to 2,048 new factoring variables | `--factor-max-variables N` or `--no-auto-factor` |

The row count includes positive clauses of length two or more. The
[reflection trial](../src/mirror.c) still checks the additive structure
before spending search conflicts. Only a model verified against the
original clauses can end the search. The factoring rule keeps the
existing work budget and occurrence checks. The jump rule applies before
the first decision, so decision levels and reasons use one consistent
policy for the entire solve. Explicit options take precedence in either
argument order. A failed structural check leaves that setting alone.

### Selective competition profile

`--profile competition-selective` uses the same reflection rule as
`competition-reflect`. It narrows the two other `competition-search` rules.

* Switch to nonchronological backtracking only when strictly more than
  half the binary clauses contain one positive and one negative literal.
  With no binary clauses the default policy stays in effect.
* Increase the factoring limit only when there are fewer than 64 binary
  clauses per variable. Each binary clause contributes two occurrences
  across the two polarities of each variable. The bound limits the mean
  number of neighbors scanned per signed literal.

The original guards and explicit overrides still apply. The bounds come
from the [backtracking and factoring controls](CONVENTIONAL.md#backtracking-and-factoring-controls).

### Disjoint square covers

If group repair fails, the automatic profile checks for square covers
on fresh inputs with 64–4096 clauses and at most 256 variables. It
requires positive rows of width n between 4 and 16, n² variables and
negative binary exclusions. The first row proposes the columns. BSAT
checks every pair in each column for an explicit exclusion and checks
that each row has one entry per column.

For any n variable-disjoint rows, at least n different entries must
be true. At most n can be true across the columns. Each selected row
therefore has exactly one true entry. BSAT adds all within-row binary
exclusions and charges n⁴ work units per square against the preprocessing
budget. The greedy search may miss a square. A failed match leaves the
original problem intact. See the [proof](PROOFS.md#square-cover-exclusions)
and the [Battleship comparison](CONVENTIONAL.md#square-cover-on-battleship).

### Relations profile

`--profile relations` combines `row-search` with `--auto-symmetry`,
`--wide-matching` and `--order-reduction`. All three accept explicit
`--no-` overrides in either argument order. The profile
also sets `--isolate-colors`. When the color pass adds no clauses,
its work still counts against resource limits and appears in statistics.
The solver offsets the first focused mode deadline by that work to
preserve the ordinary search schedule. Use `--no-isolate-colors` to
charge the first interval too. The `search-clock` and `paired-modes`
profiles already start their clocks after preprocessing. Run with `--stats` to inspect the selected pass,
the width of a matching proof and the number of checked reductions.

### Matching and support

**Pigeonhole matching** looks for disjoint positive clauses. Each clause
needs a choice. If choices can be partitioned into fewer mutually exclusive
columns than there are clauses, the formula is UNSAT. [matching.c](../src/matching.c)
checks direct binary exclusions, then implication paths. On small formulas it
also looks for first choices that force a second layer of choices into too
few slots. A DRAT refutation introduces fresh variables to reduce the table
until propagation finds a contradiction. Use `--no-matching` to skip it.

With `--wide-matching` the two-stage test also considers signed first
rows up to width 192 on inputs with fewer than 3,072 variables and
at most 100,000 clauses. A guarded three-way choice and a conditional
exclusion both have four literals. The number of guards implied by
the first row distinguishes candidate choices. Each required guard
and exclusion is then checked independently. Above width 64 the
proof must share slot exclusions. The option caps implication scans
at 16 million watch entries. The temporary pair index uses at most
36 MiB. `--no-matching` disables the entire test.

**Conditional support** uses a weaker formula. For example, `¬g ∨ a ∨ b`
requires a choice when `g` is true. Together with `g ∨ x` it implies
`a ∨ b ∨ x`. [support.c](../src/support.c) branches on a required row with
the fewest available choices, removes exclusions and activates new rows.
Each failed branch can justify a clause blocking its decisions. Child clauses
can be deleted once the parent clause has been derived. In proof mode,
both support searches first find a complete refutation, then replay it to
emit clauses. A partial search leaves the proof unchanged so later RAT
checks see the same clauses as the solver.

With root assignments this handles up to 512 choices, 512 guards and 64
branching decisions. Without root assignments it tries a separate form
of the same search for up to 64 variable-disjoint clauses of width 3–64
with arbitrary signs. It intersects a 64-bit mask per clause with the
choices permitted by binary exclusions. The smallest remaining clause
goes first, breaking ties by the number of exclusions.
`--support-budget` defaults to 60 million nodes,
with zero disabling the pass. The projection can omit constraints. When
a conditional support branch covers every required row, BSAT reconstructs
the selected options, forced choices and guards required by binary clauses.
It accepts SAT only after checking all root values and every original clause.
An invalid candidate leaves the trail untouched for CDCL.

For disjoint signed rows, `--support-model` also checks the first complete
selection as a possible model. It recovers forced last choices while
unwinding the search. Each selected literal is set true, unselected row
literals false, and unmentioned variables false. A complete selection can
still violate an omitted binary clause, so the same original-input check
is mandatory. `Support model` records a successful check. This option
does not increase the search budget or affect proof replay.

### Model searches

The exact-cover trial uses a fresh solver to choose exactly one option per
positive row. Stable restarts count conflicts in this trial. The private
formula can add exclusions and omit negative clauses, so a candidate must
satisfy every original clause. An inconsistent trial, invalid model or local
conflict limit resumes ordinary search. A query timeout or cancellation
stops both solvers. Only worker zero tries this in parallel mode.

| Walk | Automatic selection | Budget and override |
|---|---|---|
| [Exact cover](../src/exact_cover.c) | Uniform positive occurrences, at least two per variable, positive rows of width 3–16 and negative exclusions. | 1.5 million private conflicts. Disable with `--no-exact-cover`. |
| [Cover](../src/local_search.c) | Only positive groups of width 16–128 and negative binary exclusions. Both must occur. Positive occurrences must exceed the variable count. | 500,000 flips at noise 0.4. Positive `--cover-walk N` allows groups as short as three. |
| [Disjoint choices](../src/choice_walk.c) | Positive rows and negative forbidden tuples of width 3–8, plus optional units. At least 1,024 clauses. | Up to 2 million moves and 400 million work units. Disable with `--no-choice-walk`. |
| [Weighted](../src/weighted_walk.c) | Only clauses of width three or four, no root assignments, at least 1,024 clauses and at most three clauses per variable. | 3 million flips with a 200 million work threshold. Positive `--weighted-walk N` also allows smaller clause counts. |

The `relations` profile enables `--adaptive-choice-walk`, also available
on its own. For at least 32 forbidden tuples per row on average, stop
after 16,384 consecutive moves without a new low in the number of
violations. Keep the full budget once only one violation remains.
Changing tuple weights does not count as progress. A cutoff records
`Choice stalled` and leaves CDCL responsible for the answer.
`--no-adaptive-choice-walk` restores the full walk budget and
`--no-choice-walk` skips this search entirely.

The disjoint choice walk selects one option from each positive row. Each
negative tuple must involve distinct rows. A move changes one row and
updates only tuples involving the old or new option. The walk respects
root assignments and skips inputs above 4,096 variables or 200,000 entries
including clause terminators. Only worker zero runs it in parallel mode.

The cover and weighted walks require at most 16,384 variables. The cover
walk limits the input to 100,000 clauses and one million entries including
terminators. Its
overlap test skips disjoint groups such as ordinary graph coloring. The
weighted walk scores flips by the change in unsatisfied clause weight. At a
local minimum it adjusts weights and chooses from an unsatisfied clause.
Counting scanned entries as well as flips bounds the cost of high-degree
variables. Zero disables the cover or weighted walk.

Only a complete satisfying assignment can end the search here. Discard the
temporary occurrence index before any database rewrite. The separate periodic
`--local-search` option and [phase seeding](SEARCH.md#phases-and-walks) serve
different purposes.

## Structural passes

After bounded failed-literal probing and any explicitly requested standalone
passes, the default one-shot path can test simple phase assignments and close
gate equivalences. It processes these structures before general elimination.

1. [Symmetry breaking](../src/symmetry.c) checks candidate permutations against
   the reduced clauses. It can impose an order on interchangeable variables or
   rows. Check symmetry before rewriting cliques or adding variables, while the
   original structure is visible.
2. [At-most-one detection](../src/inprocess.c) can replace cliques of binary
   exclusions with Sinz sequential counters on binary-heavy inputs.
3. [Structured bounded variable addition](../src/sbva.c) factors repeated
   clause patterns through fresh variables. The automatic pass targets
   binary-heavy or dense formulas with 500–250,000 clauses.
4. On larger formulas the CLI tries [binary and ternary factoring](../src/factor.c)
   when at least three quarters of clauses are short (size two or three),
   the formula has at least 32 clauses per variable and the database
   contains at most 1.5 million clauses. This preserves periodic simplification.
   Use `--no-auto-factor` to skip it. The existing factoring budget and
   fresh-variable limits apply. Worker zero handles it in a portfolio.

Three optional switches change how the factoring pass chooses clauses.
They apply to both automatic and explicit factoring. None enables
the pass by itself.

* `--factor-degree` visits literals with more occurrences first. Counts
  use the initial graph, grouped by powers of two with literal order
  inside each group. The pass checks for deleted clauses on each visit.
* `--factor-refine` trades columns for extra rows. A row is one
  literal and a column is the rest of a binary or ternary clause.
  A complete block of `r` rows and `c` columns saves `r*c - r - c`
  clauses. The pass considers the partial row with the most overlap
  and keeps the columns it covers if adding that row alone guarantees
  a larger saving. It recounts complete rows after each change, with
  at most four changes per block. The original proof steps, work
  budget and variable limit still apply.
* `--factor-repeat` rebuilds the graph once if the first pass introduced
  variables and both work and variable budgets remain. This lets the
  pass find common columns among the new clauses. Both passes share
  one budget and one auxiliary variable limit. A first pass that uses
  all 1,024 variables at the default limit leaves no room to repeat.

During vivification, `--vivify-used` admits additional learned clauses
with a nonzero use marker, length at most 48 and LBD at most 12.
The usual learned candidates have length at most 32 and LBD at most
6. This option keeps the same work limit and prefix ordering.

The optional `--signed-rows` extends symmetry detection to rows of
4–64 mutually exclusive choices with mixed literal signs. Binary
exclusions suggest which choices correspond across rows. Ternary
exclusions suggest interchangeable columns. Before adding an ordering
clause, BSAT checks the signed swap against every affected live clause.
It then uses the ordering and the exclusion to derive a root unit.
The next swap must pass a fresh check. DRAT output includes the
conditional swap proof. Both this option and
[`--row-order`](SEARCH.md#decisions-and-restarts) require an empty root
trail and no learned clauses. `--no-sym` disables both.

`--signed-choices` includes the exact rows above and also tests rows of
3–64 literals where each literal occurs once in its polarity. These
rows need only require at least one choice. For a verified swap of
`a` and `b`, the solver can add a missing exclusion `(~a | ~b)` if
every live clause containing `a` also contains `b`. Each resolvent
on `a` is then tautological, so the exclusion is RAT. Recheck this
condition after every root change. `--stats` reports verified signed
swaps and any such extra exclusions separately.

`--auto-choices` schedules this same pass only on regular rows.
At least half the variables must occur once in one polarity and at
least twice in the other. A qualifying row has width 3–64 and contains
both signs. Each choice occurs once in its row polarity, with a
common opposite count of at least two. Four rows must share a width and all qualifying rows
together must cover at least one third of the variables. The selector
uses the existing symmetry index. `Choices selected` reports an automatic
selection. Explicit `--signed-choices` bypasses selection and `--no-sym`
disables both paths.

`--auto-symmetry` tries to prove a color shortage before falling back
to `--auto-choices`. It uses the two matching tests described below.
It leaves full color-column swaps to the explicit `--color-choices`
option. Both switches are off by default.

The first test allows unequal lists, missing colors and other constraints
outside the witness. It takes up to 256 candidate clauses of width 2–64
whose unfrozen literals occur at most twice in the row polarity and more
often in the other polarity. Starting at up to four offsets, it groups
literals into columns using binary exclusions. It can add a literal to
a column only if it conflicts with every earlier member and belongs to
a different row. Rows with no links to the current table are skipped.
The search stops after roughly two million inspections. When the table
has one more row than columns, the solver checks the original row clauses
and every required pairwise exclusion before refuting the matching.

The second test aligns graph and hypergraph colors. It looks for a
partition into 4–256 choice rows of equal
width 3–16. Every variable must occur once in its choice polarity and
at least twice in the other. The pass connects colors through negative
constraints across rows, ignoring binary exclusions within a row.
It requires exactly one representative of each component in every row.
The resulting columns propose signed swaps. Each swap must still pass
the exact live clause check above, including asymmetric constraints.

For a palette of size `k`, the solver first looks for `k+1` mutually
adjacent vertices using the binary exclusions of one color. It tries
up to four evenly spaced starting vertices, extending each candidate
with the vertex that has the most remaining neighbors. A complete
clique moves to the front of every color column. Otherwise the pass
preserves row order. Before using a clique to prove UNSAT, BSAT checks
the complete choice clause for every vertex and every pairwise exclusion
for each color in the live clause index. A successful check uses the
[matching proof writer](../src/matching.c) to refute just those rows.
Other clauses remain intact. `Color core width` reports the number of
colors in this refutation or zero. If any check fails, the proposed order
can still guide independently verified swaps.

When disjoint support search has already built binary compatibility
masks, `--auto-symmetry` first tries a cheaper check on that table.
The first row names the colors. The next rows must fit those colors
injectively and each new entry must exclude all previous entries in
its column. A complete shortage uses the same proof writer before
support enumeration. An inconclusive check leaves the masks untouched.
The general tests still run at symmetry preprocessing if needed.

Both matching tests precede signed swaps. A successful refutation
ends the solve. With explicit color swaps, root propagation invalidates
the original occurrence index and ends the pass. Long columns (over 64 rows) allow 50 million work units and at most 24,576
touched clauses per swap. The ordinary limits are 15 million and 16,384.
These are limits on starting further work. Finishing an individual proof
step can take the counter over budget. Use `--stats` to inspect signed
swaps and exclusions. `--no-sym` disables this pass too.

Assumptions, journals, reuse, LRAT, `--factor` and `--local-search` exclude
this full structural path. Explicit [factoring](../src/factor.c) has its own
work, gain and fresh-variable bounds. See [proof modes](PROOFS.md) for why
the available transformations differ.

## Simplification rounds

[solver_inprocess](../src/inprocess.c) runs at level zero, initially and then
on a growing work schedule. The following order preserves information needed
by later passes. Some steps run only in selected rounds.

1. Clean up root assignments. [GF(2) elimination](../src/gauss.c) extracts
   parity constraints, joins XOR chains and reduces connected components.
   Live matrices can propagate during CDCL. Refresh them after substitutions,
   eliminations and new units. If the proof budget expires, stop scheduling
   the matrix immediately. Keep outstanding reasons alive until a root
   backtrack makes it safe to release them.
2. Probe literals and derive binary implications. Use these edges for
   [gate congruence](../src/congruence.c) and strongly connected components
   (SCCs). Gate closure handles AND, XOR, ITE, majority and three-input parity.
   Backbone probes derive forced literals. SCC substitution merges equivalent
   literals and records how to restore their values. Before substitution
   it emits any root units propagated since the last cleanup, while their
   reasons are still available. It retains unit clauses in the proof
   when deleting old arena clauses.
3. Simulate gates to find candidates for SAT sweeping. The embedded CDCL
   solver checks candidate implications before they can change the database.
   Agreement on simulated assignments alone cannot establish equivalence.
4. Remove subsumed clauses and strengthen others by self-subsuming resolution.
   Bounded variable elimination (BVE) uses syntactic gates and bounded
   semantic definition checks to reduce the required resolvents. The ordinary
   limit is 20 occurrences per polarity. When one polarity has a single
   binary clause, allow up to 100 opposite occurrences in each round.
   Each resolution replaces the pivot with at most one literal, so the
   clauses cannot grow. Delay
   transitive reduction of binary implications until BVE has used the gates.
5. Vivify clauses by reusing common assumption prefixes. Seed phases with a
   bounded walk when eligible, synchronize matrices and collect arena garbage.

## Controls that are easy to confuse

- `--no-inprocess` skips the full rounds. Initial probing and the four
  shortcuts have independent controls. `--preprocess-budget 0` disables the
  initial default passes. Periodic rounds can still run. Use both flags to
  skip both stages. Explicit SCC, congruence and factoring passes have their
  own budgets.
- `--inprocess-interval` controls the lighter conflict-based simplification
  path when enabled for assumptions, reuse, factoring or local search. The
  full rounds use work ticks. `--factor` still allows the initial round.
  Certified handles disable inprocessing.
- `--elim` and `--equiv` request standalone passes. The default pipeline
  already includes its own BVE and SCC passes. `--no-elim` controls only the
  standalone one. `--no-congruence` skips automatic gate closure.

When [standalone SCC substitution](../src/equiv.c) replaces a solver,
transfer the `level_seen` scratch array **and its capacity** together with
input and proof ownership. Losing that capacity can silently give every
learned clause an LBD of zero, disabling useful reduction and restart signals.

## Restoring models

Every eliminated variable needs enough information for reverse reconstruction.
For parents `x ∨ Aᵢ` and `¬x ∨ Bⱼ`, a model of the resolvents satisfies every
`Aᵢ ∨ Bⱼ`. Start with `x` false and retain the positive parents. If any `Aᵢ`
is false, set `x` true. Every `Bⱼ` must then be true. The symmetric choice
works too. [Standalone elimination](../src/elim.c) keeps the cheaper polarity
by serialized size. Replay eliminations in reverse dependency order.

Protect interface variables with `bsat_freeze`. After reconstruction, check
the assignment against the original input and current assumptions. See
[model transfer](../tests/test_model_transfer.c) and the
[preprocessing tests](../tests/FEATURE_COVERAGE.md).
