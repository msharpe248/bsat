# Competition study

The historical sample uses six compressed-size quantiles from each of 24
named planning, puzzle, graph, scheduling and combinatorial families, up to
2 MiB compressed per input. Exclude all IDs listed in either recent main
track. This deliberately weights families equally. It cannot estimate the
score on the whole competition mix. The [manifest](results/study-baseline.json)
pins all 144 inputs. The holdout uses only explicitly identified, size-bounded
general-purpose families from the 278 reserved 2026 IDs. The selection code
is frozen in [study_pack.py](study_pack.py). No holdout timing or labels are
used to choose profiles, seeds or thresholds.

* Screen the 20 distinct initial BSAT profiles and Kissat on seeds 211 and
  223 for three wall seconds. The competition profile aliases default.
* Independently run default, horizon-heap and Kissat on seed 227 at 90 s.
* Use the same host and core per formula, shuffle mode order, and time
  proof-producing solver processes including input and inference. Check
  SAT models against the input and UNSAT certificates with DRAT-trim outside
  that budget. Charge twice the limit for a timeout. Reject missing results,
  failed checks, duplicate rows and disagreements in the analysis.
* Measure oracle headroom within BSAT, separately by run and with one choice
  per formula across both seeds. Compare a family selector trained on other
  formulas against a similarly trained global choice. Do not use a seed of
  the test formula for training.

## Reproduction

From competition/c, use the [managed hosts](README.md) and the [pinned
dependencies](LONG.md). On ai02 run the pack builder from the workspace
root with the mirror under keep/competition, e.g.

```sh
ssh ai02.homeip.net 'cd /opt/msharpe/bsat-ai && umask 077 && flock -n keep/job.lock python3 -B - baseline' <ai/study_pack.py
ssh ai02.homeip.net 'cd /opt/msharpe/bsat-ai/scratch/study && tar -cf - baseline' | tar -xf - -C "$BSAT_DATA_DIR"
ai/host ai01 study-baseline &
ai/host ai02 study-baseline
wait
```

Each host saves checked JSONL rows by core alongside a source snapshot
under keep. Only scratch contains bulk derived inputs and build products.
