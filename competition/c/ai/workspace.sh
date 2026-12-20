set -euo pipefail
umask 077
root=$1 action=$2 host=$3
case $root in /opt1/msharpe/bsat-ai|/opt/msharpe/bsat-ai) ;; *) exit 2 ;; esac
if [[ $action == setup && ! -e $root ]]; then
    mkdir "$root"
    mkdir "$root/keep"
    touch "$root/keep/.bsat-ai"
fi
cd "$root"
[[ $(pwd -P) == "$root" && ! -L keep && -f keep/.bsat-ai && ! -L scratch ]]
if [[ $action == status ]]; then
    du -sh keep
    if [[ -d scratch ]]; then du -sh scratch; fi
    nvidia-smi --query-gpu=name,temperature.gpu,utilization.gpu --format=csv
    exit
fi
exec 9>keep/job.lock
flock -n 9 || { echo "BSAT job active" >&2; exit 1; }
if [[ $action == clean ]]; then
    rm -rf --one-file-system -- "$root/scratch"
    exit
fi
export TMPDIR=$root/scratch/tmp XDG_CACHE_HOME=$root/scratch/cache
export CUDA_CACHE_PATH=$XDG_CACHE_HOME/cuda TORCH_HOME=$XDG_CACHE_HOME/torch
export PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=2
mkdir -p "$TMPDIR" "$XDG_CACHE_HOME"
if [[ $action == setup ]]; then
    python3 -m venv scratch/env
    scratch/env/bin/pip install --disable-pip-version-check --progress-bar off \
        --index-url https://download.pytorch.org/whl/cu130 numpy==2.5.5 torch==2.14.1
    scratch/env/bin/pip freeze >keep/requirements.txt
    exit
fi
run=keep/$(date -u +%Y%m%dT%H%M%SZ)-$action
mkdir "$run"
source_dir=$(mktemp -d "$root/scratch/build.XXXXXXXX")
tar -xf - -C "$source_dir"
extras=()
if [[ $action == compiler-* ]]; then extras+=(scripts/suite_runner.py); fi
if [[ $action == long || $action == stall-long || $action == study-* || $action == diverse-confirm || $action == decision-test || $action == decision-replicate ]]; then
    extras=(scripts/suite_runner.py)
    if [[ $action != study-* && $action != diverse-confirm && $action != decision-test && $action != decision-replicate ]]; then extras+=("benchmark_results/satcomp-${action%-long}.json"); fi
    (cd "$source_dir" && sha256sum -c <<'SUMS'
9268b6daaf76ea34ea9da503338beddc5539eb783d1a83a37a7af2a028f3b236  kissat.tar.gz
d834b649f437e091597f5347f259b9f681087f89ca0844d0cee250a1a1a0c2ee  drat-trim.c
SUMS
    )
fi
if [[ $action == diverse-collect || $action == diverse-expand || $action == decision-collect ]]; then
    (cd "$source_dir" && echo "d834b649f437e091597f5347f259b9f681087f89ca0844d0cee250a1a1a0c2ee  drat-trim.c" | sha256sum -c)
    extras+=(scripts/suite_runner.py)
fi
if [[ $action == runtime-fit ]]; then extras+=(scripts/suite_runner.py); fi
tar -czf "$run/source.tar.gz" -C "$source_dir" Makefile VERSION src include ai tests/validate.py tests/test_feedback.c tests/test_assignment_walk.c "${extras[@]}"
if [[ $action == compiler-build || $action == compiler-bench || $action == compiler-confirm || $action == compiler-wide ]]; then
    echo "$run"
    task=compiler_bench.py
    if [[ $action == compiler-build ]]; then task=compiler_build.py; fi
    python3 -u "$source_dir/ai/$task" "$host" "$run" "$action" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == decision-fit ]]; then
    echo "$run"
    scratch/env/bin/python -u "$source_dir/ai/decision_train.py" "$run" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == diverse-fit ]]; then
    echo "$run"
    scratch/env/bin/python -u "$source_dir/ai/diverse_train.py" "$run" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == runtime-fit ]]; then
    echo "$run"
    scratch/env/bin/python -u "$source_dir/ai/runtime_train.py" "$run" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == weights ]]; then
    echo "$run"
    CUDA_VISIBLE_DEVICES="" scratch/env/bin/python -u "$source_dir/ai/checkpoint_verify.py" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == router-fit ]]; then
    echo "$run"
    scratch/env/bin/python -u "$source_dir/ai/route_train.py" "$run" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == walk-fit ]]; then
    echo "$run"
    scratch/env/bin/python -u "$source_dir/ai/walk_train.py" "$run" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == backbone-fit ]]; then
    echo "$run"
    scratch/env/bin/python -u "$source_dir/ai/backbone_train.py" "$run" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == stall-collect ]]; then
    echo "$run"
    make -s -C "$source_dir" -j6 CC="cc -DBSAT_TRAIN_HORIZON" all
    python3 -u "$source_dir/ai/stall.py" "$host" "$run" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == h-collect || $action == heap-collect ]]; then
    flags=()
    if [[ $action == heap-collect ]]; then flags=(heap); fi
    echo "$run"
    make -s -C "$source_dir" -j6 CC="cc -DBSAT_TRAIN_HORIZON" all
    python3 -u "$source_dir/ai/horizon.py" "$host" "$run" "${flags[@]}" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == stall-fit ]]; then
    echo "$run"
    scratch/env/bin/python -u "$source_dir/ai/stall_train.py" "$run" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == heap-fit ]]; then
    echo "$run"
    scratch/env/bin/python -u "$source_dir/ai/heap_train.py" "$run" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == h-fit ]]; then
    echo "$run"
    scratch/env/bin/python -u "$source_dir/ai/horizon_train.py" "$run" 2>&1 | tee "$run/log"
    exit
fi
make -s -C "$source_dir" -j6 all
if [[ $action == study-target-ai01 || $action == study-target-ai02 || $action == study-target-reverse ]]; then
    # Use the same optimization level and LTO as release on a shared x86 target.
    make -s -C "$source_dir" -j6 all OBJDIR=build/v3 TARGET=bin/bsat_v3 \
        OPTFLAGS="-O3 -march=x86-64-v3 -flto -DNDEBUG"
fi
if [[ $action == n-distill ]]; then
    echo "$run"
    scratch/env/bin/python -u "$source_dir/ai/general_distill.py" "$run" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == n-audit ]]; then
    manifests=(keep/*-n-collect/manifest.gz)
    echo "$run"
    python3 "$source_dir/ai/general_audit.py" "${manifests[-1]}" | tee "$run/log"
    exit
fi
if [[ $action == n-teacher ]]; then
    echo "$run"
    scratch/env/bin/python -u "$source_dir/ai/general_train.py" "$run" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == n-policy ]]; then
    echo "$run"
    scratch/env/bin/python -u "$source_dir/ai/general_policy.py" "$run" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == n-collect ]]; then
    echo "$run"
    scratch/env/bin/python -u "$source_dir/ai/general_collect.py" "$run" 2>&1 | tee "$run/log"
    exit
fi
if [[ -f $source_dir/drat-trim.c ]]; then
    cc -O2 "$source_dir/drat-trim.c" -o "$source_dir/checker"
    sha256sum "$source_dir/drat-trim.c" >"$run/checker.sha256"
    if [[ $action == diverse-collect || $action == diverse-expand || $action == decision-collect ]]; then
        echo "$run"
        python3 -u "$source_dir/ai/diverse_collect.py" "$host" "$run" "$action" 2>&1 | tee "$run/log"
        exit
    fi
    if [[ $action == long || $action == stall-long || $action == study-* || $action == diverse-confirm || $action == decision-test || $action == decision-replicate ]]; then
        echo "$run"
        mkdir "$source_dir/kissat"
        tar -xzf "$source_dir/kissat.tar.gz" --strip-components=1 -C "$source_dir/kissat"
        (cd "$source_dir/kissat" && ./configure && make -s -j6) >"$run/kissat-build.log" 2>&1
        if [[ $action == diverse-confirm || $action == decision-test || $action == decision-replicate ]]; then
            python3 -u "$source_dir/ai/diverse_collect.py" "$host" "$run" "$action" 2>&1 | tee "$run/log"
            exit
        fi
        if [[ $action == study-* ]]; then
            python3 -u "$source_dir/ai/study.py" "$host" "$run" "${action#study-}" 2>&1 | tee "$run/log"
            exit
        fi
        python3 -u "$source_dir/ai/long_eval.py" "$host" "$run" "$action" 2>&1 | tee "$run/log"
        exit
    fi
    if [[ $action == heap-check || $action == heap-delay || $action == heap-restart ]]; then
        echo "$run"
        python3 -u "$source_dir/ai/heap_check.py" "$host" "$run" "$action" 2>&1 | tee "$run/log"
        exit
    fi
    if [[ $action == h-check ]]; then
        echo "$run"
        python3 -u "$source_dir/ai/horizon_check.py" "$host" "$run" 2>&1 | tee "$run/log"
        exit
    fi
    if [[ $action == n-validate ]]; then
        echo "$run"
        python3 "$source_dir/ai/general_validate.py" "$run" 2>&1 | tee "$run/log"
        exit
    fi
    if [[ $action == dynamics || $action == dynamics-test ]]; then
        start=400
        if [[ $action == dynamics-test ]]; then start=464; fi
        echo "$run"
        python3 -u "$source_dir/ai/dynamics.py" --start "$start" --host "$host" --solver "$source_dir/bin/bsat" \
            --checker "$source_dir/checker" --out "$run/results.jsonl" 2>&1 | tee "$run/log"
        exit
    fi
    if [[ $action == explore ]]; then
        python3 -u "$source_dir/ai/explore.py" "$source_dir/input.cnf" --solver "$source_dir/bin/bsat" \
            --checker "$source_dir/checker" --out "$run/results.jsonl" 2>&1 | tee "$run/log"
        exit
    fi
    start=0
    if [[ $host == ai02 ]]; then start=16; fi
    case $action in
        transfer) options=(--start "$start") ;;
        replicate) options=(--start "$((16-start))" --replicate) ;;
        online-test) options=(--start "$((32+start))" --online) ;;
        starts) options=(--start "$((64+start))" --starts) ;;
        guard) options=(--start "$((96+start))" --guard) ;;
        *) exit 2 ;;
    esac
    python3 -u "$source_dir/ai/generalize.py" "${options[@]}" --solver "$source_dir/bin/bsat" \
        --checker "$source_dir/checker" --out "$run/results.jsonl" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == fit-race || $action == fit-partial ]]; then
    task=${action#fit-}
    mv "$source_dir/$task.jsonl" "scratch/$task.jsonl"
    echo "$run"
    scratch/env/bin/python -u "$source_dir/ai/train.py" train "$task" "$run" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == verify ]]; then
    make -s -C "$source_dir" test-ai 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == scale ]]; then
    python3 -u "$source_dir/ai/scale.py" "$host" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == prefix ]]; then
    python3 -u "$source_dir/ai/online.py" "$host" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == score-online ]]; then
    [[ $host == ai02 ]]
    CUDA_VISIBLE_DEVICES="" scratch/env/bin/python -u "$source_dir/ai/online.py" score \
        "$source_dir/weights.pt" 2>&1 | tee "$run/log"
    exit
fi
if [[ $action == fit-scale ]]; then
    [[ $host == ai01 ]]
    python3 "$source_dir/ai/scale.py" merge "$source_dir/odd.jsonl"
fi
task=selector
if [[ $host == ai02 ]]; then task=graph; fi
if [[ $action == fit-scale ]]; then task=scaled; fi
if [[ $action == fit-online ]]; then [[ $host == ai01 ]]; task=online; fi
if [[ $action == measure || $action == fit ]]; then
    task=timed
    if [[ $host == ai02 ]]; then
        task=reuse
        if [[ $action == measure ]]; then
            make -s -C "$source_dir" -j6 MODE=diagnostic CC="cc -DBSAT_TRAIN_REUSE" all
        fi
    fi
fi
scratch/env/bin/python -u "$source_dir/ai/train.py" "$action" "$task" "$run" 2>&1 | tee "$run/log"
