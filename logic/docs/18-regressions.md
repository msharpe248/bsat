# 18. Learning from regressions

Can removing a Boolean gate make a solver slower? In [lesson 17](17-holdout.md)
a smaller encoding made three SAT problems harder. We kept the old
results and retired the sample to development. We can now use individual
cases to guide the implementation. A new competition claim needs new
inputs.

## Take one optimization away

**Gate sharing** means reusing a wire for an operation on the same
inputs. **Folding** means using a simpler equivalent expression. For
example, the output of `and(x, true)` is just x. Removing that gate
can also eliminate opportunities to share other gates, change the
order of the remaining variables and change the SAT search.

An **ablation** reruns an experiment with one component disabled.
[The study](../benchmarks/gate_study.py) used temporary binaries and
checked each against the 256 small exhaustive cases before timing it.
We selected all three losses common to both machines and all 30
repeatable gains in PSPACE and Brummayer. A loss got three trials with
a five-second ceiling. A gain got one trial with the original one-second
ceiling. The table gives median wall times in milliseconds and the
number of gains retained. Each cell lists ai01 / ai02.

| Configuration | ASP | RWS | Rubik | Gains retained |
|---|---:|---:|---:|---:|
| Default | 677 / 636 | 460 / 385 | 910 / 824 | 0 / 0 |
| Simplify | 1784 / 1552 | 1718 / 1545 | 3188 / 2713 | 30 / 30 |
| Disable sharing | 1236 / 1064 | 878 / 761 | 4026 / 3409 | 30 / 30 |
| Disable AND folding | 960 / 829 | 965 / 870 | timeout / 4529 | 29 / 30 |
| Disable XOR folding | 1804 / 1522 | 675 / 583 | 4820 / 4077 | 24 / 24 |
| Disable conditional folding | 1998 / 1672 | 634 / 586 | 2741 / 2377 | 29 / 29 |
| Disable all gate folding | 1998 / 1750 | 472 / 384 | 495 / 446 | 23 / 23 |
| Disable folding and sharing | 667 / 625 | 428 / 384 | 989 / 832 | 23 / 23 |

On Rubik, disabling folding while keeping sharing reduced conflicts
from 98,464 to 16,135. Disabling sharing alone increased them to
119,820. Removing both restored the default's 35,120 conflicts. The
RWS scheduling case benefits from keeping the conditional gates.
On ASP, even disabling all folding left 57,279 conflicts against 16,372
by default. The effects interact. No single change here recovers all
three losses and preserves all 30 gains. Keep both solver modes available.

[ai01 gate profiles](../benchmark_results/retired-1-gates-ai01.json)
and [ai02 gate profiles](../benchmark_results/retired-1-gates-ai02.json)
include clause counts, decisions, propagations, conflicts and time.
Six workers ran concurrently, one process at a time per core. Treat
small timing differences near a deadline cautiously.

## What does an asserted name buy us?

Work modulo 16. Suppose a = x × y, p = a × z, b = z × x and q = y × b.
Can p and q differ? Substitution gives the same three factors on both
sides. With x = 7, y = 3 and z = 5, we get a = 5 and b = 3 after
truncation. Both products give 9. Every four-bit assignment works
the same way because multiplication is associative and commutative
modulo 16.

Try [named-products.smt2](../examples/named-products.smt2) at the repository root.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify --incremental logic/examples/named-products.smt2
```

The script requires distinct results. The answers are `unsat`, `sat`,
`unsat`, `sat`. After popping the equation for q, the previous numbers
with q = 0 give a counterexample. A temporary assumption restores the
equation for exactly one check.

[The translator](../src/lower.c) now collects direct equations between
a variable and a sum or product from positive top-level conjuncts.
A bounded table compares variable identities on lookup. It expands
at most 16 leaves per sum or product and keeps multiplicities. A
collision or expansion limit can cost an optimization. Cyclic equations
cannot cause unbounded expansion. The same lookup exposes distributive
identities such as x × (y + z) = x × y + x × z.

Let R be the original query and E a comparison proved by those
equations. Every model of R satisfies E, so R and R AND E have identical
models. We keep the original gates and conjoin the existing comparison
wire with the query, using only variables saved by simplification.
The incremental solver can retain the definition of this new gate.
Its value is required only for this query. Permanently asserting E
would give a wrong answer after the pop above. Collecting equations
under an OR would also be wrong because another branch might hold.

## A cheap witness before division

One 1,024-bit symbolic divider has an unsimplified estimate of
4 × 1,024² = 4,194,304 gates. Sometimes one small assignment already
settles the question. For example, assign x = y = 2. The unsigned
quotient is 1 and the remainder is 0. This witnesses `x / y ≠ x`.
It tells us nothing about whether `x / y = x` has a solution. Try y = 1.

[Source evaluation](../src/solve.c) previously tried a bounded assignment
for wide multiplication. It now also tries it for division and remainder
with operands at least 256 bits wide. It evaluates the entire reachable
query, including nested operations, and publishes a model only if the
root is true. A failed guess falls through to normal translation.
Proof requests, wire or variable limits and cancellation callbacks skip
the shortcut. The [C tests](../tests/test_logic.c) cover a hit, a miss,
model invalidation, an exhausted limit and recovery.

## The targeted comparison

The [runner](../benchmarks/retired_study.py) used the same 98 scripts
before and after the change. To the 33 cases above, we added the other
12 cases with reported resource or submission failures and all 53
Wienand and log-slicing cases. Seven cases with resource failures were
already in the gains. Each process had one second and 1 GiB of address
space. Tool order rotated. Each number below counts matching decisions.

| Family or group | Cases | Earlier simplified | New simplified | Bitwuzla on rerun |
|---|---:|---:|---:|---:|
| Earlier losses | 3 | 0 / 0 | 0 / 0 | 1 / 1 |
| Earlier gains | 30 | 30 / 30 | 30 / 30 | 11 / 11 |
| Other memory cases | 12 | 0 / 0 | 3 / 3 | 1 / 1 |
| Wienand | 14 | 3 / 3 | 13 / 13 | 13 / 13 |
| log-slicing | 39 | 0 / 0 | 0 / 0 | 9 / 11 |
| Total | 98 | 33 / 33 | 46 / 46 | 35 / 37 |

Mean PAR-2 fell from 1.3574 to 1.0915 seconds on ai01 and from 1.3581
to 1.0941 on ai02. The subset deliberately includes past BSAT gains
and the cases we worked on. Do not extrapolate its ranking to the
full collection. All 39 log-slicing cases still timed out. Several
compare a shift with an explicit network of slices and masks. Following
only sum and product definitions leaves those circuits unchanged.

| Report | ai01 | ai02 |
|---|---|---|
| Before | [Decisions](../benchmark_results/retired-1-before-ai01.json) | [Decisions](../benchmark_results/retired-1-before-ai02.json) |
| After | [Decisions](../benchmark_results/retired-1-after-ai01.json) | [Decisions](../benchmark_results/retired-1-after-ai02.json) |
| Independent checks | [Evidence](../benchmark_results/retired-1-evidence-ai01.json) | [Evidence](../benchmark_results/retired-1-evidence-ai02.json) |
| 512 development scripts | [Decisions](../benchmark_results/retired-1-dev-ai01.json), [models](../benchmark_results/retired-1-dev-models-ai01.json), [proofs](../benchmark_results/retired-1-dev-proofs-ai01.json) | [Decisions](../benchmark_results/retired-1-dev-ai02.json), [models](../benchmark_results/retired-1-dev-models-ai02.json), [proofs](../benchmark_results/retired-1-dev-proofs-ai02.json) |

## Telling a resource failure from an answer

The five-second diagnostic runs kept the 1 GiB limit. Both hosts
reproduced ten default-mode clause submission failures with `ENOMEM`,
the system's out-of-memory indicator. Nine more cases hit the translator's
allocation or representation limit. In simplified mode, three failures
reported `ENOMEM` during clause submission and three during SAT search.
The latter appear on the longer run because a one-second timeout can
expire first.

The [solver bridge](../src/solve.c) clears stale errors before the call
and inspects the indicator immediately afterwards. A successful call
remains successful. A failed call with no such evidence keeps the generic
diagnostic. The [test double](../tests/test_backend.c) checks both paths.
This improves reporting. It does not increase the memory allowance.

## Checking the answers

For each host the [verifier](../benchmarks/retired_verify.py) regenerated
all 46 simplified matches. Z3 accepted 16 fixed models and DRAT-trim
checked 30 proofs. The three *other* slow exports from lesson 17 remain
separate regression cases. All three native exports again exceeded five
seconds on each host. The driver regenerated exactly the same DIMACS
bytes as the [previously certified translations](../benchmark_results/holdout-1-independent.json).
Comparing those hashes checks for translation drift. It does not produce
a fresh native proof.

On the 512 external development scripts we retained 498 default and 510
simplified matches on each host. For the latter we checked 188 models
and 322 proofs per host. A proof checker sees clauses. The
[rewrite tests](../tests/test_rewrites.py) exercise the source-level
claim separately, dropping premises, changing repeated factors,
introducing cycles and removing assumptions. Z3 agreed on all 1,601
queries in that suite.

## Reproduce

From the repository root, read the stored data without a network connection.

```sh
python3 logic/benchmarks/test_report.py RetiredStudyTests
```

For new Linux runs, use [lesson 17's setup](17-holdout.md#reproduce-the-study)
for the inputs, pinned reference binaries and DRAT-trim source. Use
the current release build. The scripts below write fresh reports to
the build directory. The control rows in the repository used the earlier
source digest from lesson 17. Running the ablation now tests the current
translator. The source and binary digests distinguish those builds.
The measurement scripts gained output-file checks after the recorded runs.

```sh
make -C logic test
PATH="$PWD/logic/build/bench/bin:$PATH" python3 logic/tests/test_rewrites.py logic/build/release/bsat-smt --z3
python3 logic/benchmarks/gate_study.py logic/build/gates.json
python3 logic/benchmarks/retired_study.py logic/build/paired.json
python3 logic/benchmarks/retired_verify.py logic/build/paired.json logic/build/checked.json
python3 logic/benchmarks/external_run.py logic/build/dev.json --run candidate
python3 logic/benchmarks/external_models.py logic/build/dev.json logic/build/models.json
python3 logic/benchmarks/external_proofs.py logic/build/dev.json logic/build/bench/drat-trim logic/build/proofs.json
```

## Try it

Can the translator equate `x × x × y` with `x × y × y` because both
use the same variable names?

**Answer.** No. At four bits take x = 2 and y = 3. The first product
is 12 and the second is 18 modulo 16, or 2. The matcher must count
each occurrence.

[Previous](17-holdout.md) · [Contents](README.md) · [Next](19-slices.md)
