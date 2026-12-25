# 44. How can the same clauses take less time?

Suppose pressing button a lights both x and y. A safety rule forbids
both lights being on while button b is pressed. Can we press a and b
together? Can we press b when only x is lit?

Run [the example](../examples/search.smt2) from the repository root.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/search.smt2
```

All four symbols have sort `Bool`, with values true and false.
`(=> a x)` means that if a is true, x must be true. The first
`check-sat` returns `unsat`. The second returns `sat` after `pop`
removes the first question. See the [SMT-LIB Core theory](https://smt-lib.org/theories-Core.shtml)
for the Boolean operators and [lesson 5](05-sessions.md) for scopes.

## Learning from a conflict

A literal is a variable or its negation. A clause is an OR of literals.
Write our three rules as clauses.

```text
¬a ∨ x
¬a ∨ y
¬x ∨ ¬y ∨ ¬b
```

Try a = true. In each of the first two clauses only one literal can
still satisfy the clause. This forces x and y true. The third clause
then forces b false. Each forced assignment is a propagation.

We can derive a shortcut by *resolution*. Combine two clauses that
contain opposite signs of the same variable. At least one of the
remaining literals must hold, whichever value that variable takes.
Resolve the third clause with the first on x, then with the second on y.

```text
¬a ∨ ¬y ∨ ¬b
¬a ∨ ¬b
```

The last clause can now force b false directly from a. Adding it
preserves every model. Simply deleting ¬y from the third clause
would be wrong. Our second query gives a counterexample with a and y
false, x and b true. This hand derivation illustrates the reasoning.
A solver may finish the tiny example without learning anything.

Conflict-driven clause learning (CDCL) traces the reasons for forced
assignments when a clause becomes false. It learns a consequence and
backs up to a point where the consequence forces an assignment.
BSAT can spend extra work looking for groups of literals from one
decision level that can be replaced by a common reason. A shorter
clause can save propagations later. The extra work and the change
in search order can also cost time.

A second choice is which unassigned variable to try next. Move-to-front
puts variables encountered in conflicts near the front of a queue.
VSIDS gives variables activity scores, with recent conflicts carrying
more weight. Switching between these strategies also affects when the
solver restarts and which truth values it tries first.

## Where the SMT solver chooses

[Lowering](../src/lower.c) already visits the expression graph.
It records two features that [the solver bridge](../src/solve.c)
uses on a fresh, simplified query.

* With at least 256 nested product nodes, no conditional choice and
  no variable shift, request `BSAT_NO_SHRINK`. This skips the extra
  block shrinking pass and keeps ordinary clause minimization.
* With a variable shift, a comparison, multiplication and division
  or remainder by a constant, request `BSAT_VSIDS` **only** when the
  query already qualifies for the lighter SAT configuration. For
  example, three arithmetic operations encoded with narrower inputs
  and at least 65,536 clauses qualify. This disables mode alternation.

The tests use expression structure and clause counts. A threshold
predicts cost and implies no new facts about a formula. Collecting
the two additional Boolean features takes constant space. The
[public creation flags](../../competition/c/API_CONTRACT.md) are
optional. Default SAT clients keep the existing policy. The SMT
bridge leaves retained incremental handles and proof queries alone.
See [SAT search](../../competition/c/src/solver.c),
[minimization](../../competition/c/src/minimize.c) and the
[policy selection tests](../tests/test_backend.c).

## Measuring work and elapsed time separately

The two cases that [lesson 43](43-guarded-products.md) missed on both
hosts were VS3-benchmark-S1 (SAT) and sine.3.0.i (UNSAT). In the
instrumented runs, each spent over 93% of its CPU time inside the
SAT call. Both hosts reported the same operation counts.

| Input | Conflicts before → after | Propagations before → after | SAT CPU seconds before → after on ai01 / ai02 |
|---|---:|---:|---|
| VS3 | 5,578 → 443 | 14,936,348 → 2,181,973 | 0.786 → 0.115 / 0.703 → 0.111 |
| sine.3 | 12,012 → 8,691 | 14,925,985 → 10,016,213 | 0.997 → 0.454 / 0.916 → 0.464 |

The two-second SAT CPU allowance here is for diagnosis. A separate
[probe](../benchmarks/search_policies.py) stopped at creation of the
first SAT handle. Of 1,024 inputs, 193 finished without a handle,
810 used the previous settings, nine VS3 circuits skipped shrinking
and twelve float circuits used VSIDS throughout. The latter included
four sine and eight Newton inputs. Sixteen of the 21 affected cases
still timed out on both hosts.

For the scored runs, allow one second of wall time and 1 GiB of
address space per process. Include reading the query and writing the
complete SAT assignment. Replay each assignment in Z3 separately.
In two rounds with alternating solver order, the targets went from
3/4 to 4/4 matches on ai01 and stayed at 4/4 on ai02. The other 126
inputs in the same families went from 100/252 to 102/252 and from
106/252 to 107/252 respectively.

The full development comparison used six workers per host. The prior
column comes from the preceding lesson. PAR-2 charges two seconds per
timeout and averages the costs across all 1,024 inputs.

| Host | Prior BSAT | Simplified BSAT | Bitwuzla | BSAT / Bitwuzla PAR-2 (s) | VS3 / sine.3 (s) |
|---|---:|---:|---:|---:|---:|
| ai01 | 631 | 634 | 502 | 0.842 / 1.095 | 0.228 / 0.725 |
| ai02 | 641 | 642 | 522 | 0.823 / 1.062 | 0.251 / 0.727 |

Both hosts kept all 126 earlier targets and added both new ones.
Bitwuzla alone matched six cases on ai01 and eight on ai02. One
case was common to those sets. The inputs have been used for tuning,
so these counts cannot establish a release advantage.

### What got slower?

In six alternating trials per build on one pinned core, the median
for sine.7 rose from 0.280 to 0.397 seconds on ai01 and from 0.289
to 0.421 on ai02. The median for sine.5 fell from 0.795 to 0.532
and from 0.812 to 0.558. Both stayed within the full-run budget.

One previously solved input per host crossed the deadline. On ai01
the Bruttomesso case had previously taken 0.992 seconds. On ai02
the ASP case had taken 0.985. Both requested the ordinary zero
flags. Both builds solved each case six times on each host in the
single-core repeats. Keep the full-run timeouts in the score.

The ASP case, `156.48.1960.36.1721325287.dat.smt2`, was the remaining
shared miss. Despite its 10,184 model inputs, SAT solving alone cost
0.899 and 0.940 CPU seconds in the diagnostic runs. Separate runs
printed 163,565 bytes of assignments and passed Z3 replay. The
Bruttomesso case took 764,646 decisions and 22,560 conflicts.
These are candidates for further search experiments.

## What did the checks establish?

[DIMACS comparisons](../benchmarks/word_compare.py) found identical
translations for the 128 family inputs and 41 earlier release
inputs. This isolates the search experiment. Two identical translations
can still share a bug. Model replay checks the original assertions.
For the paired UNSAT matches, a separate certificate run generated
a proof checked by drat-trim. For sine.3 the proof input matched
the exported clauses byte for byte after removing mapping comments.
This establishes UNSAT of the clauses. It still relies on the
translation, and the certificate run can take a different search path.

On the separate 512-input suite, each host again checked 188 models
and 322 proofs. Two inputs failed sort checking. The
[offline tests](../benchmarks/test_load.py) check the evidence in
the [load-1 reports](../benchmark_results/) including the repeating
trials and the cases where the solver reached a decision directly.

## Reproduce the measurements

Use the [previous lesson's caches](43-guarded-products.md) on both Linux
hosts. Run from the repository root with a fresh output directory.
The control builder checks the earlier solver's source digest. For
the earlier CPU profile, run the study script with `--load` alone on
that earlier solver tree with the same caches and benchmark scripts.

```sh
make -C logic smt
d="$PWD/logic/build/lesson44"
mkdir "$d"
python3 logic/benchmarks/scan_control.py --load "$d/before"
python3 logic/benchmarks/word_study.py "$d/focus.json" --load --control "$d/before"
python3 logic/benchmarks/word_study.py "$d/neighbors.json" --load --control "$d/before" --group neighbors
python3 logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 logic/benchmarks/external_run.py "$d/dev.json" --run candidate --cpu 2
python3 logic/benchmarks/external_models.py "$d/dev.json" "$d/models.json" --cpu 2
python3 logic/benchmarks/external_proofs.py "$d/dev.json" logic/build/bench/drat-trim "$d/proofs.json"
python3 logic/benchmarks/word_study.py "$d/after.json" --load --candidate-profile
python3 logic/benchmarks/search_policies.py "$d/policies.json"
python3 logic/benchmarks/gate_repeat.py --load "$d/before" "$d/repeat.json"
python3 logic/benchmarks/profile_repeats.py "$d/breakdown.json"
```

On macOS, build the solver and control as above, then run the following
with the [pinned references](35-timed-models.md).

```sh
python3 logic/benchmarks/word_compare.py --load "$d/before" "$d/dimacs.json"
python3 logic/benchmarks/mask_witnesses.py
python3 logic/benchmarks/test_report.py
```

## Try it

In the button example, remove the rule that a lights y. Does the
shortcut ¬a ∨ ¬b still follow?

**Answer.** No. Set a, b and x true and y false. Both remaining clauses
hold, but the proposed shortcut is false. Resolution needed both
implications.

[Previous](43-guarded-products.md) · [Contents](README.md) · [Next](45-counter-pairs.md)
