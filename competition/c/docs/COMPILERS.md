# Linux compiler comparison

Keep the current GCC release on the two Linux hosts. Use Clang as a second
build for validation. Profile-guided optimization (PGO) reduced CPU
time on matching solves. It earned no additional solves on the larger
122-formula follow-up. The default build flags are unchanged.

## Why the school timetable changed

A rounding difference in the [VSIDS activity decay](../src/solver.c)
calculation changed which variables BSAT selected. Early in search BSAT
adjusts the decay using this expression.

```c
decay = 0.80 + (decay - 0.80) * ((double)s->stats.conflicts / 15000.0);
```

A fused multiply-add rounds once. Separate multiplication and addition
round the product first. That small difference can change activity rankings
and the subsequent search. The observed divergence reproduced on both
Linux machines with the same compiler when we changed contraction.

On timetable 115, seed 601, with `--stable-conflicts` and a 75 CPU-second
limit, each successful build took 416,271 conflicts, 8,638,998 decisions
and 123,235,160 propagations. The model and proof stream digests agreed.

| Build | ai01 CPU s | ai02 CPU s |
|---|---:|---:|
| GCC release | Timeout | Timeout |
| GCC with `-ffp-contract=on` | 29.13 | 27.47 |
| Clang release | 37.42 | 31.75 |
| Clang with `-ffp-contract=off` | Timeout | Timeout |

Both release builds timed out with the default restart schedule. The GCC
contraction run was a separate follow-up under different concurrent load.
Use the table to compare outcomes. The timing difference between successful
builds cannot establish a compiler speed advantage.

In [eight additional Apple Clang checks](../benchmark_results/cdcl/decay.json),
we isolated the expression in temporary copies of the solver. With
`-ffp-contract=off`, replacing just its right-hand side with
`fma(decay - 0.80, (double)s->stats.conflicts / 15000.0, 0.80)` reproduced
the successful native Clang result. Conversely, with `-ffp-contract=on`,
storing just that product in a `volatile double` before adding 0.80
reproduced the timeout. On block puzzle 6 the same pairs matched on proof
prefixes at 12,000 conflicts, with 77,822 decisions for fused arithmetic
and 89,857 for separate operations. No solver source change is needed to
try the GCC variant on the tested CPUs.

```sh
make -j6 CC=gcc OBJDIR=build/gcc-contract BINDIR=bin/gcc-contract \
    OPTFLAGS='-O3 -march=native -flto -DNDEBUG -ffp-contract=on' all
bin/gcc-contract/bsat --seed=601 --stable-conflicts --stats input.cnf
```

The current solver also supports a per-run choice for this expression.
`--vsids-rounding=fused` calls C `fma` and `--vsids-rounding=split`
rounds the product before addition. The default `native` leaves the choice
to the compiler. The switch is limited to the initial VSIDS ramp below
15,000 conflicts with decay above 0.80. Other floating-point operations
and branch policies can still differ across platforms.

With Apple Clang and either contraction setting, each explicit mode
reproduced its corresponding decision count and byte-identical proof
prefix on puzzle 6 at 12,000 conflicts. These were partial searches.
On timetable 115, `--profile fused-stable` reproduced the checked model
search counts above on both builds. Reproduce using each binary and
the [baseline inputs](../ai/results/study-baseline.json).

```sh
for mode in fused split
do
    bin/bsat --vsids-rounding="$mode" --seed=601 --stats -c 12000 \
        --binary-proof --proof "$mode.drat" 6.cnf
done
bin/bsat --profile fused-stable --seed=601 --stats --binary-proof --proof 115.drat 115.cnf
```

The [restart screen](CONVENTIONAL.md#restart-and-rounding-screen)
measures what happens when we apply the same setting to a larger panel.

Keep separate build directories when changing flags. Make does not track
flag changes as dependencies. Native binaries target the build machine.

## Search throughput

The [Linux archive](../benchmark_results/cdcl/compiler.json.gz) covers
an Intel i7-11700KF (ai01) and AMD Ryzen 9 5900X (ai02), both running
GCC 15.2 and Clang 21.1.8. The release settings were C11 with
`-O3 -march=native -flto -DNDEBUG`. We changed one option at a time.

Each cell below is the percentage reduction in CPU time relative to the
same compiler's release. Positive is faster. Each comparison matched on
status, conflicts, decisions, propagations, proof and model digests for
all 14 formulas. Native GCC and Clang releases matched on just two, so
comparing their aggregate CPU times would mix throughput and search effects.

| Change | ai01 GCC | ai02 GCC | ai01 Clang | ai02 Clang |
|---|---:|---:|---:|---:|
| Use `-O2` | +0.71% | +0.73% | −0.16% | +0.20% |
| Disable link-time optimization | −0.60% | +0.63% | −0.59% | −0.48% |
| Add PGO | +3.40% | +5.94% | +3.33% | +2.73% |

Dropping `-march=native` on GCC saved 2.54% on ai02 and cost 0.25% on
ai01. Native Clang with contraction off matched GCC release work and
saved 1.74% on ai01 and 4.86% on ai02.

Each solver ran up to 12,000 conflicts, three times in shuffled order
on a pinned core. We took median CPU time per formula, then the geometric
mean of paired ratios. The report resamples formulas 5,000 times for
exploratory 95% intervals. Conflict limits can disable some preprocessing.
Unfinished proof streams measure search agreement only.

## Complete solves

Seven other formulas ran with normal preprocessing, seed 601 and a 20
CPU-second limit. Each build solved the same six per host. All timed out
on index 37. Mean PAR-2 charges 40 seconds per timeout.

| Build | ai01 PAR-2 s | ai02 PAR-2 s |
|---|---:|---:|
| GCC release | 7.287 | 7.186 |
| GCC PGO | 7.313 | 7.141 |
| GCC contraction on | 7.822 | 7.546 |
| Clang release | 7.815 | 7.512 |
| Clang PGO | 7.821 | 7.487 |

On index 68, enabling contraction in GCC increased CPU time from 1.12
to 4.38 seconds on ai01 and from 0.99 to 3.63 on ai02. One timetable
win does not justify enabling it globally. A larger multi-seed comparison
on unseen formulas is needed before changing the release.

## Broader GCC test

The [follow-up](../benchmark_results/cdcl/compiler-wide.json.gz) used
the same release and GCC PGO binaries from the initial compiler study
on all 122 baseline formulas excluded from its panels. Both builds
ran on the same pinned core per input, in shuffled order, with an
eight CPU-second limit. Seeds 719 and 727 ran on ai01 and ai02 respectively.
These historical inputs are development cases.

| Host | Each build solved | PGO CPU savings on matching solves |
|---|---:|---:|
| ai01 | 50/122 | 4.46% [2.71, 6.16] |
| ai02 | 52/122 | 4.20% [2.02, 6.24] |

The sets of solved instances and the counters, proof and model hashes
agreed. Mean PAR-2 across 244 pairs was 9.4037 s for release and 9.4035 s
for PGO. The geometric mean savings above weight short and long solves
equally. They did not translate to a material overall improvement.
For fresh data run `ai/host HOST compiler-wide` after `compiler-build`
on each host, using matching solver sources. Replay these 488 additional
launches with `python3 -B ai/compiler_report.py --wide`.

## Reproduction

Run these commands from `competition/c`. The archive is separate from
the earlier competition study. Across 1,108 Linux launches, 146 models
passed independent input checks and 164 proofs passed DRAT-trim.
The remaining 768 conflict stops and 30 timeouts gave no verdict.
Checking was outside solver timing. The replay audits saved results.

```sh
python3 -B ai/compiler_report.py
python3 -B ai/test_compiler.py
```

For new runs, prepare the [pinned historical packs](../ai/STUDY.md#reproduction)
with splits `baseline` and `fresh`, plus the [checker](../ai/LONG.md)
under `BSAT_DATA_DIR`. Run each stage in order on each host.

```sh
for host in ai01 ai02; do
    ai/host "$host" compiler-build &&
    ai/host "$host" compiler-bench &&
    ai/host "$host" compiler-confirm || exit 1
done
```

The [build script](../ai/compiler_build.py) uses separate output paths.
It trains each compiler on 12 disjoint fresh formulas with seed 701
and up to 4,000 conflicts each. GCC collects execution counts and Clang
merges instrumentation profiles with the matching LLVM tool. These CPU
builds need no GPU or learned model. Build products are under
`scratch/<build-run>/`, with the latest build recorded in
`scratch/compiler.json`. The printed `keep/` directories retain source,
metadata, logs and measurements. After scratch cleanup, rebuild before
benchmarking. The two measurement stages compile the pinned checker
separately. Its embedded source path varies, so both digests are recorded.

Copy `machine.json` and all JSONL files from each benchmark and confirmation
directory into four local folders. Preserve their order in the command.

```sh
python3 -B ai/compiler_report.py --collect bench1 bench2 confirm1 confirm2 \
    --archive /tmp/new-compiler.json.gz
```
