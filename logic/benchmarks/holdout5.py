"""Rebuild the fifth sample from two public test trees without invoking a solver."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import tarfile

from fetch import CACHE, HERE, digest, obtain
import holdout
import holdout4
from holdout import require
from timed_models import commands, prepare

ROOT = CACHE / "holdout-5"
MANIFEST = HERE / "holdout-5.json"
PRIOR = [*holdout4.PRIOR, holdout4.MANIFEST]
SEED = "bsat-qfbv-holdout-5"
CAP = 10
PROJECTS = {
    "FuzzSMT": dict(repo="SRI-CSL/yices2", revision="0bbc7930df25bf123361abdf3473aedc94f2afaf",
                    sha256="8fe1c135efe9823efeaabe964af7b2a3cf12f52bcc8270ec3fdb78813609c1a2",
                    directory="tests/regress/coverage/random/QF_BV", license="BSD-3-Clause (repository)",
                    notices=["LICENSE.txt"]),
    "SMTInterpol": dict(repo="ultimate-pa/smtinterpol", revision="f65e98f05203f1d2801bf5bd121766bfcd6451ec",
                        sha256="74a05616406cd256f8e3ec5de2ecacc88cbf0ab5fcec497af6915f7ea9d2fdf9",
                        directory="SMTInterpolTest/test/bv", license="LGPL-3.0 (repository)",
                        notices=["LICENSE", "COPYING", "COPYING.LESSER"]),
}
# At fixed width, addition and multiplication commute and a-b = -(b-a).
IDENTITIES = {"bvadd01": "(= (bvadd a b) (bvadd b a))", "bvmul01": "(= (bvmul a b) (bvmul b a))",
              "bvsub01": "(= (bvsub a b) (bvneg (bvsub b a)))"}
OVERFLOW = {f"bv{s}{op}o02" for s in "su" for op in ("add", "sub", "mul")}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def rank(path):
    return sha(f"{SEED}/{path}".encode())


def project(path):
    parent, _, name = path.rpartition("/")
    if holdout.EXCLUDE.search(path):
        return None
    if parent == PROJECTS["FuzzSMT"]["directory"] and re.fullmatch(r"[0-9a-f]{8}\.smt2", name):
        return "FuzzSMT"
    if parent == PROJECTS["SMTInterpol"]["directory"] and name in {
            k + ".smt2" for k in set(IDENTITIES) | OVERFLOW}:
        return "SMTInterpol"
    return None


def arithmetic(name, assertions):
    """Check every overflow assertion with mathematical integers and an explicit witness."""
    if name in IDENTITIES:
        require(assertions == [f"(assert (not {IDENTITIES[name]}))"], name)
        return "unsat"
    require(name in OVERFLOW and assertions, name)
    signed, op = name[2] == "s", name[3:6]
    # a op b overflows, a op c does not. Multiplication tests are closed.
    a = (1 << (31 if signed else 32)) - 1 if op == "add" else -(1 << 31) if signed else 0
    values = {"a": a, "b": 1, "c": 0}
    for assertion in assertions:
        expr = assertion.removeprefix("(assert ").removesuffix(")")
        negative = expr.startswith("(not ")
        if negative:
            expr = expr[5:-1]
        m = re.fullmatch(r"\(" + name[:-2] + r" (?:([abc]) ([abc])|\(_ bv(\d+) 4\) \(_ bv(\d+) 4\))\)", expr)
        require(m, assertion)
        if m[1]:
            x, y, width = values[m[1]], values[m[2]], 32
        else:
            x, y, width = int(m[3]), int(m[4]), 4
            require(max(x, y) < 16, assertion)
            if signed:
                x, y = (x ^ 8) - 8, (y ^ 8) - 8
        result = {"add": x+y, "sub": x-y, "mul": x*y}[op]
        lower = -(1 << (width-1)) if signed else 0
        require((lower <= result < lower + (1 << width)) == negative, assertion)
    return "sat"


def convert(path, data, gold=None):
    family = project(path)
    require(family and len(data) <= 8 * 1024**2, path)
    body, assertions, logic, source, status, declarations = [], [], [], [], [], []
    checked = False
    for head, raw in commands(data):
        op = head[1]
        if checked:
            # Some Yices tests redirect output and print auxiliary expressions.
            # Discard those requests. Only the common timed harness asks for a model.
            require(op in (b"get-info", b"get-value", b"get-model", b"get-proof") or
                    raw == b'(set-option :regular-output-channel "/dev/null")', "unexpected suffix")
            continue
        if op == b"set-option":
            require(raw in (b"(set-option :produce-proofs true)", b"(set-option :produce-models true)"), path)
            continue
        if op == b"set-info":
            if head[2] == b":source":
                source.append(head[3])
            if head[2] == b":status":
                status.append(head[3])
            continue
        require(op in (b"set-logic", b"declare-const", b"declare-fun", b"assert", b"check-sat"), path)
        if op == b"set-logic":
            logic.append(raw)
        if op in (b"declare-const", b"declare-fun"):
            declarations.append(raw.decode())
        if op == b"assert":
            assertions.append(" ".join(raw.decode().split()))
        body.append(raw)
        checked = op == b"check-sat"
    require(checked and logic == [b"(set-logic QF_BV)"] and assertions, path)
    if family == "FuzzSMT":
        require(source == [b"|fuzzsmt|"] and status == [b"unknown"] and
                gold and gold.strip() in (b"sat", b"unsat"), path)
        answer = gold.strip().decode()
    else:
        require(not status and not source and gold is None, path)
        name = Path(path).stem
        variables = "ab" if name in IDENTITIES else "" if "mulo" in name else "abc"
        require(declarations == [f"(declare-const {v} (_ BitVec 32))" for v in variables], "sort mismatch")
        answer = arithmetic(name, assertions)
    return answer, b"\n".join(body) + b"\n"


def header():
    return dict(logic="QF_BV", seed=SEED, cap_per_status=CAP, projects=PROJECTS,
                prior={p.name: digest(p) for p in PRIOR},
                inventory=digest(HERE / "holdout-4-projects.json"))


def retired():
    return holdout4.retired() + holdout4.validate(json.loads(holdout4.MANIFEST.read_text()))


def validate(spec):
    fields = spec.copy()
    rows = fields.pop("files")
    exclusions = fields.pop("exclusions")
    require(fields == header(), "changed protocol")
    require(rows == sorted(rows, key=lambda r: rank(r["path"])), "changed order")
    old = retired()
    require(not set(PROJECTS).intersection(r["family"] for r in old), "reused project")
    for p in PRIOR[:2]:
        earlier = json.loads(p.read_text())
        old += earlier.get("cases", earlier.get("files"))
    names = {Path(r["path"]).name.casefold() for r in old}
    seen = {r[k] for r in old for k in ("sha256", "normalized", "query") if k in r}
    counts = Counter()
    for row in rows:
        family, answer = row["family"], row["expected"]
        require(family in PROJECTS and family == project(row["path"]) and answer in ("sat", "unsat"),
                "unknown input or status")
        require(0 < row["bytes"] <= 8 * 1024**2 and row["license"] == PROJECTS[family]["license"], "metadata")
        name = Path(row["path"]).name.casefold()
        require(name not in names, "duplicate name")
        names.add(name)
        keys = ["original", "normalized", "sha256", "query"]
        if family == "FuzzSMT":
            require(row["gold"] == sha((answer + "\n").encode()), "gold mismatch")
        else:
            require(answer == ("unsat" if Path(name).stem in IDENTITIES else "sat"), "arithmetic label")
        values = {row[k] for k in keys}
        require(all(re.fullmatch("[0-9a-f]{64}", v) for v in values) and not seen.intersection(values),
                "duplicate or malformed digest")
        seen.update(values)
        counts[family, answer] += 1
    for family, size in (("FuzzSMT", 58), ("SMTInterpol", 9)):
        n = [counts[family, answer] for answer in ("sat", "unsat")]
        drops = exclusions[family]
        require(min(n) > 0 and max(n) <= CAP and
                set(drops) <= {"duplicate", "quota"} and all(type(x) is int and x >= 0 for x in drops.values())
                and sum(n) + sum(drops.values()) == size, "incomplete selection")
    return rows


def rebuild(download=False, freeze=False):
    spec = header()
    seen, names = holdout.dev_set()
    for row in retired():
        seen.add(row["normalized"])
        names.add(Path(row["path"]).name.casefold())
    pool, notices = {}, {}
    for family, project_info in PROJECTS.items():
        repo = project_info["repo"]
        archive = CACHE / (repo.split("/")[1] + "-61.tar.gz")
        url = f"https://codeload.github.com/{repo}/tar.gz/{project_info['revision']}"
        obtain(archive, url, project_info["sha256"], download)
        with tarfile.open(archive) as tar:
            entries = {t.name.partition("/")[2]: t for t in tar if t.isfile() and t.size <= 8 * 1024**2}
            for notice in project_info["notices"]:
                notices[family + "-" + notice] = tar.extractfile(entries[notice]).read()
            for path, member in entries.items():
                if project(path) != family:
                    continue
                raw = tar.extractfile(member).read()
                gold = tar.extractfile(entries[path + ".gold"]).read() if family == "FuzzSMT" else None
                answer, body = convert(path, raw, gold)
                pool[path] = (family, answer, body, sha(raw), gold)
    counts, rows, cache = Counter(), [], {}
    drops = {name: Counter() for name in PROJECTS}
    for path in sorted(pool, key=rank):
        family, answer, body, original, gold = pool[path]
        normalized = holdout.identity(body)
        name = Path(path).name.casefold()
        if normalized in seen or name in names:
            drops[family]["duplicate"] += 1
            continue
        seen.add(normalized)
        names.add(name)
        if counts[family, answer] == CAP:
            drops[family]["quota"] += 1
            continue
        counts[family, answer] += 1
        item = dict(path=path, family=family, expected=answer, license=PROJECTS[family]["license"],
                    original=original, bytes=len(body), sha256=sha(body), normalized=normalized,
                    query=sha(prepare(body, answer)[0]))
        if gold:
            item["gold"] = sha(gold)
        rows.append(item)
        cache[item["sha256"] + ".smt2"] = body
    spec.update(exclusions=drops, files=rows)
    validate(spec)
    if freeze:
        with MANIFEST.open("x") as f:
            f.write(json.dumps(spec, indent=2) + "\n")
    else:
        require(spec == json.loads(MANIFEST.read_text()), "selection changed")
    ROOT.mkdir(parents=True, exist_ok=True)
    for name, data in {**cache, **notices}.items():
        (ROOT / name).write_bytes(data)
    print(digest(MANIFEST), counts, drops)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--download", action="store_true")
    rebuild(cli.parse_args().download)
