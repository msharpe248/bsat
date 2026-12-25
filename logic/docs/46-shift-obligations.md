# 46. How can we check a result when the reference solver times out?

A shift instruction and a loop are supposed to produce the same
register and leave the same observable memory. Suppose a solver
can prove that the loop computes a shift when given the right input.
What if the load before the loop reads the wrong value?

Start with the [eight-bit example](../examples/split-shift.smt2)
from [lesson 31](31-shift-sweeps.md).

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/split-shift.smt2
```

The answers are `unsat`, `sat`, `unsat`. The middle question changes
the answer only at address 245 and shift count one. For x = 130 the
[logical right shift](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
by one gives 65. Inverting all eight bits gives 190. Testing only
address 244 or only count zero would miss the error.

## Divide a proof at the loop boundaries

A **proof obligation** is a claim that must hold for a larger argument
to work. To prove that assumptions A imply a claim C, ask a solver
whether A and the negation of C can both be true. An UNSAT answer
rules out every counterexample under A. A timeout leaves the claim open.

The [checker](../benchmarks/check_shift_parts.py) uses the four original
256-bit and 512-bit SMT-LIB programs from the [earlier retries](31-shift-sweeps.md).
They implement a logical right shift with a count read from a register
(SRL) or supplied directly (SRLI). Each source defines a sequence of
named expressions. The checker cuts the sequence just before and after
the loop, then asks Bitwuzla to check these claims.

1. **Input and control.** The value loaded into the loop equals the
   instruction input. The masked count k is at most 31. The two loop
   constants are zero and one. For width w, the external Boolean
   controlling step i is true precisely when k ≥ w − i, numbering
   steps from zero. This checks the actual control expressions in
   the program. For example, at width 256 and k = 2 only the last
   two controls are true.
2. **Completion.** The Boolean used by the final state checks to
   signal successful completion is true under the original assumptions.
3. **Address coverage.** The stack address is the modular negation of
   one of 0, 4, 8, …, 124. The initial attempt stopped at 112.
   Bitwuzla found a permitted offset of 116 in the immediate form.
   The checker now requires a proof that the expanded list covers
   all possible addresses. Extra unreachable addresses are harmless.
4. **Loop result.** For each k from 0 to 31, keep the original loop
   definitions and fix the controls proved in step 1. Give the loop
   a completely arbitrary input word. Ask whether its output can
   differ from `(bvlshr input k)`. Every answer must be UNSAT.
5. **Final state.** Replace the completion flag by true and the
   accumulator by the instruction result. Retain the original final
   assertions and try every address from step 3. The shift count
   stays symbolic in these queries.

Any counterexample to the full program has a count and address
covered by these checks. Its loop output agrees with the instruction
by steps 1 and 4. Its completion flag is true by step 2. The same
assignment would therefore satisfy one of the last 32 queries.
All of them were UNSAT. The proof needs 32 count checks and 32
address checks per program, avoiding a product of the two domains.

## Evidence and limitations

| Program | Initial checks | Count checks | Address checks | Inverted output |
|---|---:|---:|---:|---|
| SRL 256 | 3 UNSAT | 32 UNSAT | 32 UNSAT | SAT |
| SRLI 256 | 3 UNSAT | 32 UNSAT | 32 UNSAT | SAT |
| SRL 512 | 3 UNSAT | 32 UNSAT | 32 UNSAT | SAT |
| SRLI 512 | 3 UNSAT | 32 UNSAT | 32 UNSAT | SAT |

For the negative control, the checker complements the last loop
output at count zero. Bitwuzla found the intended disagreement in
all four variants.

The fifth pending query ended immediately after the 512-bit SRL
accumulator. The checker verifies the digest of this cut and checks
that the only extra assertions are a tautology and the disagreement
ruled out by the input and loop checks. It follows from those same
obligations.

This gives independent source-level confirmation of all five
results. The original single-query timeouts remain in the historical
reports. The argument relies on the pinned SMT-LIB sources, the
Python code that checks the cuts and generates the subqueries,
Bitwuzla's answers and the composition argument above. It uses
no BSAT gate translation. The checker recognizes these particular
flat definitions. A changed program needs a new review of the cuts.

## Reproduce

With the cached inputs and [pinned macOS reference tools](35-timed-models.md),
run from the repository root with a fresh output path.

```sh
python3 logic/benchmarks/check_shift_parts.py logic/build/shift-check.json
python3 logic/benchmarks/test_report.py
```

Each solver call has a 30-second wall limit. The [saved report](../benchmark_results/border-1-shifts.json)
records the source and query digests, replies and elapsed times.
The [offline tests](../benchmarks/test_border.py) check the selection,
coverage, solver identity and results. Repeating this procedure
measures the cost of the separate checks. The results do not enter
the one-second performance scores.

## Try it

Could we remove the input equality in step 1 and still use the
loop proof to replace its output?

**Answer.** No. If the instruction receives 130 but the loop loads
128, both implementations can compute a correct shift by one and
still disagree. Their outputs are 65 and 64.

[Previous](45-counter-pairs.md) · [Contents](README.md) · [Next](47-watched-register.md)
