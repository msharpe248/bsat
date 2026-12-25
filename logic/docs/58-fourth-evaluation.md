# 58. What happens when every solver finishes?

Every configuration answered all 59 new queries correctly in each
of five rounds on each Linux host. That gives a tie on solve count.
The time comparison tells a different story. BSAT with simplification
was fastest on the public utility formulas. Bitwuzla won the overall
comparison on both hosts.

## Look for unused projects

Counting files can exaggerate how much independent evidence remains.
The frozen 2025 QF_BV archive contains 46,191 scripts across 56 top-level
directories. The first three reserved samples used 1,107 scripts from
42 of those directories. A new directory might just be a later version
of an earlier project.

The [inventory](../benchmarks/holdout-4-projects.json) records a decision
for every directory. We kept related MCM and Ultimate submissions out.
The 22 ECRW rewrite candidates had unknown status. The path, metadata
or size filters excluded STP and TACAS07. We left opaque STP traces
out because they shared a submitter with the DWP formulas. Other
unselected directories were outside the list of approved projects.

The [selector](../benchmarks/holdout4.py) accepts DWP inputs for a fixed
list of named utility functions. It requires a source tag, QF_BV, one
known status, and at most 8 MiB per script. It applies the earlier
exclusions and checks prior names and normalized formulas. The ordering
key is SHA-256 of `bsat-qfbv-holdout-4/` followed by the archive path.
The quota is ten per status. After filtering and deduplication 10 SAT
and 9 UNSAT cases were selected. All 19 have unspecified license tags.
The repository stores their metadata and checksums. The scripts stay
in the local cache. Together they occupy just 37,173 bytes.

**This gives one new public project.** That limits how well we can
predict behavior on large industrial queries. We therefore measured
two new [generated circuit families](../benchmarks/circuit_samples.py)
separately. All 59 queries, their origins and prepared-input digests
appear in the [manifest](../benchmarks/holdout-4.json).

## Know the answers before running a solver

Each generated family has ten widths, from 7 to 128 bits, and two
versions per width. A query asks whether the circuit can violate
its specification. A correct circuit should yield UNSAT. A faulty
circuit should admit a concrete counterexample.

### A priority arbiter

A bit in a word represents a request. Starting at lane ⌊width / 3⌋,
scan upwards and wrap to lane zero. The first active lane wins. With
no requests the result is zero. The reference uses nested choices.
The implementation first masks off lanes below the starting lane.
If the result is empty it uses the entire request word. On that
eligible word x, `x & -x` isolates the lowest set bit.

At width 12 the scan starts at bit 4. With requests at bits 2, 4
and 5 the eligible word contains bits 4 and 5. Lane 4 wins. The
fault removes bit 4 from the priority mask. Lane 5 now wins. At
every tested width, setting just the starting lane and its successor
provides a counterexample.

### A Gray-code counter

For an unsigned counter x, the reflected Gray code is x XOR (x shifted
right by one). Incrementing x flips a suffix of binary bits. Inside
that suffix both inputs of each adjacent XOR flip together, preserving
their result. At its upper boundary just one input flips. Exactly
one Gray bit changes, including when the counter wraps. At wraparound,
the top bit is paired with a fixed zero.

The XOR of consecutive codes must therefore be nonzero and have only
one set bit. A word d has at most one set bit when `d & (d - 1)` is
zero. The faulty circuit masks out the change at bit k = ⌊width / 2⌋.
Starting at 2ᵏ − 1 makes that the only bit that changes. The observed
difference becomes zero. The [oracle tests](../benchmarks/test_fourth_release.py)
exercise each carry length and every single-lane request and exhaust
all values at widths 7 and 12.

## Freeze the comparison

The [protocol](../benchmarks/release.py) pins the lesson 57 solver
sources, manifest, selector, [reference executables](../benchmarks/linux-x86_64.json)
and Linux supervisor. Before the new queries ran, each host ran the
same 78 retired inputs with every configuration. The [ai01 pilot](../benchmark_results/timed-3-ai01.json)
and [ai02 pilot](../benchmark_results/timed-3-ai02.json) supplied
at least one checked SAT assignment and one UNSAT match per solver.
Each host reused its pilot binaries. Pilots do not enter the score.

The budget is one wall second per solver including model output,
1 GiB of address space and 16 MiB of output. Six workers use cores
2 through 7. Every program goes first once in five rounds. Z3 checks
the other solvers' assignments and Bitwuzla checks Z3's, with five
seconds for each check. A missed query costs two seconds in the mean
penalized time (PAR-2). With no misses, PAR-2 equals mean wall time.

As in [lesson 48](48-third-evaluation.md), the candidate needs at least
95% of Bitwuzla's matches and at most 110% of its PAR-2 on each host.
For this mixed sample we applied those same requirements to the public
and generated portions separately as well as to their union. Neither
portion can compensate for a failure on the other. A wrong answer,
invalid assignment or failed BSAT proof disqualifies the result.

## Read the results

The following totals are from [ai01](../benchmark_results/holdout-4-ai01.json)
and [ai02](../benchmark_results/holdout-4-ai02.json). Each row has
295 matches, comprising 150 SAT and 145 UNSAT. There were no unique
solves. CPU and replay columns sum seconds across trials. RSS is the
largest individual solver process in MiB. Replay runs separately.

| Host | Solver | Mean ms | CPU s | Peak MiB | Replay s |
|---|---|---:|---:|---:|---:|
| ai01 | BSAT default | 17.29 | 5.08 | 55.0 | 1.12 |
| ai01 | BSAT simplified | 11.00 | 3.23 | 14.1 | 1.12 |
| ai01 | Bitwuzla | 4.22 | 1.23 | 22.2 | 1.11 |
| ai01 | cvc5 | 20.36 | 5.99 | 70.8 | 1.11 |
| ai01 | Z3 | 15.20 | 4.47 | 46.2 | 0.40 |
| ai02 | BSAT default | 18.73 | 5.50 | 54.9 | 1.70 |
| ai02 | BSAT simplified | 11.71 | 3.43 | 14.0 | 1.67 |
| ai02 | Bitwuzla | 4.71 | 1.37 | 22.2 | 1.67 |
| ai02 | cvc5 | 19.74 | 5.80 | 70.8 | 1.67 |
| ai02 | Z3 | 21.78 | 6.40 | 46.1 | 0.48 |

| Mean wall ms | ai01 BSAT simplified | ai01 Bitwuzla | ai02 BSAT simplified | ai02 Bitwuzla |
|---|---:|---:|---:|---:|
| Public DWP | 0.62 | 2.32 | 0.84 | 2.81 |
| Generated combined | 15.94 | 5.12 | 16.88 | 5.62 |
| Arbiter | 16.85 | 4.34 | 19.21 | 4.88 |
| Gray | 15.02 | 5.89 | 14.55 | 6.35 |

The public scripts are small enough for process startup to matter.
Across individual rounds simplified BSAT averaged 10.83–11.23 ms
on ai01 and 11.65–11.78 ms on ai02. The overall difference from
Bitwuzla was larger than this variation. Both hosts passed the public
portion and missed the generated and combined time limits. All 29
distinct BSAT UNSAT results per host passed drat-trim. Producing
the proofs took 0.18 and 0.21 seconds in total. Checking them took
1.23 and 1.71 seconds. A SAT proof checker verifies the exported
CNF. It cannot establish the correctness of SMT translation by itself.

## Investigate after retirement

We retired the sample before investigating timings. A separate
[profile](../benchmarks/circuit_profile.py) runs the 40 circuits
without printing models. The SAT stage consumed most of the CPU
time. Forcing the reusable configuration skips several preprocessing
passes. The table sums SAT stage CPU milliseconds over 20 cases
per family.

| Host | Configuration | Arbiter | Gray |
|---|---|---:|---:|
| ai01 | [Ordinary](../benchmark_results/circuits-1-profile-ai01.json) | 298 | 280 |
| ai01 | [Reuse](../benchmark_results/circuits-1-reuse-ai01.json) | 199 | 70 |
| ai02 | [Ordinary](../benchmark_results/circuits-1-profile-ai02.json) | 345 | 275 |
| ai02 | [Reuse](../benchmark_results/circuits-1-reuse-ai02.json) | 236 | 69 |

The averages conceal a tradeoff. The faulty 128-lane arbiter on
ai01 rose from 7.5 to 23.3 ms under reuse. We kept the search policy
and investigated the size of the arbiter translation first.

## Reproduce

The [audit](../benchmarks/check_release.py) works offline. The
inventory and selector need the pinned archive, prior development
caches and zstd. The selector can fetch the archive with `--download`.

```sh
python3 -B logic/benchmarks/check_release.py --fourth
python3 -B logic/benchmarks/test_report.py
python3 -B logic/benchmarks/project_inventory.py
python3 -B logic/benchmarks/holdout4.py
```

On each Linux host use the reference and pilot caches from
[lesson 48](48-third-evaluation.md) plus the new holdout-4 cache.
From lesson 59 sources reconstruct the original build first.

```sh
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --priority "$d/base"
cp -R logic/benchmarks "$d/base/logic/"
ln -s "$PWD/logic/build/bench" "$d/base/logic/build/bench"
cd "$d/base"
python3 -B logic/benchmarks/timed.py "$d/pilot.json"
python3 -B logic/benchmarks/release.py --fourth "$d/evaluation.json" --run-after "$d/pilot.json"
python3 -B logic/benchmarks/circuit_profile.py "$d/profile.json"
python3 -B logic/benchmarks/circuit_profile.py "$d/reuse.json" --reuse
```

## Try it

Suppose the reference takes 10 ms on every case, while a candidate
takes 20 ms on the 19 public cases and 1 ms on the other 40. Both
always answer correctly. Does the candidate pass?

**Answer.** The combined mean is (19 × 20 + 40 × 1) / 59, about
7.12 ms. The public mean exceeds the allowed 11 ms. The separate
public check prevents an overall pass.

[Previous](57-unit-scans.md) · [Contents](README.md) · [Next](59-priority-chains.md)
