# 11. Do fewer clauses mean a faster solver?

Try repeating an eight-bit product in one formula. The second comparison
can introduce more gates even if the product itself is shared.

```sh
make -C logic -j4 smt
logic/build/release/bsat-smt --cnf-stats logic/examples/growth.smt2
logic/build/release/bsat-smt --simplify --cnf-stats logic/examples/growth.smt2
```

Compare the first two lines of each run. The original counts are 440 and
496 clauses. With simplification both are 438. Repeating the product asks
whether each result bit equals itself. An XOR of identical wires is
always false, so these comparisons disappear.

## Safe rewrites

In [lower.c](../src/lower.c) a positive wire denotes a Boolean variable.
Negative wires mean negation. Wire 1 is asserted true. The new path
recognizes constants, equal wires and complements. It can replace
`ite(c, true, x)` with `c OR x`, for example. The same rule with a false
branch would need `(NOT c) AND x`. No Boolean identity can absorb wire
zero because zero reports a failed construction.

Repeated gates can share one output. A bounded cache checks the operator
and every signed input. A hash collision can evict a useful entry without
changing the answer. Inputs to AND and XOR can be reordered. Swapping
the branches of an if-then-else changes its meaning. For two symbolic
factors the multiplier retains the source operand order.

For unsigned division by 8, shifting right three gives the quotient and
keeping the low three bits gives the remainder. For zero the quotient
is all ones and the remainder is the dividend. Recognizing these cases
before constructing a divider avoids a quadratic circuit. Other divisors
use the general circuit. The source graph stays intact for model replay.
The original variable estimate remains a conservative allocation guard.

## An independent development set

[The generator](../benchmarks/mixed.py) makes 256 scripts covering saturation,
signed distance, arithmetic shifts, rotation, modular products, division,
slices and conditional selection. Each family uses 16 widths from 5 to 33.
A mask fixes all but two bits of each of two inputs. Four choices per
input give 16 pairs. Python evaluates the operation on every pair using
integer arithmetic. A reachable target gives a SAT problem, a missing
target gives an UNSAT problem. Each SAT output must include x and y in
the requested widths and that pair must be among the enumerated solutions.

This design catches wrong models even when every solver says SAT.
The small search spaces make process startup prominent. The generated
suite is a correctness and regression check. Larger independently sourced
SAT cases and a separate performance holdout are still needed.

## Paired development runs

The baseline is commit `beae690`. The candidate runs with `--simplify`.
Both hosts used GCC 15.2 and logical CPU 2. Each run uses the
[one-second, 1 GiB protocol](09-benchmarks.md#reproduce-the-run).
The [comparison](../benchmarks/compare.py) rotates solver order and records
one observation per input and solver. Translation is timed separately.
Only that pass omits the generated model request. No cases were excluded.

| Machine | Public matches, both builds | Baseline mean PAR-2 | Simplified mean PAR-2 | SAT CPU share, original gates | SAT CPU share, simplified gates |
|---|---:|---:|---:|---:|---:|
| [Core i7-11700KF](../benchmark_results/mixed-1-ai01.json) | 14/27 | 0.997926 s | 0.992384 s | 97.11% | 97.55% |
| [Ryzen 9 5900X](../benchmark_results/mixed-1-ai02.json) | 14/27 | 0.995907 s | 0.990693 s | 96.54% | 97.00% |

For each of the 13 timeouts, two additional runs of the candidate used
a 200 ms SAT CPU budget, one with each encoding. CPU share divides the
sum of backend search times by the sum of whole-process CPU times for
those probes. This estimates where time goes early in the run. It cannot
tell us when the search would finish.

Across all 27 public files, variables fell from 79,681 to 48,778 and
clauses from 280,829 to 160,042. Both builds solved the same 14 files.
The mean PAR-2 improvement is about half a percent. Simplification
remains opt-in pending a larger evaluation on independent families.

On both hosts, each BSAT build, Bitwuzla, cvc5 and Z3 returned 128 correct
models and 128 correct UNSAT answers on the generated set. The separate
[public Intel](../benchmark_results/dev1-ai01.json) and
[public AMD](../benchmark_results/dev1-ai02.json) runs reproduced the
original public counts of 14, 14, 13 and 13 for the baseline and three
references. The row files include timings and peak memory. No claim about
a competition ranking follows from these related development inputs.

## Isolating a regression

The first experiment also sorted the factors of each variable product
by expression ID to encourage sharing. The four-bit dot product got
slower on both hosts. To investigate, [ablate.py](../benchmarks/ablate.py)
ran the original and all-rewrites versions, then removed one change at
a time. The script builds temporary copies of the encoder and checks
each experimental build on all 256 generated problems. Each timed run
used the same fixed CPU as before, with a three-second wall limit and
search statistics enabled. We rotated through five starting positions
and report medians over five trials per build. All 50 replies were UNSAT.

| Encoding | Clauses | SAT conflicts | [Intel median](../benchmark_results/dot-4-ai01.json) | [AMD median](../benchmark_results/dot-4-ai02.json) |
|---|---:|---:|---:|---:|
| Original | 2,506 | 35,502 | 521.5 ms | 491.1 ms |
| All rewrites including factor reordering | 1,120 | 41,001 | 652.1 ms | 617.8 ms |
| Without gate sharing | 1,195 | 31,751 | 475.7 ms | 449.1 ms |
| Without gate folding | 2,362 | 44,436 | 674.6 ms | 641.9 ms |
| **Without factor reordering** | **1,111** | **24,921** | **374.7 ms** | **354.4 ms** |

Changing a multiplier's row order preserves the product but changes
the intermediate carries and which clauses propagate together. Removing
factor reordering gave the largest improvement on this example. That
version is now `--simplify` and was used in the paired table above.
The result shows an interaction on one example. It gives no general
rule that one order is best.

## Run the regression checks

```sh
make -C logic test
python3 logic/benchmarks/compare.py logic/benchmark_results/mixed-1-ai01.json
python3 logic/benchmarks/compare.py logic/benchmark_results/mixed-1-ai02.json
```

The offline tests reject a changed input fingerprint, wrong result,
incorrect model or corrupted score. The comparison flags lost solves,
aggregate clause growth or over 10% higher mean PAR-2 separately on
public, generated SAT and generated UNSAT inputs. Treat these thresholds
as development alarms. Review individual rows even when they pass.

For a fresh comparison on Linux x86-64, build the baseline in a separate
directory and keep its backend alongside it. From this checkout run

```sh
base=$(mktemp -d)
git archive beae690 logic competition/c | tar -x -C "$base"
make -C "$base/logic" -j4 smt
make -C logic -j4 test
python3 logic/benchmarks/fetch.py --download --references
python3 logic/benchmarks/compare.py logic/build/bench/paired.json --baseline "$base/logic/build/release/bsat-smt" --cpu 2
python3 logic/benchmarks/ablate.py logic/build/bench/dot.json
```

## Try it

If a rewrite removes half the clauses but changes a 0.4 second solve
into a timeout at one second, how much does that row cost?

**Answer.** Its PAR-2 cost rises from 0.4 to 2 seconds. The regression
check also flags the lost solve regardless of the other rows.

[Previous](10-assurance.md) · [Contents](README.md) · [Next, higher-level reductions](12-reductions.md)
