# C solver production readiness

This is a development build. Use the [version file](VERSION) to identify
the package and record the revision and binary hash for any acceptance run.
The [solver guides](docs/README.md) describe the implementation.

## Capability matrix

| Use | Supported path | Boundary |
|---|---|---|
| Single SAT decision | DIMACS CNF, XOR-CNF, thread and resource controls | Validate SAT against the original input. A budget stop is UNKNOWN. |
| Proof output | [Text or binary DRAT and LRAT](docs/PROOFS.md) | One thread. Native LRAT uses fewer transformations and its bundled checker shares code with the emitter. |
| Parallel decisions | [Clause-sharing portfolio](docs/SEARCH.md#parallel-search) | Up to 64 workers. No proof output. Resource costs vary with thread count. |
| Optimization and analysis | [MaxSAT, OPB, enumeration, backbone and MUS](FEATURES.md) | Separate CLI modes. The one-shot CNF proof workflow does not certify these outputs. |
| C, C++, IPASIR and Python | [Installed library](INSTALLING.md), [ABI v1](API_CONTRACT.md) and [Python bindings](README.md#python-bindings) | Serialize each handle. Distinct handles can run concurrently. Internal solver layouts can change. |
| Repeated queries | [Assumptions, learning reuse and certified probing](docs/INCREMENTAL.md) | Reuse depends on query state. Check each exported proof with its exact CNF. |
| Long-lived workers | [Limits, checkpoints and recovery](docs/SERVICE.md) | Cooperative limits can overshoot. The caller owns durable input, retry policy and OS containment. |

## Current verification & benchmark evidence

The [test index](tests/FEATURE_COVERAGE.md) maps features to executable
checks. Inspect results for the exact candidate in the
[correctness](../../.github/workflows/c-solver.yml),
[integration](../../.github/workflows/c-integration.yml) and
[fuzzing](../../.github/workflows/c-fuzz.yml) workflows.
[Benchmarking](docs/BENCHMARKING.md) documents the pinned comparison,
its proof coverage and how to repeat it. Freeze an independent acceptance
corpus for the application before tuning.

## Release gates

| Gate | Evidence for the intended deployment |
|---|---|
| Candidate integrity | Clean tracked tree, reproducible install, frozen ABI clients and recorded compiler, flags, tool and input hashes. Use portable target flags for distribution. |
| Correctness | Linux GCC and Clang, macOS Clang, release and sanitizer builds, thread checks, independent integration and fuzzing pass on the candidate. |
| Answer integrity | Independently check models and proofs against exact queries. Keep UNKNOWN, failed checks and missing artifacts visible. |
| Application semantics | Validate the encoding and assumption protocol on actual histories, including additions after conditional UNSAT and cancellation. |
| Performance | Set solve rate, throughput, tail latency, memory and proof-size limits. Compare references under matched budgets. Include export and checker costs. |
| Failure recovery | Exercise allocation failure, quota exhaustion, worker death and interrupted replay under the intended supervisor. |
| Containment | Test worker and checker CPU, memory and storage limits on the deployment host. |

Use [acceptance_gate.py](scripts/acceptance_gate.py) with a workload-specific
copy of the [example policy](scripts/acceptance_policy.example.json). The
example thresholds apply to its synthetic corpus. Run the gate on a clean
candidate with a populated corpus cache.

```sh
python3 scripts/acceptance_gate.py --policy /path/to/policy.json \
  --solver bin/bsat --checker /path/to/drat-trim --report /tmp/acceptance.json
```
