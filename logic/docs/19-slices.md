# 19. When two circuits compute the same shift

**Goal.** Learn how an asserted equation between two slices lets a
translator reuse a Boolean gate. See why a missing equation can turn an
equivalence proof into a counterexample.

## A shifter you can build by hand

Take a three-bit word `x`. For now the distance `d` is either zero or
one. To shift left by one, take the low two bits and append a zero.
To shift by zero, keep the input. The following two expressions implement
the move and the choice.

```smt2
(define-const moved (_ BitVec 3) (concat ((_ extract 1 0) x) #b0))
(define-const result (_ BitVec 3) (bvor (bvand m moved) (bvand (bvnot m) x)))
```

Each bit of `m` is a switch. A one passes the corresponding bit of
`moved` and a zero passes the original bit. This is a **multiplexer**.
With all three switches tied to the low bit of `d`, the result equals
`(bvshl x d)`. To prove that claim, assert that the results differ and
ask whether any inputs satisfy the assertions.

Run the [complete example](../examples/sliced-shift.smt2) from the repository root.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify --incremental logic/examples/sliced-shift.smt2
```

| Query | Expected reply | Reason |
| --- | --- | --- |
| Tie all switches to the distance bit | UNSAT | The two implementations agree. |
| Pop the top tie and assume x = 010 and d = 001 | SAT | The mask 011 gives 000. The native shift gives 100. |
| Assume the missing tie for one query | UNSAT | The proof applies again. |
| Check again without that assumption | SAT | The top switch is free again. |

The printed model supplies the three source variables. `get-value`
also evaluates the two results, so you can check the differing bit by eye.

## From an equation to a shared gate

Bit-blasting assigns Boolean literals to the bits of every expression.
An extraction can reuse a wire. An equality between two separate
variables usually creates a constraint between different wires. If the
translator sees the two wires as different inputs, it can build two
copies of the same multiplexer. SAT then has to rediscover the agreement.

The opt-in [translator](../src/lower.c) takes three steps.

1. Walk down from the Boolean root through conjunctions. A true conjunction
   requires both children. A disjunction, negation or conditional gives no
   such permission. Mark only the facts reached this way.
2. Translate terms in dependency order. **Emit the equality first.**
   For each asserted equality, connect corresponding bits in a table of
   representatives. Edges point toward smaller variable numbers and carry a
   sign. If `a = ¬b` and `b = ¬c`, following the two edges gives `a = c`.
   Contradictory ties stay in the formula.
3. Use known representatives in later equalities, bitwise ANDs and
   complementary masks. Both orders of the masked branches are valid.
   A match on the gate operation and all input literals can reuse the
   same output. A hash collision alone can never justify reuse.

Why is this safe? At the first substitution the asserted equation is
already encoded. Every satisfying assignment must obey it. By induction,
each later substitution depends only on earlier encoded facts. A fact
that comes too late can cost sharing, but the translation still works.
The original input wires remain available for source model replay.
Each query builds its own table. Incremental solving still checks that
the retained clause prefix is compatible.

## Larger distances and signed values

A barrel shifter has one stage for each power of two below the width.
For five bits the stages shift by 1, 2 and 4. Testing only those control
bits would misread distance 8 as zero. The translator also checks the
**whole** unsigned distance against the width. A logical shift by five
or more produces zero. For negative inputs the arithmetic right shift
complements the input, shifts logically, then complements the result.
That last complement supplies all ones at an oversized distance.

To compare two unsigned words, pad with leading zeros to the next power
of two. When the high halves differ, their order decides the answer.
Otherwise compare the low halves. Repeating this selection leaves one
bit per operand, where `x < y` means `¬x ∧ y`. For signed comparisons,
different signs settle the result immediately. Equal signs preserve
unsigned order. Matching the circuit structure makes sharing possible.

The alternative encoding requires `--simplify`, an asserted slice
equality, an OR of two bitwise ANDs and a comparison or symbolic shift.
An explicit SAT variable budget keeps the original encoding. The
expanded estimate must fit within 2,097,152 variables. The gate cache
uses at most that many entries, with up to 128 probes per lookup.
A full probe sequence evicts an entry. On the measured builds the cache
and representative table together require at most about 48 MiB.
If either allocation fails the translator tries the ordinary cache.
Both temporary tables are released before SAT imports the clauses.

## What changed in the measurements?

We repeated [lesson 18's](18-regressions.md) 98 development cases with
one second of wall time per process and a 1 GiB address-space limit.
The previous build and the new build used the same SAT library. The
table counts matches with the expected status.

| Selected cases | Previous simplified, both hosts | New simplified, both hosts | Bitwuzla in the new runs, ai01 / ai02 |
| --- | ---: | ---: | ---: |
| Shifts (16) | 0 | 16 | 10 / 11 |
| Signed and unsigned comparisons (7) | 0 | 7 | 0 / 0 |
| Other log-slicing arithmetic (16) | 0 | 0 | 0 / 0 |
| Remaining development cases (59) | 46 | 46 | 26 / 26 |
| All 98 | 46 | 69 | 36 / 37 |

The slowest new match took 0.654 s on ai01 and 0.987 s on ai02.
The latter leaves little margin. The largest peak resident set among
the new matches was about 478 MiB. These are selected development
problems. They give no estimate of competition rank. The three earlier
regressions still time out in simplified mode.

| Host | Paired runs | Model and proof checks | 512-script development checks |
| --- | --- | --- | --- |
| ai01 | [Before](../benchmark_results/slices-1-before-ai01.json) · [After](../benchmark_results/slices-1-after-ai01.json) | [Evidence](../benchmark_results/slices-1-evidence-ai01.json) | [Results](../benchmark_results/slices-1-dev-ai01.json) · [Models](../benchmark_results/slices-1-dev-models-ai01.json) · [Proofs](../benchmark_results/slices-1-dev-proofs-ai01.json) |
| ai02 | [Before](../benchmark_results/slices-1-before-ai02.json) · [After](../benchmark_results/slices-1-after-ai02.json) | [Evidence](../benchmark_results/slices-1-evidence-ai02.json) | [Results](../benchmark_results/slices-1-dev-ai02.json) · [Models](../benchmark_results/slices-1-dev-models-ai02.json) · [Proofs](../benchmark_results/slices-1-dev-proofs-ai02.json) |

On each host Z3 accepted 16 models and DRAT-trim verified 53 proofs.
The three separate slow exports again exceeded five seconds. Their
DIMACS hashes still matched the earlier independently certified inputs.
The larger suite retained 498 default and 510 simplified matches, with
188 checked models and 322 checked proofs in simplified mode.

Proof checking starts at the generated clauses. To test the translation
itself, the [rewrite suite](../tests/test_rewrites.py) enumerates all
input pairs at widths one through four and selected distances at width
five. For each pair it requires the expected values to be possible and
any deviation to be impossible. Z3 agreed on all 2,746 queries across
the complete suite. The [C test](../tests/test_logic.c) also checks
that the equivalent shifters reduce to a false final unit in DIMACS.

## Reproduce

Run the stored-report checks offline with
`python3 logic/benchmarks/test_report.py RetiredStudyTests`.
For a new Linux run use [the setup and commands from lesson 18](18-regressions.md#reproduce)
with fresh output paths. The paired controls use lesson 18's final
source digest. The new build's digest begins with `9d898930`.

## Try it

At width five, why does a distance of six need a check even though
three control bits can represent six?

**Answer.** Six is representable but already discards every bit.
The unsigned test `6 < 5` is false. The logical result is zero and
the arithmetic right shift of a negative word gives `11111`.

[Previous](18-regressions.md) · [Contents](README.md) · [Next](20-memory.md)
