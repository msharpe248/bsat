# 72. Where did the reply go?

A client sends three commands, one per line.

```smt2
(check-sat)
(assert x)
(check-sat)
```

There is no declaration for `x`. Does the first answer still count?
Will the client receive a second answer?

## Read the two streams

Try the session from the repository root.

```sh
make -C logic -j5 smt
printf '(check-sat)\n(assert x)\n(check-sat)\n' | logic/build/release/bsat-smt
```

On **stdout**, the regular channel, the client receives two replies.

```text
sat
(error "<stdin>:2:9: symbol: undeclared name")
```

On **stderr**, the diagnostic channel, the person debugging the
script sees the location and reason.

```text
<stdin>:2:9: symbol: undeclared name
```

The first answer stands. With no constraints, the initial check
succeeds. The second command fails at byte column 9 on line 2. The
process exits with status 1 before reading the third command.
This is the behavior advertised by `(get-info :error-behavior)`,
which returns `(:error-behavior immediate-exit)`.

[SMT-LIB 2.7, section 4.1.2](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=59)
puts errors on the same channel as other replies. A client can now
understand the failure without reading stderr. Keep the channels
separate when parsing the responses. If a terminal shows both,
the display order can vary.

| Reply | What the client learns | What happens next in BSAT |
|---|---|---|
| `unsat` | No assignment satisfies the current query. | An enabled explanation query can follow. |
| `unknown` | The solver has no definite answer. | Ask for `:reason-unknown`. |
| `unsupported` | A requested option or information flag is unavailable. | The session and current answer survive. |
| `(error "...")` | A command failed. | Stop sending commands. Fix the input and start another process. |

BSAT still rejects unknown commands and unsupported constraint
languages as fatal errors. Continuing past a missed assertion could
give a misleading SAT answer. A failure to open the input file or
parse the CLI arguments occurs before a session exists and goes only
to stderr.

## Follow a switch

The [example](../examples/channels.smt2) turns on acknowledgements,
directs replies to a file and checks a temporary assumption. Use a
fresh directory so that the files start empty.

```sh
d=$(mktemp -d)
logic/build/release/bsat-smt --output-dir "$d" logic/examples/channels.smt2
```

The terminal shows four lines.

```text
success
success
"details.txt"
success
```

Read `cat "$d/answers.txt"` to see the other replies.

```text
success
success
success
success
success
sat
((x true))
```

The first line in the file acknowledges the very command that opened
it. The next four acknowledge the diagnostic destination, model
option, logic and declaration. The assumption forces `x` to be true
for this check. Both the answer and the value go to the file.

The second `success` on the terminal belongs to the command that
switches regular output back to `"stdout"`. The channel query then
returns the diagnostic filename. The last line acknowledges `exit`.
The file `details.txt` is empty because the script had no errors or
profiling output. The [option timing rule](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=65)
explains why acknowledgements follow the new setting immediately.

Changing either channel preserves the current model, assumptions and
explanations. A pop or `reset-assertions` preserves both channels. A
full `reset` restores the default streams and turns acknowledgements
off. The process can still use the directory selected on its command
line.

## Decide where a script may write

The [diagnostic option](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=62)
uses `"stderr"` as its special name. The [regular option](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=63)
uses `"stdout"`. Other strings name files. A regular destination
called `"stderr"` therefore means a file named stderr. Use different
files for the two channels to keep their contents separate.

BSAT deliberately limits the standard file behavior. An arbitrary
benchmark should have no say over files in the directory where you
ran it. Here is how to choose the scope of access.

* With no flag, both default streams are selectable. File requests
  receive `unsupported` and leave the previous destination in place.
* Pass `--output-dir DIR` to allow a script to create or append to
  ordinary files in that existing directory. Use a dedicated directory
  because the script chooses filenames and can append to existing data.
  This flag and `--proof` are mutually exclusive to keep certificate
  paths separate from script output.
* The [reader](../src/smt/reader.c) holds a descriptor for the directory.
  It accepts one filename component, rejects links, special files and
  the script itself, and checks the opened file before writing. A
  failed open produces an error on the previous channels.
* A doubled quote in a string represents one quote in the filename.
  A backslash is literal. When reporting errors, BSAT shows a control
  byte such as a newline as `\x0a` so the message fits one line.
  This is display text, not an SMT-LIB escape sequence.

## What changes inside the solver?

The [command loop](../src/smt/main.c) flushes the active regular
channel after each successful command. This matters for interactive
clients that wait for a reply before sending more input. The error
path flushes both channels, including failures from the scanner.
`--profile` follows diagnostics and `--cnf-stats` follows replies.

The [model printer](../src/smt/model.c) and the printer for saved
terms write directly to the selected stream. This avoids building a
second copy of a large model or assertion list. The session retains
at most two selected filenames and streams between commands. During
a change it opens the replacement before closing the previous file.

The [tests](../tests/test_channels.py) read a file while the input pipe
is still open, exercise 2,048 switches away from stdout and back, and
check all replies from the [command inventory](commands.md). A separate
session alternates 64 true and false assumptions. Each time it switches
channels between the check and the value request. Both BSAT modes
and Z3 5.5.0 agreed on the values, scope depths and destinations.
In separate checks Z3 printed the channel name and echoed text without
outer quotes. BSAT keeps the quotes in these string replies.

## Competition regressions

The [paired runs](../benchmarks/channel_pair.py) used the previous
build from [lesson 71](71-namespaces.md) and the updated build, both
with simplification. The fifth sample also used legacy let expansion.
The numbers are mean wall times in milliseconds across six rounds of
the [retired samples](67-model-labels.md#recheck-retired-inputs).

| Sample and size | Host | Previous BSAT | Updated BSAT | Bitwuzla |
|---|---|---:|---:|---:|
| Fifth, 29 | [ai01](../benchmark_results/channel-1-fifth-ai01.json) | 1.93 | 1.92 | 4.01 |
| Fifth, 29 | [ai02](../benchmark_results/channel-1-fifth-ai02.json) | 2.29 | 2.24 | 4.48 |
| Third, 42 | [ai01](../benchmark_results/channel-1-third-ai01.json) | 35.31 | 35.83 | 54.62 |
| Third, 42 | [ai02](../benchmark_results/channel-1-third-ai02.json) | 41.84 | 41.79 | 54.82 |
| Fourth, 59 | [ai01](../benchmark_results/channel-1-fourth-ai01.json) | 1.93 | 1.92 | 4.07 |
| Fourth, 59 | [ai02](../benchmark_results/channel-1-fourth-ai02.json) | 2.21 | 2.20 | 4.61 |

All three builds matched all 780 trials on each host. Z3 replayed SAT
assignments and the BSAT assignment hashes agreed. The updated build
exported 62 distinct UNSAT proofs per host. All passed drat-trim and
the clause and proof hashes matched the previous records. This
checks the Boolean certificates. The [release assessment](coverage.md)
also requires independent validation of the translation to SAT.

Each BSAT build also passed 240 Calysto repeats per host. The
mean changed from 73.14 to 73.25 ms on
[ai01](../benchmark_results/channel-1-recheck-ai01.json) and from
87.42 to 88.38 ms on [ai02](../benchmark_results/channel-1-recheck-ai02.json).

The wide run allowed one second per solver for each of 1,024 retired
bit-vector problems. The previous counts come from [lesson 71](71-namespaces.md#competition-regressions).
The last column gives the largest resident memory reading for the
updated BSAT process across individual runs.

| Host | Previous BSAT | Updated BSAT | Bitwuzla | Updated BSAT peak MiB |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/channel-1-wide-ai01.json) | 641 | 641 | 500 | 338.7 |
| [ai02](../benchmark_results/channel-1-wide-ai02.json) | 650 | 649 | 520 | 335.0 |

The only change for BSAT was a timeout on row 869 on ai02. Each host
then ran the two builds in both orders on six cores. The table shows
the number of matches out of twelve, with zero-based row numbers.

| Row | [ai01](../benchmark_results/channel-1-cutoff-ai01.json) before → after | [ai02](../benchmark_results/channel-1-cutoff-ai02.json) before → after |
|---|---:|---:|
| 217 | 12 → 12 | 12 → 12 |
| 228 | 0 → 0 | 12 → 12 |
| 316 | 0 → 0 | 6 → 6 |
| 495 | [12 → 12](../benchmark_results/channel-1-extra-ai01.json) | [12 → 12](../benchmark_results/channel-1-extra-ai02.json) |
| 617 | 12 → 12 | 12 → 12 |
| 730 | [0 → 1](../benchmark_results/channel-1-changed-ai01.json) | [12 → 12](../benchmark_results/channel-1-changed-ai02.json) |
| 869 | 0 → 0 | 4 → 4 |
| 890 | 12 → 12 | 12 → 12 |
| 1020 | 0 → 0 | 0 → 0 |

Both builds solved row 869 four times on ai02. The one-pass loss
stands, but the retries give little evidence of a repeatable slowdown.
The assessment of competition readiness still requires fresh inputs.

## Reproduce

Run from the repository root. The rollback test deliberately rejects
nine commands. Put Z3 on the search path for the differential checks.
The [report checks](../benchmarks/test_channel_study.py) run offline.

```sh
make -C logic -j5 test
make -C logic -j5 sanitize
make -C logic -f tests/rollback.mk rollback
UBSAN_OPTIONS=halt_on_error=1 make -C logic -f tests/rollback.mk MODE=sanitize rollback
python3 -B logic/tests/test_theories.py logic/build/release/bsat-smt --cases 256 --z3
python3 -B logic/tests/test_models.py logic/build/release/bsat-smt --cases 256 --z3
python3 -B logic/benchmarks/test_report.py
```

The [external check](../benchmarks/channel_external.py) needs the
[512 cached inputs](14-external.md). Run it locally. For 510 inputs
the two builds printed identical variable and clause counts. The
other two kept their input-error classification and exact diagnostic.
The new build also sent each error to the regular channel.

```sh
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --channel "$d/base"
python3 -B logic/benchmarks/channel_external.py "$d/base"
```

On each Linux host prepare the [reference tools and input caches](64-forced-shifts.md#reproduce).
The control builder verifies the source digest of the previous build.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --channel "$d/base"
for group in fifth third fourth recheck
do
    python3 -B logic/benchmarks/channel_pair.py "$d/base" "$group" "$d/$group.json"
done
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/cutoff.json" 217 228 316 617 869 890 1020
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/extra.json" 495
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/changed.json" 730
```

## Try it

In the example, replace `(get-value (x))` with `(get-value (missing))`.
Where will the error appear? Will the solver switch back to stdout?

**Answer.** The error reply goes to `answers.txt` after the valid SAT
answer. The diagnostic goes to `details.txt`. The solver exits with
status 1 before the switch, so only the first acknowledgement reaches
stdout. Use a fresh directory to distinguish this run from the first.

[Previous](71-namespaces.md) · [Contents](README.md) · [Next, command order](73-command-order.md)
