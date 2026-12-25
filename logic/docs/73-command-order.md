# 73. When can I ask for a model?

Suppose a program sends these two commands and gets a SAT answer.

```smt2
(set-logic QF_BV)
(check-sat)
```

Can the program turn on model production now and inspect that answer?
It is too late. A solver may need to retain extra information during
search to reconstruct a model. Put `(set-option :produce-models true)`
**before** `set-logic`. Then issue the check and ask for the model while
the answer is still current.

## Run a session

From the repository root, run [command-order.smt2](../examples/command-order.smt2).

```sh
make -C logic -j5 smt
logic/build/release/bsat-smt --strict-order logic/examples/command-order.smt2
```

```text
sat
success
((x true))
unsat
((not x))
success
true
sat
false
(true)
```

The script enables models and failed assumptions, selects QF_BV,
declares a Boolean `x` and asserts `x`. The first check is SAT.
Turning on `:print-success` acknowledges the change immediately.
The next query still sees the value `true` for `x`.

The second check temporarily assumes `(not x)`. That clashes with
the assertion, so BSAT returns UNSAT. The list `((not x))` identifies
the single assumption involved in the conflict. At this point, asking
for the previous value of `x` would be an error.

The next two lines, `success` and `true`, come from resetting the
assertions and asking whether model production is still enabled. The
empty stack gives SAT. A full reset then turns acknowledgements off,
so the next visible reply is `false` for the model option. The final
four commands before exit enable assertion inspection, select a new
logic, assert `true`, then ask for all active assertions. The answer `(true)`
is a list containing one formula.

## Trace the modes

A **mode** describes which requests a client may send next. The
[SMT-LIB 2.7 execution diagram](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=58)
has four modes. In BSAT, `--strict-order` checks the sequence for the
[implemented commands](commands.md). Some queries also require an
option or a particular result.

| Mode | How the client arrived | What it can do |
|---|---|---|
| Start | Launch or full reset | Set production options and select a logic. |
| Assert | Select a logic, change the stack, declare or define a name | Change the problem, inspect enabled assertions or run a check. |
| Sat | A check returned SAT or UNKNOWN | Continue with assert-mode commands. After SAT, inspect an enabled model or assignment. After UNKNOWN, ask for the reason. |
| Unsat | A check returned UNSAT | Continue with assert-mode commands or inspect the enabled core and failed assumptions. |

In every mode the client can send `echo`, read options, change dynamic
options, use supported information commands, reset or exit. Some
information requests have narrower requirements. For example,
`:all-statistics` needs a current check result. Reading assertions
does not discard a model. A new declaration, assertion, push or pop
ends the query mode, including `(push 0)` and `(pop 0)`. Another
check replaces the previous result, even with the same assertions.

There is an important gap after UNKNOWN. The
[model rules](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=72)
allow inspection of an interpretation that need not satisfy the
query. BSAT currently exposes values only after SAT. It discards the
old model on the next check and can report a
[reason for UNKNOWN](70-solver-info.md). Strict ordering does not add
an interpretation after an inconclusive check.

### Two ways to reset

| Command | From start mode | From a selected logic | Options |
|---|---|---|---|
| `reset-assertions` | Stay in start | Return to assert mode with the same logic | Preserve all settings |
| `reset` | Stay in start | Return to start and forget the logic | Restore defaults |

Both clear the active problem and result. BSAT currently has no global
user declarations, so both remove user-defined names. CLI flags such as
`--strict-order`, search limits and permission to use an output directory
survive both resets. A full reset sends subsequent replies to stdout.

## Check the option deadline

The [standard option list](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=62)
gives each option a value type and, where applicable, a start-mode
restriction. The deadline applies even if the requested value equals
the current value. Reading the setting with `get-option` is allowed
after the deadline.

| Names | Value | When to set in strict order | BSAT support |
|---|---|---|---|
| `:produce-models`, `:produce-assignments`, `:produce-assertions`, `:produce-unsat-cores`, `:produce-unsat-assumptions` | Boolean | Start | All initially false |
| `:interactive-mode` | Boolean | Start | Deprecated alias for `:produce-assertions` |
| `:global-declarations`, `:produce-proofs` | Boolean | Start | Read-only false |
| `:random-seed` | Numeral | Start | Read-only zero |
| `:verbosity`, `:reproducible-resource-limit` | Numeral | Any mode | Read-only zero |
| `:print-success` | Boolean | Any mode | Initially false |
| `:regular-output-channel`, `:diagnostic-output-channel` | String | Any mode | See [file access and defaults](72-channels.md) |

Consider three separate scripts using `:random-seed`.

| Commands under `--strict-order` | Reply | Reason |
|---|---|---|
| `(set-option :random-seed 1)` | `unsupported` | A valid request for a setting BSAT cannot change. The session continues. |
| `(set-option :random-seed 01)` | Syntax error | A decimal numeral cannot have that leading zero. |
| `(set-logic QF_BV)(set-option :random-seed 1)` | State error | The valid numeral arrived after setup ended. |

The [option handler](../src/smt/main.c) checks a known option's value,
then its timing, then whether BSAT can apply it. The [numeral reader](../src/smt/compile.c)
can validate digits without storing the number. A hundred-digit seed
is syntactically valid even if it cannot fit in a machine register.
Quantities BSAT actually uses, such as push counts, still have explicit
size limits. An unknown solver-specific option has no declared value
type here and retains its `unsupported` reply.

### Compatibility with earlier scripts

The default CLI accepts a missing logic selection and uses QF_BV.
It also accepts supported production settings after logic selection
until the first declaration, definition, stack operation, assertion,
assertion inspection or check. A full reset opens setup again.
Unsupported options can still return `unsupported` after setup in
this mode. Both modes now reject malformed standard option values.

Try the following with and without `--strict-order`.

```sh
printf '(set-logic QF_BV)\n(set-option :produce-models true)\n(check-sat)\n' |
    logic/build/release/bsat-smt --strict-order
```

The default mode reports SAT. Strict ordering stops at the second line
and sends this [error reply](72-channels.md) before exiting with status 1.

```text
(error "<stdin>:2:13: state: set this option before set-logic")
```

The [session](../src/smt/session.h) records three setup phases. The
middle one records a selected logic with no stack commands yet. This
is where compatibility mode permits the late option. Query state comes
from the current check result, independently of the setup phase.
This keeps the order check separate from model evaluation and core
reduction. No SAT search runs to decide whether a command is legal.

## Validation

The [mode tests](../tests/test_order.py) try each of the 26 recognized
commands in all four modes. They check the reply and the result left
behind, or the error and exit status. The tests also exercise all 14
standard option names, including the old alias. All 59 example scripts
gave matching replies under the two ordering policies with simplification
enabled. The [legacy label example](62-let-labels.md) also needs its
own expansion flag. Moving setup options earlier in 32 examples preserved
the replies from the previous build.

The differential test runs 64 sessions with four checks each. Both
strict BSAT configurations and Z3 agreed on all 256 answers, model
queries, option reads and acknowledgements in that sequence. It turns
off acknowledgements before full reset and explicitly sets the needed
options in each session. Z3 5.5.0 kept model production enabled across
a full reset in the worked example. BSAT restores the default per the
[reset rule](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=65).

The [input comparison](../benchmarks/order_inputs.py) checks the
actual output in strict and default ordering. The 130 prepared cases
returned identical replies, including the values on 68 SAT cases.
The 512 external scripts yielded 510 identical clause counts and two
identical input errors.

## Competition regressions

The [paired benchmark](../benchmarks/order_pair.py) kept the same CLI
settings as [lesson 72](72-channels.md#competition-regressions).
Both BSAT builds used compatibility mode and simplification. The
fifth sample also enabled legacy let expansion. The table gives mean
wall time in milliseconds over six rounds.

| Sample and size | Host | Previous BSAT | Updated BSAT | Bitwuzla |
|---|---|---:|---:|---:|
| Fifth, 29 | [ai01](../benchmark_results/order-1-fifth-ai01.json) | 1.95 | 1.94 | 4.01 |
| Fifth, 29 | [ai02](../benchmark_results/order-1-fifth-ai02.json) | 2.29 | 2.26 | 4.48 |
| Third, 42 | [ai01](../benchmark_results/order-1-third-ai01.json) | 35.50 | 35.89 | 55.49 |
| Third, 42 | [ai02](../benchmark_results/order-1-third-ai02.json) | 41.98 | 41.82 | 54.68 |
| Fourth, 59 | [ai01](../benchmark_results/order-1-fourth-ai01.json) | 1.92 | 1.91 | 4.08 |
| Fourth, 59 | [ai02](../benchmark_results/order-1-fourth-ai02.json) | 2.21 | 2.20 | 4.61 |

All solvers matched the expected answer in all 780 trials per host.
Z3 replayed SAT assignments. The two BSAT builds agreed on assignment
hashes. All 62 distinct UNSAT exports per host passed drat-trim and
matched the recorded CNF and proof hashes. Verifying the translation
from SMT into clauses remains a [separate requirement](coverage.md).

Both BSAT builds matched all 240 Calysto repeats per host. The mean
changed from 73.34 to 73.59 ms on [ai01](../benchmark_results/order-1-recheck-ai01.json)
and from 88.26 to 88.10 ms on [ai02](../benchmark_results/order-1-recheck-ai02.json).

The wider run gave each solver one second per input on 1,024 retired
bit-vector problems. The previous counts come from the saved lesson
72 run. Memory is the largest resident set measured for any updated
BSAT process during this run.

| Host | Previous BSAT | Updated BSAT | Bitwuzla | Updated BSAT peak MiB |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/order-1-wide-ai01.json) | 641 | 642 | 501 | 351.2 |
| [ai02](../benchmark_results/order-1-wide-ai02.json) | 649 | 650 | 522 | 335.0 |

The updated build gained row 85 on ai01 and row 869 on ai02. We
repeated the two builds in both orders on each of six cores. The
table counts matches out of twelve. Row numbers begin at zero.

| Row | [ai01](../benchmark_results/order-1-cutoff-ai01.json) before → after | [ai02](../benchmark_results/order-1-cutoff-ai02.json) before → after |
|---|---:|---:|
| 85 | [12 → 11](../benchmark_results/order-1-added-ai01.json) | [4 → 4](../benchmark_results/order-1-added-ai02.json) |
| 217 | 12 → 12 | 12 → 12 |
| 228 | 0 → 1 | 12 → 12 |
| 316 | 0 → 0 | 7 → 5 |
| 495 | [12 → 12](../benchmark_results/order-1-extra-ai01.json) | [12 → 12](../benchmark_results/order-1-extra-ai02.json) |
| 617 | 12 → 12 | 12 → 12 |
| 730 | [1 → 1](../benchmark_results/order-1-changed-ai01.json) | [12 → 12](../benchmark_results/order-1-changed-ai02.json) |
| 869 | 0 → 0 | 4 → 4 |
| 890 | 12 → 12 | 12 → 12 |
| 1020 | 0 → 0 | 0 → 0 |

On the two gained rows, the updated solver tied or trailed the
control on retry. The one-pass scores stand, but the measurements
give little evidence of a repeatable speed change. A competition
assessment still needs fresh inputs.

## Reproduce

Run the local checks from the repository root with Z3 on the search
path. The rollback test intentionally issues nine invalid commands.
The [report tests](../benchmarks/test_order_study.py) read the saved
data offline.

```sh
make -C logic -j5 test
make -C logic -j5 sanitize
make -C logic -f tests/rollback.mk rollback
UBSAN_OPTIONS=halt_on_error=1 make -C logic -f tests/rollback.mk MODE=sanitize rollback
python3 -B logic/tests/test_theories.py logic/build/release/bsat-smt --cases 256 --z3
python3 -B logic/tests/test_models.py logic/build/release/bsat-smt --cases 256 --z3
python3 -B logic/benchmarks/test_report.py
```

The input comparison uses the [external cache](14-external.md) and the
third, fourth and fifth [retired input caches](64-forced-shifts.md#reproduce).

```sh
python3 -B logic/benchmarks/order_inputs.py
```

On each Linux host prepare the [reference binaries and benchmark inputs](64-forced-shifts.md#reproduce).
The control builder checks the reconstructed lesson 72 source digest.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --order "$d/base"
for group in fifth third fourth recheck
do
    python3 -B logic/benchmarks/order_pair.py "$d/base" "$group" "$d/$group.json"
done
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/cutoff.json" 217 228 316 617 869 890 1020
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/extra.json" 495
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/changed.json" 730
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/added.json" 85
```

## Try it

In the example, replace the full `reset` with another
`reset-assertions`. What does the second `get-option` print?
Can you still enable assertion inspection on the following line?

**Answer.** The second `get-option` prints `true`. The solver has
kept the earlier logic, so changing `:produce-assertions` now fails.
Enable assertion inspection before the first logic selection if you
want to keep that logic. Use the original full reset to switch logics.

[Previous](72-channels.md) · [Contents](README.md) · [Next, checking the translation](74-projection.md)
