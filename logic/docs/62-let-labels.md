# 62. What survives the end of a let?

Suppose x is a declared four-bit constant. Inside a `let` that
binds y, we want to name x + 1 and inspect the result later.

```smt2
(assert (let ((y #x3)) (= (! (bvadd x #x1) :named next) y)))
```

A term is **closed** if it has no free variables. The declared
constant x belongs to the signature. It can occur in a closed
term. The addition above makes no use of the local variable y,
so the label meets the [SMT-LIB closure requirement](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2025-07-07.pdf)
even inside the let. The earlier frontend rejected every label
under a let. Run the [closed example](../examples/closed-label.smt2)
with the updated frontend.

```sh
make -C logic -j6 smt
logic/build/release/bsat-smt logic/examples/closed-label.smt2
```

You should see SAT, the values 0010 for x and 0011 for next,
then UNSAT when the next assertion forbids 0011.

## Which bindings belong to a term?

The lesson 62 [compiler](../src/smt/compile.c) recorded the active name count
at the beginning of an assertion and on entry to each label.
Consider a table containing one declaration, a local binding outside
the label and a nested binding inside it.

| Binding index | Example | Can the label read it? |
|---:|---|---|
| 1 | Declared x | Yes |
| 2 | Surrounding let variable y | No |
| 3 | A variable introduced inside the labelled term | Yes |

The [name lookup](../src/smt/names.c) checks the index of the
binding selected by ordinary lexical lookup. A reference fails
when its index is above the assertion mark and at most the label
entry count. This catches an open subterm even if simplification
would later erase its dependency, as in `(or true y)`.

A nested label saves and restores the previous limit. A nested
let can shadow y, and that local use is legal inside the expression
that introduces it. The compiler installs all bindings of a let
only after evaluating every right-hand side. The implementation
uses indices so table growth cannot invalidate these limits. Each
lookup takes two extra comparisons at most. The traversal uses its
existing explicit stack.

## Read older scripts by substitution

The [second example](../examples/expanded-label.smt2) labels an
addition that reads two names declared by the surrounding let.

```smt2
(assert (let ((x #x3) (y x)) (= (! (bvadd x y) :named sum) #x5)))
```

By default the frontend reports the open term. The explicit
`--expand-let-names` compatibility option permits the label after
substituting the local expressions. It is an extension for legacy
scripts like the nine in [lesson 61](61-fifth-evaluation.md).

```sh
logic/build/release/bsat-smt --expand-let-names logic/examples/expanded-label.smt2
```

The declared x is 2. The local x is 3, but y takes the declared
value 2 because the bindings are simultaneous. The compiler records
the expression 3 + x using the original declaration. After the let,
x is still 2 and sum is 5. Evaluating the bindings sequentially
would instead give 6 and falsely make the assertion inconsistent.

Both modes respect push, pop and reset. The flag changes neither
the SAT search configuration nor the simplification default.
The lesson 62 build exposed labels only to subsequent commands.
[Lesson 65](65-inline-labels.md) separates lexical and assertion-level
names and makes completed labels visible within the assertion. The [frontend tests](../tests/test_smt.py) cover
shadowing, nested labels, qualified identifiers, duplicate names,
scope changes and name-table reallocation.

## Recheck the original queries

We retired the fifth evaluation before making this change. For the
[development comparison](../benchmarks/label_recheck.py), we used
the original prepared inputs, including all labels. Each machine
rotated three configurations through six rounds. Both BSAT runs
used `--simplify`.

| Host | Default label rules | Expanded labels | Bitwuzla | Expanded mean ms | Bitwuzla mean ms |
|---|---:|---:|---:|---:|---:|
| [ai01](../benchmark_results/labels-1-ai01.json) | 120 / 174 | 174 / 174 | 174 / 174 | 17.09 | 3.95 |
| [ai02](../benchmark_results/labels-1-ai02.json) | 120 / 174 | 174 / 174 | 174 / 174 | 21.14 | 4.39 |

On just the nine affected queries the compatibility mode averaged
1.75 and 2.00 ms against 4.05 and 4.50 ms. Z3 checked every SAT
assignment. For those nine queries the assignments also matched
BSAT's answers on the scripts with their unused labels removed.
All 13 distinct proofs per host passed drat-trim with unchanged
CNF and proof digests.

## Explain the remaining time

Two FuzzSMT formulas account for about 90% of the updated solver's
total elapsed time. A [private probe](../benchmarks/label_counts.py)
counts clauses added during each call to the restoring divider.
It checks total variable and clause counts against the ordinary
build. The [counts](../benchmark_results/labels-1-counts.json)
show where most of the SAT representation comes from.

| File | Answer | All clauses | Divider clauses | ai01 ms | ai02 ms |
|---|---|---:|---:|---:|---:|
| 7b6e4602.smt2 | UNSAT | 1,552,586 | 1,411,943 | 188.35 | 221.76 |
| d4af409b.smt2 | SAT | 1,339,371 | 1,286,449 | 254.28 | 329.42 |

A restoring divider tries a subtraction for each dividend bit.
Each trial can span the full divisor. Doubling both widths can
therefore quadruple the number of gates. Several operands in these
two scripts are one-bit results extended to 120 bits or more.
A sign-extended one-bit value is either all zeros or all ones.
A zero-extended one is either zero or one. A future encoding can
exploit those restrictions. Clause counts alone cannot tell us
how much time the change will save.

The 27 remaining queries averaged 1.96 and 2.29 ms for BSAT versus
3.39 and 3.81 ms for Bitwuzla. The table above the diagnosis
includes all queries. BSAT peak memory reached about 180 MiB
versus 28 MiB for Bitwuzla.

## Revisit the older slowdown

We also [repeated](../benchmarks/calysto_recheck.py) the 20 Calysto
queries from lesson 60 on the two builds from that lesson. Every
case ran on all six cores, in both solver orders per core.
Each build matched all 240 trials per host.

| Host | Lesson 59 mean ms | Lesson 60 mean ms | Pairs slower in lesson 60 |
|---|---:|---:|---:|
| [ai01](../benchmark_results/gray-1-recheck-ai01.json) | 78.74 | 79.12 | 122 / 240 |
| [ai02](../benchmark_results/gray-1-recheck-ai02.json) | 92.30 | 93.19 | 129 / 240 |

The mean slowdown remained below 1% on each host. On
`bin_eventlogadm_vc351381.smt2`, the newer build was slower
in seven of twelve pairs on each host. Keep watching this case.

## Reproduce

Continue in the same shell after the [lesson 61 commands](61-fifth-evaluation.md#reproduce).
The restored tree is temporary. Keeping its path fixed preserves
the proof checker's embedded source path. The first two commands
compare the earlier builds. Only then copy the updated frontend
into that temporary tree. The repository source files stay intact.

```sh
cd "$d/base"
python3 -B logic/benchmarks/scan_control.py --gray "$d/previous"
python3 -B logic/benchmarks/calysto_recheck.py "$d/previous" "$d/calysto.json"
python3 -B "$repo"/logic/benchmarks/scan_control.py --inline "$d/lesson64"
cp "$d/lesson64"/logic/src/smt/*.c "$d/lesson64"/logic/src/smt/*.h logic/src/smt/
make -C logic -j6 smt
python3 -B logic/benchmarks/label_recheck.py "$d/evaluation.json" "$d/labels.json"
python3 -B logic/benchmarks/label_counts.py "$d/counts.json"
```

Run the solver suites and the [offline evidence checks](../benchmarks/test_fifth_release.py)
in the original repository.

```sh
cd "$repo"
make -C logic -j5 test
make -C logic -j5 sanitize
python3 -B logic/benchmarks/test_report.py
```

## Try it

Is the labelled term in `(let ((x true)) (! (let ((x false)) x) :named f))`
closed? What happens if the inner right-hand side is changed from
`false` to `x`?

**Answer.** The original term is closed. Its only variable reads
the inner x, so f means false. With the change, the inner right-hand
side reads the outer x. The default mode rejects the open term.
Compatibility mode substitutes true and f means true.

[Previous](61-fifth-evaluation.md) · [Contents](README.md) · [Next](63-wide-division.md) · [Roadmap](../PLAN.md)
