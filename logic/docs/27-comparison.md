# 27. Where does BSAT lead?

**Goal.** Compare four solvers on the same inputs and explain why
removing a small subset changes the winner.

## One dataset, two answers

The [original holdout](17-holdout.md) tested an earlier BSAT release
on 1,024 fixed-size bit-vector scripts. It put Bitwuzla ahead of BSAT
by 71 and 72 matches. We then used some of those inputs to improve the
translator. All 1,024 are now development data. We can rerun them to
track progress. A competition claim needs a new, independently selected
sample.

The [new run](../benchmarks/rematch.py) froze the [lesson 26](26-extrema.md)
build before further work on intervals. We kept the original files,
pinned reference binaries, CPUs 2–7, one-second wall deadline and
1 GiB address-space limit per process. Each worker rotated the four
tools. The clock includes starting the executable and reading the file.
Only the decision was timed. BSAT used `--simplify`. The other solvers
used their defaults. No model or proof checking time enters these scores.

| Solver | ai01 matches | ai02 matches | ai01 PAR-2 | ai02 PAR-2 |
| --- | ---: | ---: | ---: | ---: |
| BSAT with simplification | 523 | 535 | 1.0555 | 1.0339 |
| Bitwuzla 0.11.1 | 502 | 521 | 1.0929 | 1.0621 |
| Z3 5.5.0 | 425 | 433 | 1.2220 | 1.2102 |
| cvc5 1.5.0 | 374 | 377 | 1.3147 | 1.3048 |

A match is a successful reply agreeing with the expected answer before
the deadline. Every other result in these four runs was a timeout.
Mean PAR-2 is measured in seconds and charges two seconds per timeout.
Lower is better.

The [98 targeted cases](18-regressions.md) include problems selected
because earlier versions struggled with them. Many of our subsequent
changes specifically help those families. Split the same runs into
those cases and the remaining 926. Each cell gives ai01 / ai02.

| Solver | Targeted 98 | Other 926 | Other 926 PAR-2 |
| --- | ---: | ---: | ---: |
| BSAT with simplification | 92 / 92 | 431 / 443 | 1.1467 / 1.1225 |
| Bitwuzla | 33 / 37 | 469 / 484 | 1.0615 / 1.0329 |
| Z3 | 24 / 25 | 401 / 408 | 1.1906 / 1.1789 |
| cvc5 | 19 / 19 | 355 / 358 | 1.2800 / 1.2692 |

On ai01 BSAT gains 59 matches on the targeted set and gives back 38
elsewhere. That leaves a lead of 21. On ai02 the same calculation is
55 − 41 = 14. The other 926 are useful for diagnosis, though some
also appeared in earlier family studies. This split cannot recover
an unseen holdout.

Within those 926, Bitwuzla solved 50 cases on both machines that BSAT
missed on both. The reverse happened on 13. Nine of the 50 come from
the family named `float` and nine from `MCM`. They are still QF_BV
inputs. A family name alone says little about which operators are
expensive. Start with the circuits and search profiles.

## Evidence and limits

| Host | Decisions | Independent checks |
| --- | --- | --- |
| ai01 | [Four tools](../benchmark_results/rematch-1-scores-ai01.json) | [266 models, 254 new proofs, 3 archived](../benchmark_results/rematch-1-checks-ai01.json) |
| ai02 | [Four tools](../benchmark_results/rematch-1-scores-ai02.json) | [273 models, 259 new proofs, 3 archived](../benchmark_results/rematch-1-checks-ai02.json) |

Z3 checked the assignments against the source constraints. DRAT-trim
checked new UNSAT proofs against the generated CNF. For three cases
with slow proof exports, we regenerated the CNF and checked that its
SHA-256 matched the [previously certified input](../benchmark_results/holdout-1-independent.json).
The independent SAT certificates cover the CNF. Correct translation
remains a separate obligation. We checked reference decisions against
the labels and collected certificates only for BSAT.

The [next experiment](28-interval-scans.md) runs the changed BSAT
binary separately. Its scores cannot replace one row of this paired
table without also changing the measurement protocol.

## Reproduce

Use the [pinned Linux setup](17-holdout.md#reproduce-the-study), the
lesson 26 source version and fresh output paths on each machine.

```sh
make -C logic smt
cp logic/build/release/bsat-smt logic/build/control
python3 logic/benchmarks/rematch.py logic/build/scores.json
python3 logic/benchmarks/rematch.py logic/build/scores.json --verify logic/build/checks.json
```

The summary and [report tests](../benchmarks/test_report.py) work offline.

```sh
python3 logic/benchmarks/rematch.py logic/benchmark_results/rematch-1-scores-ai01.json --summary
python3 logic/benchmarks/test_report.py
```

## Try it

Suppose BSAT closes half the 38-match deficit on ai01 outside the
targeted subset, keeping the targeted scores fixed. What happens?

**Answer.** BSAT gains 19 matches, reaching 542 overall. Bitwuzla
still leads on the other 926 by 19. Both comparisons remain useful.

[Previous](26-extrema.md) · [Contents](README.md) · [Next](28-interval-scans.md)
