# Continuous coverage-guided fuzzing

`make fuzzers` builds separate libFuzzer + ASan/UBSan objects with assertions and
allocation-failure injection. It does not reuse production objects. The API target
interprets repeated add-variable, add-clause, solve and assumption operations;
its independent exhaustive oracle checks truth and original-formula SAT models
on at most six variables. Error states must remain UNKNOWN on retry. Feature
combinations cover probing, equivalence, congruence, elimination, BCE, chronological
backtracking, VMTF and frequent inprocessing/reduction.

The parser target builds bounded DIMACS streams from bytes, varies whitespace,
and introduces invalid headers, missing terminators and embedded NULs. It checks
valid formulas against a separate truth table. Both targets can fail one of the
first 256 core allocations. This bounded grammar does not replace the existing
large-header, malformed-token, process-failure or exhaustive allocation tests.
`make fuzzers` also builds a third target, `fuzz_public` (`tests/fuzz_public.c`,
the opaque `bsat.h` and IPASIR interfaces), which the fuzzing workflow runs alongside the
two targets above; the commands and execution counts below predate it.

```sh
make -C competition/c -j2 fuzzers
python3 competition/c/tests/seed_fuzz.py /tmp/bsat-fuzz
competition/c/bin/fuzz_api -max_total_time=600 -timeout=10 -max_len=512 \
  -rss_limit_mb=2048 -artifact_prefix=/tmp/bsat-fuzz/ /tmp/bsat-fuzz/api
competition/c/bin/fuzz_dimacs -max_total_time=600 -timeout=10 -max_len=512 \
  -rss_limit_mb=2048 -artifact_prefix=/tmp/bsat-fuzz/ /tmp/bsat-fuzz/dimacs
# Reproduce and reduce an actual failing artifact with the same target:
competition/c/bin/fuzz_api /path/to/crash-artifact
competition/c/bin/fuzz_api -minimize_crash=1 -exact_artifact_path=/tmp/minimized \
  /path/to/crash-artifact
```

CI runs each target for 60 seconds on relevant pushes/PRs and 600 seconds nightly
or on manual dispatch. Corpora persist through the Actions cache; logs, corpora
and failing artifacts are uploaded. A crash fails the job. Preserve the failing
binary/commit, replay the artifact, minimize it, and add a focused regression
before fixing the responsible code. Fuzz executions are bounded test evidence,
not a soundness proof or a percentage of exhaustive coverage.

The local Apple Clang installation lacks its libFuzzer runtime. For local testing
we built the runtime from the official LLVM compiler-rt 21.1.8 release's
`lib/fuzzer/*.cpp` (`clang++ -g -O2 -fno-omit-frame-pointer -std=c++17`, then `ar`).
`FUZZ_ENGINE='/tmp/bsat-libfuzzer/libFuzzer.a -lc++'` overrides only the runtime
link. Linux CI uses its installed Clang runtime. Initial local 61-second campaigns
completed 60,156 API and 409,846 parser executions with no sanitizer/oracle failure;
the subsequent 601-second campaigns added 407,661 API and 3,923,053 parser
executions without a failure (4,800,716 total). Provenance is in
`fuzzing-20260907.json`. Hosted Linux fuzzing also passed in run 34184991907.
No crash minimization was needed.

### December 2026 local rerun

The Apple Silicon rerun used the same LLVM 21.1.8 archive, verified against
the SHA-256 in the September report. Each target used a fresh starter corpus
from `tests/seed_fuzz.py`, seed 20261216, ASan and UBSan, and
`-max_total_time=120 -timeout=10 -max_len=512 -rss_limit_mb=2048`.

| Target | Executions | Peak RSS |
|---|---:|---:|
| API | 90,967 | 617 MB |
| DIMACS | 529,508 | 465 MB |
| Public ABI and IPASIR | 36,902 | 596 MB |

All three completed in 121 seconds each without a reported crash, sanitizer
violation or oracle mismatch. The external symbolizer failed to resolve some
coverage diagnostics. The public target includes mixed histories starting
with byte `0x7f`. These exercise XOR, cardinality, weighted constraints,
subsequent public variables, assumptions and checkpoints against a six-variable
truth table. Threaded histories run separately in `test_public_extensions`
because the fuzz allocator hooks use global counters.

The correctness workflow explicitly covers Linux GCC and Clang in release and
ASan/UBSan builds, plus macOS Clang in both modes. All six configurations passed in
[run 34185746931](https://github.com/msharpe248/bsat/actions/runs/34185746931),
on the retained production C source. `compiler-matrix-20260907.json` records the
individual jobs and validation stages.
