"""Check external SAT answers by constraining every constant in a separate solver."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

from external import MANIFEST, inputs
from external_run import check
from fetch import digest, references
from run import LOGIC, execute, source_digest

SYMBOL = r"([|][^|]*[|]|[^()\s|]+)"
DEFINITION = re.compile(r"\(define-fun " + SYMBOL +
                        r" \(\) (?:Bool|\(_ BitVec [0-9]+\)) (true|false|#b[01]+)\)")
# Keep quoted symbols intact, including any embedded semicolon. Consume
# metadata strings and comments before looking for the next declaration.
DECLARATION = re.compile(r'[|][^|]*[|]|"(?:[^"]|"")*"|;[^\n]*|\(\s*declare-(?:fun|const)\s+' + SYMBOL)


def fix(text, model):
    assignments = DEFINITION.findall(model)
    declared = [m[1] for m in DECLARATION.finditer(text) if m[1]]
    if (DEFINITION.sub("", model).split() not in (["sat", "(", ")"], ["sat", "()"])
            or declared != [name for name, _ in assignments]):
        raise ValueError(("incomplete model", declared[:4], model[:120]))
    constraints = "".join(f"(assert (= {name} {value}))\n" for name, value in assignments)
    return text.replace("(check-sat)", constraints + "(check-sat)"), len(assignments)


def verify(path, cpu):
    os.sched_setaffinity(0, {cpu})
    report = json.loads(path.read_text())
    check(report)
    program = LOGIC / "build/release/bsat-smt"
    if report["sources"] != source_digest() or report["tools"]["simplify"] != digest(program):
        raise ValueError("candidate changed")
    tools = references()
    rows = {}
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "query.smt2"
        for case, script in inputs():
            key = case["sha256"]
            if report["rows"][key]["simplify"][:2] != ["match", "sat"]:
                continue
            text = script.read_text()
            target.write_text("(set-option :produce-models true)\n" +
                              text.replace("(check-sat)", "(check-sat)\n(get-model)"))
            row, out, err, late = execute([program, "--simplify", target], timeout=5)
            if row["exit"] or late or err:
                raise ValueError((case["path"], row, err[:120]))
            fixed, count = fix(text, out.decode())
            target.write_text(fixed)
            status = "unverified"
            for name in ["z3", "cvc5", "bitwuzla"]:
                row, reply, err, late = execute([tools[name], target], timeout=5)
                if reply == b"unsat":
                    raise ValueError(("rejected model", case["path"], name))
                if not row["exit"] and not late and reply == b"sat":
                    status = name
                    break
            if status == "unverified":
                print(case["path"], err[:160])
            rows[key] = [status, count, hashlib.sha256(out).hexdigest()]
    print(Counter(row[0] for row in rows.values()))
    return dict(manifest=digest(MANIFEST), candidate=digest(path), runner=digest(Path(__file__)),
                tools={n: digest(p) for n, p in tools.items()},
                fields=["verified_by", "values", "model_sha256"], rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cpu", type=int, default=2)
    args = parser.parse_args()
    result = verify(args.candidate, args.cpu)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    if any(row[0] == "unverified" for row in result["rows"].values()):
        raise SystemExit(1)
