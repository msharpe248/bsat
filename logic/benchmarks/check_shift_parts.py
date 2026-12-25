"""Verify the outstanding OISC shifts by composing source-level Bitwuzla queries."""
import argparse
import hashlib
from pathlib import Path
import re
import tempfile

from fetch import digest
from holdout import ROOT, require
from holdout_run import save
from shift_controls import prefixes
from shift_cross import selection
from timed import local, setup

LIMIT = 30
COUNTS = range(32)
ADDRESSES = range(0, 128, 4)


def obligations(source, width, result=None):
    # Work on the exact pinned, flat, nullary definitions. Never replace
    # the target instruction itself or any of the assumptions.
    lines = source.rstrip().replace("(set-info :status unsat)", "").splitlines()
    mask, = [i for i, line in enumerate(lines) if "(bvand e96 " in line]
    out_guard, = re.findall(r"\(ite (e\d+) e\d+ e4\)", lines[mask + 2])
    last, = [i - 1 for i in range(mask + 3, len(lines)) if f"(ite {out_guard} " in lines[i]]
    first = next(i for i in range(mask, last) if "(bvshl " in lines[i])
    done = mask - 38
    sort = f"(_ BitVec {width})"

    def name(i):
        require(lines[i].startswith("(define-fun "), i)
        return lines[i].split()[1]

    count, data, target = name(mask), name(mask - 1), name(mask + 1)
    x, acc = name(first - 1), name(last)
    require(lines[mask + 1] == f"(define-fun {target} () {sort} (bvlshr {data} {count}))", "instruction")
    require(lines[done].startswith(f"(define-fun {name(done)} () Bool (and "), "completion flag")
    require(lines[-2:] == ["(check-sat)", "(exit)"], "query tail")
    if result:
        cut = dict(prefixes(source))["result"]
        require(hashlib.sha256(cut.encode()).hexdigest() == result, "cut digest")
        top = name(first + 4)
        require(cut.splitlines() == lines[:last + 1] + [
            f"(assert (or {top} (not {top})))",
            f"(assert (distinct {target} {acc}))", "(check-sat)"], "cut terms")
    prefix = lines[:first]
    require(not any(line.startswith("(assert") for line in prefix[done:]), "late premises")
    body = lines[first:last + 1]
    require(all(line.startswith("(define-fun ") for line in body), "unexpected loop command")
    # Only conditionals depending on a Boolean from outside the loop
    # can be skip decisions. Keep internal carry choices untouched.
    internal = {name(i) for i in range(first, last + 1)}
    controls = dict.fromkeys(g for line in body for g in re.findall(r"\(ite (e\d+) ", line)
                             if g not in internal)
    require(len(controls) == width, "guard count")
    pins = [f"(= c11 (bvneg (_ bv{offset} {width})))" for offset in ADDRESSES]
    facts = [f"(= {x} {data})", f"(bvule {count} (_ bv31 {width}))",
             f"(= e4 (_ bv0 {width}))", f"(= e6 (_ bv1 {width}))"]
    facts += [f"(= {g} (bvuge {count} (_ bv{width-i} {width})))" for i, g in enumerate(controls)]
    for label, goal in (("input", "(and " + " ".join(facts) + ")"),
                        ("complete", name(done)), ("addresses", "(or " + " ".join(pins) + ")")):
        yield label, prefix + [f"(assert (not {goal}))", "(check-sat)"]

    # Prove the untouched loop for an arbitrary input and each guard
    # pattern. Any forgotten dependency here is an undeclared symbol.
    # Negative control. Change just the output of the last loop
    # step. With count zero, an unconstrained word must now witness
    # a difference. No modified term enters a positive check.
    head = f"(define-fun {acc} () {sort} "
    require(body[-1].startswith(head), "last assignment")
    bad = head + "(bvnot " + body[-1][len(head):-1] + "))"
    for k in COUNTS:
        start = ["(set-logic QF_BV)", f"(declare-fun {x} () {sort})",
                 f"(define-fun e4 () {sort} (_ bv0 {width}))",
                 f"(define-fun e6 () {sort} (_ bv1 {width}))"]
        start += [f"(define-fun {g} () Bool {str(i >= width - k).lower()})"
                  for i, g in enumerate(controls)]
        end = [f"(assert (distinct {acc} (bvlshr {x} (_ bv{k} {width}))))", "(check-sat)"]
        yield f"count-{k}", start + body + end
        if k == 0:
            yield "inverted", start + body[:-1] + [bad] + end

    # Replace only values proved above. Any other use of an internal
    # loop wire in the suffix would now fail to parse.
    reduced = prefix.copy()
    reduced[done] = f"(define-fun {name(done)} () Bool true)"
    reduced.append(f"(define-fun {acc} () {sort} {target})")
    for offset, pin in zip(ADDRESSES, pins):
        yield f"address-{offset}", reduced + lines[last + 1:-2] + [f"(assert {pin})", "(check-sat)"]


def measure(output):
    require(not output.exists(), "choose a new report")
    program, = setup(True)["bitwuzla"]
    pending = selection()
    rows = {}
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / "part.smt2"
        for label, key in pending.items():
            if not label.endswith("-full"):
                continue
            path = ROOT / (key + ".smt2")
            require(digest(path) == key, label)
            source = path.read_text()
            checks = {}
            result = label.removesuffix("-full") + "-result"
            for tag, commands in obligations(source, int(label.split("-")[-2]), pending.get(result)):
                script.write_text("\n".join(commands) + "\n")
                metrics, out, err, late = local([program, script], LIMIT)
                expected = b"sat" if tag == "inverted" else b"unsat"
                require(not late and not metrics["exit"] and not err and out == expected,
                        (label, tag, metrics, out[:120], err[:120]))
                checks[tag] = dict(query=digest(script), reply=out.decode(), wall_s=metrics["wall_s"])
            rows[label] = dict(sha256=key, checks=checks)
            print(label, len(checks) - 1, "obligations and one negative control verified", flush=True)
            if result in pending:
                rows[result] = dict(sha256=pending[result], follows_from=label)
    require(set(rows) == set(pending), "coverage")
    save(output, dict(runner=digest(Path(__file__)), solver=digest(program), wall_s=LIMIT), rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    measure(parser.parse_args().output)
