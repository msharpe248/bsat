# Does neural guidance help during search?

## Decision rule fixed before fitting

Continue investing in this intervention only if the single neural choice
cuts mean wall PAR-2 by at least 2% against **both** default BSAT and
a deterministic rule, with the lower endpoint of each paired 95%
bootstrap interval above zero and no decrease in solved runs. Require
a gain over the linear model to justify the hidden layer. Leave the
competition default alone. Treat repeat inference as exploratory.

The [design](decision_data.py) freezes the seeds, limits, profiles and
splits. Measure each training action on both seeds from the same state.
Use four actions at the first eligible focused decision after 32 conflicts.
Keep the solver's choice, change only the variable, invert only the phase,
or take an early root restart. The fixed rule uses watch counts and recent
LBD. Fit a linear model and a hidden-layer model on paired elapsed costs.
The replay of individual choices excludes the cost of scoring. Charge
inference in the independent end-to-end test.

## M1. Where to intervene

The earlier [mixed data](DIVERSE.md) provides default runs for two seeds
per training formula. Select a formula if either run timed out or finished
with at least 32 conflicts. This identifies places worth looking. A timeout
alone does not prove that search reached the decision point.

| Family | Selected / available | Fraction of default PAR-2 on selected inputs |
|---|---:|---:|
| uniform | 1,188 / 1,750 | 99.1% |
| planted | 607 / 750 | 97.8% |
| weak | 41 / 750 | 20.0% |
| balanced | 196 / 750 | 66.6% |
| coloring | 359 / 1,750 | 26.3% |
| timetable | 1,575 / 1,750 | 99.2% |
| school | 3 / 750 | 2.1% |
| packing | 141 / 1,750 | 66.3% |

Exclude weak and school. Take up to 600 per remaining family in archive
order. Reserve every fifth for validation within family. This leaves
1,998 training and 498 validation inputs. Use new seeds and an 85 ms
timeout per action. Test on 800 new formulas with no difficulty filter,
100 per retained family plus 100 each of NAE and Latin squares. Use two
fresh seeds and 200 ms per run. Count a timeout as twice the limit.
Resample formulas within each family, keeping seeds and modes together.
