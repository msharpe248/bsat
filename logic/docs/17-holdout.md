# 17. Does simplification generalize?

Suppose we fix every timeout on a list of examples. Should we turn on
those fixes for everyone? [Lesson 16](16-rewrites.md) ended with 510
matches on 512 scripts. We had read the failures while designing the
rewrites. To find out how well they transfer, we need different examples.

A **holdout** is a collection whose results play no role in choosing the
candidate. Before solving anything, fix the source version, selection
rule, comparison solver and pass criteria. After using a result to direct
development, retire that sample to the regression suite. Running it again
is useful for measuring a change. A fresh release decision needs new data.

## How to read the scores

A SAT label predicts that at least one assignment works. An UNSAT label
predicts that none does. A **match** means the solver exited successfully
with the labelled answer by the deadline. We check the evidence separately.

Consider three cases with a one-second budget each. A solver takes 0.2 s
and 0.4 s for two matches and immediately reports an unsupported command
on the third. Averaging just the matches gives 0.3 s. That calculation
rewards a solver for skipping difficult inputs. **PAR-2** charges twice
the deadline for each miss, including an unsupported input, an error
or an unknown result. The mean is (0.2 + 0.4 + 2) / 3, about 0.867 s.
A conflicting answer disqualifies the run even if it arrives late.

The [plan](../PLAN.md#how-we-will-judge-competitiveness) requires at least
95% of the reference's matches and at most 110% of its mean PAR-2 on
**each** host. We chose cvc5 on [development data](14-external.md).
Picking the fastest solver per file after seeing the answers would create
a comparison no single solver actually achieved. We compare integer
nanosecond totals on the same rows, before rounding the displayed means.
For a default change we also check for lost answers, incorrect results,
unsupported cases and missing evidence.

## Sampling

The [selector](../benchmarks/holdout.py) reads the QF_BV archive in the
[2025 non-incremental SMT-LIB release](https://zenodo.org/records/16740866).
The [manifest](../benchmarks/holdout-1.json) records the archive checksums,
input paths, project groups, labels, sizes, file hashes, normalized hashes
and any declared licenses. The source and contributor details remain
with the original files. An unspecified license means we found no license
field in the script. We publish the selection and measurements here and
keep the original scripts in the local build cache.

An initial inventory with a 128 KiB limit and a narrower project list
had too few SAT labels. We expanded the size limit and included more
projects, including scheduling and circuit checks, before running any
solver on the sample. Neither the labels nor the scoring rule changed.

* Start from a fixed list of projects, grouping related submissions. Limit
  files to 1 MiB, one plain check and one SAT or UNSAT label. Exclude
  session commands, result requests, solver options and the paths and
  source descriptions filtered by the selector. No solver gets to filter
  inputs by what it accepts or how fast it is.
* Screen against the 27 public and 512 external development scripts by
  basename. Also compare token sequences against those scripts, the 256
  generated examples and earlier archive members. Ignore metadata,
  whitespace and comments and number identifiers by first appearance.
  This catches many renamed copies. Reordered constraints or a different
  encoding of the same problem can survive.
* Within each label, rank files by seeded SHA-256 and cycle through
  families with cases left until 512 have been selected. Shuffle the
  combined list by a separate seeded rank. Small families can run out.
  Equal label counts and a file size ceiling give a controlled sample,
  with a different distribution from the full competition.

The final pool had 580 SAT and 3,214 UNSAT cases. The sample spans 27
families, with 410 files over the initial size limit. Of the 1,024
files, 279 declare CC BY 4.0 in a license field and 745 have no license
identified by the selector. A second pass reproduced the entire manifest
in order, including both hashes per case. The manifest SHA-256 is
`369e350793de8e9127bcfab83ea5657591099965e25bf881a5d462ca6c52a126`.

## Running the comparison

The [runner](../benchmarks/holdout_run.py) times the original files from
process launch through the decision and exit. Six workers on Linux CPUs
2 through 7 each run one solver at a time. For file number i starting at
zero, worker i modulo 6 runs all six tools in rotating order. Each process
has one second of wall time, 1 GiB of virtual address space and a 64 KiB
file limit. We repeat every sixteenth file in a separate pass, rotating
the start position again. Only the first pass counts. The two BSAT modes
share a binary. The earlier build uses the same SAT backend.

The [ai01 decisions](../benchmark_results/holdout-1-ai01.json) and
[ai02 decisions](../benchmark_results/holdout-1-ai02.json) are keyed by
the file SHA-256 in the manifest. Each row records the actual launch order,
reply, exit code, wall time, CPU time, peak memory and diagnostic. The
corresponding [ai01 evidence](../benchmark_results/holdout-1-evidence-ai01.json)
and [ai02 evidence](../benchmark_results/holdout-1-evidence-ai02.json)
include the digest of the decision report they check.

## Keep simplification opt-in

Both modes cleared the predeclared performance bar. With `--simplify`,
BSAT reached 116.6% and 117.9% of cvc5's match counts, at 92.5% and
91.8% of its PAR-2 on ai01 and ai02 respectively. No solver contradicted
a label. These are short decision runs, with separate checks for the
current BSAT modes. The result supports more work on simplification.
It leaves three concrete problems for a default change.

* **Regressions.** Compared with the default, simplification gained 55
  cases and lost eight on ai01. It gained 53 and lost six on ai02. In
  both runs 22 gains came from PSPACE. Three losses occurred on both
  hosts. Even the RWS scheduling family, whose total stayed at 13,
  exchanged one match for another.
* **Failures before an answer.** Simplified mode reported two CNF
  allocation or representation limits on each host. SAT clause submission
  also failed four times on ai01 and twice on ai02. All were in Brummayer
  and OISC. These count as misses. The diagnostic alone cannot establish
  why the backend rejected a clause. We saw no unsupported reply or crash.
* **Competition gap.** Bitwuzla led on both machines. Simplification
  solved 27 cases that Bitwuzla missed on each host, but missed 98 and
  99 that Bitwuzla solved. In Wienand, BSAT matched three of 14 against
  13 for all three other solvers. In log-slicing, Bitwuzla matched nine
  and eleven while BSAT missed all 39. On files over 128 KiB, simplified
  BSAT matched 81 and 92 of 410 against Bitwuzla's 110 and 119. Changing
  the reference after the run would move the goalposts. For the next
  independent evaluation, use Bitwuzla as the fixed reference.

The first host uses an Intel i7-11700KF and the second an AMD Ryzen 9
5900X. The table counts a result as unique if all five other configurations
missed that case on that host. CPU seconds are summed over the primary
pass. Memory is the largest resident set of any single run. The previous
build is `b116348`. The pinned references are Bitwuzla 0.11.1, cvc5 1.5.0
and Z3 5.5.0. Each solver ran with its own default settings except for
the explicit BSAT simplification flag.

## Decisions on the first pass

| Host | Tool | SAT | UNSAT | Matches | Timeouts | Other misses | Unique | PAR-2 (s) | CPU (s) | Peak MiB |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| ai01 | previous | 216 | 171 | 387 | 618 | 19 | 0 | 1.30536 | 696.38 | 881.2 |
| ai01 | default | 219 | 170 | 389 | 616 | 19 | 0 | 1.30339 | 696.41 | 884.6 |
| ai01 | simplify | 234 | 202 | 436 | 582 | 6 | 19 | 1.21650 | 660.82 | 866.8 |
| ai01 | bitwuzla | 265 | 242 | 507 | 517 | 0 | 50 | 1.08732 | 597.51 | 605.5 |
| ai01 | cvc5 | 194 | 180 | 374 | 650 | 0 | 12 | 1.31490 | 697.74 | 386.5 |
| ai01 | z3 | 222 | 207 | 429 | 595 | 0 | 8 | 1.21737 | 656.39 | 879.3 |
| ai02 | previous | 226 | 173 | 399 | 608 | 17 | 0 | 1.28744 | 694.33 | 869.4 |
| ai02 | default | 227 | 174 | 401 | 609 | 14 | 0 | 1.28510 | 694.08 | 869.8 |
| ai02 | simplify | 244 | 204 | 448 | 572 | 4 | 19 | 1.19590 | 653.68 | 866.8 |
| ai02 | bitwuzla | 273 | 247 | 520 | 504 | 0 | 54 | 1.06327 | 586.17 | 629.6 |
| ai02 | cvc5 | 197 | 183 | 380 | 644 | 0 | 14 | 1.30204 | 690.93 | 407.3 |
| ai02 | z3 | 224 | 208 | 432 | 592 | 0 | 8 | 1.21196 | 655.87 | 879.5 |

## Matches by family

Each entry gives ai01 / ai02. Gains and losses count cases that change
from a miss to a match or the reverse when enabling simplification.

| Family | Cases | Previous | Default | Simplify | Bitwuzla | cvc5 | Z3 | Gains | Losses |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| ASP | 121 | 29 / 32 | 29 / 34 | 29 / 35 | 35 / 42 | 8 / 11 | 25 / 26 | 5 / 3 | 5 / 2 |
| Averroes | 49 | 49 / 49 | 49 / 49 | 49 / 49 | 49 / 49 | 49 / 49 | 49 / 49 | 0 / 0 | 0 / 0 |
| BMC | 53 | 43 / 43 | 43 / 43 | 44 / 44 | 47 / 47 | 37 / 37 | 45 / 45 | 1 / 1 | 0 / 0 |
| Brummayer | 66 | 22 / 23 | 22 / 23 | 31 / 31 | 36 / 37 | 8 / 8 | 26 / 26 | 9 / 8 | 0 / 0 |
| Bruttomesso | 39 | 20 / 20 | 20 / 20 | 27 / 27 | 32 / 32 | 25 / 27 | 31 / 32 | 7 / 7 | 0 / 0 |
| Buchwald | 4 | 0 / 0 | 0 / 0 | 0 / 0 | 1 / 1 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Calypto | 19 | 8 / 9 | 8 / 9 | 8 / 8 | 11 / 11 | 8 / 8 | 10 / 10 | 0 / 0 | 0 / 1 |
| FFT | 16 | 4 / 4 | 4 / 4 | 4 / 4 | 5 / 5 | 1 / 1 | 4 / 4 | 0 / 0 | 0 / 0 |
| GRS | 20 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Gulwani | 6 | 5 / 5 | 5 / 5 | 5 / 5 | 5 / 5 | 4 / 4 | 6 / 6 | 0 / 0 | 0 / 0 |
| Hansen | 9 | 9 / 9 | 9 / 9 | 9 / 9 | 9 / 9 | 9 / 9 | 9 / 9 | 0 / 0 | 0 / 0 |
| MCM | 116 | 0 / 3 | 1 / 3 | 3 / 4 | 12 / 13 | 0 / 0 | 9 / 9 | 2 / 1 | 0 / 0 |
| Noetzli | 122 | 114 / 114 | 114 / 114 | 115 / 115 | 120 / 120 | 116 / 116 | 119 / 119 | 1 / 1 | 0 / 0 |
| OISC | 39 | 2 / 2 | 2 / 2 | 5 / 5 | 10 / 10 | 0 / 0 | 5 / 5 | 3 / 3 | 0 / 0 |
| P4DFA | 25 | 2 / 2 | 2 / 2 | 2 / 2 | 2 / 2 | 2 / 2 | 2 / 2 | 0 / 0 | 0 / 0 |
| PSPACE | 60 | 5 / 5 | 5 / 5 | 27 / 27 | 21 / 21 | 31 / 31 | 0 / 0 | 22 / 22 | 0 / 0 |
| RWS | 20 | 13 / 13 | 13 / 13 | 13 / 13 | 14 / 14 | 9 / 10 | 14 / 14 | 1 / 1 | 1 / 1 |
| Rubik | 7 | 4 / 4 | 4 / 4 | 3 / 3 | 3 / 3 | 0 / 0 | 2 / 3 | 0 / 0 | 1 / 1 |
| UCLID | 26 | 19 / 19 | 19 / 19 | 19 / 19 | 19 / 19 | 19 / 19 | 19 / 19 | 0 / 0 | 0 / 0 |
| UUM | 8 | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 | 0 / 0 | 0 / 0 |
| Ultimate | 16 | 15 / 15 | 15 / 15 | 15 / 15 | 15 / 15 | 15 / 15 | 16 / 16 | 0 / 0 | 0 / 0 |
| VS3 | 10 | 0 / 0 | 0 / 0 | 0 / 0 | 1 / 1 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Weber | 1 | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 | 0 / 0 | 0 / 0 |
| Wienand | 14 | 3 / 3 | 3 / 3 | 3 / 3 | 13 / 13 | 13 / 13 | 13 / 13 | 0 / 0 | 0 / 0 |
| float | 118 | 19 / 23 | 20 / 23 | 23 / 28 | 36 / 38 | 18 / 18 | 23 / 23 | 4 / 6 | 1 / 1 |
| log-slicing | 39 | 0 / 0 | 0 / 0 | 0 / 0 | 9 / 11 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| pipe | 1 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

## Repeatability

| Host | Tool | Subset matches | Repeat matches | Changed outcomes | Initial PAR-2 (s) | Repeat PAR-2 (s) |
|---|---|---:|---:|---:|---:|---:|
| ai01 | previous | 30 | 30 | 0 | 1.12509 | 1.12406 |
| ai01 | default | 30 | 30 | 0 | 1.12519 | 1.12321 |
| ai01 | simplify | 34 | 34 | 0 | 1.04051 | 1.04167 |
| ai01 | bitwuzla | 38 | 37 | 1 | 0.89974 | 0.91457 |
| ai01 | cvc5 | 27 | 27 | 0 | 1.19822 | 1.19661 |
| ai01 | z3 | 31 | 31 | 0 | 1.10112 | 1.09951 |
| ai02 | previous | 32 | 31 | 1 | 1.08496 | 1.10158 |
| ai02 | default | 32 | 31 | 1 | 1.08367 | 1.10062 |
| ai02 | simplify | 35 | 35 | 0 | 1.00890 | 1.01028 |
| ai02 | bitwuzla | 38 | 38 | 0 | 0.88956 | 0.89128 |
| ai02 | cvc5 | 27 | 27 | 0 | 1.19538 | 1.19503 |
| ai02 | z3 | 32 | 32 | 0 | 1.07819 | 1.08003 |

The simplified mode gave the same outcomes on all 64 repeated files on
each machine. The two machines differed on 16 of the full 1,024 cases
in that mode. A repeated subset can miss variation elsewhere.

## Why did a smaller encoding get slower?

After retiring the holdout, we [profiled](../benchmarks/holdout_losses.py)
all three cases lost on both hosts. The follow-up allowed five seconds,
alternated the two modes on core 2 and took three trials per mode. All
36 runs matched their labels. These times are medians in seconds from
[ai01](../benchmark_results/holdout-1-losses-ai01.json) and
[ai02](../benchmark_results/holdout-1-losses-ai02.json). Each pair goes
from default to simplified. Profiles and scores come from separate runs.

| Input | Clauses | Conflicts | ai01 | ai02 |
|---|---:|---:|---:|---:|
| ASP, Hamiltonian path, `gryzzles.30.lp` | 242,457 → 171,658 | 16,372 → 54,306 | 0.520 → 1.429 | 0.539 → 1.380 |
| RWS, workforce schedule, `Example_12` | 126,630 → 92,059 | 4,124 → 45,822 | 0.333 → 1.463 | 0.349 → 1.428 |
| Rubik, `7moves_mti_8-Atd_00004_bmc` | 38,160 → 25,314 | 35,120 → 98,464 | 0.796 → 2.598 | 0.771 → 2.527 |

A conflict occurs when the current partial assignment falsifies a
clause. The SAT solver learns from conflicts and backtracks. A smaller
encoding can change which literals propagate and which choices the
solver makes. On ai01 the first RWS trial spent about 0.32 s inside SAT
in default mode and 1.45 s there after simplification. The extra time
is visible in search. To identify the responsible rewrite, disable
one optimization at a time and compare these cases **and** the gains
on PSPACE and Brummayer. Clause count alone would have selected the
slower mode in all three examples.

## What counts as evidence?

For a SAT label, suppose a script declares two four-bit variables x and
y and asserts their sum equals 5. The assignment x = 2 by itself leaves
the checker free to invent y = 3. A broken model printer that dropped y
could pass that test. The [verifier](../benchmarks/holdout_verify.py)
requires one assignment for every declared constant in order, adds them
as equalities to the original constraints, and removes the expected
status. A separate solver must still return SAT. It tries Z3 first, then
cvc5 and Bitwuzla if needed. A conflicting answer fails immediately.

For UNSAT the verifier asks the same BSAT binary and mode to export the
CNF and a binary DRAT proof. DRAT-trim must accept that proof and reject
a negative control. This verifies a contradiction in the exported
clauses. A bad word rewrite or a faulty translation could still produce
the wrong clauses. The [small exhaustive tests](16-rewrites.md) provide
a second check on that risk.

Evidence is regenerated for every primary match in both current modes,
separately on each machine. Each child gets five seconds and a 256 MiB
file limit. Production time includes launching the solver, parsing,
solving again and printing the model or writing the certificate. Checker
time includes each external attempt. The saved hashes identify artifacts
for replay. The offline checks validate the reports and their coverage.
Rerunning the verifier checks the actual models and proofs.

### Evidence coverage

Z3 accepted every fixed model. The table sums elapsed seconds across
successful attempts, so parallel work can exceed the elapsed time of the
whole study. Proof totals include the successful retries. Failed attempts
and independent certificates are accounted for below.

| Host | Mode | Models | Model production | Z3 check | BSAT proofs | Proof production | DRAT check |
|---|---|---:|---:|---:|---:|---:|---:|
| ai01 | Default | 219 | 36.71 | 3.56 | 170 | 70.37 | 54.28 |
| ai01 | Simplify | 234 | 37.75 | 3.93 | 199 | 123.08 | 84.75 |
| ai02 | Default | 227 | 40.70 | 4.42 | 174 | 197.01 | 97.21 |
| ai02 | Simplify | 244 | 42.07 | 4.91 | 201 | 111.58 | 80.50 |

Nine proof exports on ai01 and eleven on ai02 exceeded five seconds.
A [separate retry](../benchmarks/holdout_retry.py) allowed 90 seconds
each for production and checking. Of these, six [on ai01](../benchmark_results/holdout-1-retry-ai01.json)
and eight [on ai02](../benchmark_results/holdout-1-retry-ai02.json)
verified. Each machine still timed out generating the same three
simplified proofs. The [backend](../../competition/c/src/bsat.c)
disables several optimizations in certificate mode. Asking for a proof
can change search substantially.

For those three cases, we independently certified the simplified
translation once on macOS. A [small driver](../benchmarks/holdout_dimacs.c)
uses the same frontend and `bl_dimacs` to write clauses before SAT
preprocessing. [Kissat 4.0.4](https://github.com/arminbiere/kissat/tree/8af8e56f174b778aef3aa45af9f739b2a5f492c2)
generated binary proofs and DRAT-trim verified all three. These
[separate results](../benchmark_results/holdout-1-independent.json)
cover `ext_con_060_016_0128`, `ext_con_048_001_0128` and
`umulov2bw0512`. Export and solving took 2.07 s in total, checking took
7.35 s. These are independent proofs of the translated formulas. The
BSAT proof timeouts remain in the Linux reports.

## Reproduce the study

At the repository root, the saved reports require only Python. The score
command prints each solver's totals, CPU time, peak resident memory in
KiB, cases solved only by that configuration, family comparisons and
repeat variability. The [tests](../benchmarks/test_report.py) include
renamed inputs, corruption of a late answer and missing evidence.

```sh
for host in ai01 ai02
do
    scores="logic/benchmark_results/holdout-1-$host.json"
    evidence="logic/benchmark_results/holdout-1-evidence-$host.json"
    python3 logic/benchmarks/holdout_run.py "$scores"
    python3 logic/benchmarks/holdout_verify.py "$scores" "$evidence"
    python3 logic/benchmarks/holdout_retry.py "$scores" "$evidence" "logic/benchmark_results/holdout-1-retry-$host.json"
done
python3 logic/benchmarks/holdout_certify.py logic/benchmark_results/holdout-1-retry-ai0?.json logic/benchmark_results/holdout-1-independent.json
python3 logic/benchmarks/test_report.py HoldoutTests
```

For a new run use a fresh Linux x86-64 checkout with CPUs 2 through 7
available on distinct physical cores, Python 3.9 or newer, a C compiler,
Make, Git, curl, tar and zstd. Use the source snapshot of this study.
The runner checks both source digests and the [reference executable
pins](../benchmarks/linux-x86_64.json). Downloading is explicit. The
compressed QF_BV archive alone is about 1.73 GB. To replay just the
selected files, omit `--audit` and the external development download.

```sh
mkdir previous
git archive b116348cd5521456ea9e1da1a12a69eda235bae9 logic/Makefile logic/include logic/src | tar -x -C previous
ln -s ../competition previous/competition
make -C previous/logic smt
make -C logic test
python3 logic/benchmarks/fetch.py --download --references
python3 logic/benchmarks/external.py --download
python3 logic/benchmarks/holdout.py --download --audit
curl -fLsS https://raw.githubusercontent.com/marijnheule/drat-trim/2e3b2dc0ecf938addbd779d42877b6ed69d9a985/drat-trim.c -o logic/build/bench/drat-trim.c
python3 logic/benchmarks/holdout_run.py logic/build/scores.json --run
python3 logic/benchmarks/holdout_verify.py logic/build/scores.json logic/build/evidence.json --run
python3 logic/benchmarks/holdout_retry.py logic/build/scores.json logic/build/evidence.json logic/build/retry.json --run
```

For the [independent proof step](../benchmarks/holdout_certify.py),
use a matching release build and provide the two retry files in host
order. On the Mac we used the pinned Kissat build above and
[DRAT-trim](https://github.com/marijnheule/drat-trim/tree/2e3b2dc0ecf938addbd779d42877b6ed69d9a985).
To repeat the profiling step on each original host, supply both decision
files in host order. Commands create new output files. Use fresh names
for a subsequent run. The saved hashes identify the scripts used at
each stage. We added retry handling and offline checks after the first
proof timeouts.

```sh
python3 logic/benchmarks/holdout_certify.py logic/benchmark_results/holdout-1-retry-ai0?.json logic/build/independent.json --kissat /path/to/kissat --checker /path/to/drat-trim
python3 logic/benchmarks/holdout_losses.py logic/benchmark_results/holdout-1-ai0?.json logic/build/losses.json
```

## Try it

A solver gains five matches and loses three. Can its PAR-2 get worse
under a one-second deadline?

**Answer.** Yes. Suppose the gains each cost 0.9 s and the losses used
to take 0.1 s. The gains save 5 × 1.1 = 5.5 s. The losses add
3 × 1.9 = 5.7 s. With all other times unchanged, the solver returns two
more answers but its penalized total increases by 0.2 s.

[Previous](16-rewrites.md) · [Contents](README.md) · [Next](18-regressions.md)
