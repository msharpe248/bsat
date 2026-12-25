# 43. When can we follow a wire?

A small processor routes a value into a multiplier. One circuit computes
`x × y`, the other computes `y × routed`. Can they disagree? The answer
depends on what selected the input called `routed`.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify --profile logic/examples/guarded-product.smt2
```

The [example](../examples/guarded-product.smt2) prints `unsat` then
`sat`. A four-bit tag selects the source. The next tag is the current
tag plus one. A **guard** is the condition on the left of an implication.
Here the guard says the next tag is zero. Only then must the route
carry x.

| Tag | Next tag | Source | Required route | Can the products differ? |
|---|---|---|---|---|
| 15 | 0 | x | x | No |
| 0 | 1 | y | Unconstrained | Yes |

The [bit-vector rules](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
make addition wrap modulo 16. For the first row, the route must carry
x and multiplication commutes. The second row gives a counterexample
to following an inactive route. Set x and y to 1 and the routed word
to 0. One product is 1 and the other is 0. Replacing the routed word
with x unconditionally would remove this witness.

## Propagating a definition

The [translator](../src/lower.c) already evaluates small circuits in a
private table of Boolean gates. A wire can stand for a constant, an
unknown input bit or the result of another gate. When both products
use the same operand wires, the [previous symbolic
method](41-control-bits.md) can share the corresponding product bits.
How do we get the same wires when the two operands have different names?

1. Evaluate the query once with a separate set of wires for every input.
2. Look for a word equality required by the query. Follow a required
   implication only when its guard has simplified to true. If one side
   is a variable, copy the other side's wires into its place.
3. Keep those bindings and evaluate the gates again. One pass can
   establish the tag. The next can establish the next tag and another
   can establish which route carries x.
4. If the root becomes false, there is no model. If nothing changes or
   the pass budget runs out, let SAT solve the original translation.

Why is this sound even when definitions refer to each other? Fix any
model of the original query. Every required equality must hold in that
model. If each symbolic wire has the right value before a copy, it
still has that value afterwards. Evaluating gates preserves the same
property. By induction the model would make the new root true. A
constant false root therefore rules out every original model. A cycle
can prevent progress, but it cannot justify assuming equality. For
example, x = y + 1 and y = x − 1 are consistent at every width.

The pass uses the existing limits of 4,096 terms, 65,536 estimated
variables and 65,536 word bits. It adds at most eight reevaluations
when a required implication guards an equality and there are no
narrow inputs to enumerate. Cases with control-bit enumeration retain
their earlier budget. Each reevaluation visits the reachable circuit
and scans the required equations. The private gate table keeps its
size and reuses earlier gate identifiers. All substitutions expire
with the query.

## Check the original problem

The Buchwald input compares the high and low halves of a product
computed through different instruction sequences. The previous solver
exhausted two seconds of SAT search on both hosts. The new solver
finished all four one-second trials in about 4–5 ms each, including
translation. DRAT-trim checked the two exported proofs, one per host.
These proofs establish that the translated clauses are inconsistent.
They cannot establish that the translator followed the right guards.

For that reason the [source check](../benchmarks/check_routes.py)
also runs Bitwuzla on the original SMT-LIB program. It returned
`unsat`. We then inverted one guard at a time on the low product,
high product and load routes. In a fourth variant we added one to the
low product. BSAT found a counterexample for each variant. Z3 replayed
each with all 38 input values fixed. The [small tests](../tests/test_routes.py)
vary the order of an equality, enumerate tag and multiplier pairs,
exercise cycles and remove premises with pop.

## Carry choices

Two more programs spend most of their time searching a perfectly
well-defined circuit. A [majority gate](21-carries.md) can propagate
a carry when any two inputs agree. A selector reuses the parity bit
already computed for the sum and usually needs fewer clauses. Both
compute the same carry.

* The FFT programs sum the costs of many choices. Use majority carries
  for compact networks of choices with at least 16 additions of two
  zero-extended words, no multiplication or division and an estimate
  of at most 8,192 SAT variables.
* The VS3 synthesis program has many short products nested inside
  larger ones. With at least 256 nested multiplications, no choices
  and no variable shifts, use majority carries when the right operand
  is not itself a multiplication. For fresh decisions the [solver
  bridge](../src/solve.c) also skips full-database inprocessing, the
  backend's more expensive formula transformations. Proof requests
  retain the certificate configuration.

These cutoffs are empirical. The tests check both sides of the count
thresholds against integer arithmetic. Z3 agreed with the full suite of
27,153 rewrite queries and 128 large networks.

The first trial changed carry selection more broadly. It recovered
the floating-point sine target but lost two related sine cases on
both hosts and a larger FFT case on ai01. The second trial narrowed
the FFT policy and still missed VS3 in every run. The final build
restored the earlier sine translation and limited the extra product
carries. Of 189 complete SAT formulas compared, nine VS3, four FFT
and one Buchwald case changed. The 41 cases in the older release
sample all retained their original translations.

## Measurements

We ran both builds twice per input, alternating their order. The limit
was one second of wall time and 1 GiB per trial. The clock included
printing the SAT model. Z3 checked the emitted values separately.

| Target | ai01 before | ai01 after | ai02 before | ai02 after |
|---|---:|---:|---:|---:|
| Buchwald multiplication | 0/2 | 2/2 | 0/2 | 2/2 |
| FFT 256 | 0/2 | 2/2 | 0/2 | 2/2 |
| VS3 S1 | 0/2 | 2/2 | 0/2 | 2/2 |
| Sine 3 | 0/2 | 0/2 | 1/2 | 1/2 |

Among 144 neighbors, both builds matched 108 of 288 trials on ai01.
The scores on ai02 were 114 and 115. Every change of outcome on
these neighbors involved byte-identical SAT formulas. DRAT-trim
verified the nine and eleven distinct UNSAT neighbor results on
the respective hosts.

The full development pass used six cores to run separate inputs
concurrently. Each solver ran once per input. PAR-2 averages wall
times with two seconds charged for each timeout.

| Host | Simplified BSAT | Bitwuzla | BSAT PAR-2 | Bitwuzla PAR-2 |
|---|---:|---:|---:|---:|
| ai01 | 631 | 501 | 0.847 s | 1.096 s |
| ai02 | 641 | 520 | 0.825 s | 1.064 s |

Both hosts kept all 124 earlier targets and gained Buchwald and FFT.
Outside the 124 previous targets and the four selected for this
study, the counts were 505 versus 437 and 515 versus 453. The two
shared misses were VS3 and sine. Compared with the previous full
pass, ai01 also regained `ext_con_024_064_0512` and lost
`gryzzles.33.lp`. The single loss on ai02 was
`rand_100_400_1159666138_1.lp`.

In [isolated repeats](../benchmarks/gate_repeat.py) the new build
solved VS3, sine and both lost cases six times each on each host.
The old build missed one VS3 trial on ai01 and solved the rest.
The different conditions matter. Counting the isolated answers in
the full score would hide the timeouts under load.

The separate 512-case regression suite retained 188 checked models
and 322 verified proofs per host. The same two sort errors remain.
The [release test](36-release-check.md) still needs fresh project
groups. These development runs do not justify a default change.

## Reproduction

Run `make -C logic test` for the solver and [offline report
checks](../benchmarks/test_residual.py). The archived [reports](../benchmark_results/)
use the prefix `residual-1-`. The files labeled `pilot`,
`pilot-neighbors` and `second` describe the discarded builds.
The [earlier profiles](42-widened-loops.md) use the prefix
`loops-1-residual-`.

With the previous lesson's caches on each Linux host, run the
following from the repository root. Use a new directory for each run.

```sh
make -C logic smt
d="$PWD/logic/build/lesson43"
mkdir "$d"
python3 logic/benchmarks/scan_control.py --residual "$d/before"
python3 logic/benchmarks/word_study.py "$d/focus.json" --control "$d/before" --residual
python3 logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 logic/benchmarks/word_study.py "$d/neighbors.json" --control "$d/before" --residual --group neighbors
python3 logic/benchmarks/external_run.py "$d/dev.json" --run candidate --cpu 2
python3 logic/benchmarks/external_models.py "$d/dev.json" "$d/models.json" --cpu 2
python3 logic/benchmarks/external_proofs.py "$d/dev.json" logic/build/bench/drat-trim "$d/proofs.json"
python3 logic/benchmarks/gate_repeat.py --residual "$d/before" "$d/repeat.json"
```

On macOS with the [pinned references](35-timed-models.md), repeat
the build and control creation and check the translations and models.

```sh
python3 logic/benchmarks/word_compare.py --residual "$d/before" "$d/dimacs.json"
python3 logic/benchmarks/check_routes.py "$d/source.json"
python3 logic/benchmarks/mask_witnesses.py
```

## Try it

Change the example so that `next` has five bits and equals the
zero-extended tag plus a five-bit one. Keep the guard testing whether
next is zero. Can the products differ at tag 15?

**Answer.** Yes. The five-bit result is 16. The route is unconstrained.
Choose x = y = 1 and routed = 0. The two products are 1 and 0.

[Previous](42-widened-loops.md) · [Contents](README.md) · [Next](44-search-policies.md)
