# 60. Which bit changes when a counter wraps?

A three-bit binary counter goes from 011 to 100 when it counts from
three to four. All three bits change. A device reading each wire at a
slightly different instant could see a mixture of old and new values.
A reflected **Gray code** assigns a different word to each count so
that just one wire changes between adjacent counts.

For an unsigned word x, compute G(x) by shifting x right one place,
filling the vacant position with zero, then taking the bitwise exclusive
OR with x. An exclusive OR (XOR) gives one exactly where its inputs
differ. The [SMT-LIB bit-vector specification](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
calls these operations `bvlshr` and `bvxor`.

| Count | Binary x | Gray G(x) | G(x) XOR G(next) |
|---:|---|---|---|
| 0 | 000 | 000 | 001 |
| 1 | 001 | 001 | 010 |
| 2 | 010 | 011 | 001 |
| 3 | 011 | 010 | 100 |
| 4 | 100 | 110 | 001 |
| 5 | 101 | 111 | 010 |
| 6 | 110 | 101 | 001 |
| 7 | 111 | 100 | 100 |

Try the [example](../examples/gray.smt2) from the repository root.

```sh
make -C logic -j6 smt
logic/build/release/bsat-smt --simplify logic/examples/gray.smt2
```

The first query fixes x at seven. Addition in three bits wraps to
zero. The change is 100 and a mask keeping only the low two bits
reports 000. The second query releases x and asks for any transition
with zero or multiple changed bits. The answer is UNSAT.

## Derive the circuit

Write y for x + 1 at width w. Carry flips each trailing one to
zero and the first zero to one. Thus d = x XOR y consists of a
nonempty run of low ones with zeros above. This still holds when
every bit flips. Logical shift distributes over XOR, so

```text
G(x) XOR G(y) = d XOR (d >> 1)
```

The two runs cancel everywhere except at the highest one in d.
Below the top bit, the surviving position is exactly a transition
from zero in x to one in y. It takes one AND gate with a negated
input to encode that test. At the top bit use XOR instead. Using
the zero-to-one test everywhere would miss 111 → 000. At width one,
the top-bit rule covers the entire word.

The [translator](../src/lower.c) checks that each shift reads the
same word as its XOR partner and that its full distance is one.
It accepts commuted inputs and either y = x + 1 or x = y − 1.
It keeps the original words for other users and model requests.
The new circuit costs at most one gate per output bit, the same
upper bound as an ordinary bitwise XOR. It runs with simplification
outside the incremental, alias and word-reduction paths.

## How much do we know after masking?

The change has **exactly one** set bit. AND with any other word
can only clear bits, so the result v has **at most one** set bit.
Those two facts license different shortcuts.

* The expression `v & (v - 1)` clears the lowest set bit. It is
  zero for every such v, even if v is already zero.
* For a word with exactly one set bit, masking away a single lane
  gives zero precisely when that lane was set. The equality to
  zero can use that lane's Boolean wire directly.
* A mask retaining every lane preserves a nonzero input. When
  multiple lanes are missing the translator keeps the general
  zero comparison. Applying the nonzero rule after an arbitrary
  mask would erase the counterexample in the example above.

The [independent arithmetic tests](../tests/test_gray.py) enumerate
all inputs for widths one through six and check boundaries up to 129
bits. They include shared terms, reversed operands, multiple missing
bits, arithmetic shifts, incorrect shift sources, different steps and
constants whose high limb differs. Each input must admit the expected
values and reject any deviation. The tests run 4,620 queries per mode
in ordinary, simplified and simplified incremental sessions.

## Where was the time going?

We profiled the 20 retired Gray queries from [lesson 58](58-fourth-evaluation.md)
on [lesson 59](59-priority-chains.md) sources. A [private build](../benchmarks/gray_profile.py)
enables the SAT solver's inclusive CPU timers and switches off one
option at a time. The entries below sum one decision-only trial per
query, in milliseconds. Instrumentation adds overhead and nested
timers overlap. Use the separate release builds for comparisons.

| Configuration | [ai01](../benchmark_results/gray-1-profile-ai01.json) | [ai02](../benchmark_results/gray-1-profile-ai02.json) |
|---|---:|---:|
| Ordinary | 325.18 | 438.64 |
| Without symmetry detection | 221.06 | 333.99 |
| Without probing | 230.41 | 302.36 |
| Without bounded variable elimination | 292.24 | 384.37 |
| Without subsumption | 316.27 | 430.65 |
| Without congruence | 320.26 | 428.35 |
| Without Gaussian elimination | 374.06 | 572.79 |

Preprocessing accounted for 314.28 and 422.82 ms. Symmetry detection
alone took 105.19 and 104.37 ms. Disabling a pass can change later
search, so the difference between rows need not equal its timer.
The ordinary configuration shows why the widest cases matter.

| Width | ai01 correct / faulty ms | ai02 correct / faulty ms |
|---:|---:|---:|
| 7 | 1.22 / 0.80 | 1.96 / 1.58 |
| 16 | 2.49 / 2.58 | 4.44 / 4.41 |
| 32 | 5.52 / 6.76 | 7.23 / 10.75 |
| 64 | 23.14 / 21.38 | 31.17 / 29.63 |
| 96 | 38.40 / 37.60 | 51.36 / 50.49 |
| 128 | 67.38 / 65.41 | 83.57 / 82.01 |

## Which part of the translation helped?

The [encoding experiment](../benchmarks/gray_encoding.py) links
temporary versions of the translator against the same SAT library.
Each step keeps the changes above it. The table sums SAT CPU time
across 20 decision queries. It excludes parsing, lowering and model
output. The complete version bypasses SAT search on all ten correct
circuits because the asserted violation simplifies to false.

| Encoding | Clauses | [ai01](../benchmark_results/gray-1-encoding-ai01.json) ms | [ai02](../benchmark_results/gray-1-encoding-ai02.json) ms |
|---|---:|---:|---:|
| Previous | 28,542 | 283.079 | 272.315 |
| Transition gates | 27,586 | 128.362 | 129.831 |
| Propagate sparsity and clear the lowest bit | 22,270 | 1.084 | 1.176 |
| Also simplify the masked zero comparison | 22,210 | 0.439 | 0.422 |

The largest proportional drop came from exploiting sparsity.
A [separate count](../benchmark_results/gray-1-counts.json) shows
8,940 variables falling to 7,128. The other 81 queries in the two
retired samples kept their variable and clause counts. No SAT
preprocessing options changed in production.

## Compare release builds

Here each entry is a mean wall time over six rounds, in milliseconds.
The order rotates and the time includes SAT model output. All three
configurations matched 354 of 354 trials per host. The median improved
on every Gray query on both hosts.

| Host and group | Previous BSAT | Updated BSAT | Bitwuzla |
|---|---:|---:|---:|
| [ai01](../benchmark_results/gray-1-pair-ai01.json) Gray | 14.87 | 0.58 | 5.60 |
| ai01 arbiter | 4.41 | 4.41 | 4.07 |
| ai01 DWP | 0.61 | 0.61 | 2.23 |
| ai01 all 59 | 6.73 | 1.89 | 4.00 |
| [ai02](../benchmark_results/gray-1-pair-ai02.json) Gray | 14.51 | 0.80 | 6.20 |
| ai02 arbiter | 4.82 | 4.80 | 4.71 |
| ai02 DWP | 0.84 | 0.84 | 2.79 |
| ai02 all 59 | 6.82 | 2.17 | 4.60 |

BSAT peak RSS stayed around 4.5 MiB across all 59. The Gray subset
fell from about 4.5 to 3.3 MiB. The faulty 7, 16, 64 and 128-bit
circuits yielded different assignments between builds. Z3 checked
every SAT assignment against its source formula. Many different x
values can produce the same missing lane. All 29 updated UNSAT
proofs per host passed drat-trim, including ten with new CNFs.
A proof establishes that the exported clauses are inconsistent.
For a contradiction found during translation the reasoning above
and independent tests are especially important.

On the older 42 queries every configuration matched all 252 trials
per host and the 20 proof and CNF hashes stayed unchanged. BSAT
slowed slightly from 38.00 to 38.71 ms on
[ai01](../benchmark_results/gray-1-older-ai01.json) and 44.25 to
44.57 ms on [ai02](../benchmark_results/gray-1-older-ai02.json).
Bitwuzla averaged 55.11 and 54.58 ms. BSAT peak RSS remained
near 127 MiB. The slowdown was concentrated in the 20 Calysto
queries. Their mean rose from 78.81 to 80.30 ms on ai01 and
91.73 to 92.41 ms on ai02. The Crafted and Engler means fell by
0.01 to 0.02 ms. One case worth repeating is
`bin_eventlogadm_vc351381.smt2`. It took 8.68 and 12.60 ms longer
on average, but the updated build was slower in only three of six
rounds on ai01 and four of six on ai02.

## Check the one-second boundary

The wider test retained all 130 tracked cases. The only differences
in BSAT's solved set were three formerly timed-out queries.

| Host | Previous BSAT | Updated BSAT | Bitwuzla | Newly finished rows |
|---|---:|---:|---:|---|
| [ai01](../benchmark_results/gray-1-wide-ai01.json) | 639 | 641 | 500 | 217 and 617 |
| [ai02](../benchmark_results/gray-1-wide-ai02.json) | 649 | 650 | 522 | 1020 |

Each of six cores then ran both builds twice in opposite orders.
Rows are zero-based. The entries count answers within one second
out of twelve per build.

| Row | [ai01](../benchmark_results/gray-1-cutoff-ai01.json) before → after | [ai02](../benchmark_results/gray-1-cutoff-ai02.json) before → after |
|---|---:|---:|
| 217 | 12 → 12 | 12 → 12 |
| 228 | 2 → 0 | 12 → 12 |
| 316 | 0 → 0 | 10 → 10 |
| 617 | 12 → 12 | 12 → 12 |
| 869 | 0 → 0 | 4 → 4 |
| 890 | 12 → 12 | 12 → 12 |
| 1020 | 0 → 0 | 0 → 0 |

The three new finishes gave no repeatable edge. Row 228 on ai01
went the other way. Both builds reported equal variable and clause
counts for all seven inputs locally. This leaves a small timing
regression possible. The wide scores above keep the original trials.

The 59-query comparison now favors BSAT overall, but these are the
same examples used to design the changes. They contain just one
public project and two generated families. Keep simplification
opt-in pending a fresh evaluation on independent projects.

## Reproduce

Run the solver suites and [offline checks](../benchmarks/test_gray_study.py)
at the repository root.

```sh
make -C logic -j5 test
make -C logic -j5 sanitize
python3 -B logic/benchmarks/test_report.py
```

On each Linux host use the reference tools and caches from
[lesson 51](51-watch-storage.md) and [lesson 58](58-fourth-evaluation.md).
The control builder restores the previous translator and checks
the source digest. Profiling runs in that restored source tree.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --gray "$d/base"
cp -R logic/benchmarks "$d/base/logic/"
ln -s "$PWD/logic/build/bench" "$d/base/logic/build/bench"
(cd "$d/base" && python3 -B logic/benchmarks/gray_profile.py "$d/passes.json")
python3 -B logic/benchmarks/priority_counts.py "$d/base" "$d/counts.json" --gray
python3 -B logic/benchmarks/gray_encoding.py "$d/base" "$d/encoding.json"
python3 -B logic/benchmarks/calysto_pair.py "$d/base" "$d/pair.json" --gray
python3 -B logic/benchmarks/calysto_pair.py "$d/base" "$d/older.json" --control59
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/pair.json" "$d/cutoff.json" 217 228 316 617 869 890 1020
```

## Try it

Suppose the counter advances by two instead of one. Can the translator
still assume exactly one changed Gray bit?

**Answer.** Consider 000 → 010. The Gray words are 000 and 011.
Two bits differ, so the single-bit rule would give a wrong answer.
The translator checks the entire step constant, even above bit 63.

[Previous](59-priority-chains.md) · [Contents](README.md) · [Next](61-fifth-evaluation.md) · [Roadmap](../PLAN.md)
