# 70. What does the solver know about this session?

A client sends `(push 3)`, adds a constraint and gets UNSAT when it
tries a temporary assumption. After `(pop 1)`, how many levels are
left? Did finding an [UNSAT core](69-assertions.md) change the result?
An interactive client can ask BSAT directly.

## Run the example

From the repository root, run [solver-info.smt2](../examples/solver-info.smt2).

```sh
make -C logic -j5 smt
logic/build/release/bsat-smt --incremental logic/examples/solver-info.smt2
```

```text
(:name "BSAT")
false
success
success
success
success
success
(:assertion-stack-levels 0)
(:assertion-stack-levels 3)
unsat
(required)
(:status unsat)
(:assertion-stack-levels 2)
sat
(:status sat)
((x false))
(:assertion-stack-levels 0)
```

The five acknowledgements correspond to turning on `:print-success`,
enabling models, enabling cores, selecting a logic and declaring x.
Turning off acknowledgements takes effect immediately, so that command
is silent. Commands with their own replies always send just those replies.

The base level has depth zero. After three pushes the assertion named
`required` forces the Boolean x to be true. The temporary assumption
`(not x)` contradicts it. The core names the assertion and the status
still reads UNSAT. One pop removes the assertion and leaves two empty
levels above the base. This time x can be false. Asking about the
status preserves the model for `get-value`. Finally,
`reset-assertions` clears the stack.

## Ask the right question

The [SMT-LIB 2.7 information flags](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=64)
describe the solver and its most recent check. Use `(get-info FLAG)`
with one keyword. BSAT implements the seven standard flags below.

| Flag | Meaning in BSAT |
|---|---|
| `:name` | Solver name, independent of the name in the input file |
| `:authors` | Project author listed in the Logic source history |
| `:version` | Version string shared with the [native SAT backend](../../competition/c/VERSION) at build time |
| `:error-behavior` | `immediate-exit` because the CLI stops on an error |
| `:assertion-stack-levels` | Number of logical levels above the base |
| `:all-statistics` | SAT search conflicts, decisions and propagations for a current check |
| `:reason-unknown` | Why the current check returned UNKNOWN |

**BSAT extension.** `(get-info :status)` gives the current answer or
`unknown` when there is no current check. By contrast, a file header
such as `(set-info :status sat)` expresses the author's prediction.
Changing the header never changes the solver's answer. Use the
response to `check-sat` or `check-sat-assuming` for portable clients.

A conflict is a contradiction encountered in SAT search. A decision
picks a value to try. Propagation follows assignments forced by the
clauses. The statistics describe the SAT backend's work for the
query. They can all be zero when a check finishes before SAT search.
The [session code](../src/smt/main.c) snapshots the counters as soon
as the check returns. Reading the most recent backend result on demand
would be wrong. For example, trying to remove `required` during core
reduction finds a SAT assignment for a weaker problem.

Changing the context invalidates the result, including on a push or
pop with a zero count. Reading options, inspecting assertions and
asking for information preserve it. A new check replaces it.
`--cnf-stats` stops at translation and establishes no check result.

## Diagnosing UNKNOWN

Try an intentionally small translation budget.

```sh
printf '%s\n' '(declare-const x Bool)(assert x)(check-sat)' \
    '(get-info :reason-unknown)(get-info :all-statistics)' \
    '(reset-assertions)(check-sat)' | logic/build/release/bsat-smt --max-wires 1
```

```text
unknown
(:reason-unknown translation-limit)
(:conflicts 0 :decisions 0 :propagations 0)
sat
```

The formula is satisfiable with x true. The first check runs out of
space under the configured wire limit while translating it. The empty
context fits. The CLI also reports `timeout` for an interrupted search
with a SAT time limit and `search-stopped` for an otherwise inconclusive
search. These reason symbols are specific to BSAT. Asking for a reason
before a check, after SAT or UNSAT, or after clearing the context
produces a state error. The [cancellation tests](77-cancellation.md)
show how an interruption before SAT differs from one inside the SAT call.

## Talking to a running solver

The [standard options](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=62)
control what a client can retrieve. The [response rules](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=53)
matter when a client waits for one reply at a time.

* The five supported `:produce-*` options and `:print-success` default
  to false. Set production options before `set-logic` for portability.
  [Strict order](73-command-order.md) enforces that deadline. By default
  BSAT also accepts them immediately after logic selection until the
  first declaration, assertion, scope operation or query that starts
  the session. Change `:print-success` at any time.
* With acknowledgements enabled, `exit` prints `success` before
  terminating. A full `reset` restores false and is silent in BSAT.
  A `reset-assertions` preserves the option and acknowledges the command.
* An unrecognized information flag or option returns `unsupported`.
  The next command can still use the current model or explanation.
  A malformed keyword or inapplicable query is an error. BSAT sends an
  `(error "...")` reply on the regular channel and exits with status 1.
* Read-only defaults are false for global declarations and SMT proofs
  and zero for random seed, reproducible resource limit and verbosity.
  Attempts to set those options return `unsupported`.
* The [output channels](72-channels.md) default to `"stdout"` and
  `"stderr"`. File selection requires the CLI flag `--output-dir DIR`.
* `(set-logic ALL)` selects BSAT's broadest [implemented ground
  fragment](13-ground.md), combining words, scalar functions and word
  arrays. The supported sorts and operators remain the same.

## Count logical levels

A tempting implementation would print the number of saved scope
records. After `(push 3)` there is just one record. A second shortcut
would sum counts in a single 64-bit integer. On a 64-bit host,
`(push 18446744073709551615)(push 1)` would then appear to return to
depth zero. The correct answer is 18446744073709551616.

BSAT keeps two unsigned counters. The depth is the high counter
times 10¹⁸ plus the low counter. Adding a push can carry into the
high counter. A pop first checks the entire count against the depth,
then borrows if needed. An invalid pop cannot remove part of the stack.
Each push argument is limited to 64 bits and must fit the host's
`size_t`. The high counter cannot overflow on supported hosts because
each push adds at most 19 high units and requires a record larger than
19 bytes. Depth queries and counter updates take constant time.
Popping still has to reclaim the scopes and terms it removes.

The [information tests](../tests/test_info.py) compare 4,096 depth
changes, including partial pops and resets, to Python integers.
An independent explicit stack tracks which of the two Boolean values
of x remain possible during 512 checks. Both BSAT modes and Z3 5.5.0
agreed on those check results, depths and acknowledgements.
The [pipe test](../tests/test_smt.py) waits after each command without
sending a newline or closing input. That catches a missing flush
which could leave a client waiting indefinitely.

## Cost of checking the depth

The [runner](../benchmarks/info_memory.py) issues 8,192 pushes and
8,192 matching pops. The unit workload uses a count of one. The
compressed workload uses 2⁶⁴ − 1. Each workload checks satisfiability
at the top and bottom. The third run also asks for the depth after
each operation. Python checks all 16,384 depths and both SAT replies.

Each cell gives peak resident KiB and median milliseconds over six
trials. The runner uses all six orders of the three builds and modes.
All measurements include startup and printing.

| Host | Workload | Previous KiB / ms | Updated KiB / ms | Updated with queries KiB / ms |
|---|---|---:|---:|---:|
| [ai01](../benchmark_results/info-1-lifetime-ai01.json) | Unit | 3,344 / 2.74 | 3,332 / 2.76 | 3,460 / 13.08 |
| ai01 | Compressed | 3,316 / 4.54 | 3,340 / 4.62 | 3,468 / 15.96 |
| [ai02](../benchmark_results/info-1-lifetime-ai02.json) | Unit | 3,160 / 3.28 | 3,316 / 3.35 | 3,508 / 23.53 |
| ai02 | Compressed | 3,160 / 5.37 | 3,160 / 5.45 | 3,352 / 26.89 |

The two workloads use the same number of physical records. Even with
the very large counts and all queries enabled, process peak memory
stayed below 3.5 MiB. The compressed scripts also contain more decimal
digits to parse and print.

## Competition regressions

The [paired comparison](../benchmarks/info_pair.py) repeats the
[retired sample protocol](67-model-labels.md#recheck-retired-inputs).
Both builds use simplification and enable legacy let expansion for
the fifth sample. Times are means in milliseconds over six rounds.

| Sample | Host | Previous BSAT | Updated BSAT | Bitwuzla |
|---|---|---:|---:|---:|
| Fifth, 29 | [ai01](../benchmark_results/info-1-fifth-ai01.json) | 1.94 | 1.93 | 4.01 |
| Fifth, 29 | [ai02](../benchmark_results/info-1-fifth-ai02.json) | 2.30 | 2.26 | 4.45 |
| Third, 42 | [ai01](../benchmark_results/info-1-third-ai01.json) | 35.64 | 36.07 | 54.85 |
| Third, 42 | [ai02](../benchmark_results/info-1-third-ai02.json) | 41.66 | 41.97 | 54.51 |
| Fourth, 59 | [ai01](../benchmark_results/info-1-fourth-ai01.json) | 1.92 | 1.91 | 4.09 |
| Fourth, 59 | [ai02](../benchmark_results/info-1-fourth-ai02.json) | 2.20 | 2.19 | 4.59 |

All three solvers matched all 780 trials per host. Z3 checked the SAT
assignments. The two BSAT builds produced matching model hashes.
All 62 distinct UNSAT exports per host passed drat-trim with unchanged
CNF and proof hashes. This checks the Boolean certificates. Independent
verification of the translation from SMT remains open.

Both builds matched all 240 Calysto repeats per host. Mean time
went from 73.52 to 74.22 ms on [ai01](../benchmark_results/info-1-recheck-ai01.json)
and from 86.91 to 86.78 ms on [ai02](../benchmark_results/info-1-recheck-ai02.json).

The wider comparison allows one second per solver per case on 1,024
retired bit-vector inputs. All 130 tracked cases still passed.
The previous column comes from [lesson 69](69-assertions.md#competition-regressions).

| Host | Previous BSAT | Updated BSAT | Bitwuzla | Updated BSAT peak MiB |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/info-1-wide-ai01.json) | 640 | 640 | 499 | 338.3 |
| [ai02](../benchmark_results/info-1-wide-ai02.json) | 651 | 651 | 522 | 335.1 |

BSAT gained row 217 and lost row 730 on ai01. No BSAT outcomes
changed on ai02. Both builds ran twelve paired retries per row,
once in each order on each of six cores. Row numbers start at zero.

| Row | [ai01](../benchmark_results/info-1-cutoff-ai01.json) before → after | [ai02](../benchmark_results/info-1-cutoff-ai02.json) before → after |
|---|---:|---:|
| 217 | 12 → 12 | 12 → 12 |
| 228 | 1 → 0 | 12 → 12 |
| 316 | 0 → 0 | 6 → 5 |
| 495 | [12 → 12](../benchmark_results/info-1-extra-ai01.json) | [12 → 12](../benchmark_results/info-1-extra-ai02.json) |
| 617 | 12 → 12 | 12 → 12 |
| 730 | [0 → 1](../benchmark_results/info-1-changed-ai01.json) | [12 → 12](../benchmark_results/info-1-changed-ai02.json) |
| 869 | 0 → 0 | 4 → 4 |
| 890 | 12 → 12 | 12 → 12 |
| 1020 | 0 → 0 | 0 → 0 |

Row 730 took 1.00071 seconds on ai01 in the wide run. The recorded
timeout stands. Neither the gain nor the loss repeated consistently
on that host. See [coverage and release criteria](coverage.md) for
the separate requirement to measure on fresh inputs.

## Reproduce

The standalone rollback test emits nine expected diagnostics. Use Z3
on PATH for differential checking. The [report tests](../benchmarks/test_info_study.py)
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
The control builder verifies the reconstructed lesson 69 source digest.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --info "$d/base"
for group in fifth third fourth recheck
do
    python3 -B logic/benchmarks/info_pair.py "$d/base" "$group" "$d/$group.json"
done
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/cutoff.json" 217 228 316 617 869 890 1020
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/extra.json" 495
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/changed.json" 730
python3 -B logic/benchmarks/info_memory.py "$d/base" "$d/lifetime.json"
```

## Try it

Insert `(push 2)` just before the example's `(pop 1)`. What depth and
answer should the next check produce? Remove the final value request
before trying this change.

**Answer.** The depth goes from 3 to 5 and back to 4. The assertion
on level 3 remains active, so assuming `(not x)` still gives UNSAT.
The removed value request would fail without a current SAT model.

[Previous](69-assertions.md) · [Contents](README.md) · [Next, sort and term names](71-namespaces.md)
