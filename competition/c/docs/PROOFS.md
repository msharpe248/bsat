# Answers and proofs

Accept a SAT answer only after checking the model against every original
clause and every assumption. For UNSAT, check the proof against the exact
query CNF. A proof of `F ∧ a` only rules out solutions of `F` with `a` true.
UNKNOWN, a checker timeout or a partial proof leaves the query unresolved.

## One-shot decisions

Use one format per invocation and a fresh path separate from the input,
including hard links. The CLI rejects proof output with multiple threads,
OPB, MaxSAT, enumeration, backbone and MUS queries. The examples assume
ordinary DIMACS CNF. For an encoded problem, verify the encoding separately.

```sh
bin/bsat --proof answer.drat input.cnf
bin/bsat --proof answer.bdrat --binary-proof input.cnf
bin/bsat --lrat answer.lrat input.cnf
bin/bsat --lrat answer.blrat --binary-lrat input.cnf
```

A successful UNSAT run exits 20. Check for that result before submitting
the proof. A SAT result exits 10 and requires model checking instead.

| Format | What to expect |
|---|---|
| DRAT | Supports redundancy steps including RAT extensions for structural transformations. Binary encoding usually saves space. Live GF(2) proof generation limits matrices to 128 rows and 2,048 cumulative proof-row merges before falling back to CDCL at level zero. |
| Native LRAT | Tracks clause IDs, ordered antecedents and deletions. The level-zero pipeline supports root cleanup, subsumption, self-subsuming resolution, BVE, vivification and collection. Symmetry, SBVA, AMO re-encoding, Gaussian elimination and gate congruence are skipped. This can increase proof size and solve time considerably. |

The [native LRAT verifier](../src/lrat.c) shares a module with the emitter.
Use an independent checker for acceptance. The DRAT conversion workflow
below takes DRAT as its input.

## Independent checking

For a direct check run `drat-trim input.cnf answer.drat`. The
[validator](../tests/validate.py) checks both the exit code and exact status
line, including the pinned checker's special trivial-UNSAT exit. Preserve
the logs if verification fails.

For a second check, [build the pinned cake_lpr checker](../tests/build_verified_checker.py)
and run the [verification wrapper](../tests/verified_check.py).

```sh
python3 tests/build_verified_checker.py --directory /tmp/cake-lpr
export BSAT_DRAT_TRIM=/path/to/drat-trim
export BSAT_CAKE_LPR=/tmp/cake-lpr/cake_lpr
python3 tests/verified_check.py input.cnf answer.drat --artifacts /tmp/bsat-checks
```

The wrapper snapshots the CNF and proof, converts DRAT to LRAT and requires
cake_lpr to exit zero with `s VERIFIED UNSAT` on that CNF. Budget both stages
separately. Each defaults to 600 seconds. Large proofs may require increasing
`--checker-heap-mb` and `--checker-stack-mb` from 512 and 128 respectively.
The build script verifies upstream source hashes and compiles the distributed
runtime and assembly. See the [checker project](https://github.com/tanyongkiam/cake_lpr)
for its assurance scope.

### Square cover exclusions

The [matching proof writer](../src/matching.c) certifies the automatic
profile's [square cover deduction](PREPROCESSING.md#disjoint-square-covers)
with ordinary DRAT. It introduces variables for the first true entry in
each row. Every row has a first choice, and two rows cannot choose the
same column. If a column has no first choice, a dummy row can take it.
This gives n+1 choices in n exclusive columns.

The writer guards the derived row clauses in the pigeonhole refutation
by the negation of the missing-column condition. Refuting that condition
forces a first choice in every column. A second true entry in a row
would occupy a column without being its first choice, preventing every
other row from choosing that column. Unit propagation now verifies each
added exclusion. Only the binary exclusions enter the solver. Use
DRAT-trim for this proof, which has extensions beyond the restricted
checker below.

### Experimental matching certificate checker

The Linux symmetry benchmark uses a standalone C++17 checker for large
matching proofs. It reads the original DIMACS and an addition-only
binary DRAT stream. Each clause must either be blocked on its first
literal (every resolvent is tautological) or follow by reverse unit
propagation. The last addition must be the empty clause, justified by
unit propagation. The checker rejects deletions, unsupported RAT steps,
truncated streams and trailing data. Variable IDs must be below 2²³.

```sh
c++ -O3 -std=c++17 tests/check_matching.cpp -o /tmp/check-matching
/tmp/check-matching input.cnf answer.bdrat
python3 -B tests/test_matching_checker.py
```

This benchmark tool shares no code with the solver. It has no formal
verification. The tests cross-check small signed examples with the
Python verifier and remove an essential exclusion to test rejection.
Use DRAT-trim for general DRAT and for independent spot checks of the
[large matching proofs](CONVENTIONAL.md#automatic-symmetry-on-565-formulas).

## Independent exhaustive checks

For a small CNF with few independent variables, a second decision procedure
can check UNSAT when certificate generation is impractical.

```sh
cc -O3 -march=native -std=c11 tests/exhaustive.c -o /tmp/split-check
python3 tests/exhaustive.py --kernel /tmp/split-check input.cnf
```

[The driver](../tests/exhaustive.py) checks DIMACS and applies a permutation
of variable IDs to the original clauses. [The kernel](../tests/exhaustive.c)
splits on at most 32 variables and scans clauses in order of their last
variable. Every remaining variable must be forced by an actual unit clause
on every surviving branch. Only a conflict on every branch yields exit 0
and `s VERIFIED UNSAT`. Any other outcome leaves the claim unverified.
The kernel has no dependency on BSAT. This is a separate UNSAT decision
and supplies no DRAT or LRAT certificate for proof-required tracks.

## Fresh queries with assumptions

To certify a query without a persistent solver, use a new artifact directory.
The following example assumes `base.cnf` declares at least 12 variables and
uses the checker environment variables above.

```sh
python3 tests/certify_query.py base.cnf --assume=-7 --assume=12 \
  --solver bin/bsat --artifacts /tmp/bsat-query
```

[certify_query.py](../tests/certify_query.py) adds the assumptions as units
and solves the augmented input. Exits 10 and 20 mean the model or proof
passed independent checks. Preserve the base, assumptions, augmented CNF,
outputs and hash manifest together.

## Retained queries

Create a [certified handle](INCREMENTAL.md#certified-queries). After a
conclusive solve call `bsat_export_query` with two new paths. It writes the
exact encoded permanent CNF plus assumption units and a binary DRAT prefix
without solving again. See the [mapping rules](../API_CONTRACT.md) when
native constraints introduce private variables.

The journal records globally entailed reverse unit propagation (RUP)
additions. A failed assumption query contributes a clause negating its
failed assumptions. The empty clause for that query belongs in the UNSAT
export only. Keeping earlier clauses in the checker database preserves RUP
under later permanent additions. A SAT export still needs a model check.

A cancelled solve may leave a usable prefix for later queries, but only a
conclusive result is exportable. Failed output can leave partial files.
Discard those files, check `bsat_error` and use new paths for any retry.
Journal I/O errors poison the handle. Export is synchronous and outside the
solve budget. Each export copies the full prefix, so plan for
[checkpoints and disk quotas](SERVICE.md#journal-limits-and-checkpoints).
