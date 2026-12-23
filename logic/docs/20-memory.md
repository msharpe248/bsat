# 20. Following clause memory from translation to search

**Goal.** Locate a memory failure in an SMT solver. Decide whether
releasing the translator's copy of a formula is enough to finish a query.

## Where does a clause live?

The translator stores a generated clause in a row of three integers.
It pads shorter rows with zeros. On our Linux builds each row costs
12 bytes. An array that doubles when full can have room for many more
rows than it currently uses. For example, 4,206,816 clauses occupy about
48 MiB in an array with capacity for 8,388,608 clauses, or 96 MiB.

The [solver bridge](../src/solve.c) submits these rows to the SAT library
one at a time. The library builds its own representation. For some time
both copies exist, along with the expression graph, bit wires and SAT
data structures. Once SAT has accepted every clause, a fresh solve can
discard the rows. Incremental mode uses them to check whether the next
query can reuse the solver. It needs a separate lifetime analysis.

Two measurements help explain an allocation failure.

* **Virtual size** counts mapped address space, including pages the
  program has yet to touch. Our supervisor limits it to 1 GiB per process.
* **Resident size** estimates how much of the process is in physical
  memory at a given instant. Peak RSS is the largest resident size observed
  over the run. A large allocation can exceed the address-space limit
  even when the peak RSS looks comfortably below 1 GiB.

## Change one lifetime at a time

The [experiment](../benchmarks/memory_study.py) selects the six cases
where both hosts reported memory exhaustion during the five-second
diagnostics in [lesson 19](19-slices.md). It builds temporary versions
of the bridge. The SAT library, gate encoding and clause order stay fixed.

| Build | What changes |
| --- | --- |
| control | Only record memory at phase boundaries. |
| compact | Shrink the clause array to the used row count before submission. |
| release | Free the array immediately before search. |
| both | Apply both changes. |
| blocks | Copy into blocks of 65,536 clauses, then free each block after submitting it. |

The block experiment briefly holds an extra copy. This measures the
effect of releasing batches during submission. A production implementation
could generate the blocks directly. Each temporary build first passes the
256 mixed cases, including incremental checks. Each measurement uses
`--simplify` and a five-second process limit. The experiment also requests
proofs for the five UNSAT inputs with the control, combined and block builds.

## What happened?

The [ai01](../benchmark_results/slices-1-memory-ai01.json) and
[ai02](../benchmark_results/slices-1-memory-ai02.json) reports agree on
the following counts. Rows group the inputs by where the control failed.
The numbers in the last two columns count clauses successfully submitted.

| Input | Total clauses | Control | Blocks |
| --- | ---: | ---: | ---: |
| OISC SRLI-SAFE-512-512 | 13,947,074 | 6,587,913 | 7,117,901 |
| OISC SRL-SAFE-512-512 | 14,354,616 | 6,337,017 | 6,991,225 |
| Brummayer smulov4bw1024 | 7,896,542 | 7,849,071 | All |
| OISC SRLI-SAFE-256-256 | 4,206,816 | All | All |
| OISC SRL-SAFE-256-256 | 4,415,705 | All | All |
| Brummayer maxxormaxorand256 | 6,326,914 | All | All |

On the three inputs that already reached search, releasing the array
saved about 96 MiB of virtual space at that boundary. For example,
SRLI-SAFE-256-256 went from about 690 MiB to 594 MiB. Search could
still exhaust the remaining space. For smulov4bw1024 the block build
reached search with about 989 MiB already mapped.

**No variant solved any of the six inputs.** The release build timed out
once on ai02. All other decision attempts reported memory exhaustion.
For each proof configuration on each host two runs exhausted memory
and three timed out. No proof was produced and verified. These failures
are separate from the three slow certificate regressions in lesson 19.

The experiment rules out one simple fix for this set. Keep the release
solver unchanged. For the two largest submission failures, first measure
which parts of the translation produce the most clauses. For the cases
that reach search, measure SAT allocations by phase before changing how
the translator stores its rows.

## Reproduce

Use the [Linux setup](17-holdout.md#reproduce-the-study) with the
pinned inputs and DRAT-trim source. Run from the repository root.

```sh
make -C logic smt
python3 logic/benchmarks/memory_study.py logic/build/memory-new.json
```

Each snapshot records virtual KiB, resident KiB, translator buffer
capacity in bytes, total clauses and submitted clauses. The last
snapshot before a timeout can predate the actual peak. Run
`python3 logic/benchmarks/test_report.py RetiredStudyTests` to check
the stored reports offline.

## Try it

Would freeing the entire translator array immediately before search
allow the control to submit the last 47,471 clauses of smulov4bw1024?

**Answer.** No. The control fails before reaching that point.
Releasing batches earlier gets all clauses submitted, but the search
still needs more memory than the remaining budget allows.

[Previous](19-slices.md) · [Contents](README.md) · [Next](21-carries.md)
