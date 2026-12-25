# 69. Which constraints conflict?

A controller can use any four-bit address in the lower half of its
range. You ask whether it can be ready and access address 15. The
answer is UNSAT. Would dropping the readiness requirement help?

## Run the example

From the repository root, run [assertions.smt2](../examples/assertions.smt2).

```sh
make -C logic -j5 smt
logic/build/release/bsat-smt --incremental logic/examples/assertions.smt2
```

```text
((! (bvule x #x7) :named |low half|) (! ready :named enabled))
unsat
(|low half|)
((= x #xf))
((! (bvule x #x7) :named |low half|) (! ready :named enabled))
sat
((! (bvule x #x7) :named |low half|))
((x #b0100))
```

The first reply lists two active assertions. The unsigned comparison
`bvule` restricts x to 0 through 7. The vertical bars allow a space
in the name `|low half|`. The second assertion requires the Boolean
variable `ready` to be true.

The first check temporarily assumes both `ready` and `(= x #xf)`.
Hexadecimal f means 15. Look at the two lines after UNSAT. The first
gives the name of the address restriction. The second gives the
assumption that contradicts it. Even if we drop both occurrences of
`ready`, 15 is still greater than 7.

The assertion list stayed the same during the check. Popping one
level removes the assertion named `enabled`. The second check tries
4 instead of 15 and succeeds. We can read the remaining assertions
and still inspect the value of x in that model.

## Choose the question

Enable each desired option with `(set-option OPTION true)` during
setup. All three default to false. Read them with `get-option`.
A `reset-assertions` preserves the settings and clears the assertion
stack. A full `reset` restores the defaults.

| Request | Option | Result |
|---|---|---|
| [get-assertions](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=72) | `:produce-assertions` | Active asserted formulas, even before the first check or after UNKNOWN |
| [get-unsat-core](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=76) | `:produce-unsat-cores` | Names of selected assertions after UNSAT |
| [get-unsat-assumptions](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=75) | `:produce-unsat-assumptions` | Selected terms from the temporary assumption list after UNSAT |

The [deprecated option](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=63)
`:interactive-mode` is another spelling of `:produce-assertions`.
A new check, declaration, assertion or scope change ends access to
the previous explanation. Reading the assertions leaves it available.

Only a label on the **whole assertion** identifies a core candidate.
For instance, `(assert (and (! x :named inner) y))` introduces a name
for x, but the conjunction is unlabelled. It stays in the background
of every trial. If the background is contradictory, both replies
can be empty. A label on a subterm can still appear in
[get-assignment](68-assignments.md) after a SAT check.

## Why both replies must agree

Suppose the named assertions are x and y. The temporary assumptions
are their negations. Removing x and its negation leaves a conflict
on y. Removing y and its negation leaves a conflict on x. Independent
reductions could return only the name for x and the assumption
`(not y)`. Those can both hold when x is true and y is false.

BSAT computes **one sufficient subset** for both requests. To replay
it, keep the declarations, definitions and unlabelled assertions,
assert the formulas identified by the returned names and use the
returned assumptions. Preserve the meanings of any labels still
referenced by these terms. If you remove an assertion that introduced
a referenced name, retain its definition or substitute its body.
[Lesson 83](83-reused-names.md) shows how to do this across scopes.
With only core output enabled, keep all assumptions. With only
assumption output enabled, keep all assertions.

The [reduction](../src/smt/model.c) starts on the first explanation
request. It tries deleting a block of optional inputs and checks the
remaining conjunction. An UNSAT result makes that deletion safe.
On SAT it tries smaller blocks. On UNKNOWN it keeps the block.
Assumptions that introduce labels stay available because later
assumptions may refer to them. Each successful deletion preserves
UNSAT, so stopping early is safe.

A request can trigger up to **32 additional solver checks**. Limits
apply per check. Repeating a request or asking for the other part
uses the cached selection. The subset can contain redundant terms.
An internal SAT trial does not make a model available to the caller.
A core helps diagnose a conflict. A [proof](10-assurance.md) requires
independently checkable steps. BSAT exports Boolean certificates
separately and does not implement SMT-LIB `get-proof`.

Each trial rebuilds the [theory constraints](../src/smt/theory.c).
For example, x = y forces f(x) = f(y) for any function f. If a trial
removes x = y, reusing the merged function calls could incorrectly
make the remaining disequality appear impossible.

## How assertions survive simplification

Asserting x twice has the same truth conditions as asserting it once.
Reading the shared expression graph would lose the second occurrence.
The [compiler](../src/smt/compile.c) records accepted assertions in
source order. If assertion output is enabled, the [reader](../src/smt/reader.c)
saves compact tokens, including quotations and annotations. Output
normalizes spacing and omits comments. Definitions and temporary
assumptions never enter that list. The space cost is linear in the
active token data. With the option off the solver skips these copies.

Core output uses a separate list of compiled terms and binding indices.
An index survives a name table reallocation. Each [scope](../src/smt/main.c)
records the last saved formula and the input count. Pop reclaims
the suffix, even when several empty levels share one scope record.
Rejection restores the same marks along with the expression graph,
names and theory records.

## Check the answer independently

The [tests](../tests/test_explanations.py) generate 128 conflicts over
three Booleans. They alternate the request order, check membership
and multiplicity and enumerate all eight assignments for each returned
combination. Every subset remained contradictory in the default and
simplified incremental runs. Fresh BSAT and Z3 sessions confirmed
the results. Other tests cover a 12,000-deep term, a chain with 79
essential links, function calls, arrays, stale results and resets.
The [rollback test](../tests/test_inline_rollback.c) inspects the
session directly after rejected commands. It also forces UNKNOWN
during a deletion trial. The background requires x, the assertion
named `blocker` requires its negation and `spare` asserts true.
After the initial UNSAT result the test limits translation to one
wire. Even x alone exceeds that limit. The first two requests both
return `(blocker spare)`, including one after the limit is lifted.
A new check clears the cached selection and the next request returns
`(blocker)`. Both answers explain the same contradiction.

On the worked example Z3 5.5.0 returned `(|low half| (= x #xf))`
for both explanation requests. BSAT separates assertion names from
assumption terms. Different sufficient subsets can also exist, so
the replay test checks the conflict instead of matching text.

## Cost of keeping the source

The [memory runner](../benchmarks/assertion_memory.py) adds 8,192
distinct labels to the same tautology, x or its negation. It keeps
one base assertion x and checks under the temporary assumption
`(not x)`. One workload pushes once and keeps all labels together.
The other pushes and pops 128 groups of 64. Both finish with a SAT
check. The enabled run also prints all assertions before and after
each pop. The runner checks every reply.

The three columns in each group compare the lesson 68 build, the new
build with retrieval disabled and the new build with retrieval enabled.
Each cell reports maximum resident KiB and median elapsed milliseconds
across six incremental trials, using every order of the three runs.

| Host | Workload | Previous KiB / ms | Disabled KiB / ms | Enabled KiB / ms |
|---|---|---:|---:|---:|
| [ai01](../benchmark_results/assertion-1-lifetime-ai01.json) | Together | 8,568 / 16.58 | 8,668 / 16.90 | 9,316 / 18.67 |
| ai01 | Groups of 64 | 2,860 / 8.91 | 2,836 / 8.98 | 2,860 / 10.77 |
| [ai02](../benchmark_results/assertion-1-lifetime-ai02.json) | Together | 8,580 / 19.05 | 8,536 / 19.00 | 9,352 / 21.21 |
| ai02 | Groups of 64 | 2,964 / 10.43 | 2,968 / 10.45 | 2,968 / 12.79 |

Keeping all formulas available added 648 KiB on ai01 and 816 KiB
on ai02 relative to the disabled build. With frequent pops the
difference was 24 KiB or less. These are process peaks. The times
include printing. This experiment leaves core reduction disabled.

## Competition regressions

The [paired comparison](../benchmarks/assertion_pair.py) follows the
[retired sample protocol](67-model-labels.md#recheck-retired-inputs).
Both BSAT builds used simplification, with legacy let expansion on
the fifth sample. Times are means in milliseconds over six rounds.

| Sample | Host | Previous BSAT | Updated BSAT | Bitwuzla |
|---|---|---:|---:|---:|
| Fifth, 29 | [ai01](../benchmark_results/assertion-1-fifth-ai01.json) | 1.92 | 1.92 | 3.99 |
| Fifth, 29 | [ai02](../benchmark_results/assertion-1-fifth-ai02.json) | 2.29 | 2.25 | 4.47 |
| Third, 42 | [ai01](../benchmark_results/assertion-1-third-ai01.json) | 35.54 | 35.50 | 54.71 |
| Third, 42 | [ai02](../benchmark_results/assertion-1-third-ai02.json) | 42.05 | 41.52 | 54.63 |
| Fourth, 59 | [ai01](../benchmark_results/assertion-1-fourth-ai01.json) | 1.92 | 1.91 | 4.12 |
| Fourth, 59 | [ai02](../benchmark_results/assertion-1-fourth-ai02.json) | 2.20 | 2.19 | 4.61 |

All three solvers matched all 780 trials per host. Z3 checked the
SAT assignments. Both BSAT builds returned identical model hashes.
All 62 distinct UNSAT exports per host passed drat-trim with unchanged
CNF and proof hashes. These checks cover the Boolean certificates.
Checking the full SMT translation remains open.

Both builds also matched all 240 Calysto repeats per host. Mean times
went from 74.72 to 74.25 ms on [ai01](../benchmark_results/assertion-1-recheck-ai01.json)
and from 87.20 to 88.48 ms on [ai02](../benchmark_results/assertion-1-recheck-ai02.json).

On 1,024 retired bit-vector inputs with one second per solver per
case, all 130 tracked cases passed. The previous BSAT column comes
from [lesson 68](68-assignments.md#competition-regressions).

| Host | Previous BSAT | Updated BSAT | Bitwuzla | Updated BSAT peak MiB |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/assertion-1-wide-ai01.json) | 641 | 640 | 502 | 351.1 |
| [ai02](../benchmark_results/assertion-1-wide-ai02.json) | 651 | 651 | 523 | 334.8 |

The only changed BSAT answer was a timeout on row 217 on ai01.
Both builds solved it in all twelve paired retries. The table gives
matches across six cores, with both solver orders per core. Row
numbers start at zero.

| Row | [ai01](../benchmark_results/assertion-1-cutoff-ai01.json) before → after | [ai02](../benchmark_results/assertion-1-cutoff-ai02.json) before → after |
|---|---:|---:|
| 217 | 12 → 12 | 12 → 12 |
| 228 | 2 → 1 | 12 → 12 |
| 316 | 0 → 0 | 9 → 10 |
| 495 | [12 → 12](../benchmark_results/assertion-1-extra-ai01.json) | [12 → 12](../benchmark_results/assertion-1-extra-ai02.json) |
| 617 | 12 → 12 | 12 → 12 |
| 869 | 0 → 0 | 4 → 5 |
| 890 | 12 → 12 | 12 → 12 |
| 1020 | 0 → 0 | 0 → 0 |

The original timeout stays in the score. These retries give little
evidence for a speed change. The [release assessment](coverage.md)
requires a fresh evaluation on independent inputs.

## Reproduce

The standalone rollback test emits nine expected diagnostics. Use Z3
on PATH for differential checking. The [report tests](../benchmarks/test_assertion_study.py)
verify the saved measurements offline.

```sh
make -C logic -j5 test
make -C logic -j5 sanitize
make -C logic -f tests/rollback.mk rollback
UBSAN_OPTIONS=halt_on_error=1 make -C logic -f tests/rollback.mk MODE=sanitize rollback
python3 -B logic/tests/test_theories.py logic/build/release/bsat-smt --z3
python3 -B logic/tests/test_models.py logic/build/release/bsat-smt --z3
python3 -B logic/benchmarks/test_report.py
```

On each Linux host use the [reference tools and input caches](64-forced-shifts.md#reproduce).
The control builder verifies the reconstructed lesson 68 source digest.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --assertions "$d/base"
for group in fifth third fourth recheck
do
    python3 -B logic/benchmarks/assertion_pair.py "$d/base" "$group" "$d/$group.json"
done
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/cutoff.json" 217 228 316 617 869 890 1020
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/extra.json" 495
python3 -B logic/benchmarks/assertion_memory.py "$d/base" "$d/lifetime.json"
```

## Try it

Remove just the outer label on the address restriction. Leave the
assertion itself in place. What will the two UNSAT requests return?

**Answer.** The core is `()` because the restriction is now part of
the background. The failed assumptions are still `((= x #xf))`.
The background together with that equality rules out every address.

[Previous](68-assignments.md) · [Contents](README.md) · [Next, solver information](70-solver-info.md)
