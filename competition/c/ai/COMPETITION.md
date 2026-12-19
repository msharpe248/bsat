# Competition experiments

The [audit](results/competition-audit.csv) covers 254 general SAT instances
in four pinned manifests. Use `python3 -B ai/competition.py audit audit.csv`
from `competition/c`. The fixed indices in [competition.py](competition.py)
identify the sample. It excludes cryptanalysis tasks and unclassified
inputs. The first two manifests supply 155 training instances. The other
two supply 99 evaluation instances. These are separate by formula, with
some repeated families and earlier development measurements. All 254
input digests are distinct. The earlier pilot and profile experiments
included 16 of these 99 evaluation inputs.

## Reading the audit

Each row counts paired observations from archived comparisons. A miss
means Kissat returned an answer and the comparison arm reached the same
cutoff without one. The last column gives the report, arm if applicable
and seed for every miss. The JSON reports use their recorded BSAT build.
The CSV reports use competition when present, otherwise the named arm.
Cutoffs, hardware, solver versions and seeds vary. Repeated trials can
identify a recurring problem but cannot be pooled as independent samples.

Kissat had at least one exclusive solve on 39 formulas. BSAT had at least
one on 56. Only 16 of the 39 were missed every time BSAT ran in these
comparisons. Block packing was the clearest persistent loss with 14 misses.
Graph labeling accounted for eight misses. The larger timetable and
motion planning cases also show pronounced sensitivity to seeds or options.

### Residual structure

The [shape survey](results/misses-structure.csv) applies unit propagation
to each of the 39 missed formulas and records the first obstacle to the
assignment trial. These are necessary conditions. A pass still needs
usable binary exclusions and a complete witness. The survey works on
raw DIMACS rows, so duplicate removal by the solver can affect the counts.

| First obstacle | SAT | UNSAT |
| --- | ---: | ---: |
| Overlapping positive rows | 15 | 8 |
| Mixed constraints with multiple positive literals | 6 | 2 |
| Input or row limits | 3 | 3 |
| Passes initial shape | 0 | 2 |

Both initial passes are UNSAT, so they require a refutation. All 12
previously studied competition timetables still reported zero assignment
nodes and moves after the root projection change. Belief propagation
and label tables now handle two distinct subsets of the overlapping rows.
Use `python3 -B ai/structure.py ai/results/competition-audit.csv shapes.csv`
to repeat this check.

### Overlapping exact covers

[`--cover-bp`](../docs/PREPROCESSING.md#overlapping-covers) uses belief
propagation to guide a bounded model search. It combines four overlapping
rows into a single constraint before estimating the relative weight of
each choice. The option needs no trained weights and is off in every
profile. Use it when choices occur in four rows and the row intersections
form cycles of length four.

The [paired comparison](results/cover-bp.csv) covers all nine x9 inputs
in the pinned manifests, eight SAT and one UNSAT. These are development
formulas. Each ran with four fresh seeds, a four-second wall limit and
proof output enabled. Every returned model passed an independent check.
No arm solved the UNSAT case or either 600-variable case.

| Arm | Solved runs | Distinct formulas solved | Mean PAR-2 |
| --- | ---: | ---: | ---: |
| Default BSAT | 6/36 | 3/9 | 6.839 s |
| BSAT with `--cover-bp` | 9/36 | 3/9 | 6.136 s |
| Kissat 4.0.4 | 8/36 | 3/9 | 6.530 s |

All three arms solved the same three formulas at least once. The option
gained three runs over default and lost none. Against Kissat it won two
runs and lost one. The gain is in consistency across seeds. The 95%
bootstrap interval for PAR-2 reduction against default spans 0–24.75%
with only nine formulas, so keep this experiment opt-in.

The private trial supplied seven of the nine BSAT answers. In a separate
control build, replacing the message score with a uniform random score
in `guide` yielded zero private answers on the same seeds at the same
selection cap. Wall times could vary. In the two successful fallbacks, the
option added about 0.17 s and 0.24 s relative to default. A timeout marked `unreported`
ended before the harness received the final solver statistics.

Run from `competition/c` with Kissat and drat-trim paths in the environment.
Both BSAT arms used commit `0077cb5`, executable SHA-256
`98ff5971a0e009f328b56eda70c5ffeb9d651cf18e286eb0a7a0f7e9d7b93e6f`.

```sh
python3 -B ai/evaluate.py --overlap --kissat "$KISSAT" --checker "$CHECKER" \
  --seconds 4 --jobs 4 --seeds 41 42 43 44 --out /tmp/overlap.jsonl
python3 -B ai/paired.py /tmp/overlap.jsonl --expected 36 --interval cover-bp \
  --csv /tmp/overlap.csv
```

#### Extended schedule

Use `--cover-bp-deep` when the extra time before ordinary search is
acceptable. It preserves the standard attempts and adds two stages with
24 and 64 rounds of message passing. The [fresh comparison](results/cover-bp-deep.csv)
used the same nine development formulas, four new seeds per formula
and a four-second wall limit. Times include proof output. Five jobs ran
concurrently and some overlapped local tests, so short timing differences
are noisy. Compare the arms within this run.

| Arm | Solved runs | Distinct formulas solved | Mean PAR-2 |
| --- | ---: | ---: | ---: |
| Default BSAT | 6/36 | 3/9 | 6.849 s |
| Standard BP | 6/36 | 2/9 | 6.670 s |
| Deep BP | 10/36 | 4/9 | 5.811 s |
| Kissat 4.0.4 | 5/36 | 2/9 | 6.988 s |

All ten deep BP answers came from the private trial and passed model
checks. The extension gained four runs and lost none against standard BP.
The four gains were two seeds each on x9-12098 and x9-11093. On x9-12098,
a 600-variable case, both models took about 0.22 s. All arms timed out on
the other 600-variable case, x9-12035. Deep BP lost x9-11093 seed 53
to default BSAT and x9-10070 seed 51 to Kissat. The extension can cost
about a second when it fails. The paired estimate of PAR-2 reduction
against standard BP was 12.88%, with a formula-level 95% bootstrap
interval of 0–29.63%. This small sample supports keeping the option
available for this structure. All profiles still leave it off.

A useful distinction for learned rankings is how well they predict one
planted choice versus how often they complete an entire cover. A small
neural network combining scores from 13 checkpoints picked a planted choice
94.6% of the time on 12,288 generated examples. A single score after
16 rounds reached 94.5%. Both used a shortlist of 32 candidates. Many
generated examples already had some choices fixed. On the eight SAT
competition inputs with seeds 47 and 48, the neural prototype found two
checked models in 16 trials. Using the scores after 64 rounds found eight
at the same attempt limit. The released option uses no learned weights.

A separate control extended just the standard trial to 1,024 attempts
while retaining the first 128 uniform priors. That private search found
8 models on 3 formulas. The staged search found 10 on 4. These counts
exclude ordinary search and compare different work budgets.

Use the same pinned inputs, Kissat and drat-trim as above. The BSAT
executable at `ed2a804` had SHA-256
`5428df422ae4486dab3fd83a6e3f1ee97e7a4be680cd59fecab3afa6c6a55c3c`.

```sh
python3 -B ai/evaluate.py --overlap-deep --kissat "$KISSAT" --checker "$CHECKER" \
  --seconds 4 --jobs 5 --seeds 51 52 53 54 --out /tmp/deep.jsonl
python3 -B ai/paired.py /tmp/deep.jsonl --expected 36 --reference cover-bp \
  --interval cover-bp-deep --csv /tmp/deep.csv
```

### Graph labeling

[`--label-tables`](../docs/PREPROCESSING.md#label-tables) is independent
of the profiles and off by default. It targets two linked sets of distinct
choices. The trial discovers how a pair of input choices determines an
output by probing a private solver. It searches rare output values first
and accepts only a checked model. It requires no trained weights.

| Sample | Cutoff | Default BSAT | Label tables | Kissat 4.0.4 |
| --- | ---: | ---: | ---: | ---: |
| [GracefulGraph-K05-P02_c18](results/label-pinned.csv) | 4 s | 0/5 | 5/5 | 1/5 |
| [Generated graphs](results/label-graphs.csv) | 1 s | 62/64 | 64/64 | 61/64 |

The archived case is a single development formula from the historical
misses, multiseed index 83. Its five seeds took 0.061–0.064 s with the
option enabled. The deterministic trial recovered 25 relations. The
successful Kissat run took 3.926 s. The generated sample uses 16 graphs
(paths, cycles, complete bipartite graphs and grids), two encodings per
graph and two seeds per encoding. Each encoding shuffles variables,
polarities, clauses and literals. Mean PAR-2 on the generated set was
0.0109 s for label tables, 0.1933 s for default and 0.1933 s for Kissat.
All inputs here are satisfiable. These results measure a narrow structure
and give no estimate of an overall competition gain.

Run from `competition/c` with `KISSAT` and `CHECKER` pointing to Kissat
and drat-trim. The [runner](labels.py) randomizes arm order within each
pair, times solver processes with proof output enabled and checks the
returned models separately. A timeout costs twice the cutoff. Both BSAT
arms used the same executable with SHA-256
`1218c2b10ad7a8f4283c1d2949fbe3235e74b2e80efd7c04841d958c3fdebc90`.

```sh
python3 -B ai/labels.py --pinned --kissat "$KISSAT" --checker "$CHECKER" \
  --seconds 4 --seeds 1 2 3 4 5 --out /tmp/pinned.jsonl
python3 -B ai/paired.py /tmp/pinned.jsonl --expected 5 --csv /tmp/pinned.csv
python3 -B ai/labels.py --kissat "$KISSAT" --checker "$CHECKER" \
  --seconds 1 --seeds 1 2 --out /tmp/graphs.jsonl
python3 -B ai/paired.py /tmp/graphs.jsonl --expected 64 --by-family --csv /tmp/graphs.csv
```

## Offline learning

Use `python3 -B ai/competition.py measure /tmp/race.jsonl` to collect
all five fixed profiles on both seeds of the development set. This
training run used revision 4c990ca, a 1.5 s CPU limit and eight workers.
Training checks models and known answers. Independent proof checks are
part of the evaluation gate. On the second development pack, fitting on
the first pack gave mean CPU PAR-2 of 2.400 s versus 2.391 s for the
default. The exported `--profile race` uses both development packs.

Use `python3 -B ai/partial.py /tmp/partial.jsonl` for the partial assignment
experiment. At 128 learned clauses the solver samples free variables and
records saved, best and target phases, watch imbalance and volume,
activity, trail coverage and glue fraction. Labels come from the eventual
verified model. This measures agreement with one witness among potentially
many. Every fifth formula index is reserved before splitting off labels.
On 11,460 held-out labels the network matched 74.29%, saved polarity
69.35% and the conservative override 70.63%. The latter changed 212
predictions. Use `--ai-partial` to change only saved polarities with
absolute logit above 1.4, once per solve. Phase saving must be enabled
and random polarity disabled. No decisions or clauses are forced.

Set `BSAT_DATA_DIR=/tmp` in the environment. Run `ai/host ai01 fit-race`
and `ai/host ai02 fit-partial` with these JSONL files. Each command prints
a directory under `keep` containing the model header, checkpoint, log and
data digest. Copy the corresponding header to `ai/models` to deploy.
The training sets used for these exported parameters have SHA-256 digests
`58722b3aaca88aa8042cedf1ab70ad87b4cbd0302de3544188e83c1e6a356e32` (race)
and `700820c2e4a30d4cdb1e26b9d1379922e72ca818ccc347fc5349803251f26b20` (partial).
New timing measurements will vary.

## Adaptive search and propagation

Use `--profile hybrid` to combine the race selector, both assignment
searches, partial-state phases and adaptive walks. All switches can be
disabled independently. The assignment searches first attempt a checked
model. If CDCL takes over, phase prediction runs after 128 learned clauses.
During search, the solver tracks the largest stable trail reached across
rephase intervals. If the current interval fails to improve that record,
`--adaptive-walk` lets a scheduled ProbSAT walk try 30,000 flips with
30 million work units instead of 10,000 flips with 15 million units.
The walk returns phase suggestions to CDCL. Existing eligibility and
termination checks still apply. This extension skips assumptions,
retained learning, LRAT, explicit local search and large inputs.

Use `--watch-cache` on its own to prefetch the next pending watch
vector and skip rewriting satisfied watches already in place. It
preserves the order of propagation. It is off in every profile.

### Controlled CPU comparison

The [two-host check](results/dynamics.csv) used 256 additional formulas,
indices 464–527 of four generated families. It disabled preprocessing
and mode alternation, set the initial rephase interval to 250 conflicts
and stopped each solve at 12,000 conflicts. This forces the options to
run often enough to compare them. All models and refutations were
independently checked. Total CPU includes startup and proof generation.

| Mode | Solved | CPU seconds | Propagations |
| --- | ---: | ---: | ---: |
| Base | 238 | 5.519 | 25,434,279 |
| Watch cache | 238 | 5.441 | 25,434,279 |
| Partial phases | 238 | 5.543 | 25,573,610 |
| Adaptive walk | 242 | 5.218 | 23,004,686 |
| Partial phases plus adaptive walk | 242 | 5.255 | 23,016,712 |

All four additional solves came from planted formulas. The cache
experiment matched status, decisions, conflicts and propagations on
every input. Its timing difference is small. The phase network changed
521 polarities with no additional solves in isolation. Retaining scheduled
walks mattered more than predicting polarities.

For reproduction set `DRAT_TRIM_DIR` to the directory containing
`drat-trim.c`. Run `ai/host ai01 dynamics-test` and
`ai/host ai02 dynamics-test`. Pass their `results.jsonl` files in host
order to `python3 -B ai/dynamics_report.py AI01 AI02 --out summary.csv`.
The separate `dynamics` action uses development indices 400–463.

## Checked competition runs

Each experiment used the 99 reserved formulas, two seeds, a four-second
wall limit and ten workers on the development machine. PAR-2 charges
eight seconds for a timeout. The limit includes solver startup, inference
and binary DRAT output. Every SAT answer passed independent clause
checking. Every UNSAT proof passed the external checker. Verification ran
outside the limit. Some builds, tests and proof checks shared the machine.
These short runs measure early solves. They cannot predict standings at
full competition limits.

### Five-way comparison

[Seeds 31 and 32](results/competition-screen.csv) used solver revision
`1b866fa`. The cache arm enabled only `--watch-cache`. The hybrid arm used
the earlier adaptive policy that replaced scheduled walks. Each formula
counts once in the distinct column if either seed succeeds.

| Mode | Solved runs / 198 | Distinct / 99 | Both seeds / 99 | Mean PAR-2 |
| --- | ---: | ---: | ---: | ---: |
| Default | 42 | 23 | 19 | 6.547 s |
| Cache | 43 | 23 | 20 | 6.528 s |
| Race | 44 | 23 | 21 | 6.460 s |
| Earlier hybrid | 40 | 22 | 18 | 6.611 s |
| Kissat 4.0.4 | 30 | 17 | 13 | 6.938 s |

Race gained four runs and lost two against default. It gained 18 and
lost four against Kissat. Its PAR-2 reduction against default was 1.34%
with a paired 95% bootstrap interval of −1.26% to 4.32%. Against Kissat
it was 6.88% with an interval of 0.87% to 13.26%. The bootstrap resamples
formulas within each manifest while keeping seeds and modes paired.
It excludes machine variability. On the 83 inputs outside previous AI
profile runs, race solved 40/166, default 38/166 and Kissat 26/166.
All three solved 4/32 on the repeated inputs.

### Revised hybrid comparison

[Seeds 33 and 34](results/competition-confirm.csv) used solver revision
`697cdc7` with the revised walk budget. This second run was a matched
comparison of the three configurations below. Use the baseline in the
same table when judging a change.

| Mode | Solved runs / 198 | Distinct / 99 | Both seeds / 99 | Mean PAR-2 |
| --- | ---: | ---: | ---: | ---: |
| Default | 43 | 24 | 19 | 6.545 s |
| Revised hybrid | 42 | 22 | 20 | 6.551 s |
| Kissat 4.0.4 | 27 | 14 | 13 | 7.044 s |

Hybrid gained three runs and lost four against default. It gained 17
and lost two against Kissat. Both losses were on multiseed input 71.
All 42 successful hybrid runs completed through ordinary solving.
On the 83 inputs outside earlier profile runs, default solved 39/166,
hybrid 37/166 and Kissat 23/166. On the 16 repeated inputs the counts
were 4/32, 5/32 and 4/32 respectively. Keep the default configuration.
The experiment does not isolate individual contributions within hybrid.

### Reproducing the comparisons

Use the current Python harness with the indicated solver binaries.
Give `--solver` the path to the BSAT executable from the relevant
revision. Set `KISSAT` and `CHECKER` to Kissat and drat-trim executables.
The harness verifies the installed pinned inputs and reports binary
digests. Use new log paths for each run.

```sh
python3 -B ai/competition.py compare /tmp/first.jsonl --solver "$FIRST" \
  --kissat "$KISSAT" --checker "$CHECKER" --jobs 10 --seeds 31 32
python3 -B ai/competition.py report /tmp/first.csv --log /tmp/first.jsonl
python3 -B ai/competition.py compare /tmp/second.jsonl --solver "$SECOND" \
  --kissat "$KISSAT" --checker "$CHECKER" --jobs 10 --seeds 33 34 --confirm
python3 -B ai/competition.py report /tmp/second.csv --log /tmp/second.jsonl \
  --seeds 33 34 --confirm
python3 -B ai/paired.py --reference competition --interval race /tmp/first.jsonl
```

The first BSAT executable had SHA-256
`0ee0c655a00a3ab3eba144f55b7cd4769574f0dd67f97571fb82fd4f6a00e8ee`.
The second had
`e61d7e742afa24e5040e772e69fa7d939d5a888533eb5f1d91f11c6e55a93a04`.
Both experiments used Kissat
`12eedffe5f846a3771a03bf4d6ce069a47c9d9adb7bdb377370d71340d6f9cc6`
and checker
`6933827a98fcb21685fe2b4535cced9ee541eb2038e1ecac9297d229e9e39aa1`.
