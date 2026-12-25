# 57. Can we find a contradiction before building watch lists?

Consider a verification condition with three Boolean facts. If a
holds then b holds. If b holds then c holds. The program also tells
us that c is false. Is it possible for a to be true?

Run the [example](../examples/unit-chain.smt2) from the repository root.

```sh
make -C logic -j6 smt
logic/build/release/bsat-smt logic/examples/unit-chain.smt2
```

```text
unsat
sat
((a false) (b false) (c false))
```

The first query assumes a. The second drops that assertion with
`pop` and asserts its opposite. The small example illustrates the
reasoning. The implementation reserves the extra passes for
[large networks of equations](49-named-equations.md) where SAT
setup can dominate the cost of solving.

## Why go backwards?

Number a, b and c as 1, 2 and 3. In this hand translation of
the first query a negative sign denotes negation. Each row means
at least one of its literals must hold.

| Row | First pass, top to bottom | Second pass, bottom to top |
|---|---|---|
| `-1 2` | Two unknowns | Both literals false, contradiction |
| `-2 3` | Two unknowns | c is false, so b must be false |
| `-3` | Set c false | Already satisfied |
| `1` | Set a true | Already satisfied |

A **unit clause** has just one literal. A larger clause becomes
unit under a partial assignment if only one literal remains unknown
and all others are false. Assigning the last literal true is forced.
Every satisfying assignment must agree. Repeating this reasoning
preserves every solution, so finding a fully false clause proves
that the original formula has no solution.

The [two scans](../src/solve.c) keep one signed byte per variable
and read the original rows without changing them. Zero means unknown.
As soon as the scan finds a true literal or two unknown occurrences
it skips the rest of that row. For example, `x OR x` can force x,
but the scan skips it when x is unknown. The full solver can still
remove the duplicate and propagate the resulting unit.

**A scan that finds no contradiction says nothing about satisfiability.**
We discard the temporary values and pass the original clauses to the
complete backend. Even a failed allocation of the optional value table
uses this fallback. The computation is bounded by two passes, with at
most three literal checks per row per pass.

## Which queries can use it?

The final query is a required unit in a one-shot batch. Definitions
often come first, so reasoning in both directions can carry constraints
from the final unit back to earlier wires. Incremental sessions must
keep definitions separate from temporary assumptions. Proof requests
need a complete clause stream for the external checker. Both keep their
ordinary paths, as do callers that request cancellation polling.

The [backend tests](../tests/test_backend.c) check that the early
answer works with the backend disabled. They also submit the same
contradiction for proof generation and with a cancellation callback,
comparing every submitted literal with the lowering. A truth-table
test enumerates all 85 ordered rows of length zero through three
over two variables. For all 85³ = 614,125 triples of rows, every
reported contradiction must have zero satisfying assignments.
Each check also confirms that all input bytes were preserved.

## Where did the time go?

On [lesson 56](56-watch-replay.md), seven Calysto UNSAT cases
needed no decisions and no conflicts during search. They still
required importing about a million clauses each. The
[profile comparison](../benchmarks/unit_study.py) found zero backend
propagations on those seven after the change. All other Calysto
queries returned identical output and search counts in both builds.
The shared SAT library was identical in the two builds on each host.

| Group | ai01 mean ms, 56 → 57 | ai02 mean ms, 56 → 57 |
|---|---:|---:|
| Seven early contradictions | 115.35 → 54.60 | 154.45 → 67.85 |
| Other 13 Calysto queries | 90.21 → 93.70 | 104.52 → 106.27 |

The added work on misses is visible. Across the seven hits peak
RSS fell from about 142 MiB to 49 MiB, while Bitwuzla used about
31 MiB and still solved them faster. The [ai01](../benchmark_results/unit-1-study-ai01.json)
and [ai02](../benchmark_results/unit-1-study-ai02.json) reports record
the before and after search counts for all 20 cases.

## Compare the full 42-input group

Each solver matched every one of the 252 trials per host over six
rounds with a one-second limit including model output. Z3 replayed
the SAT assignments. All 20 independent drat-trim checks per host
passed with the same CNF and proof hashes as lesson 56. These proof
runs use the full backend even for the seven early contradictions.

| Host | Solver | Mean wall ms | Peak RSS MiB |
|---|---|---:|---:|
| [ai01](../benchmark_results/unit-1-pair-ai01.json) | Lesson 56 | 47.63 | 141.9 |
| ai01 | Lesson 57 | 38.57 | 126.5 |
| ai01 | Bitwuzla | 54.79 | 146.1 |
| [ai02](../benchmark_results/unit-1-pair-ai02.json) | Lesson 56 | 58.67 | 141.8 |
| ai02 | Lesson 57 | 44.77 | 126.5 |
| ai02 | Bitwuzla | 55.02 | 146.2 |

BSAT led on mean time on both hosts. The seven early contradictions
contribute a large part of the difference. This sample has already
guided development, so it cannot tell us how common such cases will
be on new projects. Simplification remains opt-in.

## Check the wider sample

Both hosts retained all 130 tracked cases. Across the 1,024 retired
queries BSAT matched exactly the same set on each host as in
[lesson 55](55-clause-import.md). A timeout costs two seconds
when computing the penalized mean (PAR-2).

| Host | BSAT matches | Bitwuzla matches | BSAT PAR-2 s | Bitwuzla PAR-2 s |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/unit-1-wide-ai01.json) | 641 | 501 | 0.828 | 1.096 |
| [ai02](../benchmark_results/unit-1-wide-ai02.json) | 650 | 521 | 0.807 | 1.063 |

The three cases that timed out in lesson 56 returned within the
deadline. Row 890 took 0.933 seconds on ai01. Rows 316 and 869
took 0.957 and 0.988 seconds on ai02. We repeated the same six
borderline cases as in lesson 56, twice per core in opposite orders.

| Row | [ai01](../benchmark_results/unit-1-cutoff-ai01.json) out of 12, 56 → 57 | [ai02](../benchmark_results/unit-1-cutoff-ai02.json) out of 12, 56 → 57 |
|---|---:|---:|
| 217 | 12 → 12 | 12 → 12 |
| 228 | 1 → 1 | 12 → 12 |
| 316 | 0 → 0 | 5 → 5 |
| 869 | 0 → 0 | 4 → 4 |
| 890 | 12 → 12 | 12 → 12 |
| 1020 | 0 → 0 | 0 → 0 |

The two builds tied on each row. These repeats give no reason
to credit the scans for a higher solve count in the wide run.

## Reproduce

From the repository root, run the solver suites and the offline
[watch](../benchmarks/test_replay_study.py) and
[unit scan](../benchmarks/test_unit_study.py) report checks.

```sh
make -C competition/c -j6 MODE=replay OPTFLAGS=-O2 test fault-test
make -C logic -j5 test
make -C logic -j5 sanitize
python3 -B logic/benchmarks/test_report.py
```

For each Linux host use the caches from [lesson 51](51-watch-storage.md).
The control builder checks the lesson 56 source digest. The profile
comparison checks that both builds use the same SAT library.

```sh
make -C logic -j6 smt
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --units "$d/base"
python3 -B logic/benchmarks/calysto_pair.py "$d/base" "$d/pair.json" --units
python3 -B logic/benchmarks/unit_study.py "$d/base" "$d/pair.json" "$d/study.json"
python3 -B logic/benchmarks/timed_pair.py "$d/wide.json" --run
python3 -B logic/benchmarks/cutoff_pair.py "$d/base" "$d/pair.json" "$d/cutoff.json" 217 228 316 869 890 1020
```

## Try it

Consider all four clauses formed by choosing either sign for x and
either sign for y in x OR y. Can the two passes prove UNSAT? Would
ten passes help?

**Answer.** Each truth assignment falsifies one of the four clauses.
The conjunction is therefore UNSAT. Both variables are unknown in
every row and there is no unit to start with. No number of identical
passes can make progress. The full solver can branch on x, which
forces both values of y in either branch.

[Previous](56-watch-replay.md) · [Contents](README.md) · [Next](58-fourth-evaluation.md) · [Roadmap](../PLAN.md)
