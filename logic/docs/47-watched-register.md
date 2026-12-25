# 47. Can we check one register at a time?

A processor writes a byte to a register. We watch one register and
compare the actual byte with the expected byte. Can an error hide
if we check every register except the last one?

Try the [four-register example](../examples/watched-register.smt2).

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/watched-register.smt2
```

A two-bit address names a register. An eight-bit word holds a byte.
The Boolean `write` enables a write. In [SMT-LIB](https://smt-lib.org/theories-Core.shtml),
`(ite condition x y)` selects x when the condition holds and y
otherwise. The first check returns `unsat`. The two expressions
agree regardless of whether we check the enable or the address first.

The second check returns `sat`. Choose watched = dest = 3, old = 0,
data = 1 and write = true. The faulty circuit keeps the old value.
Testing registers 0, 1 and 2 would never reveal this difference.

## The outstanding processor check

[Lesson 42](42-widened-loops.md) changed the translation of
`picorv32-pcregs-unrolled-nomem.smt2`. This [archived case](../benchmarks/holdout-2.json)
represents a bounded sequence of processor steps. The final assertion
asks for a violation of at least one of three conditional comparisons.
Two of them compare a read address with the same symbolic five-bit
index, `|UNROLL#21592|`. All three checks stay in the query.

The [source checker](../benchmarks/check_pcregs.py) removes the
expected status, keeps every original assertion and adds one equality
fixing the index. It runs 32 queries for the 32 possible values.
If the original formula had a model, its index would have a value j.
That same model would satisfy the query for j. BSAT with simplification
and Bitwuzla each answered UNSAT in every case. The slowest individual
queries took 2.985 and 4.978 seconds respectively on macOS with three
concurrent workers. Each call had a 30-second limit.

A conditional check can succeed just because the enable is always
false. To test for that possibility the checker fixes the index to
one and complements one of the compared words at a time. Each of
the three faulty circuits admits a counterexample. Z3 accepted all
3,436 input assignments together for each trace. These controls show
that every comparison can matter.

## Isolate the translation change

The source contains 19 instances of the following pattern, with
an eight-bit control word x.

```smt2
(ite (= x #x80) x y)
```

The [simplifier](../src/lower.c) can put the constant `#x80` in
the true arm. The equality proves x has that value whenever that
arm is selected. The false arm and the test remain unchanged.
Substituting the constant for x in the test itself would make it
always true. For x = 0 and y = 1 that would incorrectly return 128.

The [certificate script](../benchmarks/certify_pcregs.py) builds a
private copy of the translator with just this rule disabled.
Its complete DIMACS output reproduces the earlier digest from
lesson 41. The current build reproduces the digest from lesson 42.
This isolates the observed change while the two source-level solvers
check the original problem independently.

## Cover the SAT formula too

The translation has 296,112 variables and 935,916 clauses. The source
index is declaration 3,263. Its DIMACS map starts at variable 276,398
and runs through 276,402, least significant bit first. Keep the
original clause body byte for byte and append five unit clauses per
case. A unit clause forces one Boolean literal. For index one, the
additional clauses are

```text
276398 0
-276399 0
-276400 0
-276401 0
-276402 0
```

BSAT generated a binary DRAT proof for each of the 32 cases.
The independent drat-trim checker accepted every proof and rejected
a deliberately invalid proof. Every possible Boolean assignment
to these five distinct variables occurs exactly once. Even a mistaken
interpretation of a variable name could not leave part of the Boolean
formula unchecked. Correct source interpretation is a separate
question, addressed by the source checks above.

The [source report](../benchmark_results/register-1-source.json) and
[proof report](../benchmark_results/register-1-proofs.json) store
digests, outcomes and timings. The 1.22 GB of proof streams were
checked in temporary directories and discarded. The
[offline tests](../benchmarks/test_pcregs.py) check coverage,
provenance and accounting. To repeat proof checking, regenerate the
proofs. The result applies to this bounded query. Its original
single-call timeout stays in the benchmark record.

## Reproduce

Use the [second sample](36-release-check.md), pinned macOS reference
solvers and the checked drat-trim C source in the benchmark cache.
Run from the repository root, choosing fresh report paths.

```sh
make -C logic -j4 smt
make -C competition/c -j4 MODE=regproof OPTFLAGS='-O3 -DNDEBUG' TARGET=../../logic/build/bsat-regproof all
python3 logic/benchmarks/check_pcregs.py logic/build/register-source.json
python3 logic/benchmarks/certify_pcregs.py logic/build/bsat-regproof logic/build/register-proofs.json
python3 logic/benchmarks/test_report.py
```

## Try it

Could one replace all 32 cases by just two, fixing only the low
bit to zero or one?

**Answer.** Yes. Each assignment belongs to one of those cases.
The other four bits remain symbolic, so each solver call may be
harder. Fixing all five bits to either 00000 or 00001 instead
would miss 30 values.

[Previous](46-shift-obligations.md) · [Contents](README.md) · [Next](48-third-evaluation.md)
