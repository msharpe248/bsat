# 41. What changes when a switch is fixed?

Can you compare two multipliers without enumerating every input
word? Run [the example](../examples/control-split.smt2).

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/control-split.smt2
```

A Boolean switch selects one of two four-bit inputs x and y.
The [SMT-LIB](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
operator `bvmul` returns a product at the input width. The expression
`((_ extract 3 0) q)` selects the low four bits of a wider product q.
Zero extension fills new high positions with zeros. Sign extension
fills them with copies of the original high bit.

| Switch | First circuit | Second circuit in the first query |
|---|---|---|
| True | x × y | Low four bits of widened y × x |
| False | y × y | y × y |

The first query asks for a difference. Multiplication commutes, and
changing high input bits cannot affect lower product bits. Both
rows agree, so the answer is UNSAT. The second query removes the
second circuit's switch. Choose false, x = 2 and y = 3. Now the two
results are 9 and 6. The answer is SAT. Checking just the true row
would have given the wrong answer.

## A private table of gates

The [translator](../src/lower.c) already builds a Boolean circuit
and shares identical gates. A **wire** identifies a Boolean value,
and a negative wire denotes its complement. In a shared circuit,
the same wire on both sides of a comparison guarantees equality.
Different wires might still compute the same function.

The optional pass enumerates Boolean inputs and words up to three
bits wide, with a combined limit of four bits. That is at most 16
rows like the two above. All wider inputs stay symbolic. For each
row it starts with a clean table, substitutes constants for the
selected bits and evaluates gates in dependency order. This often
makes selectors disappear and reveals common arithmetic.

* Products use the first differing pair of low input wires to
  choose the operand order. This preserves the order across extensions
  whenever the shorter inputs already differ. Identical low columns
  can then share partial products and carries.
* In an addition the carry passes through when the two inputs differ.
  When they agree either input supplies the carry. Choosing the same
  one for both operand orders lets swapped addends share that gate.

The table records symbolic expressions without sending any clauses
to SAT. Every shortcut must therefore follow from the expressions
alone. A cache collision can lose a match. Only a full gate match
can reuse a wire. The pass never assumes that two different wires
disagree. Only a root that simplifies to false in **every** row
justifies a contradiction. An unresolved row, allocation failure or
ineligible circuit leaves the original encoding available.

The pass requires a conditional and at least two multiplication or
division operations. It skips circuits with partial word encoding
or alias tables, more than 4,096 terms, or more than 65,536 estimated
SAT variables or bit positions. One scratch table is reused across
rows. If the check succeeds, only the final query literal changes.
The ordinary gate definitions can survive an incremental pop.

## The last bit of a magnitude product

Sometimes the circuits agree on every bit except one whose value
is mathematically fixed. A p-bit signed word ranges from −2^(p−1)
to 2^(p−1)−1. Its magnitude, interpreted as unsigned, is at most
2^(p−1). Multiplying by a q-bit unsigned word gives a value strictly
less than 2^(p+q−1). The highest bit of a (p+q)-bit product must
therefore be zero.

For example, the magnitude of four-bit 1000 is 8. Multiplying by
15 gives 120, which still fits in seven bits. The tempting stronger
bound that every four-bit magnitude fits in three bits fails on
exactly that most negative input.

The recognizer checks the sign wire, the zero minuend, the identical
low p bits in both branches and the high zero padding. It follows at
most 32 concatenations or low slices that preserve all p positions.
Choosing the opposite sign or subtracting a different word invalidates
the bound. [The tests](../tests/test_control_cases.py) enumerate all
four-bit input pairs for those mutations too.

## A Boolean switch can also represent an increment

Some answer set programming (ASP) benchmarks count selected items.
The SMT translation represents a step with two implications. Let
g be a Boolean guard, y the previous counter and x the next counter.

```smt2
(assert (=> g (= (bvsub x y) #b001)))
(assert (=> (not g) (= x y)))
```

In this three-bit example the pair says exactly x = y + g modulo 8,
where false contributes zero and true contributes one. At y = 7 the
two possible next values are 7 and 0. In either case the subtraction
x − y equals the zero-extended guard, including across wraparound.
The equality x = y is equivalent to the negated guard.

Start the carry at g. Each next bit is the previous bit XOR the carry.
The carry for the following bit is the previous bit AND the carry.
Two clauses per bit require the computed value to agree with x.
The translator retains the exact subtraction and equality values for
other uses and model replay. A single implication would leave the
opposite case unconstrained. The rule requires both implications
as mandatory conjuncts, with exactly the same operands and guard.
The guard must already have been encoded when a substitution is made.
The pass skips incremental queries because a later pop can remove
a premise.

The threshold is a performance choice. Each guarded unit difference
of width w contributes w−1 possible carry positions. At a total of
8,192 the simplified solver tries the paired encoding and selects a
[lighter SAT configuration](../src/solve.c). Certificate runs retain
their proof configuration. The encoding costs linear time in the
number of terms plus the widths of the matched counters.

## What the profiles changed

We selected six UNSAT cases that Bitwuzla alone matched on both
hosts in the preceding [development run](40-product-bounds.md).
Three Calypto cases compare arithmetic circuits. Three ASP cases
encode hierarchical clustering with guarded counters.

On the old build, frontend compilation took at most 36 ms, lowering
at most 10 ms and clause submission at most 63 ms. Of the six SAT
calls on each host, five used the entire two-second search budget.
The sixth finished in 1.1–1.2 seconds. The two biggest ASP encodings
ran out of time before making a single decision. This led us to try
lighter preprocessing as well as changing the counter circuit.

The [paired runs](../benchmarks/word_study.py) used a one-second
wall limit and a 1 GiB address-space limit. They alternated build
order across two passes, including SAT output in the deadline and
checking the returned assignments separately. Each comparison used
the same lesson 40 control.

| Group | ai01 before | ai01 after | ai02 before | ai02 after |
|---|---:|---:|---:|---:|
| Six focus inputs | 0/12 | 12/12 | 0/12 | 12/12 |
| Other 134 Calypto and ASP inputs | 89/268 | 92/268 | 100/268 | 101/268 |
| Seven other shared misses | 0/14 | 0/14 | 0/14 | 0/14 |

The three Calypto inputs finished in under 4 ms each. The clustering
cases took 97–518 ms. Each host verified all six focus proofs and
16 neighboring proofs with DRAT-trim. Z3 replayed 60 neighboring SAT
answers on ai01 and 69 on ai02. A proof covers the CNF that was
actually submitted. In particular, a proof of a folded contradiction
does not establish the correctness of the symbolic pass itself.

### Why we rejected the first counter policy

The pilot tried lighter preprocessing on any batch of 256 guarded
increments. It solved 11 of 12 focus trials on ai01 and 12 on ai02.
Adding direct counters at that same threshold still missed one trial
on ai01. More importantly, it reduced neighboring matches from 88
to 72 on ai01 and from 98 to 78 on ai02. Short counters in Hamiltonian
path and graph coloring problems were among the losses.

The revised policy counts possible carry positions. It also reuses
the negated guard for the equality test. The [DIMACS comparison](../benchmarks/word_compare.py)
shows that it restored the old translation for every neighboring
input that lost a match in the broad trial. Both changes were tested
together, so these timings cannot isolate their individual effects.

The final CNF changed on all six focus inputs and 25 neighbors. It
stayed identical on the seven remaining misses and all 41 inputs
from [lesson 36](36-release-check.md). The ten source-level mask
certificates still passed. The additional Calypto case
`problem_16.smt2` went from two timeouts to two matches per host.
Both hosts also gained one trial on `sudoku.in1.smt2`.

### Independent source check

The [source checker](../benchmarks/check_control_cases.py) leaves the
original assertions in SMT-LIB, strips the expected answer and adds
one equality per narrow input. It uses Z3 on macOS with a ten-second
limit per query. In a direct trial Z3 confirmed `problem_14` and timed
out on the other two. Splitting the inputs gave the following results.

| Case | Narrow word widths | Settings | Z3 UNSAT |
|---|---|---:|---:|
| problem_14 | None | 1 | 1 |
| problem_10 | 1, 1, 1 | 8 | 8 |
| problem_21 | 3, 1 | 16 | 16 |

Every source assignment belongs to exactly one row of the corresponding
partition. Wider data words remain unrestricted, so the 25 checks cover
all three problems. Z3 never sees BSAT's clauses in this test. The
[offline checks](../benchmarks/test_gates.py) verify the enumeration
and recorded replies. Replaying the actual checks requires the inputs
and pinned solver.

The [small-circuit tests](../tests/test_control_cases.py) include a
wrong answer on just the last control setting, an input beyond the
four-bit budget, wraparound, missing guards and a pop that removes
a counter premise. The full suite ran 25,632 rewrite queries plus
128 large networks, with independent Z3 agreement.

## Wider comparison

The full pass ran each solver once on each of the 1,024 retired
inputs. PAR-2 is the mean time with two seconds charged for every
miss. Lower is better.

| Host | Simplified BSAT | Bitwuzla | BSAT PAR-2 | Bitwuzla PAR-2 |
|---|---:|---:|---:|---:|
| ai01 | 614 | 501 | 0.874 s | 1.096 s |
| ai02 | 623 | 523 | 0.855 s | 1.061 s |

Both hosts kept all 114 previous targets and solved the six new
ones. Excluding these 120 inputs gives 494 versus 445 matches on
ai01 and 503 versus 464 on ai02. Bitwuzla alone matched nine inputs
on both hosts, seven of which also appeared in the preceding list.
This is development data. The [release criteria](36-release-check.md)
still require a fresh sample.

Compared with the preceding run, BSAT gained nine cases on ai01 with
no losses. It gained eight and lost one on ai02. The lost case was
a blocked queens problem. It and a Hamiltonian path problem also lost
one paired trial each on ai02, despite byte-identical translations.
In [isolated repeats](../benchmarks/gate_repeat.py), both builds solved
each case six times out of six on each host. Z3 validated the models.
The original timeouts remain in the scores.

The separate 512-case regression suite retained 188 verified models
and 322 verified proofs per host. The same two sort errors remain.

## Reproduce the runs

Use `make -C logic test` for the offline checks. The archived
[reports](../benchmark_results/) use the prefix `gates-1-`. The
`pilot` and `broad` files record the discarded trials. To reproduce
the final comparison, start from the repository root with the
[lesson 40 caches](40-product-bounds.md) on each Linux host. The
control builder verifies the previous solver's source digest.

```sh
make -C logic smt
d="$PWD/logic/build/lesson41"
mkdir "$d"
python3 logic/benchmarks/scan_control.py --gates "$d/before"
cp -R logic/benchmarks "$d/before/logic/"
ln -s "$PWD/logic/build/bench" "$d/before/logic/build/bench"
ln -s "$PWD/logic/benchmark_results" "$d/before/logic/benchmark_results"
python3 "$d/before/logic/benchmarks/word_study.py" "$d/profile.json" --gates
for group in focus neighbors others
do
  python3 logic/benchmarks/word_study.py "$d/$group.json" --control "$d/before" --gates --group "$group"
done
python3 logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 logic/benchmarks/external_run.py "$d/dev.json" --run candidate --cpu 2
python3 logic/benchmarks/external_models.py "$d/dev.json" "$d/models.json" --cpu 2
python3 logic/benchmarks/external_proofs.py "$d/dev.json" logic/build/bench/drat-trim "$d/proofs.json"
python3 logic/benchmarks/gate_repeat.py "$d/before" "$d/repeat.json"
python3 logic/benchmarks/word_compare.py --gates "$d/before" "$d/dimacs.json"
python3 logic/benchmarks/mask_witnesses.py
```

On macOS with the [pinned reference programs](35-timed-models.md),
run the independent control check with a new output path.

```sh
python3 logic/benchmarks/check_control_cases.py logic/build/control-check.json
```

## Try it

Keep the first implication in the counter example and replace the
second with `(assert (=> (not h) (= x y)))` for another Boolean h.
Can the subtraction still be replaced by the zero-extended g?

**Answer.** No. Set g to false and h to true. Both implications
hold regardless of x and y. Choosing x = 3 and y = 1 gives a
difference of 2, while the zero-extended g is zero.

[Previous](40-product-bounds.md) · [Contents](README.md) · [Next](42-widened-loops.md)
