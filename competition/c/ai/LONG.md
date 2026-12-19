# Delayed heap branching on fresh competition inputs

**Keep `--profile horizon-heap` opt-in.** On this sample it solved every
run default BSAT solved and added one formula on both seeds. That is
promising, but the sample gives little evidence about the 19 formulas
that all three modes missed. The [fixed switch](HEAP.md) moves to heap
branching after 1,024 learned clauses. This experiment measures that rule
without a neural policy.

## Results

Each column of run counts includes two seeds per formula. Formula coverage
counts a formula once if either seed solved it. SAT and UNSAT are checked
runs at 30 seconds. The [full results](results/long.jsonl) contain 42 verified
models, 29 verified proofs and 145 timeouts.

| Mode | Runs at 4 s | At 15 s | At 30 s | SAT | UNSAT | Formulas | Mean PAR-2 | Peak RSS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BSAT default | 16 | 21 | 24/72 | 14 | 10 | 12/36 | 41.56 s | 1,986 MiB |
| BSAT horizon-heap | 17 | 24 | 26/72 | 14 | 12 | 13/36 | 39.68 s | 1,986 MiB |
| Kissat 4.0.4 | 10 | 13 | 21/72 | 14 | 7 | 12/36 | 45.53 s | 967 MiB |

**Against default BSAT**, delayed heap reduced mean PAR-2 by 4.53%
(paired 95% interval 0.33% to 11.22%). On SCPC-500-12 it proved UNSAT
in 18.75 and 16.15 seconds. Default timed out twice. Omitting this formula
reduces the improvement to 1.76%. Among shared solves, the largest saving
was on 5col100_15_6, down from 25.41 and 15.23 seconds to 9.82 and 4.72.
On the Summle puzzle it took about 1.6 seconds longer on each seed.

**Against Kissat**, the delayed profile won 12 runs that Kissat missed and
lost seven in the opposite direction. That gives a five-run lead. Counting
distinct formulas, eight were shared, five were unique to delayed heap
and four were unique to Kissat. The estimated PAR-2 reduction was 12.85%
(paired 95% interval −3.74% to 29.28%). The interval includes a possible
Kissat advantage. The peak memory difference also warrants attention.

For follow-up work, profile the three cases Kissat solved twice and
both BSAT modes missed twice. They are Break_triple_16_70, j3037_10_mdd_bm1
and SC23_Timetable_C_478. The fourth Kissat-only formula, stb_792_333,
was seed-sensitive. Use a separate sample and a longer cutoff for the
next decision about defaults.

## Protocol

Commit `d6b79ca` fixes the [36 inputs](../benchmark_results/satcomp-long.json),
assignments, seeds and cutoff before measurement. Each 2023–2025 SAT Competition
main track contributes six SAT and six UNSAT instances. We excluded previously
seen GBD IDs in the local archive and benchmark history, then selected varied
problems by filename and compressed size (at most 8 MiB) without trial solves.
The archived inputs also have distinct compressed SHA-256 hashes from earlier
pinned packs. Related generators can recur. This is a small, hand-selected
sample.

Each formula runs on one logical CPU for both seeds (71 and 113) and all
three modes. The order of modes is shuffled deterministically for each
formula and seed. Linux affinity pins each worker and its children. No
other worker uses its physical core or SMT sibling. Jobs on other cores
run concurrently and share memory bandwidth and thermal limits.

| Host | CPU | Worker CPUs | Formulas | Python |
| --- | --- | --- | ---: | --- |
| ai01 | Intel i7-11700KF | 1–7 | 14 | 3.13.15 |
| ai02 | AMD Ryzen 9 5900X | 1–11 | 22 | 3.14.8 |

Both machines used Linux 7.0.0-38-generic and GCC 15.2.0. BSAT used the
release Makefile (`-O3 -march=native -flto -DNDEBUG`), Kissat 4.0.4 its
default configure flags (`-O3 -DNDEBUG`), and drat-trim `-O2`. All three
modes write proofs and print SAT models. Timing includes process startup,
DIMACS parsing, solving and output. Decompression, checking every SAT
model against the original clauses and checking every UNSAT proof with
drat-trim occur outside the 30-second wall limit. The checker gets up to
900 seconds. Errors and unverified answers abort the comparison.

PAR-2 charges elapsed seconds for a solve and 60 seconds for a timeout.
Lower scores are better. The paired bootstrap draws 10,000 samples of
formulas within year and verdict, keeping both seeds and every mode together.
Intervals describe variation within this sample. The 4- and 15-second
figures apply earlier cutoffs to these same runs.

## Reproduction

Run from `competition/c`. To audit the committed data without running the
solvers, use `python3 -B ai/long_report.py --cases ai/results/long.jsonl`. The first
two lines record the machine configurations, binary hashes and manifest
hash. The remaining lines record individual trials. Formula indices are
zero-based positions in the pinned manifest.

For a new run, use the [managed host workspaces](README.md). The host
script checks the two source hashes before building. Each run prints a
directory under `keep/` with a source snapshot, machine metadata, logs
and per-core results. Builds, inputs and temporary certificates use
reclaimable `scratch/`. No GPU, model weights or Python ML packages are
needed.

```sh
python3 scripts/fetch_corpora.py fetch satcomp-long
export BSAT_DATA_DIR="$(mktemp -d)"
curl -fsSL https://codeload.github.com/arminbiere/kissat/tar.gz/8af8e56f174b778aef3aa45af9f739b2a5f492c2 -o "$BSAT_DATA_DIR/kissat.tar.gz"
curl -fsSL https://raw.githubusercontent.com/marijnheule/drat-trim/2e3b2dc0ecf938addbd779d42877b6ed69d9a985/drat-trim.c -o "$BSAT_DATA_DIR/drat-trim.c"
ai/host ai01 long
ai/host ai02 long
```

Copy `machine.json` and `core-*.jsonl` from each run into separate local
directories. Pass those directories to the report script. It checks
the schedule, hardware assignments, completeness, answers and cutoff costs
before merging. Both original runs used `keep/20261219T032440Z-long`.

```sh
python3 -B ai/long_report.py /path/to/ai01 /path/to/ai02 --save /tmp/long.jsonl
```
