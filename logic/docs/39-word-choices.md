# 39. Can both windows fit?

A three-bit bus carries two overlapping two-bit windows. Can both
windows hold the same word if its two bits must differ? Run
[the example](../examples/word-choices.smt2) with the optional simplifier.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/word-choices.smt2
```

Write the bus as `b2 b1 b0`, most significant bit first. An
[SMT-LIB extraction](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
selects an inclusive range of bits. The first window is `b2 b1` and
the second is `b1 b0`. If both hold x, then b1 is both the low bit
and the high bit of x. They must agree.

The example offers two alternatives. Either x fits both windows or y
does. In the first query both words must have different high and low
bits. Neither fits, so the answer is UNSAT. After `pop` the restriction
on y disappears. The bus 111, x = 01 and y = 11 satisfy the second
query. Combining the equations from both alternatives would wrongly
require x = y and reject that assignment.

## Reasoning about a single alternative

[Lowering](../src/lower.c) marks the root and each conjunct required
by the root. Inside a required OR, take one alternative at a time.
For each positive word equality in its conjunction, join corresponding
bits in a temporary table. Following links in the table gives a
representative for each bit, preserving the sign of negated wires.

A required inequality is impossible when every bit pair has the same
representative. If several inequalities are linked by OR, all must
be impossible to rule out the OR. Different alternatives may contradict
different requirements. Clear the table between alternatives and reject
the query only if every alternative fails. This changes only the final
query literal, so an incremental solver can still reuse the gate clauses.

The table contains one integer per SAT variable, capped at 262,144
variables. The pass skips partially encoded words and existing alias
tables. Each traversal is limited to 128 levels. A shared budget of
4,194,304 charges for term visits, table resets, scans and bit pairs.
An unsupported shape or exhausted budget leaves the SAT solver to decide.

## Multiplication and shifts

At width w, multiplication keeps the low w bits, which is arithmetic
modulo 2^w. A left shift by k multiplies by 2^k even when k is at
least w, since the result then becomes zero. Negation contributes
a factor of −1. Thus `(x × y) << k` and `x × (y << k)` are equal.

The simplifier compares lists of factors, preserving repetition, the
parity of negations and a tag distinguishing k from 2^k. It visits at
most 40 nodes and collects at most 16 factors per side. Equal products
can also replace each other inside a matching bitwise operation or
shift when the other operand agrees. There is no cancellation. At
width four, 2 × 8 and 2 × 0 are equal even though 8 and 0 differ.

Logical right shift discards low bits. At width four, (2 × 3) shifted
right once is 3, while 2 × (3 shifted right once) is 2. For small
queries combining multiplication with a variable left shift, the
[model search](../src/solve.c) tries assigning 2 to the count and
filling the low half of the other words with ones. For example, at
width 32, take s = 2 and t = 65535. The count s << s is 8. The two
expressions (s × t) >> 8 and s × (t >> 8) produce 511 and 510.
The solver evaluates the complete formula before accepting a witness.
A failed guess implies nothing. Proof export bypasses this guess.

## Two registers with a common reset

Suppose two registers start unequal. Each step either resets both to
the same value or applies the same **injective** function to each.
Injective means distinct inputs always give distinct outputs. A copy
has this property. So does the three-bit update

```text
a b c  →  b c (a XOR c)
```

XOR is 1 when its two input bits differ. Given the output we know c,
so XOR with c again recovers a. Replacing the last bit by a XOR a
would lose a. Two different inputs could become equal without a reset.

After a step the registers agree exactly when the reset occurred or
they agreed before the step. Starting unequal, they therefore agree
exactly when at least one reset occurred. An assertion equating final
agreement to *no* resets is contradictory. The recognizer traces the
updates backwards, matching one condition per negated guard. It checks
the same reset value, source widths, retained slice, missing bit, XOR
position and initial inequality. Each update and the inequality must
be required by the query. It uses a temporary index over at most
16,384 terms and walks the guard chain once.

## What the tests establish

The [small independent oracles](../tests/test_word_rules.py) add 788
queries. They enumerate arithmetic inputs at widths one through three,
check alternatives with positive and complemented bits, and simulate
all initial states and controls of tiny register pairs. The tests
vary reset values, maps, guards and the initial inequality. The
[rewrite suite](../tests/test_rewrites.py) runs them with default,
simplified and incremental simplified solving.

The eleven focus inputs came from a retired development comparison.
On both hosts Bitwuzla had solved them and simplified BSAT had timed
out. With a separate two-second search budget, process CPU through
frontend compilation took at most 4.51 ms, lowering 4.18 ms and SAT
submission 34.52 ms. The solve call alone took at least 1.007 seconds
on every input. These are measurements of the old build.

The [paired study](../benchmarks/word_study.py) used the same one-second
wall limit and 1 GiB address-space limit for both builds. Each input ran
twice with opposite orders. Matches include complete model output within
the deadline and independent SAT replay afterwards.

| Group | ai01 before | ai01 after | ai02 before | ai02 after |
|---|---:|---:|---:|---:|
| Eleven focus inputs | 0/22 | 22/22 | 0/22 | 22/22 |
| Other inputs in the same two families | 284/300 | 286/300 | 284/300 | 286/300 |
| Remaining shared misses | 0/34 | 0/34 | 3/34 | 2/34 |

All focus runs finished within 9 ms. The gain outside the focus group
came from another overlapping-window case, `ext_con_016_002_1024`.
Each host verified nine distinct focus proofs and 63 neighboring
proofs with DRAT-trim. These proofs establish UNSAT for the generated
CNF. Correctness of the word-level reasoning still depends on the
arguments above, independent solver comparisons and tests.

The [DIMACS comparison](../benchmarks/word_compare.py) found changes
on nine focus inputs and 25 neighbors. All 17 remaining misses and all
41 inputs from the second evaluation retained byte-identical CNF.
The ten [mask certificates](38-mask-bound.md) still pass their separate
source check. On each host the 512-case regression suite retained
188 independently replayed models, 322 checked proofs and two existing
sort errors.

On ai02 the old build finished one trial of `smulov3bw0512` in
0.9995 seconds. The new build missed both trials. To check whether
the loss repeated, we alternated the two builds on a single core
without other benchmark workers. Both matched six of six on each
host, in 0.776–0.812 seconds on ai01 and 0.895–0.918 seconds on ai02.
Both produced identical CNF and proof files and both proofs verified.
The original timeout stays in the table. The isolated measurements
give no evidence of a persistent slowdown.

## How far does the result travel?

The [wider comparison](../benchmarks/timed_pair.py) ran each of the
1,024 retired inputs once per solver and host. PAR-2 is the mean time
with a two-second charge for each miss. Lower is better.

| Host | Simplified BSAT | Bitwuzla | BSAT PAR-2 | Bitwuzla PAR-2 |
|---|---:|---:|---:|---:|
| ai01 | 595 | 501 | 0.909 s | 1.095 s |
| ai02 | 607 | 521 | 0.887 s | 1.063 s |

Both hosts kept all 98 earlier targets and solved the eleven new ones.
Removing those 109 cases gives 486 vs 456 matches on ai01 and 498 vs
473 on ai02. Against the preceding run, BSAT gained 14 cases and lost
two on ai01, gained 12 and lost four on ai02. Those comparisons include
timing variation. The alternating trials above give stronger evidence
about this change. Bitwuzla alone solved 19 cases on both hosts,
including all 17 remaining shared misses from the preceding run.

These inputs have guided development. The [release criteria](36-release-check.md)
still require a fresh sample. Simplification remains opt-in.

## Reproduce the study

The [offline checks](../benchmarks/test_words.py) run under
`make -C logic test`. They read the archived `words-1-*` reports in
[benchmark_results](../benchmark_results/). For fresh measurements,
use the Linux binaries and input caches from [lesson 35](35-timed-models.md)
and [lesson 36](36-release-check.md). Start in the repository root with
a new output directory. The [control builder](../benchmarks/scan_control.py)
reconstructs the previous solver and verifies its source digest before
compiling. Profile that build and measure the two uninstrumented binaries
separately.

```sh
make -C logic smt
d="$PWD/logic/build/lesson39"
mkdir "$d"
python3 logic/benchmarks/scan_control.py --words "$d/before"
cp -R logic/benchmarks "$d/before/logic/"
ln -s "$PWD/logic/build/bench" "$d/before/logic/build/bench"
ln -s "$PWD/logic/benchmark_results" "$d/before/logic/benchmark_results"
python3 "$d/before/logic/benchmarks/word_study.py" "$d/profile.json"
for group in focus neighbors others
do
  python3 logic/benchmarks/word_study.py "$d/$group.json" --group "$group" --control "$d/before"
done
python3 logic/benchmarks/word_compare.py "$d/before" "$d/dimacs.json"
python3 logic/benchmarks/mask_witnesses.py
python3 logic/benchmarks/external_run.py "$d/dev.json" --run candidate --cpu 2
python3 logic/benchmarks/external_models.py "$d/dev.json" "$d/models.json" --cpu 2
python3 logic/benchmarks/external_proofs.py "$d/dev.json" logic/build/bench/drat-trim "$d/proofs.json"
python3 logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 logic/benchmarks/mask_repeat.py --words "$d/before" "$d/repeat.json"
```

## Try it

Change the example so the two windows are bits 3 through 2 and bits
1 through 0 of a four-bit bus. Can the first query still be rejected?

**Answer.** No. The windows have no shared bit. Choose x = 01, y = 10
and bus = 0101. Both windows hold x, and both words have different
high and low bits.

[Previous](38-mask-bound.md) · [Next](40-product-bounds.md) · [Contents](README.md) · [Roadmap](../PLAN.md)
