# 38. How many masks can fit?

Can three nonempty sets of resources fit into two positions if no two
sets may share a position? Try the [example](../examples/mask-bound.smt2).

```sh
make -C logic smt
logic/build/release/bsat-smt --simplify logic/examples/mask-bound.smt2
```

The masks are two-bit vectors. Each 1 marks a resource in use. The
[SMT-LIB extraction](https://smt-lib.org/theories-FixedSizeBitVectors.shtml)
`((_ extract 0 0) a)` returns the low bit as a one-bit word. Requiring it
to differ from zero implies that a uses at least one position.

| Query | Required masks | Disjoint pairs | Result |
|---|---|---|---|
| First | a, b | ab, bc, ac | SAT with 01, 10, 00 |
| Second | a, b, c | ab, bc, ac | UNSAT |
| After pop | a, b, c | ab, bc | SAT with 01, 10, 01 |

The last query still *mentions* the ac exclusion inside an OR. The
other branch permits a = c. Counting that edge would incorrectly
turn the final SAT answer into UNSAT. Similarly, treating every declared
mask as nonempty would reject the first assignment.

## A small reason for a large contradiction

[Lesson 37](37-disjoint-masks.md) tried assigning the first available
bit to each mask. A failed guess can mean that earlier choices need
to change. To establish impossibility, look for a **clique**, a set of
vertices with an edge between every pair. Vertices here represent
masks known to be nonempty. Edges represent required zero intersections.

Select one set bit from each member of a clique. Each selected position
must be different because the corresponding masks are pairwise disjoint.
There are only w positions in a word of width w. Finding w + 1 such
masks proves a contradiction by the pigeonhole principle. A mask with
several bits set cannot avoid the argument.

The [translator](../src/lower.c) uses facts required by the query.
A nonzero word or a nonzero slice of that word establishes nonemptiness.
Both direct operands of a zero intersection must be variables. The
ordinary typing rules ensure equal widths along each edge. Duplicate
edges count once and self-edges are ignored by the clique search.

1. Start with the eligible vertices. Choose a vertex having the most
   remaining neighbors, breaking ties by term order.
2. Keep only its neighbors among the current candidates. Update degrees
   as vertices leave. Every remaining vertex is adjacent to **all**
   previous choices, so the selected vertices always form a clique.
3. If the selected count exceeds the word width, the query is impossible.
   Otherwise continue until the candidates run out.

For n vertices, building and maintaining the adjacency matrix takes
O(n²) space and O(n²) work after scanning the terms. Each vertex is
removed at most once. The search considers at most 512 vertices of
widths below 512. Exceeding the vertex budget, failing to allocate the
matrix or missing a clique leaves ordinary solving available. This
check uses the fresh simplified path. The default and incremental
paths keep their previous translations.

## What the proof covers

The simplified translation already has a true wire. As with other
contradiction checks it can assert the negation of that wire.
DRAT-trim can verify the resulting CNF without knowing anything about
sets. Consequently, checking the translation rule itself is essential.

The [source checker](../benchmarks/mask_witnesses.py) takes explicit
[lists of variable names](../benchmark_results/clique-1-witnesses.json)
and reads the pinned SMT-LIB files without running BSAT. It checks
that the names are different, that each has the specified width and
a nonzero premise, and that **every pair** has a zero intersection.
It accepts only the narrow command shapes in these files. It uses
the shared SMT token reader but does not use the C simplifier or its
greedy search. Removing one required assertion, including by turning
it into a comment, invalidates the example certificate in the
[negative controls](../benchmarks/test_cliques.py).

The [rewrite tests](../tests/test_rewrites.py) separately enumerate all
64 graphs on four vertices, all 16 choices of required vertices, and
widths 1, 2 and 3. For each graph the oracle evaluates assignments of
actual masks, including masks with multiple bits set. That supplies
3,072 new queries in each of the three solving modes.

## Where the time went

The [profiler](../benchmarks/mask_profile.py) times three regions of
a private build of the previous solver. It measures the translation
call, the clause submission loop and the whole SAT solve call, including
backend preprocessing. These are sums of process CPU seconds over all
ten UNSAT cases. Parsing, startup, checking and teardown are outside
the three calls. The SAT budget here was two seconds per input.

| Host | Translation | Submission | SAT solve | UNSAT / unknown |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/clique-1-profile-ai01.json) | 0.038 | 0.119 | 15.463 | 5 / 5 |
| [ai02](../benchmark_results/clique-1-profile-ai02.json) | 0.045 | 0.131 | 15.100 | 5 / 5 |

The [paired study](../benchmarks/disjoint_study.py) used ordinary builds
with one second of wall time, including SAT output. With both orders
on [ai01](../benchmark_results/clique-1-paired-ai01.json) and
[ai02](../benchmark_results/clique-1-paired-ai02.json), BSAT went from
11 to **20 distinct inputs out of 20**. That is 22 to 40 successful
trials per host. Every SAT assignment passed Z3 replay. Each machine
verified ten proofs with DRAT-trim. All ten source witnesses passed.
The slowest new UNSAT trial took about 0.131 seconds.

The [complete DIMACS comparison](../benchmark_results/clique-1-dimacs.json)
found exactly ten changed translations among the 41 retired inputs,
all ten confirmed UNSAT cases. On the other 21 inputs the old and new
builds each matched 9 of 42 trials on
[ai01](../benchmark_results/clique-1-other-ai01.json). On
[ai02](../benchmark_results/clique-1-other-ai02.json) they matched 9
and 8 respectively. The one lost trial involved the same borderline
`picorv32` case as in lesson 37.

The [isolated repeat](../benchmarks/mask_repeat.py) alternated the two
builds six times on a single core. Every trial matched. Median times
were 0.649 seconds for both builds on
[ai01](../benchmark_results/clique-1-repeat-ai01.json) and 0.708 versus
0.706 seconds on [ai02](../benchmark_results/clique-1-repeat-ai02.json).
The isolated runs used less concurrency. They did not reproduce a
consistent slowdown. The earlier timeout stays in the paired result.

## Does the result extend beyond these examples?

On the 512 external scripts, the simplified build matched 510 on both
[ai01](../benchmark_results/clique-1-dev-ai01.json) and
[ai02](../benchmark_results/clique-1-dev-ai02.json). Separate reruns
checked 188 models and 322 proofs per host. The two earlier sort errors
in `mul4mod.btor.smt2` and `modelgen1.btor.smt2` remain visible.

We also ran the [timed pair](../benchmarks/timed_pair.py) once on the
1,024 inputs from [lesson 17](17-holdout.md). This comparison uses
the one-second deadline and valuation requirements of
[lesson 35](35-timed-models.md). Z3 checked all returned assignments.
UNSAT matches here compare decisions with the labels. The separate
proof checks above cover the newer sample and external scripts.

| Host | Solver | SAT | UNSAT | Matches | Only this solver | Mean PAR-2 (s) |
|---|---|---:|---:|---:|---:|---:|
| [ai01](../benchmark_results/clique-1-wide-ai01.json) | BSAT simplified | 294 | 289 | 583 | 119 | 0.939 |
| ai01 | Bitwuzla | 262 | 241 | 503 | 39 | 1.094 |
| [ai02](../benchmark_results/clique-1-wide-ai02.json) | BSAT simplified | 304 | 295 | 599 | 111 | 0.912 |
| ai02 | Bitwuzla | 275 | 249 | 524 | 36 | 1.060 |

BSAT retained all 98 previously targeted inputs. Outside those inputs
the comparison was 485 to 469 on ai01 and 501 to 487 on ai02.
Bitwuzla alone solved 28 of the same inputs on both machines, including
six Noetzli and five Bruttomesso examples. These data have already
guided development. They do not establish a release result or isolate
the effect of the clique rule. The [original evaluation](36-release-check.md)
still stands and simplification remains opt-in.

## Reproduce

Run `make -C logic test` and `make -C logic sanitize` for routine checks.
The offline [report tests](../benchmarks/test_cliques.py) do not require
the archive. With the caches from [lesson 35](35-timed-models.md), use
`python3 logic/benchmarks/mask_witnesses.py` to check the ten source
certificates. Use `--create` with a new file path to generate them again.

For measurements, use a fresh output directory on each Linux host.
The [control builder](../benchmarks/scan_control.py) reverses the small
translation change in a private copy and verifies the source digest.
The profiler uses that copy. The remaining commands use the current
build. Run them sequentially to avoid contention.

```sh
make -C logic smt
d="$PWD/logic/build/lesson38"
mkdir "$d"
python3 logic/benchmarks/scan_control.py --mask "$d/before"
cp -R logic/benchmarks "$d/before/logic/"
ln -s "$PWD/logic/build/bench" "$d/before/logic/build/bench"
python3 "$d/before/logic/benchmarks/mask_profile.py" "$d/profile.json"
python3 logic/benchmarks/disjoint_study.py "$d/before" "$d/paired.json" --mask-baseline
python3 logic/benchmarks/disjoint_study.py "$d/before" "$d/other.json" --mask-baseline --other
python3 logic/benchmarks/mask_compare.py "$d/before" "$d/dimacs.json"
python3 logic/benchmarks/mask_repeat.py "$d/before" "$d/repeat.json"
python3 logic/benchmarks/external_run.py "$d/dev.json" --run candidate --cpu 2
python3 logic/benchmarks/external_models.py "$d/dev.json" "$d/models.json" --cpu 2
python3 logic/benchmarks/external_proofs.py "$d/dev.json" logic/build/bench/drat-trim "$d/proofs.json"
python3 logic/benchmarks/timed_pair.py "$d/wide.json" --run
```

## Try it

Four nonempty three-bit masks have all six pairwise exclusions except
the edge between a and d. Is the query impossible? What happens if
that edge is restored?

**Answer.** Give a and d the mask 001, b the mask 010 and c the mask
100. This satisfies the five exclusions. The sixth creates a clique of
four masks, requiring four different positions in a three-bit word.

[Previous](37-disjoint-masks.md) · [Next](39-word-choices.md) · [Contents](README.md) · [Roadmap](../PLAN.md)
