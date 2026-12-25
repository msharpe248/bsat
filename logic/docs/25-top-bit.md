# 25. Following one bit through a shift loop

**Goal.** Find the one bit that controls a loop step and check whether
two different calculations share the same SAT wires.

## Which bit was lost?

Shift the four-bit word 1011 one place left, then shift the result one
place right, filling the gap with zero each time. The answer is 0011.
The original top bit disappeared during the first shift. A logical
right shift cannot recover it.

The [example](../examples/top-bit.smt2) tests this loss by subtracting
the cleared word from the original. Run it from the repository root.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/top-bit.smt2
```

| Expression | Bits | Meaning |
| --- | --- | --- |
| x | 1011 | Original input |
| moved | 0110 | Left shift by one |
| cleared | 0011 | Logical right shift of moved by one |
| delta | 1000 | Original minus cleared |
| top | 0001 | One if delta is nonzero |
| nextA, nextB | 0110 | Both paths continue the loop |

The first two queries print UNSAT. No input makes the two next words
different and no input makes top disagree with the original high bit.
The third query prints SAT and the six words above.

## Why do the two paths agree?

Let w be the word width. Write x as a low part L plus a top bit times
2 raised to the power w − 1. The [fixed-size shift rules](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
discard the multiple of 2ʷ when shifting x left. Dividing that even
result by two with zero fill gives L. Thus the bottom w − 1 bits of
x and cleared agree. Their difference is zero exactly when x has a
zero top bit. At width one there are no low bits and cleared is zero.

Both next words select x when the same stop signal is true. Otherwise
one computes x shifted left and the other shifts L left. The discarded
bit makes no difference to either result. This argument needs the
common control. With x = 1011, stopping on just the first path gives
1011 on that path and 0110 on the other. An arithmetic right shift
also changes the example. Shifting 1100 left gives 1000, and shifting
that right with sign extension gives 1100. The difference is zero even
though the original top bit is one.

## How to share the work

The [translator](../src/lower.c) already knows how to replace a
zero test on a subtraction by direct equality. The [wide-circuit
pass](22-memory.md) normally runs only beyond 65,536 estimated SAT
variables. Small unrolled loops can contain many repetitions of the
same bit test well below that threshold.

A new cost hint recognizes the original word compared by a zero
difference with its own left-then-logical-right shift by one. For
queries with conditional choices this also enables the existing
word reductions. The hint contributes no new assertion. The solver
still checks each pair of wires, even when the words look similar.
A shared lower bit compares equal immediately. If all lower pairs
agree and the other top bit is zero, only the first word's top bit
remains. When another term needs the actual difference, the solver
retains the subtractor for that term.

The [pilot](../benchmarks/packed_study.py) enabled word reductions
on every sampled conditional circuit with carries. A temporary build
traced the comparisons and checked its total variable and clause
counts against the uninstrumented build. In all 2,632 observed tests
on each host the low wires matched and the other top bit was zero.
This includes later iterations where the two inputs have different
source expressions. That observation motivates the cost hint. It
cannot justify assuming the same fact for other circuits.

The [tests](../tests/test_rewrites.py) enumerate words of widths one
through five and both independent control bits. They include shifts by
zero, one, two when representable and the full width. They also reverse
the subtraction and use a negated addend. The 496 new checks bring the
rewrite suite to 4,354 queries, all compared with Z3.

## Did sharing help search?

The [follow-up](../benchmarks/topbit_study.py) compared circuit sizes
for all 29 cases in the shift and extrema sample. Seven changed. We
alternated the control and candidate three times on those seven, with
a two-second SAT CPU budget per trial. These are median SAT seconds.
A dash means all three trials exhausted their budgets.

| Input and width | Clauses before → after | ai01 before → after | ai02 before → after |
| --- | ---: | ---: | ---: |
| SRL 8 | 48,841 → 44,176 | 0.841 → 0.706 | 0.791 → 0.682 |
| SRL 12 | 78,287 → 65,314 | 1.448 → 1.280 | 1.363 → 1.252 |
| SRL 16 | 108,974 → 86,583 | — → — | — → — |
| SRLI 8 | 42,893 → 38,477 | 0.502 → 0.472 | 0.478 → 0.448 |
| SRLI 12 | 69,130 → 56,814 | 0.934 → 0.687 | 0.875 → 0.671 |
| SRLI 16 | 96,599 → 75,273 | — → 1.101 | — → 1.054 |
| SRLI 20 | 125,374 → 94,037 | — → 1.529 | — → 1.615 |

SRL takes its shift distance from a register. SRLI uses an immediate
value. Both hosts gained the same two SRLI cases in all three rounds.
DRAT-trim checked a separate proof for every solved build and problem
pair. Proof production and checking can take longer than the decision.
The larger loops already used the word reductions. The five large cases
in [lesson 22](22-memory.md) remain unresolved.

The repeated shift trials have a different time budget and sample from
the one-second development study. Keep their scores separate.

| Saved results | ai01 | ai02 |
| --- | --- | --- |
| Repeated shifts | [4 → 6 of 7](../benchmark_results/topbit-1-study-ai01.json) | [4 → 6 of 7](../benchmark_results/topbit-1-study-ai02.json) |
| Targeted | [89 of 98](../benchmark_results/topbit-1-after-ai01.json), [checks](../benchmark_results/topbit-1-evidence-ai01.json) | [89 of 98](../benchmark_results/topbit-1-after-ai02.json), [checks](../benchmark_results/topbit-1-evidence-ai02.json) |
| Three families | [55 → 55](../benchmark_results/topbit-1-neighbors-ai01.json), [retry](../benchmark_results/topbit-1-retry-ai01.json) | [61 → 61](../benchmark_results/topbit-1-neighbors-ai02.json), [retry](../benchmark_results/topbit-1-retry-ai02.json) |
| External development | [510 of 512](../benchmark_results/topbit-1-dev-ai01.json) | [510 of 512](../benchmark_results/topbit-1-dev-ai02.json) |

The targeted study retained 20 checked models and 69 checked proofs
per host. All 149 [DIMACS comparisons](../benchmark_results/topbit-1-dimacs.json)
from the previous study still agree. Two external input errors and
three separate slow proof exports remain open. These are development
results. Simplification stays opt-in pending a fresh holdout.

## Reproduce

Start with the packed control executable and the corresponding pilot
report from [lesson 24](24-packed.md#reproduce). Save that executable
as `logic/build/packed-control` before rebuilding with the cost hint.
Use the same Linux host, SAT library and pinned inputs.

```sh
make -C logic test
make -C logic sanitize
logic/build/release/bsat-smt --simplify logic/examples/top-bit.smt2
python3 logic/benchmarks/topbit_study.py logic/build/packed-control logic/build/packed.json logic/build/topbit.json
```

The driver checks the control binary against the pilot report,
compares the new circuit sizes to the pilot and records the proof
hashes. Follow the [paired checks](23-ripple.md#reproduce) for the
other development sets. Run `python3 logic/benchmarks/test_report.py`
to check the saved reports without rerunning the Linux experiments.

## Try it

What changes if both shifts use distance two on x = 1011?

**Answer.** The left shift produces 1100. The logical right shift
produces 0011. Although the cleared word happens to match the earlier
example, the zero test now asks whether *both* high bits were zero.
For x = 0100 the top bit is zero, but the difference is 0100.

[Previous](24-packed.md) · [Contents](README.md) · [Next](26-extrema.md)
