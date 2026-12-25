# 33. How many bits does a remainder need?

Suppose we divide an eight-bit dividend by a three-bit divisor.
Can we keep just three bits of remainder as we work through the
dividend? Try the [example](../examples/narrow-division.smt2).

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/narrow-division.smt2
```

Expect `unsat`, `unsat`, `sat`, `unsat`. The first two queries check
ordinary unsigned division. The last two expose a special rule for
division by zero.

## A discarded bit changes the answer

For a positive divisor b, the previous remainder r satisfies 0 ≤ r < b.
Bring down the next bit d to form t = 2r + d. If t ≥ b, write a one
in the quotient and keep t − b. Otherwise write a zero and keep t.
Since t < 2b, the new remainder is again below b.

Take 13 divided by 7. After reading binary 110 we have remainder 6.
Bringing down the last one gives 1101. Dropping the high bit leaves
101, or 5. A comparison of 5 with 7 would write a zero. The correct
quotient bit is one and the remainder is 6.

If b fits in k bits, the high bit of t alone suffices to settle this
case. A set high bit implies t ≥ 2^k > b. Otherwise the ordinary
k-bit subtraction tells us whether t ≥ b through its no-borrow output.
Either way the low k bits of a successful subtraction are exact because
the result is smaller than b.

The [SMT-LIB bit-vector rules](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
define `bvudiv` by zero as all ones and `bvurem` by zero as the original
dividend. Each trial subtraction of zero succeeds. The low bits remain
correct but the high bits must be restored from the dividend. For
example, 13 modulo zero must be 13. Returning 5 would be wrong.

## Why this appears in floating-point programs

The scripts use fixed-size bit-vectors to encode floating-point
calculations. A significand holds the significant digits of a number.
A circuit can append zeros to a significand before division to leave
room for fractional digits. In `div3.c.10`, each of ten divisions
appends 27 zeros to a 24-bit dividend. The other operand gets 27
**leading** zeros. Both words have width 51, but the latter still
fits in 24 bits. The quotient keeps all 51 bits.

The [translator](../src/lower.c) recognizes high zero wires. For an
n-bit dividend it needs n rounds of k-bit subtraction and selection,
plus a zero test and the high remainder outputs. The work scales as
n × k. The original bound of 4n² gates still covers the shortened
circuit. Even charging a gate per high-bit test per round, k gates for
the zero test and n − k gates for restoration gives at most 4nk + 2n
when k < n.

A related product pattern has two operands padded to twice their
original width. We use the first operand to select the partial rows.
For the carry from adding three bits, a majority gate is true when two
or more inputs are true. Two agreeing inputs determine the output
even if the third is unknown. This can improve propagation at the cost
of extra clauses. See the [carry lesson](21-carries.md).

Both changes are opt-in. A variable shift, an ordering comparison and
at least two products or divisions identify candidates. These conditions
guide performance choices. The arithmetic rule still requires the
actual zero wires. For fresh decisions with at least 65,536 clauses and
three or more shortened divisions or padded products, the
[solver](../src/solve.c) uses the backend configuration that skips
full-database inprocessing. Proof generation keeps its certificate
configuration. This work adds no native floating-point sort or rounding
mode to the frontend.

## Measure construction separately

The [clause profiler](../benchmarks/float_costs.py) builds temporary
instrumented translators. It charges each clause to the first operation
that emits it. Shared gates are counted once. The [nine profiles](../benchmark_results/float-1-costs.json)
show why fewer clauses alone cannot predict performance.

| Script | Operation | Earlier clauses for operation | New clauses for operation | Earlier total | New total |
| --- | --- | ---: | ---: | ---: | ---: |
| div3.c.10 | Division | 309,630 | 215,660 | 381,864 | 287,804 |
| div2.c.20 | Division | 619,260 | 431,320 | 762,424 | 574,304 |
| square.2.0.i | Multiplication | 49,665 | 56,001 | 144,473 | 150,809 |
| sine.3.0.i | Division | 17,480 | 3,858 | 148,037 | 140,480 |

A separate uninstrumented `--cnf-stats` process measures CPU time
through construction, including startup and parsing. The backend
reports its own CPU time during a second process with a two-second SAT
limit. The following entries sum those times over nine scripts. Earlier
timeouts contribute the time spent before cancellation. These are
capped observations. They give no estimate of how long the unfinished
searches would have taken.

| Host | Earlier construction | New construction | Earlier SAT | New SAT |
| --- | ---: | ---: | ---: | ---: |
| ai01 | 0.105 s | 0.097 s | 16.170 s | 6.025 s |
| ai02 | 0.117 s | 0.107 s | 14.701 s | 5.210 s |

All nine finished within the new SAT budget. Seven finished in each
host's separate one-second wall run. Both missed `sine.3.0.i` and
`sine.5.0.i`. A profile that finishes near the deadline can change
sides in a separate run.

## Keep the losses in view

An [initial ai01 run](../benchmark_results/float-1-candidate-ai01.json)
and [ai02 run](../benchmark_results/float-1-candidate-ai02.json)
skipped full inprocessing after even one eligible operation on a large
circuit. Both lost `e3.c`, a circuit with two wide products. Keeping
full inprocessing for isolated operations and pairs recovered it in
0.53 and 0.43 seconds. The [final ai01](../benchmark_results/float-1-final-ai01.json)
and [ai02](../benchmark_results/float-1-final-ai02.json) paired runs
used the lesson 32 build as the control. The one-second allowance
includes startup, parsing, construction, submission and solving.

| Family | ai01 control | ai01 new | ai02 control | ai02 new |
| --- | ---: | ---: | ---: | ---: |
| Nine selected misses | 0 | 7 | 0 | 7 |
| All 118 float scripts, including the nine | 27 | 39 | 33 | 42 |
| Eight integer root scripts | 6 | 6 | 6 | 6 |

Eleven gains repeated on both hosts. ai01 also gained `mult2.c.10`
and kept all previous matches. ai02 lost `newton.7.1.i` and
`newton.8.1.i`. These results cover a subset of the retired sample.
Do not add the differences to a historical 1,024-case score.

We also revisited the four [lesson 32](32-weighted-columns.md) score
changes with identical SAT inputs. Six alternating pairs per case
compared lessons 31 and 32, separately from the new solver. Both
builds solved Sudoku and `newton.7.1.i` six times per host. The queens
case finished six times per build on ai01 and zero times on ai02.
The random logic program finished once on ai01 with lesson 32 and
otherwise timed out. None reproduced a consistent advantage for one
build across the two machines.

The [ai01 checks](../benchmark_results/float-1-checks-ai01.json) and
[ai02 checks](../benchmark_results/float-1-checks-ai02.json) cover
every distinct candidate success including longer profiles. Z3 checked
37 and 38 complete models. DRAT-trim checked 10 and 12 proofs of the
exported clauses. The model checker now preserves semicolons inside
quoted symbols. A proof of the clauses still assumes sound translation.
The [arithmetic tests](../tests/test_scaled.py) compare against Python
integers, including all four-bit input pairs, zero divisors, a 66-bit
dividend and a 33-bit divisor. The example and generated cases add
2,240 queries, also checked with Z3.

## Reproduce

From the repository root, use the [pinned setup](17-holdout.md#reproduce-the-study)
on Linux with the cached scripts, Z3 and DRAT-trim source. Choose fresh
output paths. The control builder applies a [reverse patch](../benchmarks/columns_control.patch)
to a private copy and checks the previous source digest before compiling.
The [pilot patch](../benchmarks/float_pilot.patch) records the change
from the final solver back to the initial inprocessing policy.

```sh
make -C logic test
make -C logic sanitize
d=logic/build
python3 logic/benchmarks/scan_control.py --float "$d/lesson32"
python3 logic/benchmarks/scan_control.py --columns "$d/lesson31"
python3 logic/benchmarks/float_costs.py "$d/lesson32" "$d/costs.json"
python3 logic/benchmarks/float_study.py "$d/sample.json"
python3 logic/benchmarks/float_study.py "$d/sample.json" --run "$d/lesson31/logic/build/release/bsat-smt" "$d/lesson32/logic/build/release/bsat-smt" "$d/float.json"
python3 logic/benchmarks/float_verify.py "$d/sample.json" "$d/float.json" "$d/verified.json"
```

## Try it

A four-bit divisor is 13. The previous remainder is 10 and the
incoming bit is zero. Which bit forces the subtraction? What
remainder is stored?

**Answer.** The shifted value is 20, binary 10100. The fifth bit is
set. The low four bits give 4 − 13 modulo 16, which is 7. The full
calculation gives the same remainder.

[Previous](32-weighted-columns.md) · [Contents](README.md) · [Next](34-guarded-models.md)
