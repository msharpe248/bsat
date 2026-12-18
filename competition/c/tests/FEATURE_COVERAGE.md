# C solver test index

Run these commands from `competition/c`. The [Makefile](../Makefile)
discovers `tests/test_*.c` automatically. Each build mode has separate objects.
Use the [release gates](../PRODUCTION_READINESS.md#release-gates) to decide
what evidence a deployment needs.

## Find a regression test

Names without extensions below refer to C tests in this directory.

| Area | Start here | What to check |
|---|---|---|
| Input and growth | `test_dimacs`, `test_input_reader`, `test_geometric_growth`, `test_regressions` | Invalid bytes, stream errors, boundaries, normalization and original models |
| CLI shortcuts | `test_matching`, `test_support`, `test_cover_walk`, `test_weighted_walk` | Applicability, budgets, fallback, root and assumption guards |
| Propagation | `test_watch`, `test_watch_lookahead`, `test_blocker_dispatch`, `test_learned_binaries` | Mixed watches, early conflicts and implicit reasons |
| Learning | `test_chrono`, `test_minimize`, `test_binary_minimize`, `test_inprocess_and_shrink` | Logical levels, assertions, minimization budgets and shrinking |
| Decisions and restarts | `test_heap`, `test_vmtf`, `test_rephase`, `test_phases`, `test_restart_reuse`, `test_mode_start` | Priority, saved phases, assumption prefixes and mode transitions |
| Database | `test_reduction_sort`, `test_reduction_ranking`, `test_reduce_growth`, `test_clause_locks`, `test_clause_use`, `test_gc_*` | Tie order, retention, active reasons and interruptible relocation |
| Simplification | `test_equiv`, `test_congruence`, `test_factor`, `test_elim_*`, `test_bce_linear`, `test_vivify_prefix` | Equivalent literals, resolvents, reconstruction and strengthening |
| Structural passes and threads | `test_gauss_and_amo`, `test_differential_engines`, `test_portfolio` | Parity, cliques, symmetry, SBVA, frozen variables and worker agreement |
| Walks | `test_local_search_*`, `test_walk_phase_feedback`, `test_model_transfer` | Root facts, scores, selection and successful transfer |
| Other query modes | `test_xor_and_pb`, `test_maxsat`, `test_queries` | Encodings, optimum, enumeration, backbone and MUS minimality |
| Proofs | `test_proof_encoding`, `test_lrat`, `check_process_failures.py` | Text and binary encoding, in-tree LRAT checks, flush failures and signals |
| Public API | `test_public_extensions`, `test_ipasir`, `embedding_client.c`, `embedding_soak.c` | Installed interface, callbacks, numbering, thread independence and result lifetime |
| Query state | `test_api_contract`, `test_incremental_reuse`, `test_conditional_reuse`, `test_rebuild_input`, `test_hard_incremental` | Replays, short budgets, future assumptions and additions |
| Certified sessions | `test_proof_journal`, `test_query_export`, `test_journal_limits`, `test_certified_probing`, `check_retained_certificates.py`, `test_certify_query.py` | Exact contexts, RUP additions, quota boundaries and wrong-base rejection |
| Limits and recovery | `test_query_controls`, `test_accounting`, `test_service_limits`, `test_cancellation`, `test_checkpoint_policy`, `test_recovery_service` | Snapshot lifetime, cancellation, retry, checkpoint and replay |
| Application histories | `differential_histories.py`, `industrial_histories.py`, `incremental_reference.py` | Stateful reference comparison, independent circuit simulation and checked proofs |
| Measurement | `test_select_corpus.py`, `test_benchmark_manifest.py`, `test_benchmark_artifacts.py`, `test_incremental_summary.py` | Input selection, frozen hashes, retention and checker status |

## Build and exercise the interfaces

```sh
make -j4 all test fault-test recovery-fault-test
make -j4 all test fault-test MODE=debug
make shared embedding-test soak-test package-test
make MODE=tsan embedding-test soak-test
make MODE=tsan bin/tests/tsan/test_gauss_and_amo
bin/tests/tsan/test_gauss_and_amo
```

Run TSan on a supported host. Fault injection exercises deterministic
allocation failures. The [service examples](../docs/SERVICE.md#worker-recovery)
also exercise process failure and replay.

## Independently check answers

```sh
export DRAT_TRIM=/path/to/drat-trim
python3 tests/validate.py --solver bin/bsat --cases 100 --checker "$DRAT_TRIM"
python3 tests/validate_matching.py --solver bin/bsat --checker "$DRAT_TRIM"
python3 tests/validate_support.py --solver bin/bsat --checker "$DRAT_TRIM"
python3 tests/validate_local_search.py --solver bin/bsat --checker "$DRAT_TRIM"
python3 tests/check_process_failures.py --solver bin/bsat
python3 tests/check_long_search.py --solver bin/bsat --checker "$DRAT_TRIM" \
  --output /tmp/bsat-long-search.json
```

Repeat with `bin/bsat_debug` for sanitizer checks. The small-case validator
uses truth tables and checks models and certificates. The long-search driver
also requires actual restarts, reductions, collection and substitution.
See [proof acceptance](../docs/PROOFS.md) for the independent LRAT conversion
and conditional query workflows.

## Fuzz the interfaces

Use Clang with libFuzzer, ASan and UBSan. The three targets exercise the core
API, DIMACS parser and public C/IPASIR interfaces with bounded inputs and
allocation failure injection.

```sh
make -j2 fuzzers FUZZ_CC=clang
corpus=$(mktemp -d)
python3 tests/seed_fuzz.py "$corpus"
for target in api dimacs public
do
  bin/fuzz_${target} -max_total_time=60 -timeout=10 -max_len=512 \
    -rss_limit_mb=2048 -artifact_prefix="$corpus/" "$corpus/$target" || break
done
```

Preserve the binary, revision and failing artifact. Replay and minimize with
the same target, then add a focused regression. For a failure in
`fuzz_api`, run these commands.

```sh
bin/fuzz_api /path/to/crash-artifact
bin/fuzz_api -minimize_crash=1 -exact_artifact_path=/tmp/minimized /path/to/crash-artifact
```
