# 22. Making a wide circuit fit

**Goal.** Decide when a solver can omit an intermediate calculation,
recover its value for the user and measure the effect on SAT search.

## Do we need the result of a subtraction?

Suppose a circuit selects a value for a bus and checks whether the
bus changed. The [example](../examples/word-memory.smt2) uses two
Boolean controls, `p` and `q`. The operator `ite` takes its second
argument when its first is true and its third otherwise.

```smt2
(define-const inner Bus (ite q y x))
(define-const bus Bus (ite p inner y))
(define-const delta Bus (bvsub bus y))
(assert (distinct delta (_ bv0 8192)))
```

Work with four bits first. For x = 3 and y = 5, the only way to change
the bus is to choose x. That requires p to be true and q to be false.
Then delta is 3 − 5 modulo 16, or 14. Run the full 8,192-bit example
from the repository root. It prints just the four low bits of each
requested word.

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/word-memory.smt2
```

```text
sat
((p true) (q false) (((_ extract 3 0) inner) #b0011) (((_ extract 3 0) delta) #b1110))
unsat
sat
```

The second query requires q, which forces y on both paths. Popping
that assertion restores the first problem. Two rules explain how
the [translator](../src/lower.c) makes the first query smaller.

1. Combine the controls. `ite(p, ite(q, y, x), y)` selects x exactly
   when `p AND NOT q`. One Boolean gate replaces a whole word of
   selectors. If the inner choice also feeds another expression, keep
   it. The walk combines at most 64 nested choices at once.
2. Compare the operands directly. For width w, the
   [fixed-size bit-vector rules](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
   give subtraction modulo 2ʷ. The difference is zero exactly when the
   operands are congruent modulo 2ʷ. Each lies between 0 and 2ʷ − 1,
   so congruence means equality. Adding a negated operand works the
   same way. This shortcut needs a zero test. Replacing `x − y = 1`
   by `x = y` would reject x = 3, y = 2.

The original expression graph still determines the resource checks and
the result of `get-value`. A second walk from the root marks which
expressions need SAT wires after these rewrites. If another operation
uses delta as a number, that walk reaches the subtraction and keeps it.
After SAT, [model replay](../src/solve.c) evaluates the original graph
from the input assignments, compares every retained bit to the SAT
model and checks the root. This is how the example can print delta even
when there is no subtractor. For the first query the default translation
uses 335,870 clauses. Simplification uses 139,267.

## How many bits can be nonzero?

Consider an 8-bit counter that starts at either 2 or 5 and increments
once. Its maximum is 6, so three low bits suffice and the remaining
five are zero. A choice takes the larger bound of its two branches.
An addition takes the mathematical sum of its bounds. Modular reduction
can only decrease that sum.

Never wrap the bound itself. For example, an 8-bit counter bounded by
255 can become any byte after adding one. An 8-bit upper bound that
wraps from 255 to zero would force every result to zero. BSAT uses
a 32-bit bound with the maximum value reserved for unknown. If the sum
cannot be represented, it keeps all bits. A constant with any high
limb set also gets the unknown bound.

These rules apply with `--simplify` when the original estimate exceeds
65,536 SAT variables, there are conditional choices and carry positions,
and [slice sharing](19-slices.md) has no active alias table. Comparing
constants from the high end lets different values share the tests for
leading zeros. The gate table can grow to 2,097,152 entries, about
40 MiB on these builds. It checks up to 128 slots for an exact gate
match, falls back to a smaller table if allocation fails and releases
the table before SAT import.

## A witness can avoid the entire circuit

Take two 8-bit operands whose top halves are zero. Their largest
possible value is 15. The product 225 fits in an unsigned byte but
exceeds the signed maximum of 127. The same construction works in
the 1,024-bit signed overflow case, using 2⁵¹² − 1 for each operand.

The [bounded witness search](../src/solve.c) for wide products and division
first tries 2 and then fills the low half of each word with ones.
Boolean and one-bit inputs get 1. Only successful evaluation of the
entire original formula can return SAT. Two failed guesses say nothing
about UNSAT. Translation then proceeds as usual. The check requires a
root index below 16,384, at most 65,536 reachable bits and no term wider
than 4,096 bits. Proof requests, explicit variable or wire budgets and
cancellation callbacks bypass it. Asking for `--cnf-stats` still
constructs the circuit, even when a direct solve needs no clauses.

## What occupied the address space?

In [lesson 20](20-memory.md), freeing the translator's rows could not
by itself solve the six allocation failures. A [private probe](../benchmarks/capacity_probe.c)
now measures the SAT library's storage during import. After six million
clauses, the two 512-bit OISC safety checks still had more than half
their clauses to submit. Their last complete samples showed the
following capacities, rounded to MiB.

| Storage | SRLI | SRL |
| --- | ---: | ---: |
| Clause arena | 222 | 222 |
| Watch lists used for propagation | 220 | 226 |
| Original SAT input | 128 | 128 |
| Variable state | 122 | 122 |
| Clause references | 32 | 32 |
| Total SAT capacity including other allocations | 724 | 731 |
| Separate translator buffer | 192 | 192 |

The process limit was 1 GiB of address space. Allocator overhead,
other mappings and temporary growth also consume that space. Resident
memory counts pages actually in RAM and can be smaller. A failed
`realloc` records the requested new size, including the old portion.
Treat a sample marked incomplete as a diagnostic only.

After import, a fresh query now releases the translator buffer. An
incremental query retains its clause prefix. On reduced circuits with
at least one million clauses, fresh decisions use the
[reusable SAT configuration](../../competition/c/include/bsat.h).
This skips several full-database passes in the [SAT solver](../../competition/c/src/solver.c).
The fresh handle is still destroyed after the query. Proof export uses
the separate certificate configuration.

## Results on two Linux hosts

The table compares clause counts and the larger peak resident size
across the two hosts for each configuration. Both search columns use
the same new translation. The [paired driver](../benchmarks/space_search.py)
changes the SAT creation flags and allows 45 seconds of SAT search
within a 60-second process deadline. An asterisk marks allocation
failure before the search budget expired.

| Input | Old clauses | New clauses | Ordinary SAT, MiB | Candidate, MiB |
| --- | ---: | ---: | ---: | ---: |
| SRLI-SAFE-512-512 | 13,947,074 | 3,895,248 | 883\* | 497 |
| SRL-SAFE-512-512 | 14,354,616 | 4,255,256 | 901\* | 535 |
| SRLI-SAFE-256-256 | 4,206,816 | 1,552,098 | 407 | 191 |
| SRL-SAFE-256-256 | 4,415,705 | 1,732,138 | 465 | 228 |
| maxxormaxorand256 | 6,326,914 | 5,000,175 | 899\* | 656 |
| smulov4bw1024 | 7,896,542 | 7,896,542 | 7 | 7 |

**One new answer.** Z3 confirmed the overflow witness. The other five
returned `unknown` after consuming their SAT budgets on both hosts.
The separate eight-second instrumented runs reached search in all
five cases, including in proof mode. None produced a proof before the
deadline. These measurements provide no bound for an unlimited search.

| Saved reports | ai01 | ai02 |
| --- | --- | --- |
| Allocation samples | [Before](../benchmark_results/space-1-initial-ai01.json), [after](../benchmark_results/space-1-capacity-ai01.json) | [Before](../benchmark_results/space-1-initial-ai02.json), [after](../benchmark_results/space-1-capacity-ai02.json) |
| Translation and search | [Counts](../benchmark_results/space-1-operators-ai01.json), [paired runs](../benchmark_results/space-1-extended-ai01.json) | [Counts](../benchmark_results/space-1-operators-ai02.json), [paired runs](../benchmark_results/space-1-extended-ai02.json) |
| Targeted comparison | [72](../benchmark_results/space-1-before-ai01.json) → [73](../benchmark_results/space-1-after-ai01.json), [checks](../benchmark_results/space-1-evidence-ai01.json) | [72](../benchmark_results/space-1-before-ai02.json) → [73](../benchmark_results/space-1-after-ai02.json), [checks](../benchmark_results/space-1-evidence-ai02.json) |
| Three families | [48 → 48](../benchmark_results/space-1-neighbors-ai01.json) | [53 → 53](../benchmark_results/space-1-neighbors-ai02.json) |
| External development | [510 of 512](../benchmark_results/space-1-dev-ai01.json) | [510 of 512](../benchmark_results/space-1-dev-ai02.json) |

All 72 previous targeted matches survived on each host. The 73 answers
had 20 Z3 model checks and 53 DRAT-trim proof checks. Three additional
slow exports still exceeded five seconds and retained the independently
checked CNF hashes. The [148-case protocol](21-carries.md#how-the-experiment-caught-a-regression)
repeats disagreements and uses a majority. The paired solved sets were
identical within each host. One-second counts vary between runs, so
compare each candidate to its own control. The 512-script check covered
188 models and 322 proofs. Two input errors remain. A DRAT proof
certifies the emitted clauses. The translation itself still needs
separate validation. These are development data and simplification
remains opt-in.

## Reproduce

Run the [Linux setup](17-holdout.md#reproduce-the-study) from the repository
root. On the control sources, build the CLI, save the executable and
run the first two commands below. Repeat them with fresh paths after
rebuilding the candidate. Use the candidate for the remaining commands.

```sh
python3 logic/benchmarks/retired_study.py logic/build/scores.json
python3 logic/benchmarks/capacity_study.py logic/build/capacities.json
python3 logic/benchmarks/operator_study.py logic/build/operators.json
python3 logic/benchmarks/space_search.py logic/build/extended.json
python3 logic/benchmarks/retired_verify.py logic/build/scores.json logic/build/evidence.json
```

Follow [lesson 21](21-carries.md#reproduce) for the family and external
runs. The [offline checks](../benchmarks/test_report.py) run with
`make -C logic test`. The [rewrite suite](../tests/test_rewrites.py)
compares 128 additional large-network queries with an integer oracle
and optionally Z3. The [backend test](../tests/test_backend.c) checks
a 259-bit witness, resource limits and fallback after a missed guess.

## Try it

What happens if you replace the example's inner choice with
`(ite q x y)` and keep the assertion that the bus changed?

**Answer.** Both p and q must now be true. The value of delta stays
the same. Adding the assertion q still permits a model, so all three
queries return SAT.

[Previous](21-carries.md) · [Contents](README.md) · [Roadmap](../PLAN.md)
