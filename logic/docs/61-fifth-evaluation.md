# 61. What if a solver rejects the script?

Suppose two solvers agree on every formula that both can read.
Can we call it a tie? For a user submitting scripts, a rejected
command still leaves a question unanswered. For someone comparing
search algorithms, a rejected script tells us very little about
search. Keep the original experiment and investigate the cause
separately.

## Find unused projects

After [lesson 60](60-gray-transitions.md) we needed independent
inputs. The [2025 inventory](../benchmarks/holdout-4-projects.json)
already showed why selecting a different file from the same archive
might repeat an earlier project. For this fifth evaluation we went
outside that archive to two public regression suites.

* The [Yices random QF_BV directory](https://github.com/SRI-CSL/yices2/tree/0bbc7930df25bf123361abdf3473aedc94f2afaf/tests/regress/coverage/random/QF_BV)
  contains 58 FuzzSMT scripts. Each says its status is unknown.
  The accompanying `.gold` file records the expected answer. We
  require a single SAT or UNSAT answer, then remove metadata and
  output-only requests so all solvers receive the same model query.
  The repository includes a [BSD notice](https://github.com/SRI-CSL/yices2/blob/0bbc7930df25bf123361abdf3473aedc94f2afaf/LICENSE.txt).
* The [SMTInterpol bit-vector directory](https://github.com/ultimate-pa/smtinterpol/tree/f65e98f05203f1d2801bf5bd121766bfcd6451ec/SMTInterpolTest/test/bv)
  supplies three arithmetic identities and six overflow tests. We
  selected these nine single-query examples because we can derive
  their answers using ordinary arithmetic. The source archive
  includes the [LGPL text](https://github.com/ultimate-pa/smtinterpol/blob/f65e98f05203f1d2801bf5bd121766bfcd6451ec/LICENSE).

The [selector](../benchmarks/holdout5.py) pins both source archives
and keeps their notices with the local cache. The [manifest](../benchmarks/holdout-5.json)
records the repository license metadata, original file digest,
prepared file digest and timed query digest. The upstream input
files stay outside the repository.

We checked the two earlier public development manifests, mixed
generator and all four previous evaluations for name or normalized
formula overlap. Normalization ignores metadata, comments and
consistent symbol renaming. Equivalent formulas written in different
ways can still slip through. Among the 67 candidates we found no
duplicates. Sorting by a fixed seeded digest of the path and taking
up to ten per answer per project left 20 FuzzSMT and nine SMTInterpol
queries. We froze all 29 before running any solver.

## Derive an answer without running a solver

For signed four-bit addition the allowed range is −8 through 7.
Adding 7 and 1 yields 8, so signed overflow is true. Adding the bit
patterns 1111 and 1111 means adding −1 to −1. The result −2 fits.
Unsigned addition of those same patterns gives 30, outside 0 through
15. The [oracle tests](../benchmarks/test_fifth_release.py) cover all
256 input pairs for each of six four-bit predicates.

Some scripts also require a 32-bit sum or difference to overflow
with one operand and fit with another. Take the largest representable
value for addition, or the smallest for subtraction. Using 1 for
the second argument overflows. Using 0 fits. The selector checks
each assertion against that witness. The three UNSAT scripts ask
for a violation of commutativity of addition or multiplication, or
of a − b = −(b − a). Each identity holds modulo the word size.

## What we measured

The [protocol](../benchmarks/release.py) pins the lesson 60 build.
Each host first ran the 78 retired queries in its model-output pilot
([ai01](../benchmark_results/timed-4-ai01.json),
[ai02](../benchmark_results/timed-4-ai02.json)). Each configuration
then ran five rounds on the new sample in rotating order. The
one-second limit includes printing a SAT model. A different solver
checks the printed assignment outside the timer. Each unsuccessful
trial costs two seconds in the PAR-2 mean.

| Configuration | [ai01](../benchmark_results/holdout-5-ai01.json) matches / 145 | ai01 PAR-2 ms | [ai02](../benchmark_results/holdout-5-ai02.json) matches / 145 | ai02 PAR-2 ms |
|---|---:|---:|---:|---:|
| BSAT default | 90 | 771.96 | 90 | 774.72 |
| BSAT simplified | 100 | 637.34 | 100 | 641.21 |
| Bitwuzla | 145 | 4.03 | 145 | 4.61 |
| cvc5 | 95 | 696.33 | 95 | 696.22 |
| Z3 | 140 | 81.77 | 140 | 87.49 |

**The fifth evaluation failed on both hosts.** The candidate needs
at least 95% of Bitwuzla's matches and at most 110% of its PAR-2
cost overall and for each group. The arithmetic group passed, with
45 matches each and 1.63 / 1.74 ms for simplified BSAT against
2.40 / 2.98 ms for Bitwuzla. The FuzzSMT group failed with 55 of
100 matches. Simplified BSAT rejected nine SAT scripts in every
round. cvc5 also reported input errors on those nine. For this
protocol an unsupported candidate input independently blocks release.

All 13 distinct simplified BSAT UNSAT results per host passed
drat-trim. Peak RSS was about 180 MiB for simplified BSAT and
28 MiB for Bitwuzla. The [offline audit](../benchmarks/check_release.py)
checks the original pilot, executable identities, trial order,
model replays, proofs and scores. The sample is now retired.

## Investigate the nine rejections

A typical failing expression names a term that refers to an enclosing
`let` variable. The [SMT-LIB standard, sections 3.6.5 and 4.2](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2025-07-07.pdf)
specifies a closed term for a name. The programs use the names as
labels. None of the 857 labels is referenced elsewhere in its
prepared script.

A [diagnostic adapter](../benchmarks/plain_names.py) checks the
shape of every annotation and counts all symbol uses, including
quoted spellings. It refuses to drop a referenced name. It replaces
only the wrapper punctuation, attribute and label with spaces,
preserving positions and the entire enclosed expression. For
example, deleting the label in `(assert (! true :named term2))`
would be wrong if another command read `term2`.

All five configurations matched 45 of 45 trials on the nine modified
scripts per host. Simplified BSAT averaged 1.68 ms on
[ai01](../benchmark_results/plain-1-ai01.json) and 1.93 ms on
[ai02](../benchmark_results/plain-1-ai02.json), versus 4.05 and
4.65 ms for Bitwuzla. These results isolate a compatibility problem.
The original evaluation remains unchanged.

## Reproduce

The offline audit needs only the repository. Rebuilding inputs also
needs the caches for the earlier development sets from lessons
[9](09-benchmarks.md) and [14](14-external.md). Omit `--download`
when the two pinned source archives are already cached.

```sh
python3 -B logic/benchmarks/check_release.py --fifth
python3 -B logic/benchmarks/test_report.py
python3 -B logic/benchmarks/holdout5.py --download
```

On each Linux host use the pilot and reference caches from
[lesson 58](58-fourth-evaluation.md) plus the new holdout-5 cache.
From lesson 62 sources, first reconstruct the pinned lesson 60
control. The final command below runs the separate diagnostic.

```sh
repo=$PWD
d=$(mktemp -d)
python3 -B logic/benchmarks/scan_control.py --labels "$d/base"
cp -R logic/benchmarks "$d/base/logic/"
ln -s "$PWD/logic/build/bench" "$d/base/logic/build/bench"
cd "$d/base"
python3 -B logic/benchmarks/timed.py "$d/pilot.json"
python3 -B logic/benchmarks/release.py --fifth "$d/evaluation.json" --run-after "$d/pilot.json"
python3 -B logic/benchmarks/plain_names.py "$d/evaluation.json" "$d/plain.json"
```

## Try it

If nine queries fail immediately in each of five rounds, how much
do they contribute to the overall mean before any successful trial
time is counted?

**Answer.** There are 45 failures and 145 trials. Their contribution
is 45 × 2 / 145 seconds, about 621 ms per trial. The score heavily
penalizes missing answers even when the parser stops immediately.

[Previous](60-gray-transitions.md) · [Contents](README.md) · [Next](62-let-labels.md)
