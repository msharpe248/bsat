# 59. Which request wins?

Imagine a device that can serve one of three clients each cycle.
If the first asks, serve it. Otherwise try the second, then the
third. If nobody asks, return zero. A common representation uses a
word with one bit set for the selected client. This is called a
**one-hot** output.

Here is the selection in SMT-LIB. Each four-bit constant has one
active bit, except for the all-zero default.

```smt2
(ite a #b0001
  (ite b #b0010
    (ite c #b0100 #b0000)))
```

Suppose a and c are true. A word-by-word translation computes the
inner value 0100, propagates it past b and then discards it at a.
That works, but the intermediate words become expensive when a
hardware model selects from 128 possible requests.

## Share the decision

The [translator](../src/lower.c) keeps a Boolean condition called
`open`. Initially it is true. At each step the current request wins
if the chain is still open and the request is true. It stays open
only if the request is false and it was open before.

| Request | Winning condition | Open for the next request |
|---|---|---|
| a | a | NOT a |
| b | NOT a AND b | NOT a AND NOT b |
| c | NOT a AND NOT b AND c | No further requests |

The invariant is that `open` means every earlier request was false.
It holds initially because there are no earlier requests. Each
update adds exactly one more false request. This proves that at
most one request wins, and that the first true request always wins.
If two requests select the same lane, that output is the OR of
both winning conditions. If no request wins, every output is false.

Each arm needs at most three Boolean AND gates, including an OR
implemented by negating inputs and output. An ordinary w-bit
multiplexer can require w gates per arm. The new bound fits the
existing variable budget for widths of four or more. This is a
bound on gate count. Reading wide constants, representing the
source graph and evaluating intermediate model values still take work.

## When can we skip a word?

The recognizer works from children toward parents. It checks every
bit of each constant, including bits above 64. The last fallback
must be zero. A parent can absorb a qualifying suffix only if
that suffix has a single use. For example, if another assertion
reads the result of the inner choice on b, that choice still has
to supply its own output wires. Its private suffix can be combined
independently. A multi-bit arm or nonzero fallback also stops fusion.

The optimization runs under simplification, outside the separate
word-reduction and alias paths. Incremental queries and callers
with cancellation callbacks retain the usual encoding. SAT model
[replay](../src/solve.c) evaluates every original term. A skipped
suffix still has a value, which a subsequent model request can read.
The outer result still has SAT wires and must agree with that replay.

The [exhaustive tests](../tests/test_priority.py) pin every combination
of guards in seven small chains, request all suffix values, then
forbid the expected output. They check 304 queries in each of the
default, simplified and simplified incremental modes. Cases include
repeated lanes, shared suffixes and constants spanning 65 and 129 bits.

## Count clauses before timing

We used the now retired [fourth sample](58-fourth-evaluation.md).
These [counts](../benchmark_results/priority-1-counts.json) are for
the correct arbiters, including the implementation being compared
with the priority specification.

| Width | Variables before → after | Clauses before → after |
|---|---:|---:|
| 7 | 65 → 48 | 187 → 135 |
| 32 | 715 → 256 | 2,112 → 734 |
| 64 | 2,459 → 523 | 7,312 → 1,503 |
| 96 | 5,227 → 790 | 15,584 → 2,272 |
| 128 | 9,019 → 1,056 | 26,928 → 3,038 |

Across all 20 arbiters, including the faulty versions, variable
counts fell from 40,864 to 7,756. Clauses fell from 121,656 to
22,322, an 81.7% reduction. The other 39 queries and the 42 from
[lesson 48](48-third-evaluation.md) kept their prior variable and
clause counts.

## Compare the builds

Each host ran six rounds in rotated order with timed model output.
All three configurations matched all 354 trials per host. Z3 checked
the SAT assignments. The two BSAT builds agreed on those assignments.
All 29 candidate proofs per host passed drat-trim. The ten arbiter
proofs used new CNFs. The other 19 kept their CNF and proof hashes.

| Host and group | Previous BSAT ms | Updated BSAT ms | Bitwuzla ms |
|---|---:|---:|---:|
| [ai01](../benchmark_results/priority-1-pair-ai01.json) arbiter | 16.81 | 4.34 | 4.06 |
| ai01 Gray | 14.76 | 14.71 | 5.58 |
| ai01 DWP | 0.61 | 0.60 | 2.16 |
| ai01 all 59 | 10.90 | 6.65 | 3.96 |
| [ai02](../benchmark_results/priority-1-pair-ai02.json) arbiter | 19.33 | 4.80 | 4.61 |
| ai02 Gray | 14.45 | 14.43 | 6.08 |
| ai02 DWP | 0.84 | 0.85 | 2.71 |
| ai02 all 59 | 11.72 | 6.79 | 4.49 |

Median time fell for every arbiter on both hosts. Across the 59
queries BSAT peak RSS fell from about 14 to 4.5 MiB, compared with
about 22 MiB for Bitwuzla. The Gray counters still account for most
of the remaining time difference.

On the 42 older cases, all 252 trials per configuration per host
matched. BSAT went from 38.39 to 38.61 ms on
[ai01](../benchmark_results/priority-1-older-ai01.json) and from
44.66 to 44.44 ms on [ai02](../benchmark_results/priority-1-older-ai02.json).
Bitwuzla averaged 55.32 and 54.70 ms respectively. All 20 proof
checks passed per host with unchanged hashes. These development
measurements leave the original evaluation result intact.

## What happened at the one-second limit?

The wider test includes model output in the one-second budget.
Both machines retained all 130 tracked cases among 1,024 retired
queries. Three other runs crossed the limit. We count all three
as timeouts in the original scores.

| Host | Previous BSAT | Updated BSAT | Bitwuzla | New timeouts and previous times |
|---|---:|---:|---:|---|
| [ai01](../benchmark_results/priority-1-wide-ai01.json) | 641 | 639 | 501 | Row 217 at 0.966 s and row 617 at 0.930 s |
| [ai02](../benchmark_results/priority-1-wide-ai02.json) | 650 | 649 | 521 | Row 869 at 0.988 s |

We repeated those rows and earlier borderline cases with both builds.
Each of six cores ran each build twice, reversing the order on the
second run. The entries count correct answers within the deadline
out of 12 attempts per build. Row numbers start at zero.

| Row | [ai01](../benchmark_results/priority-1-cutoff-ai01.json) before → after | [ai02](../benchmark_results/priority-1-cutoff-ai02.json) before → after |
|---|---:|---:|
| 217 | 12 → 12 | 12 → 12 |
| 228 | 0 → 1 | 12 → 12 |
| 316 | 0 → 0 | 11 → 10 |
| 617 | 12 → 12 | 12 → 12 |
| 869 | 0 → 0 | 4 → 3 |
| 890 | 12 → 12 | 12 → 12 |
| 1020 | 0 → 0 | 0 → 0 |

Rows 217 and 617 finished every time in both builds. Row 869
remained sensitive to the deadline on ai02. Both builds reported
the same variable and clause counts on all seven rows with
`--simplify --cnf-stats`. Equal counts alone cannot establish
that the clauses are identical. These repeats leave a small
performance regression possible.

## Reproduce

Run the solver tests and [offline report checks](../benchmarks/test_priority_study.py)
from the repository root.

```sh
make -C logic -j5 test
make -C logic -j5 sanitize
python3 -B logic/benchmarks/test_report.py
```

On each Linux host use the caches from [lesson 51](51-watch-storage.md)
and [lesson 58](58-fourth-evaluation.md). The control builder checks
the source digest from the fourth evaluation before compiling.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --priority "$d/base"
python3 -B logic/benchmarks/priority_counts.py "$d/base" "$d/counts.json"
python3 -B logic/benchmarks/calysto_pair.py "$d/base" "$d/pair.json" --priority
python3 -B logic/benchmarks/calysto_pair.py "$d/base" "$d/older.json" --control57
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/pair.json" "$d/cutoff.json" 217 228 316 617 869 890 1020
```

## Try it

Change the third arm of the opening example to `#b0001`, so a and c
both request lane zero. Can we use a OR c for that output?

**Answer.** No. Suppose a is false and both b and c are true.
The second request wins and selects lane one. Lane zero must
remain clear. Its full winning condition is a OR (NOT a AND
NOT b AND c).

[Previous](58-fourth-evaluation.md) · [Contents](README.md) · [Next](60-gray-transitions.md) · [Roadmap](../PLAN.md)
