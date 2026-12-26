# 98. Where does the time go when everyone solves every case?

Each of five configurations answered all 120 fresh queries correctly
on both Linux hosts. If we compare only solve counts, we miss the
largest difference between the solvers.

## Freeze the questions first

The [generator and runner](../benchmarks/word_evaluation.py) uses a
single input x of 6, 8 or 10 bits. Zero-extend it to a word of 12,
17, 32, 65 or 129 bits and form b = m × x + k with deterministic
constants. Four families then test a product, unsigned quotient,
unsigned remainder or a shift combined with rotation. The constants,
expressions and choice of targets are in `problems()`.

For every shape the generator evaluates all possible x using integer
arithmetic before timing. One target is reached. The other is the
next value outside the set of possible results. That makes 60 SAT
and 60 UNSAT cases. In the quotient family, zero gives an all-ones
quotient as in [lesson 93](93-unsigned-check.md). The frozen digest
covers the input hashes, families, widths and expected answers.

From the repository root, check the manifest without running solvers.

```sh
python3 -B logic/benchmarks/word_evaluation.py
```

Expect 120 cases and digest
`6c891d95958d81d63a5bf1f4419a9f95e17f00ca3bee3df992bb01de843d13f8`.
To reproduce on Linux x86-64 with the [pinned executables](../benchmarks/linux-x86_64.json)
in `logic/build/bench/bin`, run

```sh
make -C logic -j4 smt
python3 -B logic/benchmarks/word_evaluation.py logic/build/word-evaluation.json
```

The runner checks the binary hashes, pins the process to one CPU,
rotates solver order and uses the [measurement helper](../benchmarks/measure.c)
with a one-second wall deadline and 1 GiB address-space limit.
Each invocation starts a new process. The results include startup,
parsing and solving. No solver needed a timeout penalty, so the
mean PAR-2 score here equals mean elapsed time.

## Read the measurements

| Configuration | [ai01 mean ms](../benchmark_results/word-eval-1-ai01.json) | [ai02 mean ms](../benchmark_results/word-eval-1-ai02.json) |
|---|---:|---:|
| Bitwuzla 0.11.1 | 11.48 | 11.68 |
| BSAT with `--simplify` | 22.74 | 22.75 |
| Z3 5.5.0 | 55.53 | 63.89 |
| cvc5 1.5.0 | 66.44 | 63.65 |
| BSAT default | 73.89 | 77.59 |

Where does the gap with Bitwuzla come from? Each family has 30
queries, so each contributes one quarter of the mean.

| Family | ai01 simplified BSAT / Bitwuzla ms | ai02 simplified BSAT / Bitwuzla ms |
|---|---:|---:|
| Product | 14.68 / 11.23 | 15.30 / 11.05 |
| Quotient | 31.54 / 18.45 | 30.62 / 18.51 |
| Remainder | 43.53 / 11.55 | 43.65 / 11.93 |
| Shift | 1.21 / 4.70 | 1.41 / 5.22 |

The remainder family alone adds about eight milliseconds to the
overall mean gap on each host. The measurements justify profiling
these queries. They do not isolate the cost of division from parsing,
rewriting or SAT search. The sample contains one small input domain
per query, one run per host and no public competition projects. Treat
these inputs as development data from now on. The [release criteria](coverage.md)
still require a representative independent evaluation.

## Try it

Suppose we gave the shift family ten times as many rows. Would an
improved mean imply that the solver had become faster?

**Answer.** No. The mean would fall solely because inexpensive cases
had gained weight. Keep the case distribution fixed for comparisons.

[Previous](97-proof-chain.md) · [Contents](README.md) · [Next](99-difference.md)
