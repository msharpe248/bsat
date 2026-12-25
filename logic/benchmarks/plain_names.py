"""Rerun the nine retired annotated SAT queries with unused labels removed."""
import argparse
from collections import Counter
import json
from pathlib import Path
import platform
import re
import tempfile

from fetch import digest
from holdout import require
from holdout5 import ROOT, sha
from holdout_run import CORES, parallel, save
from release import FIFTH, check_row, files
from run import BACKEND, source_digest
import timed
from timed_models import prepare, tokens


def plain(data):
    """Only unwrap (! term :named termN) where the symbol has no other occurrence."""
    spans = list(tokens(data))
    stream = [token for token, _, _ in spans]
    uses = Counter(t.strip(b"|") for t in stream)
    stack, skip = [], set()
    count = 0
    for i, token in enumerate(stream):
        if token == b"(":
            stack.append([i])
            continue
        if token != b")":
            if stack:
                stack[-1].append(i)
            continue
        require(stack, "extra closing parenthesis")
        start, *args = stack.pop()
        if stack:
            stack[-1].append(start)
        if not args or stream[args[0]] != b"!":
            continue
        require(len(args) == 4 and stream[args[2]] == b":named", "unexpected annotation")
        label = stream[args[3]]
        require(re.fullmatch(rb"term[0-9]+", label) and uses[label] == 1, "invalid or referenced label")
        skip.update((start, args[0], args[2], args[3], i))
        count += 1
    require(not stack and count == stream.count(b":named"), "incomplete annotations")
    if not count:
        return data, 0
    # Preserve all offsets, whitespace, comments and line numbers.
    result = bytearray(data)
    for i in skip:
        _, start, end = spans[i]
        result[start:end] = b" " * (end - start)
    return bytes(result), count


def prepare_cases(folder):
    result = []
    for original in files(FIFTH):
        data = (ROOT / (original["sha256"] + ".smt2")).read_bytes()
        require(sha(data) == original["sha256"], "changed input")
        clean, count = plain(data)
        if not count:
            continue
        require(original["expected"] == "sat" and original["family"] == "FuzzSMT", "unexpected label")
        case = dict(path=original["path"], expected="sat", parent=original["sha256"], sha256=sha(clean),
                    removed=count, query=sha(prepare(clean, "sat")[0]))
        with (folder / (case["sha256"] + ".smt2")).open("xb") as out:
            out.write(clean)
        result.append(case)
    require(len(result) == 9, "unexpected selection")
    return result


def measure(evaluation, output):
    baseline = json.loads(evaluation.read_text())
    require(not output.exists() and baseline["protocol"] == FIFTH and source_digest() == FIFTH["sources"]
            and platform.node().split(".")[0] == baseline["host"], "baseline")
    commands = timed.setup(False)
    tools = {name: digest(cmd[0]) for name, cmd in commands.items()}
    require(tools == baseline["tools"] and digest(BACKEND / "bin/libbsat_logic.so") == baseline["backend"],
            "build changed")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        cases = prepare_cases(folder)
        rows = {c["parent"]: [] for c in cases}
        for j in range(FIFTH["repeats"]):
            def trial(i, item):
                sequence = timed.order(i, len(CORES), j)
                row = timed.run_case(item, sequence, commands, timed.linux, folder)
                check_row(item, row, sequence)
                return row

            for key, result in zip(rows, parallel(cases, trial)):
                rows[key].append(result)
        header = dict(host=baseline["host"], evaluation=digest(evaluation), runner=digest(Path(__file__)),
                      tools=tools, backend=baseline["backend"], cores=CORES, limit_s=timed.LIMIT,
                      address_space=timed.MEMORY)
        save(output, header, inputs={c["parent"]: {k: c[k] for k in ("removed", "sha256", "query")}
                                     for c in cases}, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evaluation", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    measure(args.evaluation, args.output)
