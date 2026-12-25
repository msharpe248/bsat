# 37. Can two places share a bit?

Suppose two four-bit words describe resources in use. A set bit marks
an occupied resource. If x is 0101, which resources can y use?
The [first example](../examples/disjoint.smt2) requires every position
to be occupied by exactly one of the two words.

```smt2
(assert (= (bvand x y) #x0))
(assert (= x #x5))
(assert (= (bvor x y) #xf))
```

The [fixed-size word operations](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
`bvand` and `bvor` take the AND and OR of corresponding bits.
The first assertion forbids overlap. The last forbids gaps. Together
they force y to be 1010. Dropping the last assertion would also allow
0000, 0010 and 1000.

## Write down the forbidden pair

For each position i the only forbidden pair is xᵢ = yᵢ = 1.
The Boolean clause (¬xᵢ ∨ ¬yᵢ) excludes exactly that row of the truth
table. Joining all four clauses enforces the entire zero intersection.
We can therefore give every use of the intersection a constant zero
wire once these clauses are present. The [translator](../src/lower.c)
needs no gate variables for the intersection or its comparison to zero.

There is an important condition. The equality has to be required by
the query. In the example after `pop` the disjunction allows equal
masks. At x = y = 0001 the equality to zero is false but the
disjunction holds. Emitting a permanent exclusion would lose this
model. BSAT marks only required conjuncts, accepts either order of the
equality, checks the entire zero literal and limits this rule to two
variable operands. It skips the rule for incremental contexts, where
the next query can remove a premise, and for the alias and word
reduction paths. The shortcut lives behind `--simplify`.

## Try one available bit

In the Bouvier inputs each place has to use at least one bit from a
specified low part of its word. Certain pairs of places must have
disjoint masks. Think of places as vertices and exclusions as edges.
A choice of one bit per vertex gives a **graph coloring** if neighbors
choose different bits. Bit positions are the colors.

The [model builder](../src/solve.c) tries the lowest unused position in
term order. Each intersection is linked to its later endpoint, which
can inspect choices already made for earlier neighbors. The trial is
bounded to a small vocabulary, words up to 256 bits and a root term ID
below 262,144. For v variables, e intersections and width w, choosing
bits takes O(e + vw) time, plus graph traversal and evaluation. Each
intersection needs one link in an existing term slot.

A choice is only a proposal. It can violate an extraction constraint
or treat an intersection as an exclusion when the actual query needs
overlap. BSAT evaluates all reachable terms, accepts only a true source
root and discards the attempt on failure. A failed proposal cannot
produce UNSAT. Proof requests still go through the SAT encoding.

Run both examples from the repository root.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/disjoint.smt2
logic/build/release/bsat-smt --simplify logic/examples/mask-model.smt2
```

The [second example](../examples/mask-model.smt2) builds the path
a — b — c — d using two-bit words in declaration order a, d, b, c.
Before joining the two ends, the greedy choices are 01, 01, 10, 10.
After adding the middle edge, c cannot use either bit under those
choices. Search can instead assign a = c = 01 and b = d = 10.
Closing the triangle a — b — c — a makes two positions insufficient.
Expect SAT, SAT, UNSAT, SAT across the four queries.

## What changed on Linux?

We retired [the second holdout](36-release-check.md) before using its
results to design these changes. On each host the [paired study](../benchmarks/disjoint_study.py)
gave every Bouvier case two one-second trials per build with order
reversed on the second pass. Each comparison rebuilt the frozen control.
The following counts are for **distinct inputs**. Both trials agreed on
each host.

| Simplified build | SAT / 10 | UNSAT / 10 | Peak RSS on ai01 / ai02 (MiB) |
|---|---:|---:|---:|
| Frozen control in the first comparison | 0 | 0 | 829 / 829 |
| Direct clauses | 1 | 1 | 578 / 578 |
| Direct clauses and model proposals | 10 | 1 | 125 / 125 |

The direct encoding reduced the total across 20 translations from
47,547,546 variables and 141,958,092 clauses to 423,796 variables
and 24,148,717 clauses. The [ai01](../benchmark_results/disjoint-1-ai01.json)
and [ai02](../benchmark_results/disjoint-1-ai02.json) runs recovered
`g26` and `a01`. Neither revised configuration recorded a memory failure.

With model proposals, [ai01](../benchmark_results/mask-1-ai01.json)
and [ai02](../benchmark_results/mask-1-ai02.json) solved all ten SAT
inputs twice. The slowest SAT trial finished in 0.152 seconds or less.
Z3 accepted all 40 timed valuations. DRAT-trim checked the proof for
`a01` on both machines. The other nine UNSAT cases still timed out.
Clause counts come from a separate translation run. The model shortcut
can avoid building that CNF during an ordinary solve.

Outside Bouvier the remaining 21 inputs kept the same CNF variable and
clause counts. The two builds each matched 8 of 42 trials on
[ai01](../benchmark_results/other-1-ai01.json). On
[ai02](../benchmark_results/other-1-ai02.json) the new build matched
9 against 8. The extra match came on just one pass of the variable
`picorv32` case. Treat it as timing variation. These measurements cannot
replace a fresh release comparison.

## Reproduce

The [rewrite tests](../tests/test_rewrites.py) exercise all small mask
pairs, both equality orders, optional premises, shared terms, a nonzero
high limb and a 65-vertex clique. The [report tests](../benchmarks/test_timed.py)
check the paired evidence. Run `make -C logic test` and `make -C logic sanitize`
locally. For Linux, use the prepared caches and proof checker source
from [lesson 35](35-timed-models.md). The [control builder](../benchmarks/scan_control.py)
restores the earlier builds in new directories and checks the frozen
source digests. Run the three stages sequentially on each host.

```sh
make -C logic smt
d="$PWD/logic/build/lesson37"
mkdir "$d"
python3 logic/benchmarks/scan_control.py --holdout2 "$d/base"
python3 logic/benchmarks/scan_control.py --disjoint "$d/binary"
cp -R logic/benchmarks "$d/binary/logic/"
ln -s "$PWD/logic/build/bench" "$d/binary/logic/build/bench"
python3 "$d/binary/logic/benchmarks/disjoint_study.py" "$d/base" "$d/disjoint.json"
python3 logic/benchmarks/disjoint_study.py "$d/base" "$d/mask.json"
python3 logic/benchmarks/disjoint_study.py "$d/base" "$d/other.json" --other
```

## Try it

If the triangle has three-bit masks and each vertex needs any nonzero
mask, is it satisfiable? Does it stay satisfiable if each mask must
have a set bit in the low two positions?

**Answer.** The assignment 001, 010, 100 solves the first problem.
The second forces three pairwise disjoint nonempty choices among only
two positions. The extra high bit cannot satisfy a low-bit requirement.

[Previous](36-release-check.md) · [Contents](README.md) · [Next](38-mask-bound.md)
