# Competition study results

Read the [protocol](STUDY.md) before interpreting these results. Counts
are formula–seed runs. A timeout costs twice the limit, so lower mean
PAR-2 is better. Gain and loss counts always refer to the same formula,
seed and budget against default BSAT. Proof and model checks are separate
from solver timing.

## Native development comparison

[2,592 checked observations](results/study-native.jsonl.gz) on 144
historical formulas with two seeds and five seconds per run, arm64 macOS.
Each mode has 288 observations.

| Mode | Solved | Gains | Losses | PAR-2 (s) | Peak RSS (MiB) |
|---|---:|---:|---:|---:|---:|
| Default | 129 | 0 | 0 | 5.6540 | 339.0 |
| Compact watches | 129 | 0 | 0 | 5.6552 | 346.3 |
| Adaptive jumps | 131 | 2 | 0 | 5.6198 | 351.4 |
| Fixed jump threshold 90 | 127 | 0 | 2 | 5.6991 | 344.1 |
| Fixed jump threshold 110 | 131 | 2 | 0 | 5.5979 | 346.6 |
| Suppress new chronological jumps | 129 | 1 | 1 | 5.6574 | 333.6 |
| Disable probing | 127 | 1 | 3 | 5.6994 | 337.1 |
| Delayed heap | 124 | 0 | 5 | 5.7944 | 336.9 |
| Delayed heap without probing | 125 | 1 | 5 | 5.7542 | 335.3 |

The prespecified native candidate is `--chrono-levels=110`. Its two extra
solves came on one seed each of blockpuzzle 9x9 s8 and gripper12. The
adaptive controller gained both seeds of gripper12. Its estimated PAR-2
improvement was 0.61% (paired interval −0.55% to 2.41%). The fixed 110
setting gained 0.99% (0.02% to 2.22%). These exploratory intervals omit
selection uncertainty from screening several options.

Reduced [watch capacity](STUDY.md#watch-storage) did not translate to a
process-level saving. Median RSS rose from 32,920 to 33,720 KiB. Keep
the default unchanged.
