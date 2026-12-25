# 50. Which bits should the solver try first?

A solver can make different decisions on two copies of exactly the
same circuit. Even changing the numbers on the wires can matter.
This lesson follows the two eventlogadm timeouts from
[lesson 49](49-named-equations.md) through the SMT and SAT layers.

## A four-wire example

Suppose wire 1 is true, 2 is x, 3 is y and 4 is the output of x AND y.
The first line below fixes the true wire. The last three clauses define
the output in both directions. Each zero ends a clause.

```text
p cnf 4 4
1 0
-4 2 0
-4 3 0
4 -2 -3 0
```

If the search tries the output first and sets it false, it still needs
to work out which input is false. If it tries x first and sets it false,
unit propagation immediately sets the output false. Depending on the
rest of the circuit, either decision could be useful.

BSAT's [focused queue](../../competition/c/src/vmtf.c) initially places
higher variable numbers first. Conflicts can change the order later.
The [translator](../src/lower.c) normally numbers inputs before gates
that depend on them. To give earlier wires priority, the [SAT bridge](../src/solve.c)
maps each variable v to N − v + 1 for N variables, keeping its sign.

| Original literal | New literal for N = 4 |
|---|---:|
| 1 | 4 |
| −4 | −1 |
| 2 | 3 |
| −3 | −2 |

The clause `-4 2 0` becomes `-1 3 0`. Applying the map twice restores
each literal. This one-to-one correspondence preserves satisfiability.
The bridge applies the same map when looking up each wire in the SAT
model and then replays the original expression. Zero is padding and
never passes through the map. The implementation subtracts before
adding one so the intermediate value fits even at the largest signed
integer.

The mapping is private to a fresh search. Incremental solves keep
stable clause prefixes. DIMACS output and proof generation retain
their original variable numbers. The [backend test](../tests/test_backend.c)
compares every submitted literal with the original lowering for an
eligible circuit, a neighboring circuit and a proof request.

## Find the expensive step

The [phase probe](../benchmarks/eventlog_profile.py) times one complete
query, including the requested SAT values. These are median CPU
milliseconds from three runs on ai02 with a ten-second wall limit.
The numbers identify the two files by the suffix following `vc`.
Each column has its own median. Setup and cleanup also take time.

| Query | Version | Front end | Lower | Submit | Solve | Replay | Print | Whole process |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 352386 | [Previous](../benchmark_results/eventlog-1-before-ai02.json) | 18 | 32 | 128 | 668 | 2 | 3 | 878 |
| 352386 | [Updated](../benchmark_results/eventlog-1-final-ai02.json) | 19 | 34 | 124 | 69 | 2 | 3 | 278 |
| 351381 | Previous | 22 | 37 | 152 | 611 | 3 | 3 | 863 |
| 351381 | Updated | 22 | 39 | 149 | 58 | 3 | 3 | 306 |

Replay here means evaluating the source terms inside BSAT. The
independent Z3 assignment check runs in a separate process. The
one-second comparison below uses uninstrumented binaries.

On 352386 the decision count fell from 152,048 to 22,271 and the
conflict count from 2,543 to 118. On 351381 decisions fell from
173,569 to 30,477 and conflicts from 2,466 to 26. Both hosts saw
the same search counts. No clauses were removed.

## Test the choices separately

Each SMT clause contains one to three signed integers. Previously
the [public C API](../../competition/c/src/bsat.c) allocated an array
for every translation to internal SAT literals. The solver consumes
each clause synchronously, so up to 16 translated literals can live
in a local array. Longer clauses still allocate. Assumptions can
outlive the call and keep their own storage. The
[public API tests](../../competition/c/tests/test_public_extensions.c)
cover the 16-to-17 boundary, private variables, invalid literals and
the empty clause.

Each entry below sums per-input medians across the 20 Calysto cases.
The [private variants](../benchmarks/eventlog_variants.py) separate
the short-clause change from the search order change.

| Configuration | Submit on ai01 (s) | Submit on ai02 (s) | Total CPU on ai01 (s) | Total CPU on ai02 (s) |
|---|---:|---:|---:|---:|
| Previous | 1.579 | 1.827 | 4.387 | 5.125 |
| [Short clauses only](../benchmark_results/eventlog-1-short-ai02.json) | 1.487 | 1.798 | 4.328 | 5.188 |
| [Reverse all direct equations](../benchmark_results/eventlog-1-broad-ai02.json) | 1.490 | 1.756 | 4.212 | 4.739 |
| [Selected circuits](../benchmark_results/eventlog-1-final-ai01.json) | 1.489 | 1.760 | 2.914 | 3.455 |

The short-clause change kept all search counters identical. Its small
submission savings did not consistently improve total time. Reversing
all 20 circuits slowed some easy inputs considerably. For instance,
`cvs_vc105366.smt2` on ai02 went from 45 to 530 ms. The narrower
rule took 49 ms.

The final rule requires direct equations, the existing scaled
arithmetic pattern and the SAT configuration that skips full
inprocessing. Scaled arithmetic here means at least two products
or divisions, a variable shift and a comparison. This changed the
search counters on 14 of 20 inputs. It makes no general promise
about which order will be faster.

## Return to the one-second comparison

We used the same retired 42 cases, independent model checks and
one-second wall limit as in [lesson 48](48-third-evaluation.md).
The [runner](../benchmarks/calysto_pair.py) rotated three solvers
over six rounds. Each solver went first twice on every input.
PAR-2 averages elapsed time with a two-second charge per miss.

| Host | Solver | Matches / 252 | Mean PAR-2 (s) | Peak RSS (MiB) |
|---|---|---:|---:|---:|
| [ai01](../benchmark_results/eventlog-1-pair-ai01.json) | Previous BSAT | 252 | 0.1061 | 208.8 |
| ai01 | Updated BSAT | 252 | 0.0722 | 209.8 |
| ai01 | Bitwuzla | 252 | 0.0561 | 146.1 |
| [ai02](../benchmark_results/eventlog-1-pair-ai02.json) | Previous BSAT | 246 | 0.1524 | 208.6 |
| ai02 | Updated BSAT | 252 | 0.0853 | 209.6 |
| ai02 | Bitwuzla | 252 | 0.0561 | 146.1 |

The updated solver's slowest trial took 0.3623 seconds. All 264
updated SAT models passed independent replay. Each host verified
20 distinct UNSAT proofs with drat-trim. Every CNF and proof digest
matched lesson 49. Bitwuzla still used less time on average and
less peak memory. We used these cases to choose the rule, so the
results are development measurements. Simplification remains opt-in.

On the older 1,024 development inputs, BSAT solved 642 on
[ai01](../benchmark_results/eventlog-1-wide-ai01.json) and 650 on
[ai02](../benchmark_results/eventlog-1-wide-ai02.json). Bitwuzla
solved 498 and 522 respectively. BSAT kept every previous match,
including all 130 tracked cases. No input here triggered reversal.
One additional ai01 match in a single pass could be timing variation.

## Reproduce

Run the [saved evidence checks](../benchmarks/test_eventlog.py) from the
repository root. They need no remote hosts. The C tests cover both
clause storage paths and simulated allocation failures.

```sh
python3 -B logic/benchmarks/test_report.py
make -C logic -j4 test
make -C logic -j4 sanitize
make -C competition/c -j4 MODE=eventlog OPTFLAGS=-O2 test fault-test
```

For the Linux measurements, use the input and reference caches from
[lesson 48](48-third-evaluation.md) and the pinned proof checker.
Use a fresh output directory on each host. The
[control builder](../benchmarks/scan_control.py) restores lesson 49 in
a separate directory and verifies its source digest. Copy the scripts
into that directory and share the cache to run the earlier solver.

```sh
make -C logic -j4 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --eventlog "$d/base"
cp -R logic/benchmarks "$d/base/logic/"
ln -s "$PWD/logic/build/bench" "$d/base/logic/build/bench"
python3 -B "$d/base/logic/benchmarks/eventlog_profile.py" "$d/before.json"
python3 -B logic/benchmarks/calysto_pair.py "$d/base" "$d/pair.json" --eventlog
python3 -B logic/benchmarks/eventlog_profile.py "$d/final.json"
python3 -B logic/benchmarks/eventlog_variants.py "$d/base" "$d/short.json"
python3 -B logic/benchmarks/eventlog_variants.py "$d/base" "$d/broad.json" --broad
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
```

## Try it

For N = 4, suppose the solver assigns its variable 3 false. What
value should the front end report for x in the four-wire example?

**Answer.** False. Wire 2 maps to 3 and the sign stays the same.
Reading variable 2 directly would report the value of y instead.

[Previous](49-named-equations.md) · [Contents](README.md) · [Next](51-watch-storage.md)
