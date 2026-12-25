# 26. Rounding up and finding bitwise extrema

**Goal.** Explain when a sequence of bit operations can be replaced by
a smaller circuit and when a conclusion needs an explicit guard.

## How many shifts do we need?

To round 5 up to a power of two, subtract one, copy the highest one
down into every lower position, then add one. Subtracting first keeps
an exact power of two unchanged. The [four-bit example](../examples/round-up.smt2)
uses bitwise OR (`bvor`) and logical right shift (`bvlshr`), which
supplies zeros on the left. Each shift uses the previous row's word.

| Step | x = 5 | x = 9 |
| --- | --- | --- |
| Input | 0101 | 1001 |
| Subtract one | 0100 | 1000 |
| OR with a copy shifted right by one | 0110 | 1100 |
| OR with a copy shifted right by two | 0111 | 1111 |
| Add one | 1000 | 0000 |

The [fixed-size word rules](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
keep only four result bits. The mathematical answer 16 wraps to zero.
Zero input also produces zero. The example first asks if the rounded
word can contain two or more ones. The answer is UNSAT. The next two
queries give the columns above.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/round-up.smt2
logic/build/release/bsat-smt --simplify logic/examples/interval.smt2
```

Number the bits from zero at the right. Suppose bit i currently holds
the OR of original bits i through i + s, clipped at the top. Initially
s is zero. A shift by d brings in a second range starting at i + d.
When 1 ≤ d ≤ s + 1 the ranges meet or overlap. Their OR covers all
bits through i + s + d. Repeated inputs make no difference because
p OR p equals p. The same reasoning works for AND (`bvand`).

A gap breaks this argument. Start at 0100 and use distances 1 and 3.
The result is 0110. The bottom position never saw the original bit
at position two. It would be wrong to conclude that the next increment
can set at most one bit.

The [translator](../src/lower.c) checks the signed SAT wire at *every*
shifted position. Padding must equal the top bit or the identity of
the operation, zero for OR and one for AND. In particular, zero padding
is unsafe for AND. A failed check falls back to ordinary gates. A
successful check takes linear time in the word width. The covered
distance shares storage with the numeric bound used for other operators.

Once a range extends to the top, later matching stages can reuse that
bit. A newly complete range needs just the original bit and its
neighbor's completed range. For an OR fill or the complement of an
AND fill, the complete word consists of high zeros followed by low
ones. Incrementing it sets exactly the first zero, if any. Bit zero
is the complement of the old low bit. Higher output bit i equals
old bit i − 1 AND the complement of old bit i. Testing this result
against a power of two needs one wire. Comparing against zero still
requires checking all positions.

## Which pair maximizes AND?

Let x be an unsigned integer in [a,b] and y in [c,d]. We want the
largest possible value of x AND y. For x in [1,2] and y in [1,1],
the two upper endpoints give 10 AND 01 = 00. Lowering x to 01 gives
01 AND 01 = 01. A smaller operand can give a larger result.

The [two-bit example](../examples/interval.smt2) starts u and v at
b and d. It processes positions from high to low. At a differing bit,
try clearing the one and setting every lower bit of that operand to
one. Accept the trial if it stays above or at its lower bound. At
equal bits leave both words alone. The result is u AND v.

**Why is this optimal?** Until the first accepted change, every pair
with the best possible AND prefix must have the same individual
prefixes as the upper endpoints. To see this, consider the next bit.

* Two ones allow a one in the result. Obtaining it requires both ones.
* Two zeros cannot be raised while keeping the earlier prefixes,
  because both numbers are already at their upper endpoints.
* At a mismatch the zero is forced. The trial is the largest possible
  value with the other bit cleared and the earlier prefix unchanged.
  If it falls below the lower bound, the one is forced too.

At the first accepted change, the current AND bit stays zero. The
changed operand now has all ones below it. The other operand remains
at its upper endpoint, so its entire remaining suffix is attainable
as the AND. No pair with those earlier prefixes can do better. Any
later change can only clear a bit opposite a zero on this same side,
leaving the AND unchanged. If there is never a change, the prefix
argument covers the entire word.

Complementing a fixed-width unsigned word reverses its order. It maps
[a,b] to [~b,~a]. By De Morgan's law the complement of x OR y equals
~x AND ~y. This gives the dual algorithm for minimum OR, starting at
the lower endpoints and trying to set a zero and clear lower bits.

## What exactly may the solver conclude?

The translator walks both state words backwards through the choices
(`ite`). It checks every mismatch signal, the untouched prefix, cleared
or set bit, low fill, direction of each unsigned less-than comparison
(`bvult`), consistent limits and fallback branches. At most eight
candidate pairs are examined. One complete scan of both sequences
takes quadratic work in the width, proportional to the bits in the
unrolled steps. A missing gate or a missing bound can prevent a match.

The resulting implication uses all four bounds. For maximum AND it is

```text
(a ≤ x AND x ≤ b AND c ≤ y AND y ≤ d)  implies  (x & y) ≤ (u & v)
```

The original comparison remains available outside this implication.
The last query in the example removes y ≤ d. Now x = y = 10 gives
10 AND 10 = 10, beating the old maximum 01. Replacing the comparison
everywhere by false would lose that valid model.

The [rewrite tests](../tests/test_rewrites.py) check fills at widths
one through six, including gaps, wrong padding, altered wires and
wraparound. They enumerate all 1,296 pairs of nonempty three-bit
intervals for each objective, computing the optimum directly from
the allowed pairs. They also change guards, limits, fills and bound
polarity, and omit each premise in turn. Z3 agreed on all 8,232
rewrite queries on each Linux host.

DRAT-trim verifies the generated SAT instance. In the two large interval
queries, the added implication directly contradicts the request for
a better feasible pair. The proofs therefore rely on the translator
having recognized a valid recurrence. The argument and independent
small-word tests above address that separate obligation. A mechanically
checked translation remains open.

## What changed in the measurements?

At a one-second wall limit, the [paired development study](../benchmarks/retired_study.py)
rose from 89 to 92 matches out of 98 on both hosts. All 89 earlier
matches survived. Times include parsing, translation and solving.

| New result | Clauses before → after | ai01 seconds | ai02 seconds |
| --- | ---: | ---: | ---: |
| Maximum AND, 256 bits | 930,298 → 930,298 | 0.051 | 0.065 |
| Minimum OR, 256 bits | 930,298 → 930,298 | 0.053 | 0.063 |
| Next power of two, 512 bits | 1,193,708 → 45,481 | 0.399 | 0.409 |

The two interval checks keep the original gates. The final query
folds to false and needs zero SAT decisions. The rounding program
uses every distance from one to 511. Its ranges already cover the
word after distance 32, since 1 + 2 + … + 32 = 528.

The [separate study](../benchmarks/extrema_study.py) gave SAT search
two CPU seconds and kept the 1 GiB address-space cap. On seven word
programs the score rose from one to six, including minimum OR at 64
and 128 bits. The combined maximum-AND and minimum-OR check stayed
open. Both builds timed out on the separate Wienand control.

On the 29 shift and extrema cases the control and candidate both
solved six. A temporary build simplified the stopping condition
`h OR (g AND NOT h)` to `h OR g` and reused h when h already included
g as a disjunct. That removed three clauses on each of 27 inputs.
It lost SRLI 20 on both hosts and SRL 12 on ai01. No large shift
finished. The experiment stays in the driver. In separate five-second
profiles all six former memory failures stayed within the 1 GiB cap.
The highest peak resident size was 629,604 KiB on ai01 and 627,600
KiB on ai02.

| Saved results | ai01 | ai02 |
| --- | --- | --- |
| Targeted | [Before](../benchmark_results/extrema-1-before-ai01.json), [after](../benchmark_results/extrema-1-after-ai01.json), [checks](../benchmark_results/extrema-1-evidence-ai01.json) | [Before](../benchmark_results/extrema-1-before-ai02.json), [after](../benchmark_results/extrema-1-after-ai02.json), [checks](../benchmark_results/extrema-1-evidence-ai02.json) |
| Word and guard study | [23 proofs](../benchmark_results/extrema-1-study-ai01.json) | [24 proofs](../benchmark_results/extrema-1-study-ai02.json) |
| Three families | [55 → 55](../benchmark_results/extrema-1-neighbors-ai01.json), [proof retry](../benchmark_results/extrema-1-retry-ai01.json), [reruns](../benchmark_results/extrema-1-recheck-ai01.json) | [62 → 61](../benchmark_results/extrema-1-neighbors-ai02.json), [proof retry](../benchmark_results/extrema-1-retry-ai02.json), [reruns](../benchmark_results/extrema-1-recheck-ai02.json) |
| External development | [510 of 512](../benchmark_results/extrema-1-dev-ai01.json) | [510 of 512](../benchmark_results/extrema-1-dev-ai02.json) |

Each host produced 20 checked models and 72 checked proofs on the
targeted set. Two external input errors and the three separate slow
native proof exports remain open. The [DIMACS comparison](../benchmark_results/extrema-1-dimacs.json)
found 128 identical translations out of 149. The 20 scheduling
problems and the smaller rounding problem changed. The one lost
family match on ai02 was a different problem, a weighted dominating
set with identical DIMACS. In [alternating reruns](../benchmarks/recheck_neighbors.py)
both builds solved it in all three one-second trials on each host.
All longer profiles recorded 20,204 conflicts and 6,871,571
propagations. Z3 checked both models on each host. Keep the original
timing loss in the record. These are development measurements.

## Reproduce

Save the [lesson 25](25-top-bit.md#reproduce) executable as
`logic/build/control` and produce a fresh `logic/build/before.json`
with it. Use the paired commands in [lesson 23](23-ripple.md#reproduce),
substituting the following experiment for the ripple study.

```sh
python3 logic/benchmarks/extrema_study.py logic/build/control logic/build/before.json logic/build/study.json
```

After the [family measurements](21-carries.md#reproduce), copy both
hosts' neighbor reports into the same directory on each machine. Run
the following with fresh outputs and the local control executable.

```sh
python3 logic/benchmarks/recheck_neighbors.py logic/build/control logic/build/recheck.json logic/build/neighbors-ai0[12].json
python3 logic/benchmarks/test_report.py
```

The last command checks the archived results offline.

## Try it

What is the maximum AND of x in [6,8] and y in [2,5]? What if the
lower bound on x moves up to 8?

**Answer.** The upper endpoints are 1000 and 0101. Clearing the top
bit of x gives 0111, which is feasible. The maximum is 0101, or 5.
With x fixed at 1000 every permitted y has a zero top bit, so the
maximum falls to zero.

[Previous](25-top-bit.md) · [Contents](README.md) · [Next](27-comparison.md)
