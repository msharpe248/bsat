# 16. Testing rewrites at their boundaries

Can a memory initialized to zero equal one initialized to 255? On a
one-bit address space, two writes can change every cell. Checking only
the initializers would give the wrong answer. This lesson uses that
example to show how to test an optimization and its limits.

## Constant arrays

```sh
make -C logic -j4 smt
logic/build/release/bsat-smt --incremental logic/examples/constant-arrays.smt2
```

In [the example](../examples/constant-arrays.smt2), `Memory` means an array
with one-bit addresses and eight-bit data. The common SMT-LIB extension
`((as const Memory) #xff)` gives every cell the value 255. The initializer
can also be a word expression. It must have exactly the element sort.
See [ArraysEx](https://smt-lib.org/theories-ArraysEx.shtml) for the core
read, write and extensionality axioms.

The first check equates ram to the uniform array of 255s. Inspect
the printed definition and the read at address 0. Writing 255 at
address 0 of a zero array still leaves address 1 at zero, so the
first assumption is UNSAT. Writing both cells makes the second
assumption SAT. The final value query evaluates equality to true.

[The reduction](../src/smt/theory.c) represents each base array with
a default word and a table of observations. An initializer fixes the
default. A store inherits it. A conditional chooses between its two
defaults with the same condition that selects the array.

For an address width w, count all stores of the compared sort.

* **Fewer than 2^w stores.** There is an address untouched by all
  those writes. In an original model, choose the value at that same
  address as each base array's default. Equal arrays must agree there.
  In the reverse direction, every read, write and disequality witness
  has an observed address. Giving all other cells their array's
  default extends the finite solution to a total array.
* **At least 2^w stores.** Every cell might have been overwritten.
  Include every index in the observations and allow different defaults.
  The number of added addresses is bounded by the number of stores.
  Repeated writes to one address still leave the other cells visible.

The [model interpreter](../src/smt/model.c) compares concrete indices
by value. A new equality request compares defaults only when some cell
remains unobserved. A default of 255 can have an explicit exception
of zero. Dropping all zero cells when printing would lose that exception.

## Generate fewer constraints

For a read after sixteen writes, start at the last write and follow
dependencies back toward the base array. At each step the answer is
either the written word or the parent read. If the index is exactly
the stored expression, the written word suffices. Constant arrays
return their initializer directly. Processing newer arrays first ensures
that each parent will see every requested read. Reads of a derived
array are already determined by these equations. Only base reads and
uninterpreted functions require separate functional consistency constraints.

Suppose 32 calls have arguments known to equal y. Instead of asserting
all 496 pairwise result equalities, link the other 31 results to one
representative. [Congruence closure](13-ground.md) determines which
calls can share a representative. Different groups of the same function
still need conditional consistency unless some corresponding arguments
are distinct constants. The grouping pass can still take quadratic time.

```sh
python3 logic/benchmarks/theory_sizes.py logic/build/release/bsat-smt
```

[The size probe](../benchmarks/theory_sizes.py) uses eight-bit indices
and words and asks for the default encoding with `--cnf-stats`. The
first family has a single read at a symbolic address. The second has
multiple calls at provably equal inputs. Counts compare the build before
these changes with the current one.

| Family | Earlier clauses | Current clauses |
|---|---:|---:|
| 8 stores | 29,858 | 1,186 |
| 16 stores | 176,074 | 2,314 |
| 16 calls | 8,514 | 2,634 |
| 32 calls | 31,362 | 5,322 |

Smaller formulas can still take longer to solve. See the
[dot product study](11-simplification.md) for a counterexample.

## Why the arithmetic checks terminate sooner

The following rules in [lower.c](../src/lower.c) run with
`--simplify`. They keep the source expressions available for replay.

* **Remainder equal to divisor.** For a nonzero unsigned divisor d,
  the remainder is strictly less than d. When d is zero the remainder
  equals the dividend x. Thus `(= (bvurem x d) d)` holds exactly when
  both inputs are zero. In the development case x is the complement
  of d, so they cannot both be zero.
* **Widening division.** Zero-extending both inputs preserves unsigned
  quotient and remainder in the original low bits. Even division by
  zero gives all ones for the quotient and the unchanged dividend for
  the remainder. The matcher requires identical low wires, zero high
  wires and the same projection from both dividers. Sign extension
  would invalidate the argument.
* **Conditional equality.** Signed division and remainder can be
  written using magnitudes or separate sign cases. Try both values
  of each encountered control literal. An equality folds to true
  only if every branch has identical terms or matching operations
  on equivalent children. The limit is three control literals and
  192 visits shared by the branches. A mismatch or an exhausted
  budget falls back to ordinary encoding.
* **Single-bit sums.** Clearing the lowest set bit of x gives
  `x & (x − 1)`. A zero result means at most one bit was set. Require
  a separate nonzero fact before concluding that exactly one was set.
  Two distinct such words have disjoint bits, so addition sets two
  bits with no carry. Requiring their sum to contain at most one bit
  is contradictory. Only unconditional conjuncts count. The scan
  tracks at most 64 candidate disequalities. A contradiction changes
  only the current query literal, leaving retained gate definitions
  usable after pop.

## Check the boundaries and the evidence

```sh
python3 logic/tests/test_rewrites.py logic/build/release/bsat-smt
# Optional independent checks with Z3 on PATH
python3 logic/tests/test_rewrites.py logic/build/release/bsat-smt --z3
python3 logic/tests/test_models.py logic/build/release/bsat-smt --cases 256 --z3
python3 logic/benchmarks/test_report.py
python3 logic/benchmarks/external_run.py logic/benchmark_results/external-1-words-ai01.json
```

[The regression generator](../tests/test_rewrites.py) checks 1,384
queries in default, simplified and simplified incremental modes. It
omits subsets of premises, changes high bits and divisors, changes a
single conditional branch and permutes writes over small domains.
The optional Z3 run agrees with those expected answers. The
[model suite](../tests/test_models.py) also feeds array definitions
back through a fresh BSAT process.

The [earlier comparison](14-external.md) used the same 512 scripts
and one-second deadline. Both hosts matched the same five additional
UNSAT labels. The default still matched 498. With simplification, the
only misses were the two inputs that mix Bool with one-bit words.

| Host | Earlier matches | New matches | Earlier PAR-2 (s) | New PAR-2 (s) |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/external-1-words-ai01.json) | 505 | 510 | 0.03271 | 0.01069 |
| [ai02](../benchmark_results/external-1-words-ai02.json) | 505 | 510 | 0.03273 | 0.01089 |

The [ai01 models](../benchmark_results/external-1-words-models-ai01.json)
and [ai02 models](../benchmark_results/external-1-words-models-ai02.json)
each cover 188 SAT answers. Z3 accepted 186 and Bitwuzla the other two.
[DRAT-trim verified 322 proofs](../benchmark_results/external-1-words-proofs.json)
regenerated from the matching source version. Some rewrites reduce a
query to conflicting Boolean units. A proof of those clauses can be
very short. It does not independently prove that the word-level rewrite
was valid. The small oracles and separate solver checks test that step.
Use [lesson 14's procedure](14-external.md#reproduce) to rerun the
measurements. This set informed the implementation. Use unseen
families for any claim about competition performance.

## Try it

If two writes target the same one-bit address, can they turn a zero
array into a uniform array of 255s?

**Answer.** No. There are two writes but only one distinct address.
The other cell stays zero. Enumerating the two possible addresses
detects that difference even when the target is symbolic.

[Previous](15-models.md) · [Contents](README.md) · [Next](17-holdout.md)
