# BSAT Logic implementation plan

The goal is a competitive, well documented SMT solver. A new reader should
be able to explain each transformation, reproduce an answer, then change an
implementation and check that the answer still means the same thing.
[Start with the lessons](docs/README.md). [Check current support](README.md#current-contract)
before relying on a feature. This plan describes targets, including research
directions that may take years.

See the [current coverage assessment](docs/coverage.md) for the scope
of each native fragment, evidence and remaining release requirements.

**Current checkpoint.** Steps 0 through 2 have an initial implementation
and [local validation record](docs/04-validation.md). The
[SMT-LIB frontend](docs/05-sessions.md) supports scoped assertions,
definitions and model queries. Step 3 has implementations of all 43
[fixed-size word operators and predicates](docs/operators.md) in the
current Boolean and word inventory. The first [development run](docs/09-benchmarks.md)
covers 27 public scripts and the metadata they require. The first SMT
development baseline is `beae690`. The [paired study](docs/11-simplification.md)
adds 256 exhaustively labelled examples. [Step 4 experiments](docs/10-assurance.md)
include query budgets, cancellation, prefix reuse and externally checked
DRAT exports. The [external development study](docs/14-external.md)
adds 512 scripts, model and proof checks, and two long-session workloads.
Step 6 now includes [native ground functions and arrays](docs/13-ground.md)
alongside the [reference reductions](docs/12-reductions.md). The CLI
[prints and tests theory models](docs/15-models.md) and reclaims scoped
expressions. [Word and array improvements](docs/16-rewrites.md) resolved
all five development timeouts in simplified mode and enabled constant-array
model replay. The [first holdout](docs/17-holdout.md) added 1,024 QF_BV
scripts from 27 families. Both modes passed the fixed cvc5 comparison.
Simplification gained 47 matches per host and still trailed Bitwuzla by
71 and 72. The [targeted follow-up](docs/18-regressions.md) gained 13
matches per host on 98 development cases. [Sharing gates across slices](docs/19-slices.md)
added 23 more, reaching 69 on both hosts. [Carry and comparison
encodings](docs/21-carries.md) recovered all three repeatable losses
while keeping those 69 matches. [Reducing wide circuits](docs/22-memory.md)
brought the six memory cases within 1 GiB in the measured runs. One
additional checked model raised the score to 73. [Carry equations](docs/23-ripple.md)
added ten checked arithmetic results. With one-second deadlines the
two hosts reached 80 and 82 matches. [Packed products and division](docs/24-packed.md)
then brought the targeted result to 89 on both, including all 39
log-slicing checks. [Rounding and bitwise extrema](docs/26-extrema.md)
raised the targeted result to 92 on both hosts. The [full rerun](docs/27-comparison.md)
put simplified BSAT ahead of Bitwuzla overall and behind on the 926
cases outside the targeted set. [Interval scans](docs/28-interval-scans.md)
then raised the targeted score to 93. Keep simplification opt-in
pending a fresh holdout.
Full conformance, checked translation and competition readiness remain open.

## Scope and decisions

* Start in C11 in `logic/`, on the public [BSAT ABI](../competition/c/include/bsat.h).
  Keep the competition solver independently buildable. The starting SAT
  reference is [competition-baseline-aa772dee](../competition/c/docs/ENTRY.md)
  at `2cd7eda`. Its SAT scores tell us nothing yet about SMT performance.
* The first complete target is **QF_BV**, Boolean logic and fixed-size
  bit-vectors without quantifiers. The [operator matrix](docs/operators.md)
  records the SMT-LIB 2.7 language, logic and theory revisions used to
  inventory the operators. Archive the reviewed source versions with
  checksums before declaring conformance.
  Keep a separate matrix for the command language. A solver can cover the
  theory yet implement only a subset of interactive commands.
* Complete means all well-sorted terms in the declared logic have an exact
  decision procedure given sufficient resources. For QF_BV that includes
  all positive widths, indexed and derived operators, overflow predicates
  and all specified corner cases. Widths currently use C `unsigned` and
  solver resources bound each actual run.
  Unsupported input, an exhausted budget, a malformed term and UNSAT are
  four different outcomes. No silent approximation, truncation or fallback
  to unconstrained variables.
* General SMT spans multiple theories. Some fragments are undecidable.
  State the completeness envelope of each release. Document algorithms
  beyond that envelope as lessons or research. Defer commercial packaging,
  hosted services, licensing decisions and learned policies.

## Dependency order and exit criteria

Each milestone needs a lesson, runnable example, supported-feature table,
tests, performance evidence where meaningful, and a list of limitations.
Land changes in small, reviewable parts. Never retire an oracle merely
because a faster implementation usually agrees with it.

| Step | Deliverable | Evidence required to move on |
|---|---|---|
| 0. Establish a reference | Record the checkout, SAT ABI, reproducible build, tool versions and public test results. Keep the competition archive unchanged. | Fresh build works independently. No SAT source dependency on Logic. |
| 1. First vertical slice | Named Bool and bounded BV terms, shared typed nodes, explicit gates, full Tseitin definitions, SAT calls, decoded values and a source evaluator. | Check all small truth tables, compare both truth polarities with a separate oracle, dump inspectable CNF, test invalid terms and model lifetime. |
| 2. Input and sessions | Streaming SMT-LIB lexer with locations, iterative S-expression parser, typed name resolution, simultaneous `let`, definitions, assertions, scopes and model printing. Start with the step 1 operators. | Round trips and negative tests for names, comments, shadowing, numerals, malformed scripts, stack underflow and unsupported commands. Check each query against a fresh context. |
| 3. Complete QF_BV | Replace host-word storage with arbitrary-width values. Add every operator in the pinned logic in reviewed groups below. | One conformance row per operator. Compare small widths exhaustively, random large widths including 65/127/128/129, and independent reference solvers. No unsupported in-scope operator. |
| 4. Assurance and reuse | Incremental solving with activation literals, push/pop, check-sat-assuming, reset, model/core lifetimes, source locations, cancellation, allocation errors and budgets. | Differential query histories, proof replay for exact exported CNF and assumptions, source-model replay, versioned evidence and recovery tests. |
| 5. Competitive QF_BV release | Profile parser, memory, rewrites, bit-blasting, SAT and reconstruction. Test constant folding, shared gates, slicing and preprocessing individually. | Publish the comparison below on a new frozen evaluation set. Keep baseline and optimized paths testable. |
| 6. More theories | Begin with ground uninterpreted functions and equality (QF_UF), then arrays with BV indices and values (QF_ABV), then combinations such as QF_AUFBV. | For each, define model construction, witness generation, termination and scope of explanations. Require the same correctness and performance gates as above. |
| 7. Arithmetic and beyond | Difference constraints, exact linear real arithmetic, linear integer arithmetic and theory combination. Evaluate floating point, strings, datatypes, nonlinear arithmetic and quantifiers as distinct projects. | Publish supported fragments and counterexamples to unsound shortcuts. Do not promise termination for unrestricted quantified or nonlinear integer inputs. |

### Documentation alongside implementation

Keep two reading paths. The lessons introduce ideas in the order a reader
needs them. The implementation notes follow the data structures, invariants
and test cases a contributor will change. Link both paths from the support
table. A feature is ready to advertise when a newcomer can reproduce its
example from a clean checkout and a contributor can find its regression test.

| Step | Next reader exercise | Implementation note to publish |
|---|---|---|
| 2 | Predict the value of a shadowed name inside a simultaneous `let`. | Token positions, scope diagrams, error recovery and supported commands |
| 3 | Compare signed and unsigned division at widths one and four. | One row per operator with specification link, input sorts, result, limits, lowering, evaluator and tests |
| 4 | Retract an assertion and explain which model and core are still valid. | Session states, assumptions, proof format, checker instructions and failure paths |
| 5 | Reproduce a performance regression on one family. | Dataset manifest, timing method, raw results and a worked PAR-2 calculation |
| 6 | Derive a conflict from equal function arguments and then from an array read. | Consistency lemmas, equality explanations, witnesses and backtracking |
| 7 | Find a rational solution and explain why no integer solution exists. | Exact arithmetic, branching, shared sorts, completeness conditions and UNKNOWN |

### Step 3 progress and next changes

The C library stores narrow values inline and wider values as arrays
of 64-bit limbs. The [operator matrix](docs/operators.md) links each
implemented word operation to tests. The [signed arithmetic](docs/07-signed-arithmetic.md)
and [division](docs/08-division.md) lessons explain exceptional results.
The [validation record](docs/04-validation.md) distinguishes circuits
checked under assertions from terms evaluated only in a model.

1. Keep [qfbv-dev-1](benchmarks/qfbv-dev-1.json) fixed. Its two source
   projects contain only UNSAT-labelled examples in our selection.
   Keep [the mixed generator](benchmarks/mixed.py) as a model-validation
   regression. Keep [external-1](benchmarks/external-1.json) fixed as
   development data. Reserve distinct projects and families for holdout runs.
   Preserve the input provenance, command inventory and outcome categories.
2. Test the gaps in the command and term language. The first regression
   covers [benchmark headers](examples/metadata.smt2). Follow-up tests
   cover qualifications, outer named assertions, assumptions and reset.
   The [grammar tests](tests/test_theories.py) cover comments, whitespace,
   odd syntax and sort errors. Tests for [separate sort and term
   namespaces](tests/test_namespaces.py) include lexical shadowing.
   Continue auditing annotations under binders and option handling.
   Keep negative cases for malformed input and
   out-of-logic operators. Audit both the language rules and the operators
   against the recorded revisions. Integer conversions require a separate
   scope decision when integer arithmetic is added.
3. Preserve source multiplier order after the [dot product study](docs/11-simplification.md).
   Validate the new rules against independent families before promoting
   simplification. Profile changing scopes and measure memory
   growth when live data increases and compare against scoped reclamation.
4. Extend the [model tests](tests/test_models.py) to additional independent
   workloads. Address abstract value round trips and model validation at scale.
   Compare eager consistency constraints against adding them on demand.
   Track calls, reads and witnesses per query. Keep the scalar path independently testable.

### Architecture and trust

Frontends own declarations, environments and source locations. The typed
DAG owns sort identities and shared terms. Maintain a many-to-one mapping
from source occurrences to terms so sharing never loses an assertion name.
Lower finite terms to Boolean circuits and then definitions in CNF. Keep
the mapping from source symbols to bits separate from auxiliary variables.
Use iterative passes with checked sizes and explicit limits. Re-evaluate
SAT witnesses on the original terms before returning a model.

For UNSAT, first support independently checkable Boolean certificates with
the exact queried CNF. End-to-end assurance also needs a checked translation
and justified rewrites. Record those assurance levels separately. Test a
deliberately corrupted mapping, gate, proof and assumption list. Treat an
unexpected disagreement as a release blocker and preserve a minimized input.

The native QF_UF fragment combines finite functional consistency constraints
with congruence closure over unconditional equalities. The array reduction
accounts for equal indices, read-over-write and extensionality witnesses. Introduce a theory interface only with
explained deductions, explicit scope and backtracking tests. Maintain the
ordinary SAT path. Any change inside the SAT engine gets a separate review.

## How we will judge competitiveness

1. Freeze a versioned manifest from [SMT-LIB benchmarks](https://smt-lib.org/benchmarks.shtml)
   and independent generated tests. Record licenses, checksums, logic,
   family, source project and expected status. Separate development and
   held-out data by project and generator family. Deduplicate variants
   before splitting. Retire a holdout after inspecting it for tuning.
2. For QF_BV compare against pinned Z3, cvc5 and Bitwuzla versions.
   Report the strongest fixed reference selected on development data,
   all individual results, and the last released Logic build. Use the
   same input, answer requirements, CPU allocation, memory and deadlines.
   Rotate execution order. Predeclare seeds, repetitions and exclusions.
3. Measure end-to-end wall time including parsing and model production,
   solver CPU, peak RSS, verified solves, unique solves, timeouts, errors,
   SAT and UNSAT separately, and PAR-2 (timeouts cost twice the limit).
   Charge the same penalty for UNKNOWN, unsupported cases and failed runs
   so skipping work cannot improve a score. Disqualify incorrect answers.
   Report checker time separately. For sessions measure total work,
   throughput and median and p95 latency.
   Publish per-instance rows and per-family summaries, including losses.
4. Freeze the performance bar before evaluation. The initial proposal
   requires at least 95% of the chosen reference's solved count and
   at most 110% of its mean PAR-2 on each of two Linux hosts. Require
   zero known wrong answers and zero silently unsupported cases. Report
   repeat variability and investigate family regressions even when
   the aggregate passes.
   For the next evaluation use Bitwuzla as the fixed reference, based
   on the [retired holdout](docs/17-holdout.md). Preserve the cvc5
   comparison for continuity and select new inputs before timing.
5. Require debug and optimized builds, ASan/UBSan, parser fuzzing,
   deterministic seeds, replayable failure artifacts and regression tests.
   Verify allocator failures, cancellation, stale handles and rejected
   inputs. Run ordinary BSAT gates if the backend changes. Keep a short
   tutorial test in routine development and expensive evaluations separate.

### Next experiments for step 5

The [gate study](docs/18-regressions.md) found no single switch that
recovers the three losses and keeps all 30 selected gains. The follow-up
matched Bitwuzla's count of 13 on Wienand. Six simplified cases still
reported memory exhaustion at five seconds. Keep the three slow proof
exports and the 98-case subset in regression testing.

The [slice experiment](docs/19-slices.md) solved all 16 shift and
seven comparison cases. The [memory experiment](docs/20-memory.md)
got one additional case through submission without solving it. Of the
buffer changes tested there, the later study retained only early release
on fresh solves.

The [carry study](docs/21-carries.md) recovered the ASP, RWS and Rubik
losses on both hosts. Testing all 148 cases in their families exposed
the cost of applying majority gates to comparisons against fixed bounds.
The revised rules keep the old encoding for those circuits and limit
extra carry clauses on large queries. Conditional choices accounted
for 30–33% of clauses in the four OISC cases. A single product accounted
for over 99% in Brummayer smulov4bw1024.

The [follow-up memory study](docs/22-memory.md) found that the SAT
backend alone reserved over 720 MiB partway through the largest imports.
Smaller word circuits and a different SAT configuration let all five
unresolved cases reach a 45-second search limit on both hosts.
The 512-script development result stayed at 510 matches.

The [ripple-carry study](docs/23-ripple.md) solved the three additions
and seven subtractions with no SAT decisions. Both builds solved the
three borderline cases in every alternating repeat. Reversing word
selectors helped one small shift check on one host only. Extra selector
clauses raised peak memory. Keep those experiments out of the release.

The [packed product study](docs/24-packed.md) recovered both modular
multiplications, one unsigned division and three remainders. All six
proofs passed independent checking. The external result stayed at 510
matches. The nine targeted misses include four OISC shift programs.
[Tracing their top-bit tests](docs/25-top-bit.md) found identical low
wires at 2,632 comparisons on each host. The cost hint now enables
word reductions on smaller circuits that perform this test. The two
additional SRLI results repeated on both hosts at two seconds of SAT
time. The 89 targeted one-second matches were unchanged.

The [interval and fill study](docs/26-extrema.md) added maximum AND,
minimum OR and rounding up to a power of two. Both hosts reached 92 of
98 with all earlier matches retained. The six memory checks stayed
within 1 GiB. Simplifying the stopping guard saved only three clauses
on 27 circuits and lost one or two results. Keep it experimental.

The [four-solver rerun](docs/27-comparison.md) yielded 523 and 535
matches for simplified BSAT on the 1,024 retired cases. Bitwuzla led
by 38 and 41 on the 926 outside the targeted selection. The [interval
scans](docs/28-interval-scans.md) recovered five common timeouts in
a separate run, reaching 528 and 541 overall. The four large shifts
and one Booth multiplier remain open in the 98-case set.

The [guarded shift study](docs/29-guarded-shifts.md) checked all
twelve register, count and bound claims and four counterexamples.
Simplifying the early stops cut the largest circuits by over 40%.
The same study profiled the nine MCM and nine float misses. Eleven
MCM gains repeated on both hosts, raising the one-second scores to
540 and 552. The targeted set remained at 93 of 98. The other 926
still trail the earlier Bitwuzla scores by 22 and 25. The [Booth
checker](docs/30-booth.md) validated all 65,536 eight-bit products,
including all four partial products and the unsigned correction.

The [shift sweeps](docs/31-shift-sweeps.md) solved all 29 search
cases at two seconds and kept the six memory cases within 1 GiB.
The one-second runs added 24 shared shifts. The [weighted column
check](docs/32-weighted-columns.md) solved the last targeted case on
both hosts and preserved counterexamples for three altered versions
of the full multiplier. The combined result is 98 of 98 targeted
cases and 565 and 576 of 1,024 overall. Outside that subset, 467 and
478 still trail the earlier Bitwuzla counts of 469 and 484.

The [scaled arithmetic study](docs/33-scaled-arithmetic.md) separated
construction and SAT costs for all nine float misses. Shorter remainder
paths, direct carries and selective inprocessing solved seven of nine
at one second and all nine at two seconds of SAT time. The paired float
runs improved from 27 to 39 and 33 to 42 of 118. The eight integer
root cases retained six matches on both machines. Alternating reruns
of the four earlier score changes with identical SAT formulas found
no consistent advantage for either earlier version.

The [guarded model study](docs/34-guarded-models.md) isolated five
arithmetic choices. No single reversal recovered both Newton losses
without losing another case. Trying values adjacent to comparison
constants solved all 11 satisfiable Newton programs without search.
Z3 accepted each model. On the retired sample, BSAT reached 585 and
598 against Bitwuzla's 507 and 523. On the 926 cases outside the
targeted subset the counts were 487 and 500 against 472 and 486.
Both hosts retained all 98 targets and 510 external matches.

The [timed model pilot](docs/35-timed-models.md) replayed 107 SAT
answers across five configurations on 78 retired inputs on macOS.
Four correct replies exceeded 64 KiB. The Linux protocol now allows
16 MiB per file. The [second Linux evaluation](docs/36-release-check.md)
covered 41 cases from four project groups over five passes. The frozen
candidate matched 25 and 23 trials against Bitwuzla's 35 and 45. Both
hosts met the PAR-2 limit and missed the match requirement. The sample
is now retired. Keep simplification opt-in.

[Disjoint masks](docs/37-disjoint-masks.md) reduced total Bouvier
clauses from 142 million to 24 million. Checked first-fit assignments
solved all ten SAT inputs on each host. One UNSAT input passed with
verified proofs. The remaining nine timed out.

The [mask bound](docs/38-mask-bound.md) recovered all nine on both
hosts. The SAT solve call dominated the earlier profile. A clique of
nonempty disjoint masks now gives a directly checkable contradiction.
All ten UNSAT inputs passed source and proof checks. Simplified BSAT
kept 510 external matches. With SAT output timed on the retired 1,024
cases it matched 583 and 599 against Bitwuzla's 503 and 524. Both
hosts retained all 98 targets.

[Products, overlapping slices and resets](docs/39-word-choices.md)
recovered all six Noetzli and five Bruttomesso targets. Both hosts went
from zero to 22 matches in 22 alternating trials per build. Simplified
BSAT matched 595 and 607 in the full timed development comparison
against Bitwuzla's 501 and 521. Both hosts kept the previous 98 targets.

[Product bounds and interval minima](docs/40-product-bounds.md)
recovered all five Brummayer targets and three neighboring cases.
The full development comparison reached 605 and 616 matches against
Bitwuzla's 501 and 521. Both hosts kept all 109 earlier targets.

[Control splitting and guarded increments](docs/41-control-bits.md)
recovered all three Calypto and three clustering cases. An initial
counter policy lost neighboring matches. Restricting the change to
large carry workloads and sharing the equality test restored those
translations. The full comparison reached 614 and 623 matches against
Bitwuzla's 501 and 523. All 120 targets passed on both hosts.

[Widened division and shift loops](docs/42-widened-loops.md) recovered
the two BMC and two OISC cases and eleven more neighbors on both hosts.
All 124 targets passed. The full comparison reached 629 and 640 matches
against Bitwuzla's 501 and 521. Four shared misses remained.

[Guarded products and carry selection](docs/43-guarded-products.md)
recovered the Buchwald and FFT cases on both hosts. Simplified BSAT
reached 631 and 641 against Bitwuzla's 501 and 520. VS3 passed the
paired trials but missed the full pass on both hosts. The first sine
change lost two neighboring cases and was dropped.

[Search policies](docs/44-search-policies.md) brought VS3 and sine
under the deadline in both full runs. All 128 targets passed. Simplified
BSAT reached 634 and 642 against Bitwuzla's 502 and 522. The policy
changes reached 21 inputs. One neighboring sine query ran more slowly.

[Guarded counts and overlapping windows](docs/45-counter-pairs.md)
recovered the ASP and Bruttomesso cases. All 130 targets passed on
both hosts. Simplified BSAT reached 641 and 650 against 500 and
522 with no lost matches. Four and six cases respectively were
solved only by Bitwuzla, with no overlap between those sets.

[Independent shift checks](docs/46-shift-obligations.md) established
the five outstanding logical shift results through 268 smaller
Bitwuzla queries. All four deliberately inverted loops admitted
counterexamples.

[Watched registers](docs/47-watched-register.md) closed the remaining
PicoRV32 question from lesson 42. One conditional rewrite explained
the change in translation. Both source solvers and all 32 SAT proof
checks agreed.

The [third evaluation](docs/48-third-evaluation.md) missed both
performance thresholds on both hosts. Simplified BSAT solved 34
and 33 of 42 per round against Bitwuzla's 42. Every miss came from
Calysto. The sample is now retired to development.

[Direct equations](docs/49-named-equations.md) cut the Calysto clause
total by 38.4%. No single skipped SAT pass matched the effect of the
reuse configuration. With direct clauses and selective reuse, the
three-round development comparison improved from 102 to 126 matches
and from 99 to 121. Bitwuzla solved all 126 on both hosts. Peak BSAT
memory fell from 348 MiB to 209 MiB.

[Input ordering](docs/50-input-order.md) reduced the two eventlogadm
searches from over 150,000 decisions each to 22,271 and 30,477.
Both solvers matched all 252 trials on both hosts. Bitwuzla still
averaged 56 ms against 72 and 85 ms, with peak memory around 146 MiB
against BSAT's 210 MiB.

[Batch loading](docs/51-watch-storage.md) saved about 27 MiB of
peak memory and reduced mean time to 63 and 70 ms in a six-round
comparison. Every answer and proof digest matched. Two wget inputs
ended search with slightly more capacity after growing watch lists.
The 1,024-case run retained all 130 tracked inputs on both hosts.

[Compact growth and checkpoint rebuilds](docs/52-watch-growth.md)
reduced final SAT capacity on all 20 Calysto inputs, including both
wget cases. Rebuilding the shared block lowered peak RSS from 302
to 286 MiB during a forced retry. The 42-case one-shot peak stayed
at 183 MiB, about 37 MiB above Bitwuzla. On ai02 the wider pass lost
two answers near the cutoff, rows 228 and 869. Keep those timeouts
in the score and track both alongside the established regression set.

[Clause storage and ownership](docs/53-clause-lifetime.md) lowered
the one-shot peak from 183 to 160 MiB and the checkpoint peak from
286 to 280 MiB. Reserving the arena and freeing temporary rows before
building the watch block gave the lowest peak among eight strategies.
Reserving references alone increased the peak to 203 MiB. Bitwuzla
still led on the 42 development cases at 146 MiB and about 56 ms.
The wider pass retained all 130 tracked cases on each host. Follow
rows 228, 869 and 1020 across runs as their times are near one second.

[Variable reservation](docs/54-variable-capacity.md) reduced array
growth from 237 steps to 20 across the Calysto sample. Peak RSS fell
to 142 MiB against Bitwuzla's 146 MiB on the 42 development inputs.
Both solved all 252 trials per host. Bitwuzla led by about 3 ms on
ai01 and 8 ms on ai02. The checkpoint peak fell to about 251 MiB.
All 130 tracked inputs passed. The broader run lost one match per
host. Include row 217 alongside 228, 869 and 1020 in cutoff repeats.

[Reusing validation during import](docs/55-clause-import.md) reduced
mean wall time from 57.8 to 48.6 ms on ai01 and 63.8 to 59.7 ms on
ai02. Bitwuzla averaged 55.6 and 54.8 ms respectively. Peak RSS
stayed near 142 MiB. All 130 tracked inputs passed on each host.
The wider pass gained one match per host, but repeats on the two
gained rows tied. Keep tracking rows 217, 228, 869 and 1020.

[Filling watch pairs directly](docs/56-watch-replay.md) reduced
median replay time on all 20 Calysto queries per host. The sum of
checkpoint medians fell from 0.878 to 0.855 seconds on ai01 and
1.042 to 1.005 seconds on ai02. The wider comparison lost one match
on ai01 and two on ai02. Include rows 316 and 890 in cutoff checks.

[Two unit scans](docs/57-unit-scans.md) found seven contradictions
before allocating the SAT solver. BSAT averaged 38.6 ms on ai01 and
44.8 ms on ai02 against 54.8 and 55.0 ms for Bitwuzla on the retired
42 queries. Peak RSS fell to about 127 MiB. All proof checks passed.
The wide comparison matched the same 641 and 650 queries as lesson 55,
against 501 and 521 for Bitwuzla. All 130 tracked cases passed.

The [fourth evaluation](docs/58-fourth-evaluation.md) froze one new
public project and two independent circuit generators. All solvers
matched 295 of 295 trials per host. Simplified BSAT met the public
timing target and missed the generated and overall time targets.
The 59 cases are now retired. Do not count later development runs
as new release evidence.

[Priority chains](docs/59-priority-chains.md) reduced the arbiter
clause count by 81.7%. All 20 arbiter medians improved on both hosts.
All 130 tracked cases passed in the wide study. Repeat rows 217, 228,
316, 617, 869, 890 and 1020 when checking the one-second cutoff.

[Gray transitions](docs/60-gray-transitions.md) reduced mean time
across the retired 59 queries to 1.89 and 2.17 ms against Bitwuzla's
4.00 and 4.60 ms. The 42 older queries slowed slightly. The wider
scores reached 641 and 650 with all 130 tracked cases retained. The
cutoff repeats did not confirm a gain. Keep row 228 on ai01 under
observation.

The [fifth evaluation](docs/61-fifth-evaluation.md) froze 20 FuzzSMT
and nine SMTInterpol inputs. Nine SAT queries contained open named
subterms. Simplified BSAT matched 100 of 145 trials per host and missed
the overall target. The sample is retired. [Let expansion](docs/62-let-labels.md)
now accepts those queries with an explicit compatibility flag. All 174
development trials per host matched with that flag. The older Calysto
recheck showed a mean slowdown under 1% on both machines.

[Wide division](docs/63-wide-division.md) now limits each trial
subtraction to the consumed prefix and checks the high divisor bits.
The existing concrete assignments also cover 64-bit and wider
divisions. On the fifth sample mean time fell to 3.25 and 3.86 ms,
with peak RSS near 40 MiB. All 62 distinct UNSAT exports across
the third, fourth and fifth samples passed drat-trim on both hosts.

[Required shift counts](docs/64-forced-shifts.md) now settle
`7b6e4602.smt2` before building its division circuits. The mean
on the 29 retired inputs fell to 1.93 and 2.26 ms. Peak memory
fell to about 8 MiB. All 62 exported clause sets and proofs
matched the previous hashes on both hosts.

[Inline labels](docs/65-inline-labels.md) now become visible to later
subterms in an assertion. The compiler tracks lexical names separately
from labels and removes unfinished definitions on failure. Both Linux
hosts retained all 780 answers and all 62 checked proofs on the three
smaller retired samples.

[Labels in definitions and assumptions](docs/66-command-labels.md)
now have assertion-level scope. A temporary check preserves the
expression behind each label for later models. The command tests
cover capture, rejection, model changes and reclaiming unrelated
terms. The independent suite checks 916 answers across 582 scripts.

[Model requests](docs/67-model-labels.md) can now introduce closed
labels. The solver preserves their symbolic meaning across changes of
model, including temporary function calls and previously unseen array
reads. The tests cover all 64 Boolean function transitions and 256
pairs of two-cell array states in the lesson.

[Boolean assignments](docs/68-assignments.md) now expose active Boolean
labels independently of model printing. Model requests retain compact
syntax and share one replay buffer.

[Assertion inspection and explanations](docs/69-assertions.md) preserve
active source formulas separately from the expression graph. After
UNSAT the solver can return a named core and temporary assumptions
from one sufficient subset.

[Solver information](docs/70-solver-info.md) now exposes logical depth,
search counters and UNKNOWN reasons for the user's last check. Clients
can request acknowledgements and inspect option defaults. The command
inventory exercises 26 of 32 standard names. Complete command semantics
remain open.

[Separate sort and term namespaces](docs/71-namespaces.md) now permit
shared spellings across declarations, definitions, labels and binders.
The model checks include abstract sorts and word arrays with matching
term names. The inventory remains at 26 of 32 command names.

[Error replies and output channels](docs/72-channels.md) separate
machine-readable failures from diagnostics. Scripts may append to files
in an explicitly selected output directory. The tests check interactive
flushing, quoting, switching, resets and the first failed command.

[Command ordering](docs/73-command-order.md) now has an opt-in
`--strict-order` check. Compatibility mode keeps the previous setup
window. Both modes validate standard option values. Every recognized
command has a test in each of the four execution modes.

[Input projection tests](docs/74-projection.md) now compare the
truth tables of small source formulas with independently solved
DIMACS exports in three configurations. The exporter preserves the
original input IDs when equality propagation redirects later reads.

[Wide arithmetic and assumptions](docs/75-wide-assumptions.md) now
cover whole-word results through 257 bits on small input domains.
The session checks compare fresh exports and live answers against
the same truth tables through nested scopes and temporary assumptions.

[Backend replay](docs/76-retained.md) checks actual SAT clause
submissions and solve arguments against fresh exports and source
truth tables. It covers prefix extension, shortening, incompatible
definitions and resets, with an optional longer stress test.

[Cancellation and retry](docs/77-cancellation.md) now checks the
previous model, accepted clauses and subsequent queries before, during
and after an incremental extension. The optional sweep covers every
submission poll in two division scripts.

[Finite ground checks](docs/78-ground-projection.md) now compare
fresh and retained queries against independent table enumeration.
They cover equal arguments, nested calls, repeated stores, array
witnesses and the removal of temporary observations. Live model
checks read the complete tables for these small domains.

[Abstract sort checks](docs/79-partitions.md) now enumerate equality
patterns separately for each sort. They check function congruence,
temporary assumptions, scoped assertions and conditional terms. The
optional Z3 pass replays model definitions against observed calls
and additional applications introduced by model inspection.

[Mixed word and function checks](docs/80-word-lookup.md) now cover
QF_UFBV with concrete words and abstract values in both directions.
They include arithmetic wraparound, conditional arguments, nested
scopes and comparisons across the highest bit of wide addresses.

[Memory checks](docs/81-item-memory.md) now cover QF_AUFBV with
abstract items, address functions and decoders. They verify both cells
of each array, conditional writes, indirect reads and nested scopes.
Z3 and cvc5 independently check the answers and returned values.

[Partially observed memories](docs/82-sparse-memory.md) now have
independent completion checks for four-cell arrays. They cover a
difference at an unseen address, repair by a single copy and the
effect of inspecting models between incremental checks. The
[repair explanation test](tests/test_explanations.py) also checks
joint assertion and assumption subsets by enumeration and fresh replay.

[Scoped explanation checks](docs/83-reused-names.md) now cover two
independent conflicts, both request orders and names reused after a
pop. Fresh replays preserve the definitions of referenced labels even
when their introducing assertions drop out of the core. The tests
cover each explanation option separately and both together.

[Recovery checks](docs/84-recovery.md) now cover translation limits
and cancellation. They reject stale explanations after UNKNOWN, replay
the selected terms after a retry and check that stopping a deletion
trial leaves the public UNSAT result intact.

The [Boolean translation checker](docs/85-boolean-check.md) now
checks one Boolean query against its DIMACS export. It validates input
mappings and gate definitions and compares the final query function
with the source by decision diagrams. Tests include 128-input queries
and deliberate changes to mappings, clauses and final literals.

The [word translation checker](docs/86-word-check.md) covers bitwise
logic, concatenation, extraction, equality and conditional selection
through 257 bits in the tests. It checks direct input restrictions as
well as the final query and rejects swapped bits at limb boundaries.

[Ordering checks](docs/87-order-check.md) cover all eight signed and
unsigned comparisons and both width extensions. The tests replay the
checker's counterexamples using integer arithmetic and a separate
Boolean solver with the reported inputs fixed in the original clauses.

[Modular arithmetic checks](docs/88-carry-check.md) cover addition,
subtraction and negation at widths from 1 to 257. They replay
counterexamples to lost carries, borrows and high bits at four
64-bit boundaries and check 18 identities per mode.

[Overflow checks](docs/89-overflow-check.md) widen the operands by
one bit to verify five predicates. They check 30 identities per mode
and replay counterexamples to confusing signed and unsigned overflow
or treating zero as a negation overflow.

[Shift checks](docs/90-shift-check.md) cover left shifts and both
right shifts. They compare symbolic counts through width 129 and
150 fixed-distance identities through width 257. Counterexamples
expose lost high bits in the distance and incorrect sign fill.

[Rotation and repetition checks](docs/91-rotate-check.md) compare
both directions with windows into repeated words. They cover inverse
rotations, 5,001-digit indices, exact width limits and counterexamples
to missing or misaligned copies.

[Product](docs/92-product-check.md), [unsigned](docs/93-unsigned-check.md)
and [signed division](docs/94-signed-check.md) checks complete the
43-operation vocabulary. [Scoped queries](docs/95-session-check.md)
and [finite tables](docs/96-table-check.md) now have a second symbolic
interpretation. The [proof driver](docs/97-proof-chain.md) binds
verified exports to DRAT runs by exact CNF comparison.

The [fresh arithmetic study](docs/98-word-evaluation.md) identifies
remainder as the biggest observed gap with Bitwuzla. These 120 cases
are now development data. [Native difference arithmetic](docs/99-difference.md)
has a standalone C engine and exact bounded rational models.

1. Profile the remainder gap by separating translation from search.
   Extend symbolic projection to abstract sorts and retained backend
   traces. For native arithmetic, add negative-cycle explanations and
   incremental rollback before combining the theory with SAT. Keep
   limits explicit in the [release assessment](docs/coverage.md).
2. Keep the 130 tracked cases, Calysto rechecks, priority chains,
   Gray transitions, label visibility and ten cutoff rows in the
   regression set. Recheck solve counts, memory and timing on both
   hosts.
3. Keep simplification and legacy label expansion opt-in. Before a
   new evaluation, exclude the five retired samples and their related
   projects, check the portability of annotations and pin independent
   reference answers before timing any solver.
