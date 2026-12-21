# Sequential competition baseline

Use `competition-baseline-aa772dee` as the control for future sequential
solver comparisons. The tag includes the [benchmark report](CHOICE_QUEUE.md)
and reproduces the tested package from `99699da` with SHA-256
`aa772dee5c9b0ea7d487520534351e0d897cc70f1d3c1a46a8240d3a66a1c9c3`.

To build the baseline archive from the repository root without changing
the current checkout, run

```sh
work=$(mktemp -d)
git archive competition-baseline-aa772dee build.sh run.sh LICENSE competition/c | tar -xf - -C "$work"
python3 "$work/competition/c/scripts/competition_package.py" "$work/bsat.tar.gz"
```

Compare future entries against this archive with the same inputs,
limits and checker. The [74-case regression](CHOICE_QUEUE.md#regression-on-74-earlier-inputs)
recorded 44 solves on ai01 and 47 on ai02. Keep previously measured
cases separate from new evaluation samples.

## Baseline performance

The baseline uses the `competition-adaptive` profile.
It prioritizes variables from choice clauses in focused search on
older timetable encodings. On eleven new timetables, it solved four
on each Linux host, compared with two for Kissat and one for the
[previous package](SCHEDULING.md) from `6d58d6e`. On a separate
[mixed sample](CHOICE_QUEUE.md#mixed-evaluation) BSAT solved eight
of fifteen on each host and Kissat solved six.

The entry follows the [2026 sequential interface](https://satcompetition.github.io/2026/nhr.html).
Check the target year's requirements before entering. The competition
runner supplies time and memory limits. Use a fresh output directory
for every invocation.

From the repository root, build and run an ordinary DIMACS CNF with
the following commands.

```sh
./build.sh
out=$(mktemp -d)
./run.sh path/to/instance.cnf "$out"
```

The build uses a separate object directory, a portable CPU target,
C11, POSIX, pthreads and `-O3 -DNDEBUG`. The wrapper selects the
single-threaded `competition-adaptive` profile without diagnostics or
experimental BVE switches. It forwards the solver's exit code and
stdout, including SAT models. Exit 10 requires a checked model. Exit
20 requires checking binary DRAT in `$out/proof.out` against the
original CNF. A file left after a timeout or SAT run is not an UNSAT
certificate. See [proof checks](PROOFS.md).

## Standalone build check

```sh
work=$(mktemp -d)
python3 competition/c/scripts/competition_package.py "$work/bsat.tar.gz"
mkdir "$work/source"
tar -xzf "$work/bsat.tar.gz" -C "$work/source"
CC=gcc "$work/source/build.sh"
python3 "$work/source/competition/c/tests/competition_entry.py" --checker /path/to/drat-trim --cases 500 --seed 2132
python3 "$work/source/competition/c/tests/validate.py" --solver "$work/source/competition/c/bin/competition/bsat" --checker /path/to/drat-trim --cases 20 --seed 2132
```

The archive contains the C sources, headers, build inputs, license,
third-party notices and two test programs. It omits binaries, user data,
the benchmark corpus, large result archives and external checkers.
The package command refuses an existing destination. Run twice to
different paths and compare with `cmp`. The release CI jobs repeat
this check before extracting and testing outside the checkout.

## Competition image check

With a running Docker engine, use the archive and the pinned checker
source. Add `--runtime podman` for Podman. The script pulls the
[SoSy-Lab user image](https://gitlab.com/sosy-lab/benchmarking/competition-scripts/#computing-environment-on-competition-machines)
for Linux amd64 and prints its image ID. It streams the two inputs into
a fresh container with networking disabled and no checkout mounted.
It compiles both programs and runs 504 checked cases. Keep the image ID
with the candidate hash because the image tag can change.

```sh
curl -fLsS https://raw.githubusercontent.com/marijnheule/drat-trim/2e3b2dc0ecf938addbd779d42877b6ed69d9a985/drat-trim.c -o "$work/drat-trim.c"
python3 competition/c/scripts/check_entry_container.py "$work/bsat.tar.gz" "$work/drat-trim.c"
```

## Evidence from 20 December 2026

Two local archive builds produced SHA-256
`cf542df6cfcab428cd0a4c28df3007680241e4368bc4c35b2cb4be216a3f7ef1`.
Both Linux machines unpacked that archive into fresh directories.
The wrapper checks ran from outside the package using relative inputs
with a leading dash, spaces, and a separate proof directory. They
checked SAT assignments against the clauses, proof replacement,
binary proofs with the Python verifier and UNSAT proofs with the
[pinned DRAT-trim](https://github.com/marijnheule/drat-trim/tree/2e3b2dc0ecf938addbd779d42877b6ed69d9a985).

| Machine | Compiler | Seed | Wrapper SAT | Wrapper UNSAT | Additional CLI solves |
|---|---|---:|---:|---:|---:|
| ai01 | GCC 15.2 | 2132 | 261 | 243 | 5,942 |
| ai02 | Clang 21.1.8 | 2133 | 256 | 248 | 5,942 |

The additional CLI runs use many flag combinations on small inputs.
They check correctness, not competitiveness. The [Schur comparisons](CONVENTIONAL.md#schur-13-at-the-same-deadline-on-linux-and-macos)
used separate diagnostic binaries. A new package must be assessed on
its own merits.

## Paired Linux regression

We used the second input of each of the 24 families in the
[historical baseline](../ai/results/study-baseline.json). The same
inputs have appeared in development work. These results measure
regressions on familiar cases. They cannot predict a competition score.

Each host ran six workers pinned to CPUs 0–5. Each worker ran the two
solvers serially on the same core, with order reversed on the other
host. BSAT ran through the packaged `run.sh`. The reference was
[Kissat 4.0.4](https://github.com/arminbiere/kissat/tree/8af8e56f174b778aef3aa45af9f739b2a5f492c2)
built with its default configuration. Both used default seeds. Wall
time includes process startup and proof output. Input decompression,
model checks and DRAT-trim run outside each time limit. Mean PAR-2
assigns twice the limit to each timeout. All SAT counts require checked
models. All UNSAT counts require independently checked proofs.

| Host | Limit | BSAT SAT / UNSAT | Kissat SAT / UNSAT | BSAT mean PAR-2 | Kissat mean PAR-2 |
|---|---:|---:|---:|---:|---:|
| ai01 | 10 s | 8 / 4 | 8 / 1 | 10.036 | 12.565 |
| ai02 | 10 s | 8 / 4 | 8 / 2 | 10.033 | 12.116 |
| ai01 | 60 s | 11 / 4 | 10 / 2 | 48.505 | 62.565 |
| ai02 | 60 s | 11 / 4 | 11 / 2 | 47.596 | 59.235 |

At ten seconds BSAT alone solved mchess, rphp and tseitingrid on both
hosts. Kissat alone solved blockpuzzle on ai02. Both solvers timed out
on the remaining 12 cases on ai01 and 11 cases on ai02.

At 60 seconds BSAT solved exactly the same 15 inputs on both machines.
BSAT alone solved mchess, rphp, Schur and tseitingrid on both. It also
solved j30 on both, which Kissat solved on ai02. Kissat alone solved
blockpuzzle and SC23_Timetable on both. Seven cases timed out for both
solvers on each machine. The 60-second runs used the same binaries as
the 10-second runs and also recorded proof sizes.

| Host | Solver | Checked UNSAT proofs (MB) | Partial traces at timeout (MB) |
|---|---|---:|---:|
| ai01 | BSAT | 5.14 | 2,484.78 |
| ai01 | Kissat | 53.85 | 3,291.48 |
| ai02 | BSAT | 5.14 | 3,016.46 |
| ai02 | Kissat | 53.85 | 3,687.84 |

Totals use decimal MB across different sets of solved formulas. They
do not measure proof efficiency on matched UNSAT inputs. Only the
completed proofs entered the checker.

Replay the results from `competition/c`.

```sh
for panel in benchmark_results/cdcl/package-*.json.gz; do
    python3 -B scripts/entry_panel.py "$panel"
done
```

For a new collection, put `entry.tar.gz`, its built extraction in
`candidate/`, the reference in `kissat/build/kissat`, DRAT-trim as
`checker` and the selected compressed files named `<gbd>.cnf.xz` in
an isolated working directory. The runner verifies the input hashes
before launch and records the executable, archive and wrapper hashes.
Run `python3 -B /path/to/competition/c/scripts/entry_panel.py new.json.gz --collect ai01 --limit 10`
on the named host. A failed model or proof check rejects the panel.

## Packing profile comparison

The follow-up archive has SHA-256
`9d3f4fe0fef530b7b2fb59c72fd799be444190a4327a3a4ec5b89ca6af6c1ac1`.
It includes the separate `competition-packing` profile and leaves
`run.sh` on `competition-auto`. The mixed Linux results above belong
to the earlier archive. To test the alternative after building,
run this command from the package root with a fresh proof path.

```sh
competition/c/bin/competition/bsat --profile competition-packing --quiet --binary-proof --proof proof.out -- puzzle.cnf
```

On macOS, the new profile matched the route, displayed settings and
features of the explicit trial configuration on all 19 packing inputs.
The corresponding outputs matched unmodified `competition-auto` on the
other 138 baseline cases. Reproduce the comparison from `competition/c`
with `python3 -B scripts/packing_fallback.py --audit PACK_ROOT bin/competition/bsat`.
The pack root must contain the `baseline/` and `focus/` input directories.
This comparison checks configuration, not solve times or certificates.

The second archive passed 6,032 solver checks per machine on macOS
(seed 2137), ai01 (GCC, seed 2138) and ai02 (Clang, seed 2139). The
Linux wrapper checks added 204 solves per host. The named profile also
solved the four selected UNSAT inputs below, with all eight binary
proofs independently verified. Each input produced the same conflict
count and proof size on both machines.

| Original input | ai01 (s) | ai02 (s) | Conflicts | Proof bytes |
|---|---:|---:|---:|---:|
| baseline 7 | 41.30 | 35.67 | 1,512,498 | 91,402,900 |
| focus 3 | 12.14 | 10.63 | 629,870 | 30,777,630 |
| focus 9 | 13.09 | 11.64 | 540,094 | 36,568,042 |
| focus 12 | 17.00 | 14.79 | 668,931 | 44,185,480 |

These confirmation runs used the original clause order, four workers
restricted to CPUs 0–3, a 90-second limit, and
`--profile competition-packing --stats --seed=2135 --binary-proof --proof FILE`.
The times exclude verification. The four cases were selected after
seeing the earlier gains.

Both Linux hosts then repeated the 24-case comparison on that archive
with the same executable, default seed, 60-second wall limit, binary
proofs and opposite launch orders. The only changed verdict was
baseline 7, the 5×12 block puzzle. The packing profile solved it on
both hosts and DRAT-trim verified each 91,402,900-byte proof.

| Host | Auto solved | Packing solved | Auto mean PAR-2 | Packing mean PAR-2 | Puzzle 7 (s) |
|---|---:|---:|---:|---:|---:|
| ai01 | 15 | 16 | 48.440 | 45.372 | 50.60 |
| ai02 | 15 | 16 | 47.584 | 44.240 | 38.54 |

Replay `benchmark_results/cdcl/profiles-60-ai01.json.gz` and its
ai02 counterpart with `scripts/entry_panel.py`. To collect new data
use `--profiles --limit 60 --collect ai01` with the archive as
`profile.tar.gz` and its compiled extraction under `trial/`.

The follow-up in `74cadac` preserves ordinary settings for inputs
that match the clause counts but fail packing recognition. This
includes overlapping cells and too many resource columns. The same
19 packing cases and 138 controls passed the profile comparison
after this change. The packing release selected the guarded profile.
The default CLI settings are unchanged.

## Packing source package

SHA-256 `4d3c7723a4468c98982f61230f282fa4022ac46c63e8832163e62b13ef8ce3a9`
identifies the archive with guarded packing enabled in `run.sh`.
Its 507 wrapper checks include a valid packing board, an impossible
board and two overlapping rows. Each machine built from the same
archive and verified all returned models and UNSAT proofs.

| Machine | Seed | SAT | UNSAT | 5×12 puzzle (s) |
|---|---:|---:|---:|---:|
| macOS | 2143 | 247 | 260 | — |
| ai01 | 2144 | 269 | 238 | 41.70 |
| ai02 | 2145 | 260 | 247 | 35.72 |

The Linux runs also used the packaged wrapper on baseline inputs
1, 7, 19, 61 and 97 and focus inputs 3, 9 and 12. Both hosts verified
two models and six proofs each. Four workers shared CPUs 0–3 at a
90-second limit. The puzzle 7 proof was 91,402,900 bytes on both
machines. These eight selected cases confirm the entry interface.

The final wrapper also ran the 24-family regression at 60 seconds
against the same reference executable on each host. This repeat used
the stricter streamed DIMACS model checks. Each host verified the
same 11 SAT models and five UNSAT answers for BSAT. The sole change
in coverage from the original entry was the additional packing solve.
The reference still solved that puzzle faster on both machines.

| Host | BSAT solved | Kissat solved | BSAT mean PAR-2 (s) | Kissat mean PAR-2 (s) |
|---|---:|---:|---:|---:|
| ai01 | 16 | 12 | 45.715 | 62.528 |
| ai02 | 16 | 13 | 44.155 | 59.213 |

Replay the [ai01](../benchmark_results/cdcl/selected-60-ai01.json.gz)
and [ai02](../benchmark_results/cdcl/selected-60-ai02.json.gz)
archives with `scripts/entry_panel.py`. This sample was used to
choose the packing configuration and remains a development set.

## Separate historical panels

We froze [35 inputs](../benchmark_results/cdcl/separate-inputs.json)
before measuring the packing entry above. We excluded member names
already in the study manifests and compressed files above 4,000,000
bytes from the 2002–2024 archive. Within each of the 26 family
prefixes in the manifest we took the first member by ascending SHA-256
of its UTF-8 name. The longer TimetableCNFEncoding prefix takes
precedence over Timetable. The next five SC23 and two each of SC21
and SC22 form a separate scheduling test. All 35 have distinct GBD
IDs and file digests. Related encodings can still share structure.
These are now development data.

Each pair ran sequentially on core `index % 8`, with the order
reversed across hosts. Both solvers had 60 seconds, including proof
writing. Model validation and DRAT-trim ran outside the limit. The
mixed comparison used the exact packing and Kissat binaries above.
The scheduling comparison ran the same BSAT executable with
`--deep-restarts --no-chrono` added to the wrapper's options.

| Panel | Host | Packing solved | Other solved | Packing mean PAR-2 (s) | Other mean PAR-2 (s) |
|---|---|---:|---:|---:|---:|
| Mixed vs Kissat | ai01 | 13/26 | 16/26 | 61.584 | 53.949 |
| Mixed vs Kissat | ai02 | 14/26 | 17/26 | 58.046 | 49.270 |
| Scheduling vs restart trial | ai01 | 0/9 | 5/9 | 120.000 | 73.523 |
| Scheduling vs restart trial | ai02 | 2/9 | 5/9 | 105.272 | 68.750 |

On both machines BSAT alone solved mchess and rphp. Kissat alone
solved SC23_Timetable, Timetable, TimetableCNFEncoding, knight and
pcmax. On ai01 BSAT also gained j30 and lost frb. The restart trial
solved all five SC23 cases on both hosts. Both configurations timed
out on the four older timetables on both hosts.

Replay from `competition/c`. To collect, use the same layout as
`entry_panel.py` with the compressed files in the working directory.
Append `--collect ai01 --panel mixed` or `--collect ai02 --panel restart`
to the script command with a fresh result path on the named host.

```sh
for panel in benchmark_results/cdcl/separate-*.json.gz; do
    python3 -B scripts/separate_panel.py "$panel"
done
```

## Adaptive source package

SHA-256 `d18cea3ca0a9da653eb4158d5e57cbf98082c2bf6a132086928f805178327955`
identifies the package with `competition-adaptive` in the wrapper.
It preserves the packing rules and adds two decisions based on the
original clauses. No filenames or benchmark IDs enter either decision.

* On the direct walk route the solver considers disjoint positive rows
  of equal width at least four covering every variable, with no units
  or wider negative clauses. Each pair of neighboring rows must have
  a perfect matching of exclusions. This check allows permuted colors.
  The graph check shares the walk budget. Only a full checked model
  can return SAT. Use `--no-tabu-walk` to keep the original walk.
* At 65,536–500,000 variables, the timetable rule requires at least two
  clauses per variable, a unit, a clause of width at least 16, between
  one third and half binary clauses, and at least half ternaries.
  A majority of binaries must have mixed signs. This selects
  `--deep-restarts --no-chrono` together. Explicit chronology or
  restart policy settings suppress the pair. Above 250,000 variables
  other routes retain their original cutoff.

On macOS the unpacked wrapper passed 507 cases with seed 2152. We ran
the same binary under `competition-packing`, the new wrapper, and
Kissat with the 204 SATLIB inputs from flat100-239, flat200-479 and
gcp-large. Four workers used five seconds per solve. All three solved
the 200 flat instances. Only the wrapper solved g125.18 and g250.15.
All returned models passed validation. The other two large graphs
timed out for all three solvers. The [individual runs](../benchmark_results/cdcl/adaptive-color-macos.json.gz)
include the input and executable hashes. This set was used to choose
the width cutoff.

GCC on ai01 and Clang on ai02 built the same archive. Both verified
266 SAT models and 241 UNSAT proofs in the wrapper checks with seed
2152. Repeating the separate mixed panel with the new wrapper yielded
the following results at 60 seconds.

| Host | BSAT solved | Kissat solved | BSAT mean PAR-2 (s) | Kissat mean PAR-2 (s) |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/cdcl/separate-adaptive-ai01.json.gz) | 14/26 | 15/26 | 57.638 | 56.440 |
| [ai02](../benchmark_results/cdcl/separate-adaptive-ai02.json.gz) | 15/26 | 17/26 | 53.934 | 49.317 |

BSAT gained SC23_Timetable on both hosts in 18.01 and 13.20 seconds
and retained every previous solve. Kissat's ai01 run on
TimetableCNFEncoding changed from a 59.31 second solve to a timeout.
The change in this reference result also narrowed the gap on ai01.

On the original 24-family development sample the same adaptive archive
retained the 16 packing solves. Both hosts also solved SC23_Timetable
115, taking 35.05 and 29.62 seconds. BSAT solved every case Kissat
solved on this sample. Replay the 60-second runs with `scripts/entry_panel.py`.

| Host | BSAT solved | Kissat solved | BSAT mean PAR-2 (s) | Kissat mean PAR-2 (s) |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/cdcl/adaptive-60-ai01.json.gz) | 17/24 | 12/24 | 42.176 | 62.537 |
| [ai02](../benchmark_results/cdcl/adaptive-60-ai02.json.gz) | 17/24 | 13/24 | 40.412 | 59.250 |

### PCMAX branching trial

We tried `--no-alternating --vsids` on top of the adaptive profile
after a local screen. The [macOS runs](../benchmark_results/cdcl/adaptive-pcmax-macos.json.gz)
used `--stats --binary-proof --proof FILE` with a 60-second limit.
Six workers tested the default seed on baseline 72–77, wide 22–23
and separate 20. Four workers repeated wide 22 and separate 20 with
seeds 2154 and 2155. All eight completed proofs passed DRAT-trim.

| Instance | Seed | Adaptive (s) | Fixed VSIDS (s) |
|---|---:|---:|---:|
| Wide 22 | 1 | 23.24 | 13.94 |
| Wide 22 | 2154 | 26.85 | 18.12 |
| Wide 22 | 2155 | 27.22 | 17.44 |
| Separate 20 | 1 | Timeout | 36.70 |
| Separate 20 | 2154 | Timeout | Timeout |
| Separate 20 | 2155 | Timeout | 41.62 |

Both configurations timed out on the other seven inputs. The wrapper
keeps alternating modes. The two improvements are worth checking on
more instances and on Linux before changing the factoring route.

### Additional evaluation sample

After freezing the adaptive source archive we reserved
[24 more historical inputs](../benchmark_results/cdcl/holdout-inputs.json).
We used the same size and name ordering rules as for the separate
panels, excluded all 35 inputs above and retained the next available
case per family. We also included the first eligible GracefulGraph,
Kakuro, SocialGolfers, clique, magicSquare, ortholatin and sortnet.
All names, GBD IDs and file hashes are distinct from the 26 study
manifests at `b37a8ae` and the 35 separate inputs. This is a test of
new instances within a limited mix of families. It contains four
older timetable encodings and no SC23 case. Collect with
`scripts/separate_panel.py` using `--panel holdout` at 60 seconds.

| Host | BSAT solved | Kissat solved | BSAT mean PAR-2 (s) | Kissat mean PAR-2 (s) |
|---|---:|---:|---:|---:|
| [ai01](../benchmark_results/cdcl/separate-holdout-ai01.json.gz) | 9/24 | 12/24 | 75.726 | 66.993 |
| [ai02](../benchmark_results/cdcl/separate-holdout-ai02.json.gz) | 10/24 | 12/24 | 72.554 | 64.990 |

Kissat alone solved GracefulGraph, SC21_Timetable and Timetable on
both hosts, plus magicSquare on ai01. BSAT alone solved php on both.
Across the 74 paired historical cases, the adaptive entry solved
40 versus 39 on ai01 and 42 versus 42 on ai02. Mean PAR-2 was 58.49
versus 61.84 and 55.59 versus 57.62 seconds respectively. BSAT verified
12 UNSAT proofs per host and Kissat verified seven. These totals
combine development cases and evaluation cases. The separate 24-case
evaluation above is the better guide to transfer.

## Wider graph budget

SHA-256 `dddd5c8a56335289d14fa7de1472da4950e028d1ee7c9327636a791cc2af79c9`
identifies the revised source package. The automatic graph walk can
spend up to 512 million work units after verifying a matching with at
least 64 rows of width eight or more. The other walks retain the
32 million limit. Termination checks use the same interval. A K9
regression checks cancellation after the earlier budget runs out.

With five seconds per solve and four workers on macOS, the
[repeated coloring panel](../benchmark_results/cdcl/adaptive-wide-macos.json.gz)
verified 204/204 SAT models for the revised wrapper, 202/204 for
`d18cea3c` and 200/204 for Kissat. The new solves were g125.17 and
g250.29. The wrapper passed 507 additional checks with seed 2157 and
the solver passed 6,161 checks with seed 2158.

The same source built on both Linux hosts. Each verified 263 models
and 244 proofs in the wrapper checks. The four gcp-large inputs ran
on cores 0–3 in filename order. For each input we rotated the earlier
wrapper, revised wrapper and Kissat left by the sum of the zero-based
index and host number modulo three. The five-second runs verified
two models for the earlier wrapper and all four for the revised one.
Kissat timed out on all four. The slowest revised solve took 0.329 s
on [ai01](../benchmark_results/cdcl/adaptive-graphs-ai01.json.gz) and
0.114 s on [ai02](../benchmark_results/cdcl/adaptive-graphs-ai02.json.gz).

All historical timings above belong to the earlier archives. On
macOS the two adaptive builds printed identical routes and settings
on the 24 development, 26 mixed, nine scheduling and 24 additional
instances. Only the two frb cases printed `graph-tabu=1`. Both
rejected the matching check and reported `Tabu walk used` as zero.

The revised archive then ran alone at the same 60-second limit on
the 74 cases with paired Kissat measurements. All returned answers
passed the model or proof checker. The table uses the revised
wrapper times. The Kissat counts come from the earlier paired runs.
Each host used the same core for each input as before, with up to
eight simultaneous jobs across the three panels.

| Host | Development | Mixed | Additional | BSAT total | Earlier Kissat total | BSAT mean PAR-2 (s) |
|---|---:|---:|---:|---:|---:|---:|
| [ai01](../benchmark_results/cdcl/adaptive-recheck-ai01.json.gz) | 16/24 | 14/26 | 9/24 | 39/74 | 39/74 | 59.653 |
| [ai02](../benchmark_results/cdcl/adaptive-recheck-ai02.json.gz) | 17/24 | 15/26 | 10/24 | 42/74 | 42/74 | 55.596 |

The only coverage change across the 148 runs was a timeout on
blockpuzzle 7 on ai01. The earlier run finished in 51.76 seconds.
The revised run wrote 89,968,640 bytes before reaching its limit.
That partial trace does not establish UNSAT.
In a [separate repeat](../benchmark_results/cdcl/adaptive-packing-ai01.json.gz)
with a 90-second limit and only two workers, the earlier wrapper
on core 0 finished in 39.25 seconds and the revised wrapper on core 1
finished in 39.10 seconds. Both proofs passed DRAT-trim and measured
91,402,900 bytes. This repeat leaves the original timeout in the score.

Replay the wrapper recheck from `competition/c` with the paired
archives beside the new runs. This validates the recorded coverage
and reports any change in status by input.

```sh
for result in benchmark_results/cdcl/adaptive-recheck-*.json.gz; do
    python3 -B scripts/entry_recheck.py "$result" --compare benchmark_results/cdcl
done
```

To repeat the measurement, put the source archive in `wide.tar.gz`,
the built extraction in `candidate/` and DRAT-trim in `checker`.
Use `--collect ai01` or `--collect ai02` with a fresh output path.
Set `--development`, `--mixed` and `--holdout` to directories holding
the corresponding inputs under their GBD IDs with suffix `.cnf.xz`.

### Search trials after evaluation

We used the 24 additional cases for development only after recording
the paired results. The [macOS follow-up](../benchmark_results/cdcl/adaptive-followup-macos.json.gz)
screened five configurations on six inputs for 48 seconds each.
For the two follow-ups the limit was 60 seconds. Each command used
`--profile competition-adaptive --stats --binary-proof --proof FILE`.
The archive records extra switches, seed, worker count and input for
every run. These were local trials on the revised binary.

* On GracefulGraph both ordinary search and `--no-alternating --vmtf`
  solved three of four seeds. They timed out on different seeds.
  The fixed queue improved seed 1 from 49.07 to 12.37 seconds but
  slowed seed 2159 from 16.60 to 50.65 seconds.
* On six older timetables `--no-reuse-trail --no-chrono` solved
  one SC21 instance in 36.58 seconds. The ordinary settings timed
  out on all six. Neither trial changed the packaged settings.

## Performance work to follow

1. Check the packaged wrapper on new packing encodings beyond the
   [development cases](CONVENTIONAL.md#automatic-placement-with-two-search-settings).
2. Check the seven shared timeouts from the eleven-case timetable
   comparison. Keep the four solved cases as regression tests.
3. Preserve an independent set of mixed formulas for evaluating a new
   candidate after tuning. Record both regressions and gains against
   this archive. Keep inputs used for development out of that evaluation.

## Before submission

- Test the unpacked archive in the [prescribed container](https://gitlab.com/sosy-lab/benchmarking/competition-scripts/#computing-environment-on-competition-machines).
  Native Linux results do not establish container compatibility.
- Run the exact packaged entry under competition-style limits on a
  mixed held-out set. Keep checker failures, timeouts and proof sizes.
- Confirm the target year's [registration and eligibility rules](https://satcompetition.github.io/2026/rules.html),
  source and AI disclosures, author information, system description
  and benchmark obligations. No publication or registration is automated.
