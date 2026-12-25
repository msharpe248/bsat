# 48. Do the gains carry over to new projects?

In [lesson 45](45-counter-pairs.md), simplified BSAT solved more development
queries than Bitwuzla on both Linux hosts. We had studied those queries
while choosing simplifications. How would the same solver do on projects
it had never been tuned against?

**Bitwuzla solved all 42 fresh queries in every round.** Simplified BSAT
solved 34 on ai01 and 33 on ai02. All of its timeouts came from one group.
The default stays unchanged.

## Choose the inputs before timing

A holdout is a set of problems set aside while developing a solver.
Related files can differ by just one constant. To reduce the chance of
testing on a close relative of a training example, the
[selector](../benchmarks/holdout3.py) chose different project directories
from the archived 2025 [SMT-LIB](https://smt-lib.org/benchmarks.shtml)
QF_BV collection. These are quantifier-free formulas over fixed-width words.

| Archive group | Project | SAT | UNSAT |
|---|---|---:|---:|
| spear | Calysto | 10 | 10 |
| bench_ab | Engler | 10 | 0 |
| crafted | Crafted | 2 | 10 |

The selector required source metadata, one known status and a size of
at most 8 MiB. It applied the prior exclusions, checked names and
normalized contents against earlier inputs and took up to ten files
per project and status. It ranked paths by the SHA-256 digest of
`bsat-qfbv-holdout-3/` followed by the archive path. ECRW had no
eligible known answers. The group choices and metadata rules were
settled before timing.

Unlike the [second evaluation](36-release-check.md), this sample allows
files without individual license tags. All 42 entries have license
`unspecified`. We store the [manifest](../benchmarks/holdout-3.json)
and measurements here. The input files stay in the local build cache.
A group label alone cannot establish that two formulas are unrelated.
These three groups are a small sample, with Calysto accounting for
almost half the inputs.

## Decide what counts

The [protocol](../benchmarks/release.py) pins the manifest, lesson 45
solver sources, reference binaries and Linux supervisor. The default
build provides a baseline alongside the candidate, the same binary
with `--simplify`. Bitwuzla is the fixed reference.

First, the [ai01](../benchmark_results/timed-2-ai01.json) and
[ai02](../benchmark_results/timed-2-ai02.json) pilots each ran 78
retired inputs. Every configuration had to complete at least one
checked SAT and one UNSAT query. Both pilots passed. The evaluation
used the same binaries on each host as its pilot.

Each query ran five times per solver. The order rotated so each solver
went first once. Six workers used cores 2 through 7. Each process had
one wall second, 1 GiB of address space and a 16 MiB output limit.
For SAT, the clock includes printing all requested input values.
A second solver then had five seconds to check the assignment.
Z3 checked the other solvers and Bitwuzla checked Z3.

For example, two runs taking 0.04 seconds and one timeout cost
`(0.04 + 0.04 + 2) / 3 = 0.6933` seconds on average. This is PAR-2.
A miss costs twice the time limit. We compare unrounded totals over
all 210 trials on each host. To qualify, the candidate must pass
the correctness checks, match at least 95% of Bitwuzla's solved count
and have mean PAR-2 at most 110% of Bitwuzla's on **both** hosts.

## Read the scores

SAT and UNSAT count successful trials. CPU is the sum of solver CPU
seconds. RSS is the highest resident memory observed for one process.
Replay and proof checks are separate from these times.

| Host | Solver | SAT | UNSAT | Total / 210 | PAR-2 (s) | CPU (s) | RSS (MiB) |
|---|---|---:|---:|---:|---:|---:|---:|
| [ai01](../benchmark_results/holdout-3-ai01.json) | BSAT default | 60 | 90 | 150 | 0.64993 | 77.15 | 443.5 |
| ai01 | BSAT simplified | 80 | 90 | 170 | 0.48557 | 62.30 | 347.6 |
| ai01 | Bitwuzla | 110 | 100 | 210 | 0.05859 | 12.28 | 146.2 |
| ai01 | cvc5 | 75 | 55 | 130 | 0.84213 | 97.07 | 346.5 |
| ai01 | Z3 | 85 | 70 | 155 | 0.69083 | 90.62 | 267.8 |
| [ai02](../benchmark_results/holdout-3-ai02.json) | BSAT default | 60 | 90 | 150 | 0.66472 | 80.49 | 408.1 |
| ai02 | BSAT simplified | 75 | 90 | 165 | 0.52860 | 66.58 | 347.6 |
| ai02 | Bitwuzla | 110 | 100 | 210 | 0.05951 | 12.47 | 146.0 |
| ai02 | cvc5 | 75 | 55 | 130 | 0.84325 | 97.39 | 342.6 |
| ai02 | Z3 | 81 | 65 | 146 | 0.74283 | 92.97 | 268.0 |

The minimum was 200 matches. The PAR-2 ceilings were about 0.06445
and 0.06546 seconds. The candidate missed both thresholds even though
it solved more queries than Z3 and cvc5 overall. Z3 returned more SAT
models than the candidate on both machines.

All 811 SAT assignments across the two hosts passed replay. After
timing, drat-trim verified one proof for each of the 18 distinct
candidate UNSAT results on each host. These proofs cover the translated
clauses. [Lesson 47](47-watched-register.md) explains why it is useful
to check the original formula separately. Every missed trial was a timeout.

## Investigate after retiring the sample

Every configuration solved all Engler and Crafted queries. The candidate
missed the same eight Calysto inputs in all ten runs across both hosts
and one more in every ai02 round. These inputs are now development cases.
Future changes need a separate fresh evaluation.

We ran a [diagnostic](../benchmarks/calysto_study.py) on all 20 Calysto
queries. Each process answered a decision question without printing a
model. It had two CPU seconds for SAT search and ten wall seconds overall.
A private build forced `BSAT_REUSE_LEARNTS`. Each process starts fresh,
so there are no learned clauses to carry over from an earlier query.
The flag also changes which [preprocessing and search steps](../../competition/c/src/solver.c)
are eligible. The paired builds recorded the same variable and clause
counts on every input.

| Host | Normal settings | Forced reuse |
|---|---:|---:|
| ai01 | [18/20](../benchmark_results/calysto-1-profile-ai01.json) | [19/20](../benchmark_results/calysto-1-reuse-ai01.json) |
| ai02 | [16/20](../benchmark_results/calysto-1-profile-ai02.json) | [19/20](../benchmark_results/calysto-1-reuse-ai02.json) |

On ai01 the 213,901-clause SAT case took 1.322 CPU seconds under normal
settings and 0.138 with reuse. The 214,458-clause SAT case went the
other way, from 0.052 to 0.136 seconds. Clause count alone is a poor
guide here. The next experiment should vary the affected steps one at
a time and repeat the full timed model checks. These single diagnostic
runs leave the release scores and production settings unchanged.

## Reproduce

From the repository root, audit the saved records without downloading
the inputs. The [tests](../benchmarks/test_third_release.py) also try
a wrong pilot, a missing trial and an unsupported candidate answer.

```sh
python3 logic/benchmarks/check_release.py --third
python3 logic/benchmarks/test_report.py
```

For a Linux rerun, start with the frozen sources and prepare the caches,
references and proof checker from [lesson 35](35-timed-models.md#reproduce-the-protocol).
The [lesson 49 control builder](49-named-equations.md#reproduce) restores
these sources. Run from the restored tree with its benchmark scripts and cache.
Run the following on each host using a fresh output directory.

```sh
make -C logic -j4 smt
python3 logic/benchmarks/holdout3.py
d=$(mktemp -d)
python3 logic/benchmarks/timed.py "$d/pilot.json"
python3 logic/benchmarks/release.py "$d/results.json" --third --run-after "$d/pilot.json"
python3 logic/benchmarks/calysto_study.py "$d/profile.json"
python3 logic/benchmarks/calysto_study.py "$d/reuse.json" --reuse
```

## Try it

Could a solver with exactly 200 matches pass the ai01 time threshold
if every successful answer took zero seconds?

**Answer.** No. Ten misses alone cost 20 seconds. Dividing by 210
gives 0.09524 seconds, already above the 0.06445-second ceiling.

[Previous](47-watched-register.md) · [Contents](README.md) · [Next](49-named-equations.md)
