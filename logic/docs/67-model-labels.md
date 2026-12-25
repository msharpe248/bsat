# 67. Can a value request define a name?

You ask for the value of a function call, `(f x)`, and give it the
name `result`. The solver prints 7. Later you change x and ask again.
Should result still be 7?

**The name denotes the expression.** The model supplies its current
value. In this lesson both the argument and the interpretation of a
function can change between models.

## Follow a lookup through two models

Run the [example](../examples/model-labels.smt2) from the repository root.

```sh
make -C logic -j5 smt
logic/build/release/bsat-smt --incremental logic/examples/model-labels.smt2
```

Here f is an **uninterpreted function**. It maps each four-bit
input to a four-bit output. Within a single model, equal inputs
must give equal outputs. We choose two inputs with different outputs.

```smt2
(check-sat-assuming ((= x #x1) (= (f #x1) #x7)))
(get-value ((! (f x) :named result) result))
(get-value ((! (= result #x7) :named hit) hit))
```

The first query temporarily fixes x to 1 and f(1) to 7. The first
value request names the call. Its second argument reads that new
name immediately. The second request names a test of the result.

```smt2
(assert (= x #x2))
(assert (= (f #x1) #x7))
(assert (= (f #x2) #x3))
(check-sat)
(get-value (x result hit))
```

The first assertion ends inspection of the first model. The new
constraints deliberately keep f(1) equal to 7. Saving the earlier
lookup of f(1) would give the wrong answer just as surely as saving
the literal 7. The expression f(x) now looks up f(2).

| Model | x | f(1) | result | hit |
|---|---:|---:|---:|---|
| First | 1 | 7 | 7 | true |
| Second | 2 | 7 | 3 | false |

The final assertion asks whether result can differ from f(x).
The complete output is below. The last line rules out a difference.

```text
sat
(((! (f x) :named result) #b0111) (result #b0111))
(((! (= result #x7) :named hit) true) (hit true))
sat
((x #b0010) (result #b0011) (hit false))
unsat
```

## What the language requires

[SMT-LIB 2.7, section 4.1.6](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=62)
gives closed annotations the scope of definitions. A later subterm
can use a name once its annotation is complete. An enclosing let
cannot supply a free variable to a label. See the [visibility
walkthrough](65-inline-labels.md) and [assumption example](66-command-labels.md).

[Section 4.2, model inspection](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=74)
requires successive requests to use the same model. In BSAT the
`:produce-models` option must be enabled before the session starts
and the current answer must be SAT. A value request introduces no
additional search. The solver echoes annotated terms in the returned
pairs. `get-model` continues to print the declared symbols.

For uninterpreted sorts BSAT chooses a prefix for abstract values
such as `@bsat!1!0`. New labels in a model request cannot change the
prefix of an already printed value. In UF modes this implementation
reserves names beginning with one or more `@` signs followed by
`bsat!` for that purpose in these requests. Reading a solver-generated
abstract value back as a term remains outside the supported subset.

## Why retain the syntax?

The [model interpreter](../src/smt/model.c) evaluates a function by
looking up the current tuple of argument values. A previously unseen
tuple gets a default. A read from an array follows the store matching
the current address. An equality between arrays can immediately
produce true or false. These operations can lose the original
arguments, index or comparison.

1. The [term compiler](../src/smt/compile.c) checks the complete
   request in source order. It accepts closed labels and rejects
   forward references, captures and duplicate names.
2. For a labelled request, the [session](../src/smt/main.c) uses
   the same two passes as for [labelled assumptions](66-command-labels.md).
   It keeps the expressions needed for the labels together, then
   rebuilds the remaining terms for printing. An ordinary request
   needs only one pass.
3. Before printing, the interpreter copies each outer annotation
   with its nested tokens and atom text. The command reader reuses
   its buffers on the very next command. The copy has no references
   to temporary graph nodes. Other request expressions can be
   reclaimed immediately after printing.
4. At the next check or context change BSAT retires the current
   evaluations and temporary assumptions together. It compiles the
   saved annotations in order with ordinary symbolic function calls,
   array reads and equality witnesses. The definitions now participate
   in later checks. Pop removes definitions at the discarded levels.
   A reset or the end of the session can discard the copies directly.

Saving only outer annotations avoids storing a separate copy of
every enclosing expression in a deeply nested term. Total saved
syntax grows with the number of tokens and bytes in those annotations
until model inspection ends. The [direct test](../tests/test_inline_rollback.c)
inspects the tables after failures. It verifies that an unnamed store
is reclaimed, an unrelated assumption call disappears and the named
call is rebuilt with the intended argument.

## Check every small model transition

The [model label tests](../tests/test_model_names.py) use Python to
predict both values and satisfiability. They include multiple reads
before a new check, defaults for unseen tuples, quoted names, scope
changes, two resets and 1,024 nested annotations followed by a command
large enough to force the reader to grow.

* A Boolean argument has two choices. A unary Boolean function has
  four possible tables. That gives eight states and **64 ordered
  pairs** of states. Each script checks a named call and its negation
  in both models.
* A one-bit index selects one of two cells. With a one-bit value per
  cell, each array has four possible contents. Two arrays give 16
  states and **256 ordered pairs**. The index changes from zero to one.
  Each script follows a named equality, a read and an updated array.

BSAT evaluated native array equality. The local Z3 5.5.0 build sometimes
returned a quantified expression or an equality involving a lambda
in place of a simple Boolean. For the reference scripts we therefore
expanded array equality into equality at both indices. This exhausts
the domain. For wider arrays, checking just those two cells would
be unsound. Both paths agreed with all expected replies. The existing
[theory suite](../tests/test_theories.py) also matched 916 answers
across 582 scripts.

## Measure the cost

The [long-session benchmark](../benchmarks/model_label_lifetimes.py)
makes 8,192 value requests in one model. Every request includes a
different unlabelled comparison and a new name for the same expression,
x = 0. The control script defines all names explicitly before solving.
The other script introduces one name per request. Both then switch
to x = 1, check the first and last names and ask whether they can
disagree. The runner checks every line. Times are medians of four
incremental runs in alternating order. Memory is the maximum resident
set size over those four runs.

| Host | Explicit, ms | Labelled, ms | Explicit, KiB | Labelled, KiB |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/model-labels-1-lifetime-ai01.json) | 16.17 | 26.72 | 3,624 | 9,216 |
| [ai02](../benchmark_results/model-labels-1-lifetime-ai02.json) | 23.37 | 36.50 | 3,700 | 9,288 |

Both scripts use the same solver. The labelled script retains syntax
during the first model and prints longer replies. It cost about
5.5 MiB more on both machines. The timings include parsing and output.
They do not isolate the cost of copying tokens. Reducing retained
syntax is measured in [lesson 68](68-assignments.md).

### Recheck retired inputs

The [paired study](../benchmarks/model_label_pair.py) uses the
[lesson 66 protocol](66-command-labels.md#did-older-results-change).
Both BSAT builds used simplification and enabled legacy let expansion
for the fifth sample. Times are mean milliseconds over six rounds.

| Sample | Host | Previous BSAT | Updated BSAT | Bitwuzla |
|---|---|---:|---:|---:|
| Fifth, 29 | [ai01](../benchmark_results/model-labels-1-fifth-ai01.json) | 1.93 | 1.92 | 4.04 |
| Fifth, 29 | [ai02](../benchmark_results/model-labels-1-fifth-ai02.json) | 2.29 | 2.25 | 4.50 |
| Third, 42 | [ai01](../benchmark_results/model-labels-1-third-ai01.json) | 35.32 | 36.09 | 54.61 |
| Third, 42 | [ai02](../benchmark_results/model-labels-1-third-ai02.json) | 41.83 | 42.23 | 54.81 |
| Fourth, 59 | [ai01](../benchmark_results/model-labels-1-fourth-ai01.json) | 1.94 | 1.94 | 4.08 |
| Fourth, 59 | [ai02](../benchmark_results/model-labels-1-fourth-ai02.json) | 2.20 | 2.20 | 4.64 |

Each solver matched all 780 trials per host. Z3 checked the SAT
assignments. Both BSAT builds produced identical assignment hashes.
All 62 distinct UNSAT exports per host passed drat-trim with unchanged
clause and proof hashes. These certificates cover the Boolean formulas.
The model and translation tests above exercise separate obligations.

Both BSAT builds also matched all 240 Calysto repeats per host.
Mean time changed from 73.53 to 73.45 ms on
[ai01](../benchmark_results/model-labels-1-recheck-ai01.json) and
from 87.51 to 87.10 ms on
[ai02](../benchmark_results/model-labels-1-recheck-ai02.json).

The 1,024-input comparison allowed one second per solver per case.
The previous column comes from lesson 66. All 130 tracked cases
still passed on both hosts.

| Host | Previous BSAT | Updated BSAT | Bitwuzla | Updated BSAT peak MiB |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/model-labels-1-wide-ai01.json) | 641 | 639 | 501 | 340.5 |
| [ai02](../benchmark_results/model-labels-1-wide-ai02.json) | 649 | 650 | 521 | 335.1 |

Rows 217 and 495 timed out on ai01. Row 869 finished on ai02.
The next table counts matches out of twelve paired trials per build,
using both orders on each core. Row 495 was added separately after
its timeout in the larger run. Indices start at zero.

| Row | [ai01](../benchmark_results/model-labels-1-cutoff-ai01.json) before → after | [ai02](../benchmark_results/model-labels-1-cutoff-ai02.json) before → after |
|---|---:|---:|
| 217 | 12 → 12 | 12 → 12 |
| 228 | 0 → 1 | 12 → 12 |
| 316 | 0 → 0 | 7 → 5 |
| 495 | [12 → 12](../benchmark_results/model-labels-1-extra-ai01.json) | [12 → 12](../benchmark_results/model-labels-1-extra-ai02.json) |
| 617 | 12 → 12 | 12 → 12 |
| 869 | 0 → 0 | 4 → 2 |
| 890 | 12 → 12 | 12 → 12 |
| 1020 | 0 → 0 | 0 → 0 |

On ai01 the median time for row 217 changed from 957 to 945 ms,
and for 495 from 825 to 823 ms. Both losses disappeared in the
paired runs. The gain on ai02 also failed to repeat reliably.
These retired inputs are useful for detecting regressions. A new
competition estimate still needs independent inputs.

## Reproduce

From the repository root, run the local checks. The standalone test
intentionally emits nine diagnostics. The differential run requires
Z3 on PATH. The [report checks](../benchmarks/test_model_label_study.py)
run offline.

```sh
make -C logic -j5 test
make -C logic -j5 sanitize
make -C logic -f tests/rollback.mk rollback
UBSAN_OPTIONS=halt_on_error=1 make -C logic -f tests/rollback.mk MODE=sanitize rollback
python3 -B logic/tests/test_theories.py logic/build/release/bsat-smt --z3
python3 -B logic/benchmarks/test_report.py
```

Use the [reference tools and input caches](64-forced-shifts.md#reproduce)
on each Linux host. The control builder checks the reconstructed
source digest before compiling the lesson 66 build.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --model-labels "$d/base"
for group in fifth third fourth recheck
do
    python3 -B logic/benchmarks/model_label_pair.py "$d/base" "$group" "$d/$group.json"
done
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/cutoff.json" 217 228 316 617 869 890 1020
python3 -B logic/benchmarks/model_label_lifetimes.py "$d/lifetime.json"
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/extra.json" 495
```

## Try it

Change just the first annotation of the example to
`(! (f #x1) :named result)`. What happens to the second model and
the final query?

**Answer.** The name now always looks up f(1), which both models
fix to 7. In the second model hit stays true and f(x) is 3. The
final assertion that result differs from f(x) is satisfiable.
