# 51. How much space does a clause need?

Suppose the SMT front end has already translated a formula to a list
of clauses, as in [lesson 2](02-bit-blasting.md). Before the solver
makes its first decision, how much memory does it need to find the
clauses affected by that decision?

## Follow one watch

Let a, b, c and d be Boolean variables. Write OR as ∨ and negation as ¬.
Consider these clauses, all of which must hold.

| Clause | Signed integers | Initially watched literals |
|---|---|---|
| a ∨ b ∨ c | 1 2 3 | a, b |
| ¬a ∨ b | −1 2 0 | ¬a, b |
| c ∨ d | 3 4 0 | c, d |

The zero pads a short row. A *literal* is a variable or its negation.
A *watch* puts a clause on the list to visit if that literal becomes
false. Two watches suffice for a clause with at least two distinct
literals. While both watched literals remain unassigned, that clause
cannot force either one. A true watched literal already satisfies it.

Set a to false. The first clause still has b and c available. Move its
watch from a to c. Now set b to false. Only c can satisfy the first
clause, so the solver must set c to true. This is *unit propagation*.
The second clause was already satisfied by ¬a.

Initially b needed two entries and c needed one. After the move c needs
two. A fixed array with one slot per initial watch would overwrite the
next list or lose the new entry. To see why losing an entry matters,
set c false next instead of b. Without the new watch on c, the solver
could miss the obligation to set b true.

## Allocate once, allow growth

[The batch API](../../competition/c/API_CONTRACT.md#input-and-numbering)
consumes rows of three integers. The caller retains ownership. Here is
the example as a C test after including `bsat.h` and `assert.h`.

```c
const int rows[][3] = {{1, 2, 3}, {-1, 2, 0}, {3, 4, 0}};
const int assumptions[] = {-1, -2};
bsat *s = bsat_create(BSAT_ABI_VERSION, BSAT_REUSE_LEARNTS);
assert(s && bsat_load_clauses3(s, rows, 3));
assert(bsat_solve(s, assumptions, 2) == BSAT_SAT);
assert(bsat_value(s, 3) == 3);
bsat_destroy(s);
```

1. [Count the input words](../../competition/c/src/bsat.c), including
   one terminator per clause. Save the original literals in order. A
   checkpoint or proof export may need them later.
2. [Normalize each clause](../../competition/c/src/solver.c) in the
   usual order. Drop tautologies, merge duplicates and account for
   assignments already forced by earlier rows. Count the two actual
   endpoints of every surviving non-unit clause. Counting the first
   two input columns would mishandle a ∨ a ∨ c, which needs a and c.
3. [Allocate one block](../../competition/c/src/watch.c) and give each
   nonempty list a slice of the requested length. Replay the normalized
   clauses in order to populate those slices. Binary clauses still
   record their partner literal directly.
4. When a list fills, copy it into a private allocation and mark it as
   independent. Neighbors keep their addresses. New variables can own
   new lists. A detached list's old slice stays allocated until the
   manager releases the entire block.

For W initial watch entries and V variables, counting and filling the
lists takes O(V + W) work after normalization. With three integers per
row, reading and normalizing N rows takes O(N) work apart from storage
growth. The ownership map costs one byte per allocated literal list.
[Capacity accounting](../../competition/c/src/accounting.c) includes
the whole block, the map, every private allocation and the two
literal-value entries per variable. Older estimates missed the last
item. A configured capacity ceiling can therefore trip sooner.

The [SMT caller](../src/solve.c) takes this path for fresh
[direct equations](49-named-equations.md) without a proof request or
cancellation callback. It preserves [lesson 50's numbering](50-input-order.md).
Retained queries, cancellable imports and SMT proof generation still
submit individual clauses. The C API also uses ordinary additions for
native LRAT and explicit capacity limits. These boundaries keep
cancellation points, prefix handling and proof IDs stable.

## Separate the effects

The [instrumented study](../benchmarks/watch_study.py) rotates five
configurations through five passes over the 20 Calysto inputs. Each
configuration uses the corrected accounting. The table sums the
median import CPU time per input. Peak RSS is the highest resident
memory reported by Linux for a solver process. It includes the SMT
front end and allocator effects. Owned capacity measures storage
requested by the SAT core at a particular instant.

| Import strategy | [ai01](../benchmark_results/watch-1-modes-ai01.json) seconds | [ai02](../benchmark_results/watch-1-modes-ai02.json) seconds | Highest RSS across hosts, MiB |
|---|---:|---:|---:|
| Individual clauses | 1.545 | 1.836 | 210.0 |
| Smaller individual lists | 1.654 | 1.970 | 206.0 |
| Exact input only | 1.516 | 1.657 | 200.3 |
| Shared watches only | 1.458 | 1.573 | 208.1 |
| Exact input and shared watches | 1.398 | 1.478 | 183.1 |

On `bin_eventlogadm_vc354406.smt2`, 1,113,292 of 3,090,782 initial
watch entries represented binary clauses. The same endpoints fit in
42,552,154 bytes of watch storage instead of 57,964,168. The retained
input shrank from 33,554,176 to 22,499,860 bytes. These changes saved
25.24 MiB of owned capacity at import. All 1,000 instrumented runs
matched. Conflicts, decisions, propagations and SAT assignments
agreed across modes for each input.

All 20 used less initial capacity. After search, six had larger watch
allocations. For `src_wget_vc18196.smt2` and `src_wget_vc18197.smt2`
this outweighed the input savings by 74,438 and 109,894 bytes
respectively. Median peak RSS fell slightly for both. This is why a
single measurement before search cannot predict the whole run.

## Compare the uninstrumented solvers

We rotated the lesson 50 control, the new build and Bitwuzla through
six rounds on all 42 retired inputs. Both BSAT builds used
`--simplify`. Every solver matched 252 of 252 trials per host under
the one-second limit, so mean wall time equals mean PAR-2 here.

| Host | Previous BSAT, ms | Updated BSAT, ms | Bitwuzla, ms | Peak RSS in the same order, MiB |
|---|---:|---:|---:|---|
| [ai01](../benchmark_results/watch-1-pair-ai01.json) | 71.3 | 63.1 | 55.7 | 209.9 / 183.0 / 146.0 |
| [ai02](../benchmark_results/watch-1-pair-ai02.json) | 84.3 | 70.4 | 55.9 | 209.7 / 182.9 / 146.0 |

The timed queries include SAT model output. Z3 checked each assignment
after timing. Both BSAT builds returned identical assignments.
A separate proof run per distinct UNSAT query produced 20 checked
proofs per host with identical CNF and proof hashes to lesson 50.
This checks the unchanged proof route. The [API truth table](../../competition/c/tests/test_public_extensions.c)
and [exact export test](../../competition/c/tests/test_query_export.c)
also exercise a batch directly. The [allocation failure test](../../competition/c/tests/fail_alloc_driver.c)
covers failed imports and list growth.

On the older 1,024 development inputs, BSAT matched 641 against
Bitwuzla's 501 on [ai01](../benchmark_results/watch-1-wide-ai01.json)
and 650 against 520 on [ai02](../benchmark_results/watch-1-wide-ai02.json).
All 130 tracked cases passed. One ai01 answer from lesson 50 took
0.99995 s then and missed the limit this time. We repeated that case
on six cores with balanced order. Both versions solved 24/24 on
[ai01](../benchmark_results/watch-1-repeat-ai01.json) and
[ai02](../benchmark_results/watch-1-repeat-ai02.json), with median
times within 1 ms on each host. Those repeats leave the original score
unchanged. All these inputs have been used during development.
Simplification remains opt-in.

## Reproduce

From the repository root, run the [evidence checks](../benchmarks/test_watch_study.py)
and the C and SMT tests locally.

```sh
python3 -B logic/benchmarks/test_report.py
make -C logic -j4 test
make -C logic -j4 sanitize
make -C competition/c -j4 MODE=watch OPTFLAGS=-O2 test fault-test
```

For Linux use the cached first and third samples, pinned tools and
proof checker from [lesson 48](48-third-evaluation.md). The
[control builder](../benchmarks/scan_control.py) restores the previous
sources in a separate directory and checks their digest. The instrumented
study builds its own private solver. Use a new output directory on
each host.

```sh
make -C logic -j4 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --watch "$d/base"
python3 -B logic/benchmarks/watch_study.py "$d/modes.json"
python3 -B logic/benchmarks/calysto_pair.py "$d/base" "$d/pair.json" --watch
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/watch_retry.py "$d/base" "$d/repeat.json"
```

## Try it

In the opening example, suppose each watch takes eight bytes and c's
list doubles when the first clause moves. How many bytes of watch
entries does the manager own then, ignoring metadata?

**Answer.** The original six entries occupy 48 bytes. The new list
adds two entries, or 16 bytes. The manager owns 64 bytes even though
only six watches are live. It cannot free a single slice of the block.

[Previous](50-input-order.md) · [Contents](README.md) · [Next](52-watch-growth.md)
