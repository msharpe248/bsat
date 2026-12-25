# 34. Which value is worth trying first?

A four-bit register x passes through a circuit. If x is below ten, the
circuit adds one. Otherwise it subtracts one. Can the result y be ten?

Try the [example](../examples/guarded-model.smt2) from the repository root.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify --profile logic/examples/guarded-model.smt2
```

Expect `sat`, `sat`, `unsat`, `sat`. Look at the two models. The
simplified solver tries x = 9 first. Exclude that value for a single
check and x = 11 works. Exclude both and there is no solution. The
last query drops those assumptions and is satisfiable again.

## Reading a guarded equation

The [bit-vector specification](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
defines `bvult` as unsigned less-than. Write p for x < 10. The script
uses the following two assertions, each a disjunction.

| Assertion | If x = 9 | If x = 11 |
| --- | --- | --- |
| ¬p or y = x + 1 | Requires y = 10 | Already true |
| p or y = x − 1 | Already true | Requires y = 10 |

A **guard** is a condition controlling whether an equation applies.
When the other disjunct is false, the equation must hold. Treating both
equations as unconditional would demand x + 1 = x − 1 modulo 16.
That would incorrectly reject both models.

The [word evaluator](../src/solve.c) already computes values of source
expressions to check SAT models. It can also build a model before any
SAT clauses are allocated.

1. Find an unsigned comparison between a variable and a constant c.
   Propose c − 1 and c + 1 where representable, regardless of which
   operand is the variable. The comparison itself may be negated.
2. Mark the current query and its required conjuncts. Evaluate expressions
   with known inputs. Use a required equality, or one with a false
   alternative, to fill an unknown variable from a known value.
3. Never overwrite an assigned variable. Revisit earlier expressions
   whose operands have just become available. Two conflicting assignments
   will leave at least one required equality false.
4. Accept only when the **original Boolean root evaluates to true**.
   If none of the proposals works, send the unchanged query to the
   regular solver.

The last step is essential. Change the target to y = 5. Neither 9
nor 11 works. But x = 4 gives 5. Even eliminating both proposals says
nothing about whether any other assignment works.

Each ready expression depends only on immutable values. By induction
on term order, its stored value agrees with evaluation under the proposed
assignment. Evaluating the root requires all its descendants to be
ready. A cycle of unknown values cannot become a proof. The check
uses the same word evaluator as ordinary model replay, which is why
independent model checking remains important.

## Cost and limits

This optional search requires a conjunction and a candidate guarded
equality. It examines at most four eligible comparisons, tries at most
eight values and makes up to four forward passes per value. A backward
pass marks reachable terms and required conjuncts. For bounded word
width the time and scratch space are linear in the size of the term
table. A query may miss an opportunity if earlier terms use up the
comparison budget.

The implementation skips this path once the root index reaches 32,768.
It assigns variables up to 64 bits wide and accepts intermediate values
up to 128 bits wide. A missed proposal consumes no SAT decisions. It
still costs wall time. Explicit wire or variable limits, a cancellation
callback and proof requests bypass this shortcut. A successful assignment
belongs to just one query, including in an incremental session.

The [generated tests](../tests/test_neighbors.py) enumerate the values
of two three-bit inputs to compute the correct answers with missing
branches and excluded neighbors. They also cover cycles and the width
limits. The [backend test](../tests/test_backend.c) makes the SAT solver
unavailable and still retrieves two valid 64-bit assignments. It checks
that a conflict returns to the ordinary path.

## Why try this on Newton programs?

[Lesson 33](33-scaled-arithmetic.md) improved many programs encoding
floating-point operations as integer circuits. Two Newton cases on ai02
slipped past one second. The [diagnostic runner](../benchmarks/newton_study.py)
varied five choices individually in the earlier build. The table gives
wall seconds on ai01 / ai02 with a two-second SAT CPU budget. A dash
means the search budget expired.

| Only change from lesson 33 | newton.7.1.i | newton.8.1.i | newton.6.2.i |
| --- | ---: | ---: | ---: |
| None | – / – | – / 1.891 | 0.594 / 0.490 |
| Keep source product order | – / – | 0.772 / 0.750 | – / – |
| Select product carry through a multiplexer | – / – | – / – | – / – |
| Select divider carry through a multiplexer | – / – | 1.373 / 1.402 | – / – |
| Restore full divider width | – / – | 1.721 / 1.620 | – / – |
| Restore full inprocessing | 0.955 / 0.905 | – / 1.806 | – / – |

A multiplexer selects one of two signals using a Boolean input.
Inprocessing simplifies the SAT clause database during solving. Restoring
it helped the first case. Reordering the multiplication helped the
second. Both changes lost the third. The [ai01](../benchmark_results/newton-1-study-ai01.json)
and [ai02](../benchmark_results/newton-1-study-ai02.json) diagnostics
also include two sine programs, the recovered `e3.c` and three other
arithmetic cases. These are single observations for choosing experiments.

In these Newton scripts, comparison constants bound an input word.
Many other variables describe intermediate results through guarded
equations. Trying the neighbors of the raw bit patterns can expose a
solution. The solver does not need to recognize a floating-point type,
variable name or particular algorithm.

## Check every satisfying Newton input

There are 19 Newton scripts in the retired sample, 11 labelled SAT.
BSAT matched all 11 SAT cases on each host and timed out on the other
eight. [Separate model runs](../benchmarks/newton_models.py) requested
every declared value for the SAT cases. Fresh and incremental modes
produced identical assignments with zero SAT decisions or propagations.
Each assignment matched the digest from the full verification run.
Z3 accepted every fixed model on [ai01](../benchmark_results/newton-1-models-ai01.json)
and [ai02](../benchmark_results/newton-1-models-ai02.json). Trying a
few values helps find a witness but cannot prove that none exists.

## How much of the lead comes from the targeted cases?

The [four-solver protocol](27-comparison.md) rotates the solvers on
1,024 fixed-size bit-vector scripts. The per-process limits are one
second of wall time and 1 GiB of address space. The timing includes
startup and input processing. It stops after a decision. BSAT uses
`--simplify`. Each tool gets a two-second penalty for a timeout when
computing the mean PAR-2 in seconds. Lower is better.

| Solver | ai01 matches | ai02 matches | ai01 PAR-2 | ai02 PAR-2 |
| --- | ---: | ---: | ---: | ---: |
| BSAT | 585 | 598 | 0.9339 | 0.9120 |
| Bitwuzla | 507 | 523 | 1.0880 | 1.0604 |
| Z3 | 427 | 433 | 1.2196 | 1.2106 |
| cvc5 | 374 | 379 | 1.3152 | 1.3027 |

Every other outcome in this comparison was a timeout. Separate out the
[98 earlier targets](18-regressions.md). Each pair gives ai01 / ai02.

| Solver | Targeted 98 | Other 926 | Other 926 PAR-2 |
| --- | ---: | ---: | ---: |
| BSAT | 98 / 98 | 487 / 500 | 1.0232 / 0.9990 |
| Bitwuzla | 35 / 37 | 472 / 486 | 1.0583 / 1.0310 |
| Z3 | 25 / 25 | 402 / 408 | 1.1890 / 1.1789 |
| cvc5 | 19 / 19 | 355 / 360 | 1.2806 / 1.2669 |

Outside the 98 targets, BSAT leads Bitwuzla by 15 and 14 matches.
That set includes many programs used to develop the arithmetic changes.
All 1,024 cases are development data. A release decision still needs
a fresh sample and timed model production for all four solvers.

| Host | Decisions | Separate BSAT checks |
| --- | --- | --- |
| ai01 | [Four solvers](../benchmark_results/newton-1-scores-ai01.json) | [295 models, 288 new proofs, 2 archived](../benchmark_results/newton-1-checks-ai01.json) |
| ai02 | [Four solvers](../benchmark_results/newton-1-scores-ai02.json) | [304 models, 292 new proofs, 2 archived](../benchmark_results/newton-1-checks-ai02.json) |

Z3 checked models against the source constraints. DRAT-trim checked
proofs of the generated SAT formulas. For each archived proof, the
exported formula matched the digest of a previously certified input.
Translation still needs its own checks. For example, we separately
retried the five [unresolved shifts](31-shift-sweeps.md) with 90 seconds
and 2 GiB per process. [Z3](../benchmark_results/newton-1-cross-ai01.json)
timed out on four and reported insufficient memory on one.
[cvc5](../benchmark_results/newton-1-cross-ai02.json) aborted near the
memory limit on all five without a diagnostic. These independent
source-level checks remain open.

The separate 512-script regression suite kept 510 matches per host.
The [ai01 models](../benchmark_results/newton-1-dev-models-ai01.json)
and [ai02 models](../benchmark_results/newton-1-dev-models-ai02.json)
each include 186 checks by Z3 and two by Bitwuzla. DRAT-trim verified
322 proofs on [ai01](../benchmark_results/newton-1-dev-proofs-ai01.json)
and [ai02](../benchmark_results/newton-1-dev-proofs-ai02.json).
Two input errors remain in each run.

## Did any previous matches disappear?

Compared with the [last full run](32-weighted-columns.md), ai01 gained
22 matches and lost two. ai02 gained 24 and lost two. The float family
accounted for 22 gains on each host. That comparison spans both the
arithmetic changes in lesson 33 and this new model search.

Both hosts lost `sudoku.in1`. ai01 also lost a connected dominating
set case and ai02 lost `umulov2bw0512`. To isolate the latest change,
we alternated the lesson 33 and 34 builds six times on each of the
three inputs. Both builds finished all six attempts on
[ai01](../benchmark_results/newton-1-losses-ai01.json) and
[ai02](../benchmark_results/newton-1-losses-ai02.json). The smaller
rerun had fewer concurrent workers. It did not reproduce a persistent
regression. The original timeouts remain in the scores.

## Reproduce

Start with the [pinned Linux inputs and binaries](17-holdout.md#reproduce-the-study)
and a fresh output directory. The diagnostics use a private copy of
the earlier sources. The [control builder](../benchmarks/scan_control.py)
checks their digest. Run these stages sequentially on each host.

```sh
make -C logic test
make -C logic sanitize
d="$PWD/logic/build/lesson34"
mkdir "$d"
python3 logic/benchmarks/scan_control.py --newton "$d/before"
cp -R logic/benchmarks "$d/before/logic/"
ln -s "$PWD/logic/build/bench" "$d/before/logic/build/bench"
python3 "$d/before/logic/benchmarks/newton_study.py" "$d/study.json"
python3 logic/benchmarks/rematch.py "$d/scores.json"
python3 logic/benchmarks/rematch.py "$d/scores.json" --verify "$d/checks.json"
python3 logic/benchmarks/newton_models.py "$d/models.json"
python3 logic/benchmarks/newton_losses.py "$d/losses.json"
python3 logic/benchmarks/newton_losses.py "$d/losses.json" --run "$d/before/logic/build/release/bsat-smt" "$d/repeat.json"
python3 logic/benchmarks/external_run.py "$d/dev.json" --run candidate --cpu 2
python3 logic/benchmarks/external_models.py "$d/dev.json" "$d/dev-models.json" --cpu 2
python3 logic/benchmarks/external_proofs.py "$d/dev.json" logic/build/bench/drat-trim "$d/dev-proofs.json"
```

The losses script selects cases from the two archived comparisons.
The additional [shift checks](../benchmarks/shift_cross.py) use CPUs
8–12 and run outside the comparison. Use `z3` on ai01 and `cvc5` on ai02.

```sh
python3 logic/benchmarks/shift_cross.py "$d/shifts"
python3 logic/benchmarks/shift_cross.py "$d/shifts" --run z3 --output "$d/cross.json"
```

## Try it

In the four-bit example, replace the target by zero. Could the
addition wrap at 15 and give a solution?

**Answer.** No. The addition runs only below ten. Above or at ten the
subtraction gives a value from 9 through 14. Neither branch produces
zero. Missing both neighboring guesses would still require a proof.

[Previous](33-scaled-arithmetic.md) · [Contents](README.md) · [Next](35-timed-models.md)
