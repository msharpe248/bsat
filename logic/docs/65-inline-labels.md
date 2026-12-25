# 65. When does a name become visible?

Can the second operand of an equality use a name introduced in the
first? Try this assertion.

```smt2
(assert (= (! #x3 :named n) n))
```

Yes. The symbol n stands for the four-bit value 3. Reversing the
operands would give an undeclared name if n had no prior definition.
The annotation introduces a name for a term. It does not introduce
a new unknown for the solver to assign.

[SMT-LIB 2.7, section 4.1.6](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=62)
specifies **left-to-right postorder**. Visit the children from left
to right, finishing each one before proceeding. Process their parent
last. For a closed term, think of each finished label as a constant
definition whose body is already known. Here we study
`(! term :named symbol)` inside `assert`. [Lesson 66](66-command-labels.md)
extends this rule to definitions and assumptions.

## Walk through a simultaneous let

Run the [example](../examples/inline-labels.smt2) from the repository root.

```sh
make -C logic -j5 smt
logic/build/release/bsat-smt logic/examples/inline-labels.smt2
```

The script fixes x to 2 and then asserts the following formula.

```smt2
(assert (let ((a (! (bvadd x #x1) :named next))
              (b (bvadd next #x1)))
          (and (= a next) (= b #x4))))
```

| Step | Assertion-level names | Local names | What just happened |
|---|---|---|---|
| Enter the let | x | None | The assertion already constrains x. |
| Finish the first right-hand side | x, next | None | next names x + 1. |
| Finish the second right-hand side | x, next | None | Read next and compute 4. |
| Enter the body | x, next | a, b | Install both local bindings together. |
| Leave the body | x, next | None | Remove only a and b. |

Changing the second right-hand side to `(bvadd a #x1)` would be
an error here. The let is simultaneous. If an outer a existed,
that expression would use the outer a. The label next follows a
different rule and is available immediately after its annotation.

The example then uses a local named next. It hides the label for
one body. After the body the label is visible again. The first query
prints SAT and the values 0010 for x and 0011 for next. Popping the
assertion level removes the label, freeing its spelling for a Boolean
declaration. The second query returns SAT with next true.

## Separate the two lifetimes

The [name tables](../src/smt/names.c) store assertion-level names
and lexical bindings separately. Lookup tries the lexical table
first. Each table has its own hash buckets and a stack of entries.
Shortening one stack leaves the other untouched. An entry uses an
index to find its predecessor, so moving the table in memory cannot
invalidate a saved scope.

The [compiler](../src/smt/compile.c) already finishes child terms on
an explicit stack. When a labelled frame finishes, it installs the
typed term in the assertion-level table. Publishing on entry would
allow a name to refer to itself. Waiting until the end of the command
would reject the example above. The new traversal also removes the
extra scan that used to collect labels after compilation.

Each label records the number of active locals on entry. A reference
to one of those locals would leave a free variable in its definition.
Strict mode rejects it. Bindings introduced inside the labelled term
are allowed. A nested label checks its own boundary. The optional
[legacy expansion](62-let-labels.md) can save the substituted value
of an enclosing local. Neither mode allows duplicate definitions
in the active signature.

The compiler saves the assertion-level name count before it starts.
On a duplicate name, an ill-sorted root or a failed child, it drops
the new names and unfinished locals and leaves the old assertion
unchanged. The CLI stops at the first error. The [direct test](../tests/test_inline_rollback.c)
therefore checks the tables inside the compiler and then submits
a valid assertion that reuses the discarded names.

## Check the implementation

The [CLI cases](../tests/test_inline_names.py) exercise quoted symbols,
qualified identifiers, nested labels, arrays, uninterpreted sorts,
shadowing and both reset operations. A generator constructs 256
chains of named word operations from 1 to 129 bits. Python computes
the values modulo the word size. Each case shadows intermediate
names and then reads the original definitions again. BSAT and the
local Z3 reference agreed with all 532 expected answers across the
454 scripts in the [theory suite](../tests/test_theories.py).

The reset test is separate. With the default declaration scope,
[section 4.2 of the standard](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf)
clears definitions on `reset-assertions`. The local Z3 5.5.0 build
reported a duplicate when a script reused a label immediately after
that command. BSAT accepts the reuse. The differential chains use
a full reset between scripts.

## Check older inputs

The [paired study](../benchmarks/inline_pair.py) repeats the
[previous protocol](64-forced-shifts.md#measure-the-change) on
three retired samples. Both BSAT builds used `--simplify` and
enabled `--expand-let-names` on the fifth sample. The table shows
mean wall time in milliseconds across six rounds.

| Sample | Host | Lesson 64 | Updated | Bitwuzla |
|---|---|---:|---:|---:|
| Fifth, 29 | [ai01](../benchmark_results/inline-1-fifth-ai01.json) | 1.94 | 1.93 | 4.03 |
| Fifth, 29 | [ai02](../benchmark_results/inline-1-fifth-ai02.json) | 2.30 | 2.24 | 4.49 |
| Third, 42 | [ai01](../benchmark_results/inline-1-third-ai01.json) | 35.61 | 35.58 | 55.17 |
| Third, 42 | [ai02](../benchmark_results/inline-1-third-ai02.json) | 41.82 | 41.85 | 54.54 |
| Fourth, 59 | [ai01](../benchmark_results/inline-1-fourth-ai01.json) | 1.93 | 1.92 | 4.11 |
| Fourth, 59 | [ai02](../benchmark_results/inline-1-fourth-ai02.json) | 2.20 | 2.20 | 4.66 |

Each solver matched all 780 trials per host. Z3 replayed the SAT
assignments. All 62 distinct updated UNSAT exports per host passed
drat-trim. The two BSAT builds produced identical model hashes and
the proof reruns retained the earlier clause and certificate hashes.
Peak BSAT memory on the fifth sample stayed near 8 MiB.

Both builds matched all 240 Calysto repeat trials on each host.
Mean time changed from 73.56 to 72.59 ms on
[ai01](../benchmark_results/inline-1-recheck-ai01.json) and from
87.29 to 88.07 ms on [ai02](../benchmark_results/inline-1-recheck-ai02.json).

The larger comparison kept all 130 tracked cases. One earlier timeout
finished on ai02. That gain did not repeat in paired runs.

| Host | Lesson 64 matches | Updated matches | Bitwuzla matches | Updated BSAT peak MiB |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/inline-1-wide-ai01.json) | 641 | 641 | 500 | 338 |
| [ai02](../benchmark_results/inline-1-wide-ai02.json) | 649 | 650 | 521 | 335 |

The table below counts repeated matches within one second out of
twelve trials per build. Each core ran the two builds in both
orders. Row numbers start at zero. Row 869 on ai02 was the extra
match above. Keep watching row 228 on ai01.

| Row | [ai01](../benchmark_results/inline-1-cutoff-ai01.json) before → after | [ai02](../benchmark_results/inline-1-cutoff-ai02.json) before → after |
|---|---:|---:|
| 217 | 12 → 12 | 12 → 12 |
| 228 | 1 → 0 | 12 → 12 |
| 316 | 0 → 0 | 6 → 6 |
| 617 | 12 → 12 | 12 → 12 |
| 869 | 0 → 0 | 4 → 4 |
| 890 | 12 → 12 | 12 → 12 |
| 1020 | 0 → 0 | 0 → 0 |

These are regression checks on retired inputs. A new release
evaluation still requires independent inputs.

## Reproduce

Run these checks from the repository root. The standalone rollback
test also covers lessons 66 and 67 and prints nine expected diagnostics.
The final command requires Z3 on PATH.

```sh
make -C logic -j5 test
make -C logic -j5 sanitize
make -C logic -f tests/rollback.mk rollback
UBSAN_OPTIONS=halt_on_error=1 make -C logic -f tests/rollback.mk MODE=sanitize rollback
python3 -B logic/benchmarks/test_report.py
python3 -B logic/tests/test_theories.py logic/build/release/bsat-smt --z3
```

On each Linux host, use the same reference tools and caches as
[lesson 64](64-forced-shifts.md#reproduce). The control builder
checks the previous source digest. The [offline tests](../benchmarks/test_inline_study.py)
verify the recorded comparisons.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --inline "$d/base"
for group in fifth third fourth recheck
do
    python3 -B logic/benchmarks/inline_pair.py "$d/base" "$group" "$d/$group.json"
done
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/cutoff.json" 217 228 316 617 869 890 1020
```

## Try it

In a fresh session, what is the value of n inside the let body?
What does n mean in the final operand?

```smt2
(assert (and (let ((n false)) (and (! true :named n) (not n))) n))
(check-sat)
```

**Answer.** The local n is false. Its binding hides the label until
the body ends. The final operand reads the label, which is true.
The entire assertion is satisfiable.

[Previous](64-forced-shifts.md) · [Contents](README.md) · [Roadmap](../PLAN.md)
