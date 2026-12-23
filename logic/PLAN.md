# BSAT Logic implementation plan

The goal is a competitive, well documented SMT solver. A new reader should
be able to explain each transformation, reproduce an answer, then change an
implementation and check that the answer still means the same thing.
[Start with the lessons](docs/README.md). [Check current support](README.md#current-contract)
before relying on a feature. This plan describes targets, including research
directions that may take years.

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
additional checked model raised the score to 73. Keep simplification
opt-in pending a fresh holdout. Full conformance, checked translation
and competition readiness remain open.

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
   odd syntax and sort errors. Next audit annotations under binders, separate
   sort and term namespaces and option handling.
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

1. Investigate search on the four OISC safety checks and the remaining
   maximum-value identity. Start with small widths, compare propagation
   and conflicts, and check any new UNSAT results with proof exports.
   Keep the six memory cases under the same 1 GiB limit.
2. Study carry equations in the three additions and seven subtractions
   left in log-slicing. Check each omitted carry premise on small words
   and compare against a second solver before measuring the full widths.
3. Recheck the 98 cases, the three complete families and the 512-script
   development set. Freeze a new holdout before tuning further on new
   data. Include timed model production across all tools.
