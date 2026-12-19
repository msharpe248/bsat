# Competition experiments

The [audit](results/competition-audit.csv) covers 254 general SAT instances
in four pinned manifests. Use `python3 -B ai/competition.py audit audit.csv`
from `competition/c`. The fixed indices in [competition.py](competition.py)
identify the sample. It excludes cryptanalysis tasks and unclassified
inputs. The first two manifests supply 155 training instances. The other
two supply 99 evaluation instances. These are separate by formula, with
some repeated families and earlier development measurements.

## Reading the audit

Each row counts paired observations from archived comparisons. A miss
means Kissat returned an answer and the comparison arm reached the same
cutoff without one. The last column gives the report, arm if applicable
and seed for every miss. The JSON reports use their recorded BSAT build.
The CSV reports use competition when present, otherwise the named arm.
Cutoffs, hardware, solver versions and seeds vary. Repeated trials can
identify a recurring problem but cannot be pooled as independent samples.

Kissat had at least one exclusive solve on 39 formulas. BSAT had at least
one on 54. Only 16 of the 39 were missed every time BSAT ran in these
comparisons. Block packing was the clearest persistent loss with 14 misses.
Graph labeling accounted for eight misses. The larger timetable and
motion planning cases also show pronounced sensitivity to seeds or options.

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
