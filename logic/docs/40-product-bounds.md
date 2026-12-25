# 40. How much of a product can be nonzero?

Can two four-bit unsigned inputs have a product whose five highest
bits agree if bit 1 of x and bit 2 of y are both set? Try the
[example](../examples/product-bound.smt2).

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/product-bound.smt2
```

The [SMT-LIB bit-vector operators](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
multiply at the width of their operands. `((_ zero_extend 4) x)`
prepends four zero bits, so the eight-bit product p is exact. Bits
are numbered from zero at the right. The two required bits mean
x ≥ 2 and y ≥ 4, hence p ≥ 8.

| Bits 7 through 3 of p | Possible values | Why this fails |
|---|---|---|
| 00000 | 0 through 7 | The required bits already contribute 8. |
| 11111 | 248 through 255 | The largest possible product is 15 × 15 = 225. |

The first query is UNSAT. The second query drops just the comparison
with bit 7. Now x = 10 and y = 12 work. Their product, 120, is
01111000 in binary. Bits 6 through 3 agree. Ignoring a missing
comparison would reject this valid assignment.

## Two ways to shrink a multiplier

**Start with the inputs.** If only p low bits of x and q low bits of
y can be nonzero, their unsigned product is less than 2^(p+q).
No higher column can carry a one. The [translator](../src/lower.c)
can stop building columns at that boundary and skip rows selected
by a known zero. This works even if the full product is truncated by
the output width.

Some inputs express a mandatory condition C as a one-bit vector
`(ite C #b1 #b0)`, conjoin such vectors with `bvand`, then require
the result to differ from zero. A one-bit vector has only two values.
The translator can follow that exact path to C. It never infers C
from an optional disjunct or a reversed conversion. For a required
zero high slice it emits a negative unit clause for each fixed input
bit before substituting false. The original input identifiers remain
available for model and DIMACS mapping. Query-dependent units are
disabled in incremental solving, where a pop could remove a premise.

**Start with the output.** For n-bit unsigned operands the full 2n-bit
product is at most (2^n − 1)². If its high n+1 bits agree, all ones
would give at least 2^(2n) − 2^(n−1), greater than that maximum.
So the product is less than 2^(n−1). This yields two consequences.

1. For each i + j ≥ n−1, x[i] and y[j] cannot both be one. The
   translator adds the binary clause ¬x[i] OR ¬y[j].
2. Either a factor is zero, or each factor is itself below 2^(n−1).
   In either case the signed product of the same input bit patterns
   fits in n signed bits. Sign extension copies the high bit. In an
   (n+1)-bit product of the sign-extended inputs, bits n and n−1
   must agree. Two binary clauses express that equivalence.

The second rule checks the actual signed input wires, including the
extra sign bits. A similar-looking multiplication with a different
extension does not qualify. The pass tracks one product per query,
checks every distinct required position and limits n to 256. At most
n(n+1)/2 exclusions and two equivalence clauses are added. When both
products match, [solver setup](../src/solve.c) can use the lighter
SAT configuration because the binary clauses already connect the
inputs. Proof export still uses the certificate configuration.

## What does an interval minimum have to do with this?

Two other slow cases ask whether different programs for computing
extrema agree. An unsigned interval [a,b] contains every integer
from a through b. [Lesson 28](28-interval-scans.md) covered maxima.
Here we need the minimum of x AND y and the minimum of x XOR y
for two nonempty intervals X and Y.

Complementing each bit of an unsigned word reverses order. Thus
~[a,b] is [~b,~a]. By De Morgan's law the minimum AND is the
complement of the maximum OR on the complemented intervals. The
ascending scan starts at the low endpoints. At a shared zero it
tries to raise a bit and clear the suffix without passing the upper
bound. When either trial succeeds the AND suffix is all zero, so
it stops. This is exactly the complemented maximum OR scan.

For minimum XOR, scan downwards from the most significant position,
starting at the lower endpoints. At a differing bit, try to raise
the zero to one and clear its suffix. A successful trial removes the
current difference. A failed one means the difference is forced for
that prefix. If both bits are zero and both intervals can reach one,
the zero halves already overlap at their largest suffix. Keeping
both zeros therefore still permits equality. Once a prefix is chosen,
the current endpoints are the least feasible values with that prefix.
Repeating the argument on the remaining bits gives the minimum.

### Why two directional minima combine

Let P be the minimum of x AND ~y, and Q the minimum of ~x AND y.
Then the minimum XOR is P OR Q. To see why, split both intervals by
the high bit and reason inductively on their suffixes. At zero bits
all results are zero.

* If each interval stays in one half, all high bits are fixed. Apply
  the identity to the suffixes. The two fixed directional bits give
  the XOR high bit.
* If both cross the midpoint, the intervals intersect, so all three
  minima are zero.
* Suppose X crosses and Y stays low. Minimum XOR and minimum P must
  use the low part of X. This part contains all suffixes from its
  lower bound to all ones. Choose a pair attaining P and replace x
  by x OR y. It stays in that interval, keeps x AND ~y unchanged,
  and makes ~x AND y zero. Hence Q is zero and the minimum XOR is P.
  No smaller XOR is possible because it contains the first directional
  part for every pair.
* If Y stays high instead, use the high part of X, with suffixes from
  zero through its upper bound. Starting from a pair attaining Q,
  replace x by x AND y. Now P is zero and minimum XOR is Q.
  Exchanging X and Y covers the remaining cases.

The implementation checks the full scan, including the bit guards,
trial words, stopping conditions and interval endpoints. It adds the
equality only under the two comparisons establishing nonempty ranges.
A missing comparison, failed gate lookup or unrecognized step leaves
the original SAT problem in place.

## Evidence

The [product tests](../tests/test_product_bounds.py) vary each high
comparison, the sign extension and the polarity of the conversion to
a one-bit word. The [interval tests](../tests/test_extrema.py) enumerate
every pair of three-bit intervals against an integer oracle and check
the directional identity up through four bits. Mutating a guard, a
stopping condition or an endpoint turns valid identities into useful
counterexamples. The full suite has 24,446 rewrite queries plus 128
large networks. Z3 agreed on both sets.

The five focus cases were Brummayer inputs from the retired sample
where Bitwuzla alone matched on both hosts in [lesson 39](39-word-choices.md).
All five were UNSAT. At a two-second search budget the old build
ran out of time on both interval cases and the 96-bit product on
both hosts. The 512-bit products took about a second end to end
despite zero decisions and zero conflicts. Each had nearly two
million clauses to import and process.

The first attempt still missed the 96-bit case once on ai01. The
final run includes the lighter SAT setup for the bounded product.
Each build ran twice per input with alternating order, a one-second
wall limit, a 1 GiB address-space limit and timed SAT model output.

| Group | ai01 before | ai01 after | ai02 before | ai02 after |
|---|---:|---:|---:|---:|
| Five focus cases | 3/10 | 10/10 | 2/10 | 10/10 |
| Other 61 Brummayer inputs | 100/122 | 106/122 | 100/122 | 106/122 |
| Other 14 shared misses | 0/28 | 0/28 | 2/28 | 2/28 |

The 96-bit case took 88–102 ms, the two interval cases about 2–3 ms
and the 512-bit cases 11–15 ms. Both hosts gained the same three
neighbors, two 896-bit products and a 64-bit interval comparison.
DRAT-trim verified all five focus proofs and 27 neighboring proofs
per host. A proof checks the generated clauses. The arguments and
independent tests above address the translation from the source.

Comparing complete DIMACS output found changes on the five focus
cases and 18 neighbors. All 14 other shared misses and all 41 cases
from the second evaluation retained identical translations. The ten
mask certificates still passed their independent source check.

## Wider checks

These are development scores on the same 1,024 retired inputs. PAR-2
charges twice the deadline for each miss and averages over all inputs.

| Host | Simplified BSAT | Bitwuzla | BSAT PAR-2 | Bitwuzla PAR-2 |
|---|---:|---:|---:|---:|
| ai01 | 605 | 501 | 0.890 s | 1.096 s |
| ai02 | 616 | 521 | 0.870 s | 1.063 s |

Both hosts kept the previous 109 targets and solved the five focus
inputs. Outside those 114, the counts were 491 versus 450 on ai01
and 502 versus 468 on ai02. Bitwuzla alone matched 13 inputs on both
hosts. A fresh evaluation is still needed before changing the default.

Compared with the preceding wide run, BSAT gained eleven matches and
lost one on ai01, and gained nine with no losses on ai02. The ai01
loss was `ext_con_024_064_0512`. In the isolated follow-up both builds
matched six of six times on each host. They produced identical CNF
and proof files, verified independently with DRAT-trim. Timing near
the deadline can move a case in either direction. The table retains
the original timeout.

On the separate 512-case sample each host again verified 188 models
and 322 proofs. Two existing sort errors remain.

## Reproduce the checks

Run `make -C logic test` for the [offline checks](../benchmarks/test_overflow.py).
The [archived reports](../benchmark_results/) use the prefix
`overflow-1-`. The pilot describes the intermediate build before the
SAT configuration change. To compare the final build to lesson 39,
use the caches from [lesson 39](39-word-choices.md) and a fresh
directory on each Linux host. The full DIMACS comparison can run
separately. It streams some translations with over 100 million clauses.

```sh
make -C logic smt
d="$PWD/logic/build/lesson40"
mkdir "$d"
python3 logic/benchmarks/scan_control.py --overflow "$d/before"
cp -R logic/benchmarks "$d/before/logic/"
ln -s "$PWD/logic/build/bench" "$d/before/logic/build/bench"
ln -s "$PWD/logic/benchmark_results" "$d/before/logic/benchmark_results"
python3 "$d/before/logic/benchmarks/word_study.py" "$d/profile.json" --overflow
for group in focus neighbors others
do
  python3 logic/benchmarks/word_study.py "$d/$group.json" --control "$d/before" --overflow --group "$group"
done
python3 logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 logic/benchmarks/external_run.py "$d/dev.json" --run candidate --cpu 2
python3 logic/benchmarks/external_models.py "$d/dev.json" "$d/models.json" --cpu 2
python3 logic/benchmarks/external_proofs.py "$d/dev.json" logic/build/bench/drat-trim "$d/proofs.json"
python3 logic/benchmarks/mask_repeat.py --overflow "$d/before" "$d/repeat.json"
python3 logic/benchmarks/word_compare.py --overflow "$d/before" "$d/dimacs.json"
python3 logic/benchmarks/mask_witnesses.py
```

## Try it

Can a three-bit unsigned product with all four high bits equal have
both factors greater than one? Use six bits for the full product.

**Answer.** No. The high bits must all be zero, so the product is
less than four. Two factors greater than one give at least 2 × 2 = 4.

[Previous](39-word-choices.md) · [Next](41-control-bits.md) · [Contents](README.md) · [Roadmap](../PLAN.md)
