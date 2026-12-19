# Optional solver profiles for three problem families

**Use witness for planted 3-CNF and timetable for the supported Schooltt
encoding.** Choose packing when the priority is finding a placement.
Kissat still leads on packing proofs. Keep the competition default for
unknown inputs. These experiments used conventional search throughout.

## Checked development results

Each of the [72 inputs](results/study-focus.json) ran twice per configuration,
with seeds 317 and 331 and an eight-second wall limit. The specialist column
uses the known family to select the profile in advance. A user would need to
make the same choice. No learned selector or automatic detector was tested.

| Input group | Profile | Default | Lean | Specialist | Kissat |
|---|---|---:|---:|---:|---:|
| Historical packing puzzles | packing | 2/26 | 2/26 | 6/26 | 12/26 |
| Schooltt, teacher multiplier 0.2 | timetable | 0/40 | 0/40 | 0/40 | 0/40 |
| Schooltt, teacher multiplier 2.2 | timetable | 36/36 | 36/36 | 36/36 | 36/36 |
| Planted 3-CNF, 3,000 to 7,500 variables | witness | 31/42 | 30/42 | 42/42 | 40/42 |
| **Solved runs** | | **69/144** | **68/144** | **84/144** | **88/144** |
| Distinct formulas solved on either seed | | 36/72 | 35/72 | 42/72 | 47/72 |
| Mean PAR-2, seconds | | 8.840 | 8.897 | 6.694 | 7.447 |
| Peak RSS, MiB | | 143.9 | 156.1 | 130.8 | 50.3 |

**Why the rankings differ.** Kissat returned 80 checked SAT models and
eight checked UNSAT proofs. The specialists returned 84 checked models.
All 84 came from the initial model searches. Kissat solved four more runs
overall. The specialists finished the planted and better-staffed cases in
0.012 and 0.047 seconds on average. That speed gave them the lowest mean
PAR-2 even after charging 16 seconds per timeout. Against default BSAT,
the specialist choice reduced mean PAR-2 by 24.27% (paired bootstrap
interval 14.66% to 34.84%, resampling formulas within families). It added
15 solved runs and lost none.

**Memory.** Lean reduced median paired peak RSS by 2.20% on schools and
had no median effect on planted formulas. It increased the packing median
by 8.02%. Exact initial allocations leave little room for later watches.
Measure growth during search before considering this mode for wider use.

**Limits.** Unknown results on the 20 low-staffing schools give no verdict.
The two school groups also differ in grade ranges and slots, so the
comparison cannot isolate the effect of staffing. The SAT cases use a
known generator. These inputs exclude the earlier six packing development
cases and the 2026 holdout. See the [independent competition results](STUDY_RESULTS.md)
for the earlier default comparison. The next useful checks are proof search
on the packing losses and transfer to unrelated satisfiable formulas.

Each formula stayed on one Linux CPU core for both seeds and all four
modes. Order varied by formula and seed. The timer included parsing and
proof output. The runner checked models against the original clauses and
verified UNSAT certificates with DRAT-trim outside the time limit.

## How the profiles work

Use `bin/bsat --profile NAME --stats input.cnf`. All four are optional.
They run locally in C on the CPU. The first three try a bounded candidate
assignment and check every original clause and root assignment before
reporting SAT. On failure they fall through to normal search, subject to
the remaining budget. They skip the model attempt for assumptions, reuse,
LRAT, proof journals, decision or conflict limits and disabled preprocessing.

* **witness** starts from majority polarity on 3-CNF. It picks an unsatisfied
  clause and samples a variable with weight approximately
  `(1 + broken clauses)^-2.3`. The walk is capped at 250 flips per variable
  and 80 million occurrence visits.
* **timetable** interprets disjoint positive clauses as course or period
  choices. Four-literal implications suggest a slot, room, instructor and
  occupancy. The search picks teachers, then repairs clashes in the binary
  exclusions. Multiple parts can share one room or instructor occupancy.
  It relies on the generator's literal order for these suggestions.
* **packing** infers candidate pieces from implications and exclusions,
  then searches board cells with bit masks and caches failed subproblems.
  Skipping equivalent footprints and merging one-way implications may
  exclude valid models. Exhausting this search never proves UNSAT.
  The fallback enables binary SCC substitution with a 20 million work
  budget and filters duplicate exclusions. Use `--equiv-budget 0` to
  disable that substitution. Only the proof-producing solver can refute
  an instance.
* **lean** counts the initial watched endpoints during DIMACS parsing and
  allocates lists to fit. It then installs watches in the original order.
  Later growth follows the usual policy. Subsequent loads and LRAT use
  the existing incremental path.

## Reproduce

Run from competition/c. To inspect the [individual trials](results/study-focus.jsonl.gz)
and [builds](results/study-builds.json), run `python3 -B ai/study_report.py focus`
and `python3 -B ai/study_report.py audit`.

For a new run use the [managed hosts](README.md#reproducing-training)
and the [pinned mirror](STUDY.md#reproduction) on ai02. Create a fresh
BSAT_DATA_DIR and fetch kissat.tar.gz and drat-trim.c using the two curl
commands in [LONG.md](LONG.md). The [Schooltt generator](https://github.com/domschrei/schooltt/tree/4a1f5c1a17e4944afaca90d7ec77e4a78f0957af)
reads subjects relative to its src directory. The pack builder sets that
working directory and checks the revision.

```sh
set -e
d=${BSAT_DATA_DIR:?}
scp ai/results/study-baseline.json ai02.homeip.net:/opt/msharpe/bsat-ai/scratch/previous.json
ssh ai02.homeip.net 'cd /opt/msharpe/bsat-ai && umask 077 && flock -n keep/job.lock python3 -B - blocks' <ai/focus_pack.py
ssh ai02.homeip.net 'cd /opt/msharpe/bsat-ai/scratch && tar -cf - focus' | tar -xf - -C "$d"
git clone https://github.com/domschrei/schooltt.git "$d/schooltt"
(
    cd "$d/schooltt"
    git checkout 4a1f5c1a17e4944afaca90d7ec77e4a78f0957af
    c++ -std=c++17 -O3 src/main.cpp -o timetabler
    c++ -std=c++17 -O3 src/generate/generator.cpp -o generator
)
python3 -B ai/focus_pack.py "$d/schooltt" "$d/focus"
cmp ai/results/study-focus.json "$d/focus/manifest.json"
ai/host ai01 study-focus >"$d/ai01.log" 2>&1 &
pid=$!
ai/host ai02 study-focus >"$d/ai02.log" 2>&1
wait "$pid"
for host in ai01 ai02; do
    root=/opt/msharpe/bsat-ai
    if [ "$host" = ai01 ]; then root=/opt1/msharpe/bsat-ai; fi
    run=$(grep -E '^keep/[0-9]{8}T[0-9]{6}Z-study-focus$' "$d/$host.log")
    ssh "$host.homeip.net" "cd $root/$run && cat core-*.jsonl" >"$d/$host.jsonl"
done
python3 -B ai/study_report.py focus "$d/ai01.jsonl" "$d/ai02.jsonl"
```
