# 42. How wide should the divider be?

Suppose a program reads two signed four-bit integers, widens them to
eight bits and divides. Can we do the expensive part with a four-bit
circuit? Try −8 divided by −1.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/widened-division.smt2
```

The [example](../examples/widened-division.smt2) prints `unsat`, then
`sat`. In the first check we ask if the quotient can differ from 8.
The bit pattern 1000 represents −8 at four signed bits. Widening
copies the sign bit, giving 11111000. Dividing by −1 produces
00001000. Doing **signed** division at four bits first would produce
1000, which widens to 11111000. That gives the wrong sign.

## Keep the magnitude and restore the sign

A magnitude is the absolute value stored as an unsigned integer.
The [term builder](../src/terms.c) implements signed division with
unsigned magnitudes and negates the quotient if the operand signs
differ. The signed remainder takes its sign from the dividend.

In the [translator](../src/lower.c), `magnitude_width` recognizes
a choice between a word's negation and the word itself, controlled
by that word's sign bit. If the high wires repeat bit k−1, the signed
value is between −2^(k−1) and 2^(k−1)−1. Its magnitude fits in k
unsigned bits, including the endpoint 2^(k−1). We must keep bit k−1.
For −8 this bit is the only one set in its magnitude.

The unsigned divider consumes one dividend bit per step. It shifts
that bit into the remainder, subtracts the divisor when possible and
sets the corresponding quotient bit on success. If both inputs have
a common prefix of zeros, the dividend prefix there is zero. The
remainder stays zero. The quotient bits there are one exactly when
the divisor is zero. One shared zero test restores all those bits.
This works alongside the [smaller remainder circuit](../examples/narrow-division.smt2)
when the divisor is narrower still. The packed output keeps its full
width for the caller.

The second query shows why we need the zero test. The
[SMT-LIB bit-vector rules](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
give all ones for unsigned division by zero. Negating eight ones
gives 1, so signed −8 divided by zero gives 1 and its remainder is
−8. Zero-extending a four-bit quotient of 1111 before negating would
give −15 instead.

Finding the common prefix costs a linear scan. When both operands
shrink from 32 to 8 bits, the main subtraction grid falls from
32 × 32 to 8 × 8. The full formula also includes sign handling,
comparisons and the surrounding program.

## What else can a loop tell SAT?

Arithmetic right shift copies the sign bit into the vacated positions.
For example, shifting 1001 by one gives 1100. Logical right shift
would give 0100. A loop can compute the sign separately by clearing
the high bit of x and subtracting the result from x. Call the
difference d. The expression `(ite (= d #x00) d #x80)` means
“if d equals zero, return d, otherwise return 128.” In its true arm
d is necessarily zero. Using the constant there avoids rebuilding
the subtraction just to copy that value. The equality still has to
be checked.

The [shift sweeps](31-shift-sweeps.md) can now compare an arithmetic
right shift with such a loop. They try each count in a proved small
range and keep facts common to all surviving cases. A fact can be
useful even when the sweep cannot prove the entire query false.
For example, every permitted count might make a check pass while the
shifted value varies. The translator can give SAT a **unit clause**,
a clause asserting just one literal, for each fixed gate. These facts
depend on the current assertions. BSAT skips the extra units for
incremental solving because a later pop could remove a bound.
The final scan costs at most one visit and one extra clause per
variable. The sweep limits from lesson 31 still apply.

The [tests](../tests/test_loop_rules.py) enumerate all operand pairs
at one through four bits and sample eight-bit boundaries. They also
combine both divider reductions, change the sign test, introduce a
shift error for a single count and value, and remove a count bound.
Z3 agreed on all 26,552 rewrite queries and 128 large-network queries.

## Evidence from the two Linux hosts

The [profiles](../benchmarks/word_study.py) of the previous build
showed over a second of SAT solving on all four targets. The BMC
cases unroll a greatest-common-divisor loop, promoting eight-bit
inputs to 32 bits for each remainder. The OISC programs compare a
shift instruction with an unrolled implementation.

Each build ran twice per case per host, alternating order. The limit
was one second of wall time and 1 GiB per run. SAT answers included
a complete valuation. The last column spans all four new runs per
case, including parsing and translation.

| Case | Clauses before | Clauses after | New wall time |
|---|---:|---:|---:|
| SRAI 16 | 76,847 | 76,050 | 29–34 ms |
| SRAI 20 | 97,849 | 95,615 | 36–41 ms |
| gcd_1, 17 steps | 286,128 | 23,549 | 139–146 ms |
| gcd_1, 21 steps | 353,074 | 28,902 | 176–186 ms |

Both hosts went from zero to eight matches in eight target trials.
Peak resident memory for the 21-step input fell from about 106 MiB
to 13 MiB. Among 88 neighbors the scores went from 148 to 172 of
176 on ai01 and 148 to 170 on ai02. Eleven more inputs passed both
trials on both machines. SRAI 128 passed both trials on ai01 only.

DRAT-trim verified all four target proofs and 72 and 71 distinct
neighbor proofs on the respective hosts. A proof checks the
translated clauses. To check the translation separately, we compared
complete DIMACS output on 138 inputs. [Bitwuzla](../benchmarks/check_loops.py)
confirmed UNSAT directly on all 18 changed BMC and OISC sources.
Two PicoRV32 inputs from the earlier release sample also changed.
Bitwuzla and both BSAT builds confirmed the first. All three timed
out at 30 seconds on the register check, `pcregs-unrolled`. Separate
60-second Z3 and cvc5 retries also timed out. Later work verified
the [five logical shifts](46-shift-obligations.md) and the
[register check](47-watched-register.md) by splitting each query.

## Full development comparison

Each solver ran once per input on the retired 1,024-case sample.
PAR-2 charges two seconds for a miss and averages over all cases.

| Host | Simplified BSAT | Bitwuzla | BSAT PAR-2 | Bitwuzla PAR-2 |
|---|---:|---:|---:|---:|
| ai01 | 629 | 501 | 0.850 s | 1.096 s |
| ai02 | 640 | 521 | 0.828 s | 1.063 s |

Both hosts kept all 120 previous targets and solved the four new
ones. Excluding these 124, the counts were 505 versus 441 and 516
versus 458. Relative to lesson 41, BSAT gained 16 and lost one on
ai01. It gained 17 and lost none on ai02. The one loss was
`ext_con_024_064_0512`. A blocked queens case also lost one paired
trial on ai01. Both translations were unchanged. In [isolated
repeats](../benchmarks/gate_repeat.py), both builds solved both
inputs six times on each host. SRAI 128 went from zero matches to
six and five respectively. The original scores stand.

On the separate 512-case regression suite, both hosts retained 188
checked models and 322 verified proofs. The same two sort errors
remain. The [release criteria](36-release-check.md) require a fresh
sample. Simplification remains opt-in.

### Four remaining shared misses

Bitwuzla alone matched four cases on both hosts. In a separate
two-second SAT profile, the Buchwald multiplication comparison
exhausted the budget on both hosts. Sine took 0.99–1.08 seconds of
solving, VS3 took 1.13–1.14 and FFT took 1.31–1.46. In separate
runs allowing ten seconds for complete SAT output, VS3 finished
in 0.97–1.00 seconds and FFT in 1.28–1.38 seconds. Z3 checked each
model in under 16 ms. These timings come from distinct processes.
Subtracting them would give an unreliable estimate of output cost.

## Reproduce the checks

Run `make -C logic test` for the [offline report checks](../benchmarks/test_loops.py)
and solver tests. The [reports](../benchmark_results/) use the prefix
`loops-1-`. Start at the repository root with the [previous
lesson's caches](41-control-bits.md) on each Linux host. The control
builder checks the earlier solver's source digest.

```sh
make -C logic smt
d="$PWD/logic/build/lesson42"
mkdir "$d"
python3 logic/benchmarks/scan_control.py --loops "$d/before"
cp -R logic/benchmarks "$d/before/logic/"
ln -s "$PWD/logic/build/bench" "$d/before/logic/build/bench"
ln -s "$PWD/logic/benchmark_results" "$d/before/logic/benchmark_results"
python3 "$d/before/logic/benchmarks/word_study.py" "$d/profile.json" --loops
for group in focus neighbors others
do
  python3 logic/benchmarks/word_study.py "$d/$group.json" --control "$d/before" --loops --group "$group"
done
python3 logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 logic/benchmarks/external_run.py "$d/dev.json" --run candidate --cpu 2
python3 logic/benchmarks/external_models.py "$d/dev.json" "$d/models.json" --cpu 2
python3 logic/benchmarks/external_proofs.py "$d/dev.json" logic/build/bench/drat-trim "$d/proofs.json"
python3 logic/benchmarks/gate_repeat.py --loops "$d/before" "$d/repeat.json"
python3 logic/benchmarks/word_study.py "$d/residual.json" --residual
```

On macOS with the [pinned references](35-timed-models.md), repeat
the build and control creation and run the translation checks.

```sh
python3 logic/benchmarks/word_compare.py --loops "$d/before" "$d/dimacs.json"
python3 logic/benchmarks/check_loops.py "$d/before" "$d/dimacs.json" "$d/source.json"
python3 logic/benchmarks/mask_witnesses.py
```

## Try it

Widen the four-bit value 0111 to eight bits. What are the signed
quotient and remainder when the divisor is zero?

**Answer.** The dividend is positive, so the quotient stays 11111111
(−1). The remainder is 00000111 (7).

[Previous](41-control-bits.md) · [Contents](README.md) · [Next](43-guarded-products.md)
