# 66. What outlives a temporary assumption?

Suppose you ask whether a counter can reach four on its next step.
You name that condition `hit`. Can you ask for a model in which
`hit` is false immediately afterwards?

Yes. **The check temporarily requires the condition to hold. The
name continues to denote the condition.** Its value depends on the
current model, an assignment that satisfies the active constraints.

## Run the counter

Run the [example](../examples/command-labels.smt2) from the repository root.

```sh
make -C logic -j5 smt
logic/build/release/bsat-smt --incremental logic/examples/command-labels.smt2
```

```text
sat
((x #b0011) (delta #b0001) (saved #b0100) (hit true))
sat
((x #b0010) (saved #b0011) (hit false))
sat
```

A four-bit counter wraps from 15 to zero. The function below adds
one to its argument. In hexadecimal `#x1` is the same four-bit word
as binary `#b0001`. The annotation gives this word the name `delta`.

```smt2
(define-fun step ((v (_ BitVec 4))) (_ BitVec 4)
  (bvadd v (! #x1 :named delta)))
(define-const next (_ BitVec 4) (! (step x) :named saved))
```

A **closed** term can be understood outside its surrounding local
bindings. It can refer to a declared constant such as x. It can even
have its own local bindings. Replacing the body of step with
`(! (bvadd v #x1) :named result)` fails because v is a parameter.
Which invocation of step would supply it? In contrast, `saved`
denotes `(step x)` wherever x has a value.

After a push, the example asks the first question.

```smt2
(check-sat-assuming ((! (= next #x4) :named hit) (= saved (bvadd x delta))))
```

The second equality follows from the definitions. The first forces
x to three. Think of the command as two operations.

```smt2
(define-const hit Bool (= next #x4))
(check-sat-assuming (hit (= saved (bvadd x delta))))
```

A tempting mistake is to save `(assert hit)`. That would make the
next assertion, `(assert (not hit))`, contradictory. Another mistake
is to save `true`, the value seen in the first model. Both mistakes
lose the second solution, where x is two and the next count is three.
The final pop discards the definition of hit, allowing a fresh Boolean
declaration of the same name.

## Two lifetimes

[SMT-LIB 2.7, section 4.1.6](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=62)
gives the rule for closed named terms. As in [lesson 65](65-inline-labels.md),
finish children from left to right before publishing the parent's
name. Later assumptions in the same list may use it. A reference
before the annotation is an error if no such name is in scope.
[Section 4.2.5](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=73)
describes the temporary Boolean constraints of an assumption check.

| Object | How long is it needed? |
|---|---|
| Parameter or local let binding | Through its body |
| Closed label | Through the enclosing assertion level, even if the check returned UNSAT |
| Assumption as a constraint | One check |
| Temporary expressions used by a SAT model | Through inspection of that model |

A rejected definition or assumption list contributes no labels.
[Lesson 67](67-model-labels.md) covers reading and defining names in
`get-value`. The `get-model` command prints interpretations of
declared symbols. The [legacy expansion option](62-let-labels.md)
applies only to assertions. Parameterized definitions retain the
[existing restrictions](commands.md) on sorts and theory operations.

## Keeping just the right terms

The [session](../src/smt/main.c) allocates terms in order. It can
[discard a suffix](15-models.md#when-can-a-temporary-term-be-freed)
efficiently. Consider this check, with f a function on four-bit words.

```smt2
(check-sat-assuming ((= (f #xf) #x2) (! (= (f #x1) #x1) :named keep)))
```

Keeping the whole query would also keep the unrelated call on 15.
Discarding everything would leave keep pointing at freed storage.
BSAT uses the following order.

1. Validate the entire list in source order. This checks sorts,
   [local capture](../src/smt/names.c) and duplicate names. A list
   without new labels is ready to solve after this pass.
2. For a labelled list, clear temporary token references and restore
   the starting scope. Compile just the outer annotations in order.
   Closed terms can be evaluated outside surrounding lets. The
   [term walker](../src/smt/compile.c) installs nested labels as it goes.
3. Save the graph size, names, assertion root and theory lists. Rebuild
   the query using each annotation's stored expression. Looking up
   its spelling could accidentally read a shadowing let binding.
4. Keep the query available for [model requests](../src/smt/model.c).
   On the next check or context change, restore the saved state before
   proceeding. The call on 1 survives. The call on 15 can be freed.

This costs extra traversal for labelled lists. The annotation bodies
and the surrounding expressions are each compiled twice in total.
The saved terms can still consume memory until their scope ends.
The [direct test](../tests/test_inline_rollback.c) checks the two
calls and inspects name tables, term counts and theory lists after
rejected commands. The CLI itself stops at the first diagnostic.

## Evidence

The [command tests](../tests/test_command_names.py) cover two models
of the same expression, nested labels, shadowing, quoted names, sort
errors, pop, reset, arrays and function calls. They include a nest
of 1,024 annotations. Another 128 scripts compute expected results
using Python arithmetic modulo the word size. The [combined suite](../tests/test_theories.py)
gave the expected 916 answers across 582 scripts with default BSAT,
incremental BSAT with simplification, and Z3.

### Does replay cost much?

The [long-session benchmark](../benchmarks/command_lifetimes.py)
compares two equivalent scripts with incremental solving. One uses
explicit definitions, the other uses labels in assumption lists.
Each check fixes x to a new 16-bit word and introduces another name
for x = 0. Each value request reads both the first name and the newest.
A final check requires those two names to disagree and must return
UNSAT. The runner checks every response, including the model values.

Each script makes 8,192 such SAT checks, then the final UNSAT check.
The table gives median wall time over four runs in alternating order
and the largest resident set size. Both variants use the updated solver.

| Host | Explicit, ms | Labelled, ms | Explicit, KiB | Labelled, KiB |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/command-1-lifetime-ai01.json) | 540 | 567 | 4,948 | 3,852 |
| [ai02](../benchmark_results/command-1-lifetime-ai02.json) | 594 | 606 | 4,876 | 3,892 |

The labelled script took about 5% longer on ai01 and 2% longer on
ai02. Both scripts deliberately share one expression across all
names. This test cannot predict memory use for 8,192 distinct
labelled expressions.

### Did older results change?

The [paired comparison](../benchmarks/command_pair.py) follows
[lesson 65](65-inline-labels.md#check-older-inputs). Both builds
used simplification and enabled legacy let expansion on the fifth
sample. Times are mean milliseconds over six rounds.

| Sample | Host | Previous BSAT | Updated BSAT | Bitwuzla |
|---|---|---:|---:|---:|
| Fifth, 29 | [ai01](../benchmark_results/command-1-fifth-ai01.json) | 1.93 | 1.92 | 3.99 |
| Fifth, 29 | [ai02](../benchmark_results/command-1-fifth-ai02.json) | 2.28 | 2.24 | 4.47 |
| Third, 42 | [ai01](../benchmark_results/command-1-third-ai01.json) | 35.09 | 35.86 | 54.87 |
| Third, 42 | [ai02](../benchmark_results/command-1-third-ai02.json) | 41.47 | 41.37 | 54.22 |
| Fourth, 59 | [ai01](../benchmark_results/command-1-fourth-ai01.json) | 1.92 | 1.91 | 4.08 |
| Fourth, 59 | [ai02](../benchmark_results/command-1-fourth-ai02.json) | 2.20 | 2.19 | 4.61 |

All three solvers matched all 780 trials per host. Z3 replayed
the SAT assignments. Both BSAT builds gave identical model hashes.
All 62 distinct UNSAT exports per host passed drat-trim with the
same clause and proof hashes as in lesson 65. Those certificates
cover the Boolean formulas. The frontend still needs separate tests
of its translation and scope rules.

Both BSAT builds matched all 240 Calysto repeats per host. Mean time
went from 72.91 to 73.26 ms on [ai01](../benchmark_results/command-1-recheck-ai01.json)
and 86.83 to 86.97 ms on [ai02](../benchmark_results/command-1-recheck-ai02.json).

The larger run allowed one second per input across 1,024 retired
inputs. BSAT retained all 130 tracked cases. The previous column
comes from the earlier run on the same host.

| Host | Previous BSAT | Updated BSAT | Bitwuzla | Updated BSAT peak MiB |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/command-1-wide-ai01.json) | 641 | 641 | 500 | 338 |
| [ai02](../benchmark_results/command-1-wide-ai02.json) | 650 | 649 | 521 | 335 |

The only changed BSAT outcome was a timeout on row 869 on ai02.
The table counts finishes out of twelve paired trials per build
with both run orders on each core. Row numbers start at zero.

| Row | [ai01](../benchmark_results/command-1-cutoff-ai01.json) before → after | [ai02](../benchmark_results/command-1-cutoff-ai02.json) before → after |
|---|---:|---:|
| 217 | 12 → 12 | 12 → 12 |
| 228 | 1 → 0 | 12 → 12 |
| 316 | 0 → 0 | 5 → 7 |
| 617 | 12 → 12 | 12 → 12 |
| 869 | 0 → 0 | 5 → 4 |
| 890 | 12 → 12 | 12 → 12 |
| 1020 | 0 → 0 | 0 → 0 |

These counts vary near the cutoff. Keep rows 228, 316 and 869 under
observation. The results are development checks on retired inputs.
A competition estimate requires independent cases.

## Reproduce

The rollback test now emits nine intentional diagnostics. The differential
test requires Z3 on PATH. The [offline checks](../benchmarks/test_command_study.py)
read the saved reports.

```sh
make -C logic -j5 test
make -C logic -j5 sanitize
make -C logic -f tests/rollback.mk rollback
UBSAN_OPTIONS=halt_on_error=1 make -C logic -f tests/rollback.mk MODE=sanitize rollback
python3 -B logic/tests/test_theories.py logic/build/release/bsat-smt --z3
python3 -B logic/benchmarks/test_report.py
```

For Linux use the [reference tools and input caches](64-forced-shifts.md#reproduce)
on each host. The control builder reverses the frontend change in a
separate directory and verifies its source digest before building.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --command-labels "$d/base"
for group in fifth third fourth recheck
do
    python3 -B logic/benchmarks/command_pair.py "$d/base" "$group" "$d/$group.json"
done
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/cutoff.json" 217 228 316 617 869 890 1020
python3 -B logic/benchmarks/command_lifetimes.py "$d/lifetime.json"
```

## Try it

What happens if the first assumption list is contradictory?

```smt2
(declare-const p Bool)
(check-sat-assuming ((! p :named first) (not first)))
(assert (not first))
(check-sat)
```

**Answer.** The first answer is UNSAT because both p and its negation
are required. The check is well formed, so first still denotes p.
The second answer is SAT with p false.
