# 14. External scripts, witnesses and long sessions

A solver gains 48 answers. How many came from faster search? To find
out, keep the inputs fixed and compare each outcome, including failures
before search starts.

This lesson records the first run. The [follow-up](16-rewrites.md)
retains these reports and compares the later implementation on exactly
the same inputs.

## What was measured

[external-1](../benchmarks/external-1.json) freezes 512 QF_BV files.
The [selector](../benchmarks/external.py) reads the pinned
[Bitwuzla](https://github.com/bitwuzla/bitwuzla/tree/0.11.1/test/regress)
and [cvc5](https://github.com/cvc5/cvc5/tree/b86f0e920d1439848fee0f579096da201b665ab2/test/regress/cli)
regression trees. It limits files to 160,000 bytes, requires a single
check and a consistent expected label, filters commands and filenames,
and removes duplicates after a simple text normalization. Within each
project and label it selects in SHA-256 order. The archives and files
have separate checksums. The original scripts stay in the build cache.

| Project | SAT | UNSAT |
|---|---:|---:|
| Bitwuzla | 150 | 202 |
| cvc5 | 40 | 120 |
| Total | 190 | 322 |

This is a development set. We used the failures to change the frontend
and translation. The sample favors small tests and solver-specific
syntax. Related inputs can remain after text deduplication. Reserve
different projects and families for a competition evaluation. The
scores here include process startup, parsing, translation and solving.

The [runner](../benchmarks/external_run.py) used core 2 on each Linux host,
one process at a time, with a one-second wall deadline and 1 GiB of virtual
address space. Tool order rotates within each of two runs. The first
compares the prior checkout with three [pinned tools](../benchmarks/linux-x86_64.json).
The second compares both modes of the candidate. Matched answers cost
elapsed time. Every miss costs two seconds. Divide by 512 for the mean
PAR-2 in seconds. A disagreement invalidates the score.

| Solver | SAT | UNSAT | Matches | Timeouts | Other misses | ai01 PAR-2 | ai02 PAR-2 |
|---|---:|---:|---:|---:|---:|---:|---:|
| BSAT Logic b116348 | 176 | 281 | 457 | 9 | 46 | 0.22027 | 0.22021 |
| Bitwuzla 0.11.1 | 186 | 308 | 494 | 6 | 12 | 0.07410 | 0.07433 |
| cvc5 1.5.0 | 183 | 316 | 499 | 8 | 5 | 0.05970 | 0.05966 |
| Z3 5.5.0 | 186 | 308 | 494 | 4 | 14 | 0.08202 | 0.08555 |
| Candidate default | 186 | 312 | 498 | 10 | 4 | 0.06029 | 0.06029 |
| Candidate with `--simplify` | 188 | 317 | 505 | 5 | 2 | 0.03271 | 0.03273 |

Both hosts had the same counts and zero conflicting answers. The
[raw reports](../benchmark_results/) retain failures and per-case metrics.
The default frontend reduced 44 unsupported or malformed outcomes to
two. One more timeout left a net gain of 41. The default run also hit
a CNF resource limit and a SAT clause submission error on very wide
products. Simplification gained seven matches over that default and
kept every previous match. This comparison cannot attribute each gain
to an individual rewrite.

Two inputs, `mul4mod.btor.smt2` and `modelgen1.btor.smt2`, mix Boolean
and one-bit word sorts. The CLI keeps those types separate. The five
timeouts in the first simplified run were `test-bv_intro_pow2.smt2`, `issue9874.smt2`,
`udiv32castdown16.btor.smt2`, `smtaxiombvsdiv16.smt2` and
`smtaxiombvsrem16.smt2`. All five have UNSAT labels.

## What changed inside the solver

[The translator](../src/lower.c) recognizes equal modular sums or
products after flattening up to 16 leaves. It matches each operand once,
so x·x·y cannot accidentally match x·y·y. It also recognizes the two
sides of a distributive identity. These rules can fix an equality wire
to true even when its operands have different circuit shapes. Child
terms still have circuits for replay. A failed pattern match uses the
ordinary equality circuit.

For an eight-bit example, multiplying by 252 is multiplying by −4
modulo 256. Negate the low six bits, then shift left by two. All
discarded bits would have landed outside the word. The dense constant
now needs a linear sequence of gates.

[The checker](../src/solve.c) also tries one concrete assignment for
small expression graphs containing products at least 256 bits wide.
It sets each word of width at least two to 2 and other inputs to 1.
This is a cheap way to try distinguishing products with different
degrees. Every reachable term is evaluated in the source arithmetic.
Only a true root establishes SAT. A miss continues through translation
and SAT search. The shortcut skips proof requests and queries with
translation ceilings or a cancellation callback. The graph, individual
widths and total reachable bits have explicit caps. These changes are
opt-in with `--simplify`.

## Check evidence separately from timing

* [Model replay](../benchmarks/external_models.py) reruns the simplified
  SAT cases on each host, requires a value for every declared constant
  in order, adds those equalities to the source and asks another solver.
  Z3 accepted 186 assignments and Bitwuzla accepted the remaining two
  on each host. A rejected model stops the run.
* [Certificate replay](../benchmarks/external_proofs.py) regenerated
  all 317 simplified UNSAT answers locally using the same source digest.
  DRAT-trim verified each exported CNF and proof and rejected a false
  control. The [record](../benchmark_results/external-1-proofs.json)
  includes checker, CNF and proof hashes. This checks Boolean
  unsatisfiability. The parser, word rewrites and encoding remain trusted.
* [Offline tests](../benchmarks/test_report.py) check input order, scores,
  cross-report identities and coverage. A changed reply and an incomplete
  model exercise the rejection paths. Rechecking the mathematical evidence
  requires the original inputs and tools.

## Does incremental reuse pay for itself?

The [session experiment](../benchmarks/sessions.py) uses two eight-bit
variables constrained by x + y = 0. Push x = v, check, temporarily
assume y differs from −v, check, pop and check again. Each round must
give SAT, UNSAT, SAT. Repeat 1,000 times, either fixing v at 1 or cycling
through 256 values. Six trials rotate the order of the three commands.
The table gives median wall milliseconds for the full 3,000 queries.

| Host and workload | Fresh candidate | Incremental b116348 | Incremental candidate |
|---|---:|---:|---:|
| ai01 repeated | 72.39 | 77.69 | 12.68 |
| ai02 repeated | 78.14 | 87.48 | 18.88 |
| ai01 changing | 71.54 | 82.60 | 75.24 |
| ai02 changing | 78.76 | 91.69 | 83.34 |

Maximum observed candidate incremental RSS was 3,156 KiB on ai01 and
2,824 KiB on ai02. The differing constants often require a rebuild,
so fresh solving still wins in the changing workload. The result
supports keeping reuse optional. These short sessions with a bounded
set of expressions cannot demonstrate bounded memory in a program that
keeps constructing new terms.

## Reproduce

The first commands inspect saved results offline. For new measurements
use a Linux x86-64 host with core 2 available, a C compiler, Python 3.9+
and curl. The download steps need network access. Build the earlier
checkout separately to obtain the prior executable for the session test.

```sh
python3 logic/benchmarks/test_report.py
python3 logic/benchmarks/external_run.py logic/benchmark_results/external-1-candidate-ai01.json
make -C logic -j4 smt
python3 logic/benchmarks/external.py --download
python3 logic/benchmarks/fetch.py --download --references
python3 logic/benchmarks/external_run.py logic/build/candidate.json --run candidate
python3 logic/benchmarks/external_models.py logic/build/candidate.json logic/build/models.json
python3 logic/benchmarks/external_proofs.py logic/build/candidate.json "$(command -v drat-trim)" logic/build/proofs.json
python3 logic/benchmarks/sessions.py /path/to/b116348/logic/build/release/bsat-smt logic/build/sessions.json
```

To repeat the first run, copy the external manifest, selector and runner
into a separate b116348 checkout, prepare the inputs and pinned tools
there, build its solver and use `--run baseline` with a new report path.
That flag selects the comparison group. It runs the executable built in
that checkout. The runner compiles the Linux measurement helper used by
the model and session tests. Timing and binary hashes can vary by build.

## Try it

If one timed-out case now matches in 0.5 seconds, how far does mean
PAR-2 fall across these 512 scripts?

**Answer.** The saving is 2 − 0.5 = 1.5 seconds in total, or about
0.00293 seconds per script. A gain from recognizing input syntax can
move this score just as much as a faster SAT search.

[Previous](13-ground.md) · [Contents](README.md) · [Next, reading theory models](15-models.md)
