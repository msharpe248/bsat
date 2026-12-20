# Competition study results

Read the [protocol](STUDY.md) before interpreting these results. Counts
are formula–seed runs. A timeout costs twice the limit, so lower mean
PAR-2 is better. Gain and loss counts always refer to the same formula,
seed and budget against default BSAT. Proof and model checks are separate
from solver timing.

## Decision from the independent 2026 sample

**Keep default BSAT.** It solved 32 distinct formulas against Kissat's
18 on the 72 eligible inputs. Pooled backbone guidance and the 110 jump
threshold matched default on every solved and timed-out run. Neither
earned promotion. All experimental behavior remains opt-in.

[720 holdout observations](results/study-final.jsonl.gz) cover two seeds
at 60 seconds each. The formula column counts a problem once if either
seed solved it. SAT, UNSAT and the gain and loss columns count runs.

| Mode | Formulas / 72 | Runs / 144 | SAT | UNSAT | Gains | Losses | PAR-2 (s) | Peak MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Default | 32 | 63 | 14 | 49 | 0 | 0 | 69.51 | 377.8 |
| Pooled backbone | 32 | 63 | 14 | 49 | 0 | 0 | 69.52 | 382.8 |
| Jump threshold 110 | 32 | 63 | 14 | 49 | 0 | 0 | 69.58 | 388.8 |
| Auto | 29 | 56 | 15 | 41 | 2 | 9 | 74.59 | 371.2 |
| Kissat 4.0.4 | 18 | 33 | 16 | 17 | 11 | 41 | 95.90 | 213.8 |

At formula level, 13 were solved by both default and Kissat, 19 by
default alone, five by Kissat alone and 35 by neither. At run level,
default led 32 to 17 on seed 269 and 31 to 16 on seed 271. It reduced
mean PAR-2 by 27.51% relative to Kissat (paired 95% interval 21.15% to
33.11%). Default used more peak memory. Kissat solved two more SAT runs.
BSAT's entire net advantage came from UNSAT runs.

| Family or group | Runs | Default | Kissat |
|---|---:|---:|---:|
| adv_gc | 24 | 18 | 9 |
| lightsout | 14 | 14 | 2 |
| mexam | 12 | 12 | 0 |
| clqcl and php_sudoku | 8 | 8 | 0 |
| schooltt | 24 | 0 | 8 |
| BubbleVsPancakeSort | 6 | 0 | 2 |
| vdw | 22 | 1 | 2 |
| Remaining families | 34 | 10 | 10 |

The study selected 72 of 278 reserved IDs by the predeclared family and
size filters. It excludes cryptographic and unclassified problems. The
time limit, proof requirement and family distribution matter. This result
does not establish a win over the full competition track. Do not tune
against the released holdout. For the next round, use fresh development
instances to study school timetabling, block packing and SAT search,
and reserve another independent sample for confirmation.

The [follow-up development comparison](FOCUS.md) adds 576 trials on
separate inputs for packing, school scheduling and planted SAT. It
leaves the holdout and the above selection unchanged.

The [walk and routing studies](WALK.md) contribute another 1,800
trials. On fresh 3-CNF the conventional walk matched the best solve
count. Fixed routing matched manual specialist selection on the reused
development set.

The [timing study](RUNTIME.md) adds 6,480 training and validation calls
and 1,728 held-out calls. Distillation reduced the full network's CPU
cost. Neither the distilled policy nor the time-trained selector beat
the conventional walk reliably on the fresh generated inputs.

### Focused decisions on historical formulas

The [follow-up](CLASSIC.md) compares conventional and learned decisions at
four, five and thirty seconds. The network added no solves. The transient
phase flip added one solved run at four seconds while matching default on
the number of distinct formulas solved. Keep these profiles optional.

The [three-minute comparison](../docs/CONVENTIONAL.md#three-minute-comparison)
adds 90 conventional solver runs on historical misses and controls.
Kissat solved 16 of 18 runs and default BSAT solved 12. Watch-local
matched BSAT's solved runs and lowered mean PAR-2 by 1.26%.

On [69 disjoint formulas](../docs/CONVENTIONAL.md#independent-watch-validation)
the watch-local reduction shrank to 0.07%. The
[family comparisons](../docs/CONVENTIONAL.md#battleship-and-school-timetables)
recovered two Battleship runs with group-cover and exposed a timetable
regression at 60 seconds. [Packing-static](../docs/CONVENTIONAL.md#block-puzzle-proofs)
cut solver and checker time on the two block puzzles. All three profiles
remain opt-in.

The [restart screen](../docs/CONVENTIONAL.md#restart-and-rounding-screen)
found two additional solved runs with conflict-based stable restarts,
at the cost of three losses. [Packing-vsids](../docs/CONVENTIONAL.md#packing-with-vsids)
reduced mean solve time on the two puzzles to 8.64 seconds.

The [60-second comparison](../docs/CONVENTIONAL.md#independent-60-second-comparison)
used 46 separate historical formulas. Default solved 24, conflict-based
stable restarts solved 25 and Kissat solved 20. Four BSAT-only solves
came from two families where BSAT needed no branching decisions.
Across [three seeds](../docs/CONVENTIONAL.md#three-seed-comparison),
all three BSAT modes solved 74 of 138 runs and Kissat solved 62.
Removing those two families left all four tied at 62 of 126.

On [six inputs where specialist selection changed settings](../docs/CONVENTIONAL.md#targeted-linux-check),
the selector solved seven of 12 runs against five for default. Both
gains came from factoring on PCMAX 22, one on each Linux host. The
separate macOS diagnostics and transfer checks are outside this audit.

The [conflict priority and restart experiments](../docs/CONVENTIONAL.md#conflict-priorities-and-restart-averages)
support keeping both defaults. BSAT led Kissat by one run on the
15-second screen and trailed by one distinct formula.

On [six Grid inputs](../docs/CONVENTIONAL.md#binary-alternatives-on-grid),
pair-resolution and Kissat each solved eight of 12 runs against six for
default. The new profile was faster on each joint finish. All three
configurations timed out on both coloring formulas at six seconds.

Combining [binary coverage and paired modes](../docs/CONVENTIONAL.md#binary-coverage-and-search-schedules)
gained one run over default on nine wide inputs and two runs on 18
different baseline inputs. Kissat trailed by two runs on the former
and led by four on the latter. In the separate [J30 check](../docs/CONVENTIONAL.md#j30-check),
default won on solved runs (7 against 5 for the combination) while
the combination covered more distinct inputs (4 against 3).

On the [18 development formulas](../docs/CONVENTIONAL.md#mixed-selector)
mixed solved 32/36 against 28 for Kissat and 24 for default. In the
[separate 23-family comparison](../docs/CONVENTIONAL.md#separate-23-family-comparison)
default and specialists each solved 62/138, mixed solved 60 and Kissat
solved 41. Keep the new selector opt-in.

On [nine selected formulas at 120 seconds](../docs/CONVENTIONAL.md#two-minute-comparison)
each BSAT setting solved 12/18 runs and Kissat solved 11/18. All four
covered six distinct formulas each. BSAT solved all six on both
seeds. Kissat solved five on both seeds and PCMAX on one.

The [binary closure comparisons](../docs/CONVENTIONAL.md#binary-closure-in-conflict-analysis)
cost default two solves on each panel. With mixed the extension gained
four solves at 20 seconds and lost one net solve on the separate
12-second repeat. Keep it opt-in.

On the [18 new general inputs](../docs/CONVENTIONAL.md#three-minute-comparison-on-unseen-inputs)
at 180 seconds, default, mixed and Kissat solved the same ten formulas.
All completed answers were SAT.

On the [held-out J30 comparison](../docs/CONVENTIONAL.md#held-out-j30-results),
selective closure with paired modes and binary cover solved 9/14 runs
with either stable restart setting. Default solved seven and Kissat six.
All settings reached five of the seven distinct formulas.

The [separate proof comparison](../docs/CONVENTIONAL.md#separate-proof-comparison)
gave each solver seven verified UNSAT answers from 12 other inputs.
Kissat finished first on four of five shared solves. BSAT's two
exclusive solves were both relativized pigeonhole inputs.

On the [calendar panel](../docs/CONVENTIONAL.md#scheduling-transfer-to-other-families)
selective closure with binary cover and paired modes solved 1/18 runs,
Kissat 2/18 and all other configurations zero.

On the [nine refutation inputs](../docs/CONVENTIONAL.md#learned-clauses-on-unsat-searches)
thinner retention with shorter clauses solved 7/18, VSIDS alone 7/18,
default 6/18 and Kissat 8/18. Neither clause change alone added a solve.

Every setting solved 16/18 runs on the [generated job shops](../docs/CONVENTIONAL.md#generated-job-shops).
All 20 SAT models also passed direct checks of the original schedules.

The [six-seed repeat](../docs/CONVENTIONAL.md#unsat-sensitivity-to-solver-seed)
selected three of those formulas. VSIDS alone solved 16/18, thinner
retention with shorter clauses 14/18, both together 15/18, default
12/18 and Kissat 18/18. The default configuration stays unchanged.

[Skipping startup preprocessing](../docs/CONVENTIONAL.md#job-shop-preprocessing-costs)
reduced BSAT's total time from 55.21 to 46.32 seconds on the 16 shared
job-shop solves with two more seeds. Kissat took 35.76 seconds.

On the [branching comparison](../docs/CONVENTIONAL.md#adaptive-branching-with-normal-phase-changes)
adaptive order solved 11/18, default 12/18 and Kissat 18/18. VSIDS
solved 15/18 with alternation off and 9/18 with phase changes enabled.

On [nine new job shops](../docs/CONVENTIONAL.md#adaptive-budgets-on-new-job-shops)
all settings finished every run. Adaptive preprocessing took 7.89 s
in total, default 19.40 s, a fixed zero budget 6.59 s and Kissat 4.39 s.

In the [15-second general check](../docs/CONVENTIONAL.md#adaptive-options-on-general-inputs)
all settings solved the same eight of 18 inputs. Adaptive branching saved
0.81% PAR-2 against default with an interval spanning zero.

[Adaptive branching with focused restarts](../docs/CONVENTIONAL.md#adaptive-branching-with-focused-restarts)
beat Kissat on all six Gripper runs. It solved 12/18 overall, matching
default. Fixed VSIDS solved 16/18 and Kissat solved 18/18.

On the [harder job-shop repeat](../docs/CONVENTIONAL.md#adaptive-budgets-on-the-harder-job-shops)
adaptive preprocessing saved 21.6% of solver time over default on the
16 shared solves. All settings timed out on the same two runs.

On [18 additional Gripper seeds](../docs/CONVENTIONAL.md#what-helped-on-gripper-10u)
focused adaptive beat Kissat 18 times. Periodic switching matched the
mean time within 1% and won nine of the 18 pairings.

On [nine new job shops](../docs/CONVENTIONAL.md#delaying-the-first-periodic-pass)
deferred preprocessing cut the time on shared solves to 11.80 s from
14.50 s with the earlier adaptive budget. A fixed zero budget took 10.23 s.

On the [harder repeat](../docs/CONVENTIONAL.md#harder-job-shops-with-deferred-preprocessing)
deferred preprocessing took 43.17 s compared with 46.49 s for adaptive
and 35.70 s for Kissat. Both BSAT policies chose zero startup work on
all 16 shared solves. The extra delay helped without changing coverage.

In a [local Gripper test](../docs/CONVENTIONAL.md#stable-restart-triggers-and-polarity-on-gripper-10u)
using saved signs and focused restart triggers in stable phases
cut conflicts from 3.51 to 1.82 million across six verified proofs,
close to focused adaptive at 1.94 million.

Across [three related Gripper inputs](../docs/CONVENTIONAL.md#other-gripper-inputs)
focused adaptive was faster than Kissat on all 18 runs. Both solved
all 18. Periodic switching won 11 of 18 comparisons with adaptive,
although adaptive used less total time.

On the [17-family transfer check](../docs/CONVENTIONAL.md#focused-search-outside-gripper)
all nine settings solved the same 16/34 runs. Periodic switching and
the combined stable-phase controls lost time, mainly on FRB and MRPP.

The [work-only delay](../docs/CONVENTIONAL.md#work-only-scheduling-of-the-first-periodic-pass)
matched deferred search counters on all 32 shared job-shop solves.
Kissat retained a 9.36 s lead over work-only on the harder set.

On [six previously solved inputs](../docs/CONVENTIONAL.md#transfer-on-previously-solved-inputs)
adaptive with normal phase changes led at 1.15 s mean PAR-2. Focused
periodic improved on focused VSIDS but lost time against normal
adaptive on both MRPP inputs.

In [local job-shop controls](../docs/CONVENTIONAL.md#disabling-bsat-passes-on-the-harder-projects),
disabling probing helped project 6 but cost time on project 4.
Disabling subsumption increased total solve time.

Across [three costly job shops](../docs/CONVENTIONAL.md#why-kissat-led-on-the-harder-job-shops),
work-only improved coverage from 13/18 to 16/18. Kissat solved 18/18.
Disabling stable phases cost Kissat two solves, while disabling
vivification sped up 16 runs. All timeouts occurred on ai01.

In [matched Linux replays](../docs/CONVENTIONAL.md#matched-linux-replays-of-the-scheduling-gap)
ai01 solved 110/126 trials and ai02 solved all 126. Every joint
solve produced the same proof digest and recorded search counters.
Kissat beat work-only on all 32 runs where both finished.

With the [same x86-64-v3 binary](../docs/CONVENTIONAL.md#same-binary-on-both-hosts),
ai02 was faster in all 12 comparisons. Median ai01 time was 1.77
times ai02 time. Reversing the build order on ai02 changed the
winner on total time. Keep native compilation as the default.

### Audit

Run `python3 -B ai/study_report.py audit` from competition/c. Across 69
experiments, 33,172 solver calls produced 16,588 checked SAT models, 4,759
checked UNSAT proofs and 11,825 timeouts. No conclusive answers disagreed.
The audit checks the schedule, verdict consistency, timing and resource
fields, intervention masks when both are available, and selection of
the two screening winners. Model and proof verification happened during
collection. Rerunning the audit does not regenerate certificates.
[Build digests](results/study-builds.json) identify binaries and remote
source archives. The holdout used the same BSAT executable as the neural
study on each Linux host. The [protocol](STUDY.md) describes reproduction.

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

## Historical screen and selector ceiling

The three-second screen has 6,048 observations, two seeds for each of
144 formulas, 20 distinct BSAT profiles and Kissat. This historical sample
weights older combinatorial families heavily. It is not a competition score.

| Mode or selection rule | Solved / 288 | Mean PAR-2 (s) |
|---|---:|---:|
| Default BSAT | 121 | 3.5794 |
| Existing neural profile | 122 | 3.5829 |
| Auto | 124 | 3.5200 |
| Coloring | 124 | 3.5207 |
| Online | 124 | 3.5211 |
| Kissat | 91 | 4.1846 |
| Global profile trained on 143 other formulas | 121 | 3.5687 |
| Family profile trained on five other formulas | 124 | 3.5207 |
| Best BSAT profile in hindsight per formula | 128 | 3.4355 |
| Best BSAT profile in hindsight per run | 130 | 3.4016 |

Auto advanced by the lowest PAR-2, with a negligible time gap to coloring.
The two selection rules hold out both test seeds together. Family selection
improved PAR-2 by 1.34% relative to global selection (−0.05% to 2.80%).
It tied auto on solves. The hindsight rows optimize PAR-2 and use the
answers to the test set. They bound potential savings from choosing among
these profiles while ignoring selector overhead.

Only three families accounted for the six extra runs over auto. The
adaptive burst profile alone added a Schur run, heap-policy alone added
one FRB run and general alone added a gripper run. Multiple profiles
could rescue the other FRB run and two more gripper runs. Each rescue
was seed-specific. A perfect choice per formula across both seeds saved
only 2.40% in PAR-2 relative to auto. Larger gains require better search
options or improvements within a run.

## Backbone prediction and specialization

[Exact-label tests](results/backbone-metrics.json) use 256 larger generated
formulas per family after training on 2,048 smaller formulas per family.
Coverage is the fraction of forced variables passing the confidence gate.
Gated accuracy excludes non-forced variables, even when selected.

| Family | Model | Forced-sign accuracy | Coverage | Gated accuracy |
|---|---|---:|---:|---:|
| Planted 3-SAT | Pooled | 89.37% | 63.30% | 97.64% |
| Planted 3-SAT | Specialist | 89.68% | 65.26% | 97.56% |
| List coloring | Pooled | 73.04% | 14.15% | 100.00% |
| List coloring | Specialist | 73.73% | 15.41% | 99.07% |

On planted test inputs, just 3,098 of 11,491 pooled selections were
actually forced. Even excellent accuracy on that subset cannot tell
us how helpful all the remaining suggestions are. Native C matched
all 270 reference logits within 0.000006 on arm64.

All five modes solved 192/192 [generated transfer runs](results/study-special.jsonl.gz).
The list-coloring cases finished before inference. On planted cases,
mean wall time was 8.3 ms for default, 11.5 ms pooled, 12.3 ms for the
planted specialist and 18.6 ms for randomized selected signs. These
durations include process startup and are too short to support a general
claim about performance on harder problems.

### Harder transfer checks

On [48 larger planted formulas](results/study-large.jsonl.gz) all five
modes solved exactly the same 64 of 96 runs. Mean PAR-2 was 3.8462 s for
default and 3.8499 s for pooled phases. All 96 pooled runs changed saved
polarities. In the [historical graph subset](results/study-graphs.jsonl.gz),
default, pooled and random phases solved 22/48 each. Each specialized
model lost one solve, reaching 21/48. Neither test supports deploying
a specialist. The graph test reuses development inputs and cannot serve as
independent confirmation.

The distinction between saved and target phases matters here. On the
7,500-variable planted sample at study index 107, a trace with a 30-conflict
limit showed the same first 48 decision signs for default, pooled and random
advice. Stable mode reads its target phase first. Updating both saved and
target phases changed that trace. A logged change to saved polarity alone
therefore does not establish that any actual decision changed.

## Ninety-second baseline

[All 6,480 historical observations](results/study-baseline.jsonl.gz)
include the short screen and a fresh seed for 90 seconds on each formula.

| Solver | Solved / 144 | SAT | UNSAT | Gains | Losses | Mean PAR-2 (s) |
|---|---:|---:|---:|---:|---:|---:|
| BSAT default | 79 | 53 | 26 | 0 | 0 | 85.42 |
| BSAT delayed heap | 78 | 53 | 25 | 3 | 4 | 86.65 |
| Kissat 4.0.4 | 68 | 52 | 16 | 3 | 14 | 98.43 |

Default BSAT saved 13.21% in PAR-2 relative to Kissat (paired interval
7.79% to 18.50%). Ten of BSAT's 14 exclusive solves came from just
two families, mchess and tseitingrid. Removing those two families leaves
a net lead of one solve. Kissat's exclusive solves were two block puzzles
(5x12 s6 free3 and 7x10 s10 free4) and Schur 160 5 d39. Delayed heap
did not rescue any of them. The gains on older structured families are
real on this sample, but their concentration limits generalization.

## Competition phase intervention

[972 checked runs](results/study-neural.jsonl.gz) compare pooled inference
against default and the same confidence mask with randomized signs.

| Budget | Mode | Solved | Gains | Losses | Mean PAR-2 (s) |
|---|---|---:|---:|---:|---:|
| 10 s | Default | 130/288 | 0 | 0 | 11.2091 |
| 10 s | Pooled | 132/288 | 2 | 0 | 11.1278 |
| 10 s | Random | 129/288 | 0 | 1 | 11.2479 |
| 300 s | Default | 19/36 | 0 | 0 | 301.2275 |
| 300 s | Pooled | 19/36 | 0 | 0 | 301.5434 |
| 300 s | Random | 20/36 | 1 | 0 | 291.3444 |

Pooled advice changed saved signs on 226 short and 29 long runs. The
two short wins came on one seed each of blockpuzzle 9x9 s8 and mrpp 8x8
18 20. Randomized signs alone solved j3045 10 gmto b on the long subset.
Pooled PAR-2 savings versus default were 0.73% (−0.17% to 1.91%) and
−0.10% (−0.74% to 0.54%) respectively. The budgets have different
samples and seeds, so this is not a time series. These results test the
compact BSAT implementation. They cannot establish that the published
NeuroBack result is incorrect.

### Does targeting stable phases help?

The separate `--backbone-target` experiment changed actual decisions.
The apparent gain on the first sample reversed on new generated formulas.

| Sample | Default solves | Learned targets | Random targets | Learned PAR-2 saving vs default |
|---|---:|---:|---:|---:|
| [48 planted formulas](results/study-target.jsonl.gz) | 59/96 | 62/96 | 60/96 | 10.06% (−3.78% to 23.25%) |
| [192 fresh planted formulas](results/study-repeat.jsonl.gz) | 249/384 | 244/384 | 247/384 | −2.90% (−10.19% to 3.85%) |
| [144 historical formulas](results/study-transfer.jsonl.gz) | 133/288 | 130/288 | 133/288 | −1.50% (−2.91% to −0.24%) |

The repeat gained 20 runs and lost 25. Relative to randomized targets
its PAR-2 saving was −0.22% (−6.56% to 5.99%). The historical test gained
zero and lost three. Updating stable targets is useful as an experimental
control. Leave it off for competition.
