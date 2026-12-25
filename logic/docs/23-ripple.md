# 23. When does a circuit really add?

**Goal.** Prove an equality between two descriptions of an adder. Learn
which premises justify that equality and how to use it in a solver that
allows assertions to be removed.

## Where did the extra one come from?

Run the [four-bit example](../examples/ripple.smt2) from the repository root.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify --incremental logic/examples/ripple.smt2
```

It asks whether a circuit can disagree with `bvadd` when x = 7 and
y = 1. The first answer is SAT. The circuit produced **9**.

| Word | First model | Model with the initial carry fixed |
| --- | --- | --- |
| x | 0111 | 0111 |
| y | 0001 | 0001 |
| Incoming carries | 1111 | 1110 |
| Outgoing carries | 0111 | 0111 |
| Circuit sum | 1001 | 1000 |
| Built-in sum | 1000 | 1000 |

The rightmost bit is bit zero. In the first column it receives a carry
of one from nowhere. The example then pushes an assertion that fixes
that bit to zero. The disagreement becomes UNSAT for *every* pair of
inputs. After a pop the disagreement is possible again.

## From one bit to a whole word

Write c for the word of incoming carries, d for outgoing carries and s
for the sum. The [fixed-size bit-vector theory](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
defines each bitwise operator independently at every position.
The [full adder](21-carries.md) uses the following two equations.

```text
s = x XOR y XOR c
d = (x AND y) OR (y AND c) OR (c AND x)
```

For three input bits, the sum bit records whether an odd number are one.
The carry records whether at least two are one. Their integer relation is

```text
x[i] + y[i] + c[i] = s[i] + 2 d[i].
```

To connect w such adders, require c[0] = 0 and equate the high w − 1
bits of c to the low w − 1 bits of d. Multiplying each integer relation
by 2ⁱ and summing cancels every internal carry. What remains is

```text
x + y = s + 2ʷ d[w−1].
```

Discarding the multiple of 2ʷ gives exactly `bvadd`. The proof also
explains why the final outgoing carry can be one. Forcing it to zero
would exclude 15 + 1 at width four.

Subtraction uses two recognized additions. First add one to the
bitwise complement of y. Since that complement represents 2ʷ − 1 − y,
the first sum is −y modulo 2ʷ. Adding x produces `bvsub x y`.
Omitting the one would give x − y − 1.

## Using the conclusion safely

The [translator](../src/lower.c) collects up to 64 positive word
equalities from the query's top-level conjunction. It matches the sum
and all three pairs of the majority circuit, accepting reordered terms
and consuming each pair once. Duplicating a pair can lose information.
For x = y = 1 and c = 0, dropping the pair x AND y loses the carry.

The two slices must cover exactly the required ranges. The low bit
must be zero. If a separate name holds the shifted carry word, an
asserted equality must connect that name to the incoming carries.
A conditional premise such as `(or guard (= cin shifted))` establishes
no such link when guard is true. A missing premise, a full table or
an unrecognized shape leaves the ordinary bit circuit available.

Suppose Q is the original query and E is an existing comparison between
the circuit sum and the corresponding arithmetic result. The premises
prove Q implies E. Asking for Q AND E therefore preserves every solution.
The translator retains the original gate definitions and spends only
variables saved by simplification. The final query literal carries the
extra condition. This matters for incremental solving, where the next
query can omit a premise but still use the same comparison.

For a query that already requires the opposite of E, the SAT solver
can now find the conflict by unit propagation. The [rewrite tests](../tests/test_rewrites.py)
exercise both operands, separate carry words, reversed equations,
missing and conditional premises, wrong slices, a duplicate vote and
an incorrect two's-complement constant. The example checks model values
on both sides of a scope change. Z3 agreed on all 3,463 rewrite queries,
including 129 new ones. DRAT-trim checks the exported CNF. Validating
the word-level implication requires the independent reasoning and
source-level tests above.

## Ten new answers, four missed deadlines

The [targeted comparison](../benchmarks/retired_study.py) used one
second of wall time and 1 GiB of address space per process. Both hosts
solved all three additions and seven subtractions that previously timed
out. The log-slicing score rose from 23 to 33 of 39. In a second run
with two seconds of SAT time, the control exhausted its budget on all
ten. The candidate used **zero decisions and zero conflicts** in the
search counters. Propagation already exposed the contradiction.
All ten proofs passed DRAT-trim on both hosts.

| Study | ai01 | ai02 |
| --- | --- | --- |
| Targeted, 98 cases | [73](../benchmark_results/ripple-1-before-ai01.json) → [80](../benchmark_results/ripple-1-after-ai01.json) | [73](../benchmark_results/ripple-1-before-ai02.json) → [82](../benchmark_results/ripple-1-after-ai02.json) |
| [Independent checks](../benchmarks/retired_verify.py) | [18 models and 62 proofs](../benchmark_results/ripple-1-evidence-ai01.json) | [20 models and 62 proofs](../benchmark_results/ripple-1-evidence-ai02.json) |
| ASP, RWS and Rubik, 148 cases | [31 → 30](../benchmark_results/ripple-1-neighbors-ai01.json) | [45 → 45](../benchmark_results/ripple-1-neighbors-ai02.json) |
| External development, 512 cases | [510 matches](../benchmark_results/ripple-1-dev-ai01.json) | [510 matches](../benchmark_results/ripple-1-dev-ai02.json) |

How can ten new answers yield gains of seven and nine? Three earlier
matches missed the deadline on ai01 and one of the same three did on
ai02. Timing near one second is sensitive to load. In the overlapping
family study, a Rubik instance on ai01 finished twice in three tries
with the control and once with the candidate. All six runs were within
22 milliseconds of the cutoff.

We compared [the complete DIMACS outputs](../benchmark_results/ripple-1-dimacs.json)
for all 148 family cases plus the remaining slow case. The input
comments, variable numbers and clauses matched byte for byte. We also
alternated the builds on the three slowest previous matches, reversing
the order between rounds. Both finished under one second in all three
rounds on each host. Separate profiles gave identical decisions,
conflicts and propagations for each problem. These checks found no
repeatable loss. The table keeps the original scores.

The external suite still has two input errors. Its 188 models and 322
proofs passed independent checks. Three other known slow proof exports
on the retired sample still exceeded five seconds. Their CNF hashes
matched the earlier independently certified inputs.

## Can stronger propagation solve the five large cases?

The [search study](../benchmarks/ripple_study.py) includes all 27 SRL
and SRLI safety checks and two maximum-value identities in the retired
sample. It measures SAT CPU time separately from reading, lowering and
import. Each run has a two-second search budget and a 20-second process
deadline. Proof generation and checking run separately.

| Encoding | [ai01](../benchmark_results/ripple-1-study-ai01.json) | [ai02](../benchmark_results/ripple-1-study-ai02.json) |
| --- | ---: | ---: |
| Current candidate | 3 | 4 |
| Two additional clauses per selector gate | 3 | 3 |
| Reverse word selector order | 3 | 5 |
| Always use majority for carries and borrows | 3 | 4 |

For a selector z = ite(c, a, b), the two extra clauses say that
a = b = 1 forces z = 1 and a = b = 0 forces z = 0. This can propagate
a result before c is known. It also costs memory. Peak resident size
over the sample rose from about 613 to 710 MiB. On the largest SRLI
case on ai02, propagations increased from 50.7 million to 71.9 million
while conflicts fell from 829 to 547. Neither run finished the proof.

Reversing the branches and negating the condition gained one 16-bit
case on ai02 only. No variant solved any of the five large cases from
[lesson 22](22-memory.md). All conclusive answers in the experiment
had checked proofs. The experimental choices stay in the study driver.
These inputs have been used for development and cannot settle whether
to change the default.

## Reproduce

Use the [pinned Linux inputs](17-holdout.md#reproduce-the-study)
and run from the repository root on both hosts. First build revision
`e20bbd5` in a separate worktree or save its executable before building
the candidate in the same directory. The family and search drivers
require the same SAT backend for both executables. Use fresh output paths.

```sh
make -C logic smt
cp logic/build/release/bsat-smt logic/build/control
python3 logic/benchmarks/retired_study.py logic/build/before.json
```

With the candidate sources and the saved control in place, run

```sh
make -C logic test
make -C logic sanitize
PATH="$PWD/logic/build/bench/bin:$PATH" python3 logic/tests/test_rewrites.py logic/build/release/bsat-smt --z3
python3 logic/benchmarks/retired_study.py logic/build/after.json
python3 logic/benchmarks/retired_verify.py logic/build/after.json logic/build/evidence.json
python3 logic/benchmarks/ripple_study.py logic/build/control logic/build/before.json logic/build/study.json
python3 logic/benchmarks/ripple_compare.py logic/build/compare.json
```

The [DIMACS comparison](../benchmarks/ripple_compare.py) reads the old
translator with `git show` and links each translator with the same
remaining objects. Follow [lesson 21](21-carries.md#reproduce) for the
family and development checks. The [offline tests](../benchmarks/test_report.py)
validate the saved scores, input selection, counter comparisons and
evidence coverage.

## Try it

Take x = 1111 and y = 0001. Keep the carry links and set c[0] = 0.
What are c, d and s? What would change if you required d[3] = 0?

**Answer.** The low bit adds one and one, starting a carry that runs
through all three remaining positions. Thus c = 1110, d = 1111 and
s = 0000. Requiring d[3] = 0 would make this valid wrapping addition
impossible.

[Previous](22-memory.md) · [Contents](README.md) · [Next](24-packed.md)
