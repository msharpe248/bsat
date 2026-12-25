# 35. Did the solver finish its answer?

A solver says SAT after 0.98 seconds. It finishes printing its answer
at 1.03 seconds. Did it solve a one-second problem? If we asked for a
complete **valuation**, a value for every declared input, it missed the
deadline. [Lesson 34](34-guarded-models.md) timed decisions and regenerated
evidence separately. Here we check exactly what arrived under the clock.

## Try a four-bit counter

Run the [example](../examples/timed-model.smt2) from the repository root.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/timed-model.smt2
```

The sort `(_ BitVec 4)` represents four bits. The equation
`(= |next value| (bvadd x #x1))` adds one modulo 16. The bars let a
name contain a space. We require the next value to be zero. The only
possible starting value is 15. The [model printer](../src/smt/model.c)
returns both requested terms in [SMT-LIB](https://smt-lib.org/language.shtml)
syntax.

```smt2
sat
((x #b1111) (|next value| #b0000))
```

Suppose the solver returned only `((|next value| #x0))`. Adding that
equality to the original and asking a second solver for SAT would pass.
The checker can choose 15 itself. We would have verified the existence
of a completion while missing an incomplete answer.

The [valuation reader](../benchmarks/timed_models.py) first checks each
declared name occurs exactly once and has a concrete value of the right
sort. It accepts binary, hexadecimal and indexed decimal words and the
Boolean values `true` and `false`. A one-bit vector has a different sort
from a Boolean. The checker gets two additional assertions in this example.

```smt2
(assert (= x #b1111))
(assert (= |next value| #b0000))
```

With every input fixed, satisfaction means this valuation makes every
assertion true. Definitions follow from their bodies. This argument
covers single-query Boolean and bit-vector constants. Arrays and
functions would need a different completeness test.

## Where the clock starts

The [runner](../benchmarks/timed.py) verifies the file digest, removes
the expected status and any final exit, enables model production and
constructs **one identical file for every solver**. For labelled SAT it
appends a `get-value` request in declaration order. A closed SAT query
requests `true` because the term list must be nonempty. For labelled
UNSAT it stops at `check-sat`. A model request there would be illegal.
The shape of the script therefore reflects the label. This protocol
measures known-answer workloads. It does not simulate an interactive
client discovering the answer for the first time.

Startup, parsing, solving, printing and exit count toward the deadline.
The checker runs afterwards. Z3 checks the other programs and Bitwuzla
checks Z3. The checker gets the original assertions plus equalities made
from declared names and validated literals. It gets no expected status.
A conflicting decision disqualifies a run even if the following command
fails. A checker timeout leaves the model unverified. The report stores
the digest of the canonical equalities and the replay result. It cannot
reconstruct the values from that digest.

Reading a flat valuation costs time proportional to the text and the
expanded bits. Rechecking it adds a second parse and solve. The checker
can still have bugs. Passing this test says nothing about the proof of
an UNSAT answer.

## Development pilot

Take the first two files by SHA-256 in every available family and
status of the [retired sample](17-holdout.md), or the only file if
there is just one. This gives 33 SAT and 45 UNSAT cases from 27
families. The [macOS report](../benchmark_results/timed-1-macos.json)
records one serial pass on Apple silicon with a one-second deadline
and a five-second replay allowance. The first solver rotates by case.

| Configuration | Replayed SAT | Labelled UNSAT matches | Total | Timeouts | Mean PAR-2 (s) |
|---|---:|---:|---:|---:|---:|
| BSAT default | 22 | 18 | 40 | 38 | 1.061 |
| BSAT with `--simplify` | 25 | 24 | 49 | 29 | 0.821 |
| Bitwuzla 0.11.1 | 22 | 23 | 45 | 33 | 0.903 |
| cvc5 1.5.0 | 16 | 17 | 33 | 45 | 1.183 |
| Z3 5.5.0 | 22 | 18 | 40 | 38 | 1.045 |

All 107 SAT responses passed replay. Four exceeded the previous 65,536
byte file limit. The largest was 104,111 bytes. A single case required
5,649 inputs. The next Linux protocol allows 16 MiB per output file.
The pilot has no CPU pinning or Linux memory cap and collected wall time
only. It checks interoperability on development data. Its UNSAT column
only compares decisions with the labels. No default changes follow from it.

For an offline check run `python3 logic/benchmarks/test_report.py TimedTests`.
The [tests](../benchmarks/test_timed.py) also substitute a wrong valuation,
drop a repetition and corrupt a proof result. To repeat the local pilot,
use the matching arm64 release binaries under `logic/build/bench/mac/`
named `bitwuzla` and `cvc5` from the static release archives. The runner
checks their binary digests. It uses Z3 and the GMP and MPFR libraries
from the cvc5 wheel in `logic/build/references` for the local setup.
The Linux path uses its own [pinned executables](../benchmarks/linux-x86_64.json).

```sh
python3 logic/benchmarks/timed.py --mac-smoke logic/build/mac-pilot.json
```

## Freeze a fresh comparison

The [second manifest](../benchmarks/holdout-2.json) reserves four
previously unused project groups from the
[2025 SMT-LIB release](https://zenodo.org/records/16740866).
The [selector](../benchmarks/holdout2.py) inspects archive metadata,
declarations and labels without invoking any solver.

| Project group | Question | SAT | UNSAT |
|---|---|---:|---:|
| Bouvier | Decomposing Petri nets into networks of automata | 10 | 10 |
| fmbench | Checking hardware designs | 6 | 7 |
| Mann, both years together | Checking hardware and data integrity | 1 | 6 |
| Favaro | Checking an arithmetic identity | 0 | 1 |

We require a labelled, licensed QF_BV input at most 8 MiB in size from
the explicit project list. We exclude previously used basenames, screen
source metadata and compare normalized tokens against the earlier public,
generated and retired samples. This catches simple renamings. Different
encodings of the same problem may survive. Within each project and status
take up to ten distinct files in order of SHA-256 of the UTF-8 string
`bsat-qfbv-holdout-2/` followed by the archive path. The manifest binds the
prior datasets, licenses, original bytes and prepared queries. The
41 files are a narrow sample, with almost half from one project. Keep
generated correctness checks and other theories separate.

The [release protocol](../benchmarks/release.py) fixes the candidate
source digest and Bitwuzla as reference. There is no tagged Logic release.
The current default is a control. On **each** of ai01 and ai02, first run
the development pilot using the same local executables. Then run five
passes on CPUs 2 through 7, one sequential worker per core. Rotate the
order so each configuration occupies every position once per input.
Each trial has one second and 1 GiB of address space. Each pass counts
equally. For each host separately, across 205 trials per configuration,
require at least 95% of Bitwuzla's matches and at most 110% of its mean
PAR-2. Each miss costs two seconds. Inspect per-pass, per-status and
per-family results as well as unique solves.

Reject wrong answers and invalid valuations. Check each distinct candidate
UNSAT match after timing with a separate proof run and DRAT-trim, allowing
60 seconds each for production and checking. That proof covers the
generated CNF. Correct translation still needs independent tests.
Unverified candidate evidence blocks promotion. Both hosts must pass
alongside the [engineering checks](../PLAN.md#how-we-will-judge-competitiveness),
including review for silent omissions and family regressions. Any use of
the results to tune the solver retires this sample.

### Reproduce the protocol

Use the Linux prerequisites and pinned DRAT-trim source in
[lesson 17](17-holdout.md#reproduce-the-study). On each host, begin in a
clean build of the frozen source. The first block prepares the inputs
and runs only the retired pilot. The selector needs the development
caches for overlap checks.

```sh
make -C logic test
python3 logic/benchmarks/fetch.py --download --references
python3 logic/benchmarks/external.py --download
python3 logic/benchmarks/holdout.py --download
python3 logic/benchmarks/holdout2.py
python3 logic/benchmarks/timed.py logic/build/linux-pilot.json
```

The following command runs the reserved inputs. See [lesson 36](36-release-check.md)
for the recorded evaluation. Omit `--run-after` and its argument to
rescore a saved report offline.

```sh
python3 logic/benchmarks/release.py logic/build/release-score.json --run-after logic/build/linux-pilot.json
```

## Try it

A solver reports `((x #xf) (|next value| #b0))`. Both numbers have the
expected mathematical values. Should the reader accept this assignment?

**Answer.** No. The binary literal has width one. The declaration requires
four bits, so the answer must give a four-bit zero such as `#b0000` or
`#x0`. Padding a malformed answer would hide a sort error.

[Previous](34-guarded-models.md) · [Contents](README.md) · [Next](36-release-check.md)
