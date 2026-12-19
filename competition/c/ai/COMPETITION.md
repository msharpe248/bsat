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
