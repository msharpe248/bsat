# 71. Can Byte be a byte?

A hardware description uses `Byte` for an eight-bit type. A signal in
the same design is also called `Byte`. Can an SMT client keep both
names when it asks whether the signal could equal 42?

```smt2
(define-sort Byte () (_ BitVec 8))
(declare-const Byte Byte)
```

Read the second line as “declare a constant called Byte of type Byte.”
SMT calls a type a **sort**. The first occurrence after `declare-const`
names a term. The second identifies its sort. Position tells the
reader which meaning to use.

## Run the example

From the repository root, run [namespaces.smt2](../examples/namespaces.smt2).

```sh
make -C logic -j5 smt
logic/build/release/bsat-smt --incremental logic/examples/namespaces.smt2
```

```text
sat
((Byte #b00101010) ((bump Byte) #b00101011) ((let ((Byte #x00)) (as Byte Byte)) #b00000000))
unsat
sat
((Byte #b00101010))
```

The first assertion fixes the signal to hexadecimal 2a, or decimal
42. Within a pushed level we define a function that adds one.

```smt2
(define-fun bump ((Byte Byte)) Byte (bvadd (as Byte Byte) #x01))
```

The parameter hides the signal inside the function. This is called
**shadowing**. The parameter sort and result sort still denote eight-bit
words. The qualification `(as Byte Byte)` asks for the term called
`Byte` at that sort. It checks the type without converting the value.

| Expression | Which term is used? | Value in decimal |
|---|---|---:|
| `Byte` | The outer signal | 42 |
| `(bump Byte)` | The signal is passed to the parameter, then incremented | 43 |
| `(let ((Byte #x00)) (as Byte Byte))` | A local bound to zero | 0 |

A pop removes the function and leaves both outer meanings of `Byte`
in scope. The next check assumes the signal differs from 42 and
returns UNSAT. The final check drops that assumption and reads back
42. Z3 5.5.0 also returned 42, 43 and 0 for the first three values,
using hexadecimal numerals.

## How lookup works

A **namespace** is a set of names used for a particular purpose.
[SMT-LIB 2.7, remark 2](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=26)
distinguishes sorts from terms. The [declaration rules](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf#page=66)
check duplicates within the relevant namespace. Here are three
consequences.

* A second declaration of the constant `Byte` is an error. Writing
  `|Byte|` makes no difference. Quotation preserves the spelling.
* An existing sort called `Byte` can coexist with a constant, a function
  or a [label](65-inline-labels.md) of that name. The term names still
  compete with one another.
* A built-in operator such as `and` remains a Boolean operator in term
  position. A user-defined sort can have that spelling. A user-defined
  sort cannot replace the built-in sort `Bool`.

A single lookup by spelling used to reject the second line of the
example as a duplicate. Simply allowing duplicate entries in one
table would still be wrong. Consider this smaller case.

```smt2
(define-sort W () (_ BitVec 4))
(assert (let ((W #x3)) (= (as W W) #x3)))
(check-sat)
```

There is no global term named W. Searching local terms first for
both occurrences of W would find the value 3 where the qualification
requires a sort. The correct result is SAT. Changing the binding to
`#x03` gives an eight-bit value, so the qualification must now fail.

The [name resolver](../src/smt/names.c) uses the following lookup order.

| Position | Search |
|---|---|
| Sort after a declaration, qualification or parameter | User sorts and the built-in sort syntax |
| Array index or element sort | Same sort lookup, then a check for a word sort |
| Term, including a function in operator position | Lexical terms, then assertion-level terms, with built-in operations recognized by the compiler |

A named term inside a let can use a sort whose spelling matches the
local variable. The term is still closed when that spelling appears
only in a sort position. Referring to the variable itself would
[capture a local value](65-inline-labels.md) and is rejected by
default.

The word, Boolean, array and abstract sort descriptors fit directly in
[table entries](../src/smt/session.h). A sort alias copies the descriptor.
An abstract sort declaration creates a fresh identity. This distinction
matters when two abstract sorts use the same width internally. Their
values cannot be compared for equality unless the sorts agree.

[Push and pop](../src/smt/main.c) save and restore both table lengths.
An insertion copies the spelling, and each bucket link stores an index
that survives reallocation. Undo removes names in reverse order.
A local binding ends at its lexical boundary. Rebuilding a temporary
label can change the term table while leaving the sort table intact.
The [model printer](../src/smt/model.c) finds the original abstract sort
by identity and uses its name in type positions. Only declared terms
and functions receive model definitions.

Name lookup hashes the spelling and searches one bucket. The expected
cost grows with the spelling length for a well-distributed table.
The worst case also includes all names in a bucket. Each sort entry
avoids the former separate allocation for a single sort descriptor.
The tables grow independently and keep capacity after a pop.

## Check the result independently

The [namespace tests](../tests/test_namespaces.py) generate 128 sessions
at widths from 1 to 129 bits. Python computes the expected sum modulo
the word size. The first check tests the sum, the second reuses a
popped name for a Boolean, and the third contradicts a surviving value.
The default and simplified incremental builds and Z3 agreed on all
384 answers. Other cases exercise labels, duplicate names, quoted
identifiers, resets and reuse after growing both tables by 512 entries.

The [model tests](../tests/test_models.py) include an abstract constant
sharing a name with its sort, a function sharing a name with an alias,
and an array whose index and array sorts share names with constants.
The expanded run checked 262 models per mode. In a fresh session Z3
first accepts the definitions and then rules out any violation of the
original constraints or reported values. The array-only cases also
replay in BSAT. These checks cover the exercised ground fragments.
Parameterized sort constructors, overloaded user functions and general
polymorphism remain open.

The proof test uses the fact that adding one to an eight-bit x
can give zero only when x is 255. It asserts both that the sum is
zero and that x differs from 255. Renaming the sort from `Word` to
`x` leaves the constraints unchanged. The two queries produced
byte-identical CNF and DRAT files. The pinned drat-trim checker
verified both proofs.

## Memory and lookup time

The [memory runner](../benchmarks/namespace_memory.py) declares
8,192 eight-bit sort aliases and as many constants. Each constant
is fixed to a known value. The runner checks every value and asks
for an empty model after popping all declarations. One workload
keeps all pairs in scope together. The other uses 128 scopes of
64 pairs, reusing the same names after each pop.

The first two columns of measurements use distinct names such as
`s0` and `x0`. The third uses `s0` for both the sort and the term.
The previous solver rejected that input. Each cell gives maximum
resident KiB and median elapsed milliseconds over six incremental
runs. The runner uses all six orders, including startup and printing.

| Host | Workload | Previous KiB / ms | Updated KiB / ms | Updated with shared names KiB / ms |
|---|---|---:|---:|---:|
| [ai01](../benchmark_results/namespace-1-lifetime-ai01.json) | Together | 75,920 / 121.43 | 75,332 / 119.53 | 75,200 / 119.88 |
| [ai01](../benchmark_results/namespace-1-lifetime-ai01.json) | Groups of 64 | 3,556 / 27.25 | 3,508 / 26.51 | 3,528 / 26.44 |
| [ai02](../benchmark_results/namespace-1-lifetime-ai02.json) | Together | 75,880 / 142.71 | 75,184 / 138.17 | 75,308 / 137.25 |
| [ai02](../benchmark_results/namespace-1-lifetime-ai02.json) | Groups of 64 | 3,544 / 30.38 | 3,452 / 29.77 | 3,544 / 29.95 |

For 8,192 pairs in one scope, the updated distinct-name run used
588 KiB less peak memory on ai01 and 696 KiB less on ai02. Sharing
names changed the peak by at most 132 KiB relative to that updated
run. These are whole-process measurements. Small scopes reduce the
amount of live data, including the formula and SAT encoding.

## Competition regressions

The [paired comparison](../benchmarks/namespace_pair.py) follows the
[retired input protocol](67-model-labels.md#recheck-retired-inputs).
Both BSAT builds used simplification, with legacy let expansion on the
fifth sample. Times are mean milliseconds over six rounds.

| Sample | Host | Previous BSAT | Updated BSAT | Bitwuzla |
|---|---|---:|---:|---:|
| Fifth, 29 | [ai01](../benchmark_results/namespace-1-fifth-ai01.json) | 1.95 | 1.93 | 4.03 |
| Fifth, 29 | [ai02](../benchmark_results/namespace-1-fifth-ai02.json) | 2.29 | 2.24 | 4.46 |
| Third, 42 | [ai01](../benchmark_results/namespace-1-third-ai01.json) | 35.16 | 35.76 | 54.57 |
| Third, 42 | [ai02](../benchmark_results/namespace-1-third-ai02.json) | 41.79 | 41.87 | 54.81 |
| Fourth, 59 | [ai01](../benchmark_results/namespace-1-fourth-ai01.json) | 1.92 | 1.91 | 4.12 |
| Fourth, 59 | [ai02](../benchmark_results/namespace-1-fourth-ai02.json) | 2.20 | 2.19 | 4.61 |

Each solver matched all 780 trials per host. Z3 checked SAT assignments
and the two BSAT builds produced identical assignment hashes. All 62
distinct UNSAT exports per host passed drat-trim. The CNF and proof
hashes were unchanged. This checks the Boolean certificates. Verifying
the translation from SMT to CNF remains a separate obligation.

Both builds matched all 240 paired Calysto repeats per host. Mean
times went from 73.80 to 73.57 ms on [ai01](../benchmark_results/namespace-1-recheck-ai01.json)
and from 87.62 to 86.94 ms on [ai02](../benchmark_results/namespace-1-recheck-ai02.json).

The wider comparison allowed one second per solver per case on
1,024 retired bit-vector inputs. All 130 tracked cases passed.
The previous BSAT column comes from [lesson 70](70-solver-info.md#competition-regressions).

| Host | Previous BSAT | Updated BSAT | Bitwuzla | Updated BSAT peak MiB |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/namespace-1-wide-ai01.json) | 640 | 641 | 500 | 340.6 |
| [ai02](../benchmark_results/namespace-1-wide-ai02.json) | 651 | 650 | 522 | 335.1 |

The only changes for BSAT were a gain on row 730 on ai01 and a
timeout on row 1020 on ai02. The table gives matches in twelve
paired retries, with both run orders on each of six cores. Row
numbers start at zero.

| Row | [ai01](../benchmark_results/namespace-1-cutoff-ai01.json) before → after | [ai02](../benchmark_results/namespace-1-cutoff-ai02.json) before → after |
|---|---:|---:|
| 217 | 12 → 12 | 12 → 12 |
| 228 | 0 → 1 | 12 → 12 |
| 316 | 0 → 0 | 5 → 6 |
| 495 | [12 → 12](../benchmark_results/namespace-1-extra-ai01.json) | [12 → 12](../benchmark_results/namespace-1-extra-ai02.json) |
| 617 | 12 → 12 | 12 → 12 |
| 730 | [0 → 1](../benchmark_results/namespace-1-changed-ai01.json) | [12 → 12](../benchmark_results/namespace-1-changed-ai02.json) |
| 869 | 0 → 0 | 4 → 5 |
| 890 | 12 → 12 | 12 → 12 |
| 1020 | 0 → 0 | 0 → 0 |

On ai01 only one updated run solved row 730 on retry. Neither
build solved row 1020 on ai02 on retry. The one-pass results stand.
These data give little evidence of a repeatable speed change. The
[release assessment](coverage.md) requires a fresh evaluation.

## Reproduce

The standalone rollback test emits nine expected diagnostics. Use Z3
on PATH for differential checking. The [report tests](../benchmarks/test_namespace_study.py)
verify the saved measurements offline.

```sh
make -C logic -j5 test
make -C logic -j5 sanitize
make -C logic -f tests/rollback.mk rollback
UBSAN_OPTIONS=halt_on_error=1 make -C logic -f tests/rollback.mk MODE=sanitize rollback
python3 -B logic/tests/test_theories.py logic/build/release/bsat-smt --cases 256 --z3
python3 -B logic/tests/test_models.py logic/build/release/bsat-smt --cases 256 --z3
python3 -B logic/benchmarks/test_report.py
```

On each Linux host use the [reference tools and input caches](64-forced-shifts.md#reproduce).
The control builder verifies the reconstructed lesson 70 source digest.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --namespace "$d/base"
for group in fifth third fourth recheck
do
    python3 -B logic/benchmarks/namespace_pair.py "$d/base" "$group" "$d/$group.json"
done
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/cutoff.json" 217 228 316 617 869 890 1020
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/extra.json" 495
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/third.json" "$d/changed.json" 730
python3 -B logic/benchmarks/namespace_memory.py "$d/base" "$d/lifetime.json"
```

## Try it

Suppose we move the declaration of the signal `Byte` inside a pushed
level and pop it before declaring a new constant `other`. Can
`(declare-const other Byte)` still succeed? What about
`(assert (= other Byte))`?

**Answer.** The sort alias was defined at the base level, so the
declaration succeeds. The assertion fails because the signal has
left scope. Declare a new constant called `Byte` of the same sort
before asserting the equality and the result is SAT.

[Previous](70-solver-info.md) · [Contents](README.md) · [Next, output channels](72-channels.md)
