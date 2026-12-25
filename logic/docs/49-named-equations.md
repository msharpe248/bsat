# 49. When can a solver reuse the value of a name?

A program can name every intermediate result. After translating the
program, the solver might have thousands of assertions like
`(assert (= copy (bvadd x #x1)))`. Can we read the sum directly
wherever we later see `copy`?

Run the [four-bit example](../examples/named-values.smt2) first.

```sh
make -C logic -j4 smt
logic/build/release/bsat-smt --simplify logic/examples/named-values.smt2
```

The first answer is UNSAT. With x = 1 the sum is 2. The flag says
the sum is larger than x, so the implication requires 2 to equal 3.
The second answer is SAT. With x = 15 the four-bit sum wraps to 0,
the flag is clear and the implication imposes no restriction on the sum.

The first two equalities are required in every model. The equality
inside the implication is conditional. Treating all three as assignments
would lose the second model. The example illustrates the reasoning.
The performance rule below targets much larger circuits.

## What the SAT solver needs

For two bits a and b we can express equality with two clauses.

```text
(¬a ∨ b) ∧ (a ∨ ¬b)
```

The first rules out a = 1 and b = 0. The second rules out a = 0
and b = 1. Repeat for every pair of corresponding bits. A 32-bit
equality needs at most 64 binary clauses this way. If we first build
32 exclusive-or gates and combine the comparisons with 31 AND gates,
the corresponding cost before simplification is 32 × 4 + 31 × 3 = 221
clauses. That circuit also computes a Boolean answer for the equality.
When the root requires equality, its answer is already known.

The [translator](../src/lower.c) marks equalities reached through
the top-level conjunction. It emits the clauses before using true
as the equality result. If the left side is a variable, subsequent
operations can read the already computed wires of the right side.
The pattern `(= (= flag #b1) predicate)` works too. A one-bit word
equals one exactly when its bit is true. This reasoning does not
identify a wider word with a Boolean.

Each step preserves the original solutions. Earlier bindings hold
by their clauses. The next equality therefore compares the same
values as in the source. Its clauses enforce exactly that comparison,
so the next binding is valid too. If x has already been bound to y,
a second assertion x = z still imposes y = z. The implementation
stores a reference to computed wires. It never recursively expands
a cycle. In particular x = x + 1 remains impossible.

Original input wires stay available for DIMACS export and model
replay. An incremental query may later pop the assertion, so the
translator keeps these permanent clauses out of retained prefixes.
A difference already folded to a comparison can lack operand wires.
It continues through the existing subtraction rule.

## Separate preprocessing from translation

[Lesson 48](48-third-evaluation.md) found a promising configuration
that supports reuse of learned clauses. A fresh process handles
each input. Any difference here must come from the configuration's
other effects. We built a [private control](../benchmarks/calysto_ablation.py)
that can skip individual SAT passes. Each trial included printing
the requested values. Z3 checked the returned models separately.

| Change to the old solver | [ai01](../benchmark_results/calysto-1-ablation-ai01.json) / 20 | [ai02](../benchmark_results/calysto-1-ablation-ai02.json) / 20 |
|---|---:|---:|
| No change | 11 | 11 |
| Skip the early assignment attempts | 10 | 10 |
| Skip automatic congruence checking | 11 | 13 |
| Skip symmetry breaking | 11 | 11 |
| Skip clique processing and its associated pass | 11 | 11 |
| Skip initial inprocessing | 12 | 12 |
| Force the reuse configuration | 18 | 16 |
| Reuse with VSIDS only | 17 | 17 |
| Reuse without learned clause shrinking | 17 | 17 |

No single omission reproduced the full gain. On ai01 one easy case
with fixed divisors rose from 58 to 142 ms under forced reuse.
These are single trials. They guide experiments and cannot isolate
all interactions between passes.

The resulting policy applies only to fresh simplified queries already
using word reductions, outside the top-bit path analysis. It requires
at least 64 asserted equations and two divider circuits of width 32 or
more. The [SAT bridge](../src/solve.c) selects the reuse configuration
for these networks at 65,536 clauses or more when at least two wide
dividers have a symbolic divisor. Other existing search rules still
apply. The thresholds are performance choices. Proof generation
continues to use the certificate configuration.

## Measure the result

The [scope check](../benchmark_results/calysto-1-scope.json) found
all 20 Calysto queries eligible. Their combined clause count fell
from 24,017,456 to 14,798,691, a 38.4% reduction. The largest went
from 2,595,982 clauses to 1,545,402. All 20 used fewer variables and
clauses. The other 22 queries in this sample and all 1,024 and 41
queries in the previous two samples missed the trigger. So did all
27 development queries and 510 external queries. Two external files
produced identical diagnostics in both builds before reaching the rule.

The [comparison](../benchmarks/calysto_pair.py) ran all 42 inputs
three times with a one-second deadline and a different solver going
first each round. The baseline and candidate both use `--simplify`.
The [timing rules](35-timed-models.md) include model output. Mean
PAR-2 charges two seconds per miss. RSS is the maximum per process.

| Host | Solver | Matches / 126 | PAR-2 (s) | RSS (MiB) |
|---|---|---:|---:|---:|
| [ai01](../benchmark_results/calysto-1-paired-ai01.json) | Previous BSAT | 102 | 0.4867 | 347.6 |
| ai01 | Updated BSAT | 126 | 0.1102 | 208.8 |
| ai01 | Bitwuzla | 126 | 0.0592 | 146.0 |
| [ai02](../benchmark_results/calysto-1-paired-ai02.json) | Previous BSAT | 99 | 0.5276 | 347.6 |
| ai02 | Updated BSAT | 121 | 0.1715 | 208.4 |
| ai02 | Bitwuzla | 126 | 0.0585 | 145.9 |

All 127 updated BSAT SAT assignments passed Z3 replay. Each host
verified 20 distinct UNSAT proofs with drat-trim. The five remaining
timeouts on ai02 came from two satisfiable eventlogadm queries.
Bitwuzla still has a substantial time and memory advantage here.

On the older 1,024 queries simplified BSAT retained the same 641
matches on [ai01](../benchmark_results/calysto-1-wide-ai01.json)
and 650 on [ai02](../benchmark_results/calysto-1-wide-ai02.json),
including all 130 tracked inputs. Bitwuzla solved 502 and 521.
Both datasets have been used in development. The original release
evaluation stands and simplification remains opt-in.

## Reproduce

The [offline tests](../benchmarks/test_calysto.py) check the saved
reports. The [circuit tests](../tests/test_equations.py) exercise the
63-to-64 threshold, repeated definitions, division by zero, pushed
constraints and all 32 assignments to a small cyclic network. The
[backend test](../tests/test_backend.c) checks which configuration
is selected.

```sh
make -C logic -j4 test
make -C logic -j4 sanitize
```

For the measurements, prepare the caches from [lesson 48](48-third-evaluation.md).
Use the [lesson 50 control](50-input-order.md#reproduce) with the scripts
and cache attached to restore the solver from this lesson.
The control builder applies the reverse patch to a new copy and checks
the frozen source digest. Run the scope check on macOS.

```sh
d=$(mktemp -d)
python3 logic/benchmarks/scan_control.py --calysto "$d/base"
python3 logic/benchmarks/calysto_scope.py "$d/base" "$d/scope.json"
```

On each Linux host, build the candidate, create a fresh control as
above, and use the following commands. The copy lets the private
experiment use the old sources with the same benchmark scripts.
The link shares only the local benchmark cache.

```sh
make -C logic -j4 smt
cp -R logic/benchmarks "$d/base/logic/"
ln -s "$PWD/logic/build/bench" "$d/base/logic/build/bench"
python3 "$d/base/logic/benchmarks/calysto_ablation.py" "$d/ablation.json"
python3 logic/benchmarks/calysto_pair.py "$d/base" "$d/paired.json"
python3 logic/benchmarks/timed_pair.py "$d/wide.json" --run
```

## Try it

Could we use the same two clauses per bit to implement
`(assert (or (= a b) (= a c)))` by emitting them for both equalities?

**Answer.** No. That would force all three values to agree. For
a = b = 0 and c = 1 the original assertion holds. The extra clauses
would rule it out.

[Previous](48-third-evaluation.md) · [Contents](README.md) · [Next](50-input-order.md)
