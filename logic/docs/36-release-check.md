# 36. How many different problems did we solve?

Consider a solver that matches the expected answer on five one-second
trials. Did it solve five different problems? It might have solved the
same one five times. When we repeat a measurement we learn how stable
it is. We need new inputs to learn how widely a technique applies.

[Lesson 35](35-timed-models.md) froze the programs, model requests and
performance criteria. Here we run the comparison on two Linux hosts
and keep each host's measurements separate.

## First check the measuring equipment

The [ai01 pilot](../benchmark_results/timed-1-ai01.json) and
[ai02 pilot](../benchmark_results/timed-1-ai02.json) used the same 78
retired queries as the macOS pilot. Each executable had to return at
least one complete, independently checked SAT assignment and one
correct UNSAT decision before proceeding. Timeouts and resource limits
cost two seconds each. A rejected assignment stops the evaluation.

| Configuration | ai01 matches | ai02 matches | ai01 PAR-2 (s) | ai02 PAR-2 (s) |
|---|---:|---:|---:|---:|
| BSAT default | 35 | 36 | 1.185 | 1.163 |
| BSAT with `--simplify` | 46 | 46 | 0.902 | 0.895 |
| Bitwuzla | 45 | 46 | 0.929 | 0.907 |
| cvc5 | 31 | 31 | 1.246 | 1.240 |
| Z3 | 37 | 38 | 1.129 | 1.112 |

All 99 SAT assignments on ai01 and 102 on ai02 passed replay. On each
machine BSAT with simplification and Bitwuzla both returned a model
larger than the old 64 KiB limit. Default BSAT hit a CNF allocation or
representation limit on `unconstrained05.smt2` on both hosts.
Simplified BSAT solved it on both. All other pilot misses were timeouts.

## Count trials and inputs separately

For one input, suppose our candidate takes 0.1, 0.2, 0.2 and 0.3 seconds
and times out once. A second solver takes 0.4 seconds every time.

| Quantity | Candidate | Second solver |
|---|---:|---:|
| Distinct inputs solved at least once | 1 | 1 |
| Successful trials | 4 | 5 |
| Mean time on successes | 0.2 s | 0.4 s |
| Mean PAR-2 | 0.56 s | 0.4 s |

Dropping the timeout would make the less reliable solver look faster.
The candidate pays (0.1 + 0.2 + 0.2 + 0.3 + 2) / 5. Choosing the best
trial would miss the timeout too. Keep all five in the score and count
the number of inputs solved on zero, one, two, three, four or five passes
to see what changed between runs.

For the [41 reserved inputs](../benchmarks/holdout-2.json) each host
contributes 205 trials per configuration. We use the same one-second
limit as in the pilot. Each input stays on one core and every solver
runs first once. The other four positions rotate too. No pilot trials
enter these totals. The [protocol](../benchmarks/release.py) requires
at least 95% of Bitwuzla's matches and at most 110% of its PAR-2 on
**each host**. A faster machine cannot compensate for a missed target
on the other one.

## What passed?

| Configuration | ai01 matches / 205 | ai02 matches / 205 | ai01 PAR-2 (s) | ai02 PAR-2 (s) |
|---|---:|---:|---:|---:|
| BSAT default | 15 | 15 | 1.868 | 1.869 |
| BSAT with `--simplify` | 25 | 23 | 1.809 | 1.823 |
| Bitwuzla | 35 | 45 | 1.717 | 1.664 |
| cvc5 | 0 | 0 | 2.000 | 2.000 |
| Z3 | 15 | 15 | 1.871 | 1.871 |

**Neither host passed the match requirement.** The candidate needed at
least 34 matches on [ai01](../benchmark_results/holdout-2-ai01.json)
and 43 on [ai02](../benchmark_results/holdout-2-ai02.json). Its PAR-2
was about 105.4% and 109.6% of the reference, within the limit on both.
When most trials time out, many of the costs are exactly two seconds for
both solvers. This compresses the difference in the means. The match
requirement matters.

On ai01, simplified BSAT solved the same five inputs on all five passes.
On ai02 it solved four every time and `picorv32-check-unrolled-nomem`
three times. Bitwuzla solved seven inputs on every pass on ai01. On ai02
it solved eight every time, one four times and one once. All 90 SAT
answers across the five configurations passed independent replay. Each
host also verified DRAT proofs for the four distinct candidate UNSAT
answers. The proof checks cover the generated CNF. We still rely on
correct translation from SMT-LIB.

## Which cases made the difference?

Each entry gives the candidate and Bitwuzla match counts in that order.

| Project | Trials per host | ai01 | ai02 |
|---|---:|---:|---:|
| Bouvier | 100 | 0 / 20 | 0 / 30 |
| fmbench | 65 | 10 / 0 | 8 / 0 |
| Mann | 35 | 15 / 15 | 15 / 15 |
| Favaro | 5 | 0 / 0 | 0 / 0 |

On both machines Bitwuzla solved four Bouvier SAT inputs every time
that BSAT missed every time. Simplified BSAT did the reverse on
`zipcpu-busdelay-unrolled-nomem`. The candidate logged 40 resource
failures on ai01 and five on ai02, all while submitting SAT clauses for
Bouvier. A run can time out before reaching that allocation, so fewer
resource failures alone do not establish a memory improvement.

This is a small, difficult sample. The pilot and fresh results answer
different questions. We kept simplification opt-in and retired these
41 cases when we began the [mask study](37-disjoint-masks.md).

## Check the result

From the repository root run the [offline audit](../benchmarks/check_release.py)
and [regressions](../benchmarks/test_timed.py). These use the archived
reports and manifests. No solver downloads are required.

```sh
python3 logic/benchmarks/check_release.py
python3 logic/benchmarks/test_report.py TimedTests
```

The audit checks that each pilot preceded its evaluation on the same
platform with matching executable digests. It recomputes the scores,
checks order and replay verdicts, and lists consistent pairwise wins.
It checks the recorded evidence without regenerating the proofs.
For a Linux rerun, prepare the caches from [lesson 35](35-timed-models.md).
The [control builder](../benchmarks/scan_control.py) restores the frozen
solver in a new directory and checks its source digest before building.

```sh
base="$PWD/logic/build/lesson36"
python3 logic/benchmarks/scan_control.py --holdout2 "$base"
cp -R logic/benchmarks "$base/logic/"
ln -s "$PWD/logic/build/bench" "$base/logic/build/bench"
python3 "$base/logic/benchmarks/timed.py" "$base/pilot.json"
python3 "$base/logic/benchmarks/release.py" "$base/scores.json" --run-after "$base/pilot.json"
```

## Try it

Suppose a reference has 35 matches. Would 33 matches and a 5% lower
PAR-2 suffice?

**Answer.** No. 95% of 35 is 33.25. The comparison uses the unrounded
threshold, so the candidate needs at least 34 matches.

[Previous](35-timed-models.md) · [Contents](README.md) · [Next](37-disjoint-masks.md)
