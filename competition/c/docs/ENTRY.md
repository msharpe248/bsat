# Sequential competition candidate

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
single-threaded `competition-auto` profile without diagnostics or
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

## Performance work to follow

1. Check the [packing fallback comparison](CONVENTIONAL.md#automatic-placement-with-two-search-settings)
   on additional formulas and input orders before changing the automatic
   profile. Keep the current grid placement and test both fallback paths
   through the same solver executable.
2. Investigate school timetable index 115 with a control on indices
   114–119. Earlier [restart experiments](CONVENTIONAL.md#battleship-and-school-timetables)
   gained some cases and lost others. The solver's `timetable` profile
   targets a different encoding.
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
