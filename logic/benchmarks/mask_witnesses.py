"""Verify explicit pigeonhole witnesses against the original Bouvier SMT assertions."""
import argparse
from itertools import combinations
import json
from pathlib import Path
import re

from disjoint_study import sample
from fetch import HERE, digest
from holdout import require
from holdout2 import ROOT
from timed_models import commands

WITNESSES = HERE.parent / "benchmark_results/clique-1-witnesses.json"
DECLARE = re.compile(rb"\(declare-const (p[0-9]+) \(_ BitVec ([1-9][0-9]*)\)\)")
NONZERO = re.compile(rb"\(assert \(distinct (p[0-9]+) #b(0+)\)\)")
PREFIX = re.compile(rb"\(assert \(distinct \(\(_ extract ([0-9]+) 0\) \|(p[0-9]+)\|\) #b(0+)\)\)")
EXCLUDE = re.compile(rb"\(assert \(= \(bvand (p[0-9]+) (p[0-9]+)\) #b(0+)\)\)")


def premises(data):
    """Recognize only whole commands in this corpus, never strings or subterms."""
    widths, required, edges = {}, set(), set()
    checked = False
    for head, raw in commands(data):
        if head[1] in (b"set-info", b"set-logic"):
            continue
        if raw == b"(exit)" and checked:
            continue
        require(not checked, "command after query")
        if raw == b"(check-sat)":
            checked = True
        elif m := DECLARE.fullmatch(raw):
            name = m[1].decode()
            require(name not in widths, "duplicate variable")
            widths[name] = int(m[2])
        elif m := NONZERO.fullmatch(raw):
            name = m[1].decode()
            require(widths[name] == len(m[2]), "wrong width")
            required.add(name)
        elif m := PREFIX.fullmatch(raw):
            name = m[2].decode()
            require(int(m[1]) + 1 == len(m[3]) <= widths[name], "bad slice")
            required.add(name)
        elif m := EXCLUDE.fullmatch(raw):
            x, y = m[1].decode(), m[2].decode()
            require(widths[x] == widths[y] == len(m[3]), "incompatible widths")
            edges.add(tuple(sorted((x, y))))
        else:
            raise ValueError(("unexpected command", raw[:80]))
    require(checked, "missing query")
    return widths, required, edges


def verify(graph, names):
    widths, required, edges = graph
    require(len(names) >= 2 and len(set(names)) == len(names), "duplicate or missing names")
    require(all(x in required and widths[x] == len(names) - 1 for x in names), "missing nonzero mask")
    for pair in combinations(sorted(names), 2):
        require(pair in edges, ("missing exclusion", pair))


def propose(graph):
    widths, required, edges = graph
    adjacent = {v: set() for v in required}
    for x, y in edges:
        if x in required and y in required and x != y:
            adjacent[x].add(y)
            adjacent[y].add(x)
    # Search is unnecessary during verification. Only the explicit names matter.
    pool, names = set(required), []
    while pool:
        x = max(pool, key=lambda v: (len(adjacent[v] & pool), -int(v[1:])))
        names.append(x)
        if len(names) > widths[x]:
            return names
        pool &= adjacent[x]
    raise ValueError("no witness found")


def check(path=WITNESSES, create=False):
    items = [c for c in sample() if c["expected"] == "unsat"]
    rows = {} if create else json.loads(path.read_text())
    for item in items:
        key = item["sha256"]
        source = ROOT / (key + ".smt2")
        require(digest(source) == key, "source changed")
        graph = premises(source.read_bytes())
        if create:
            rows[key] = propose(graph)
        verify(graph, rows[key])
    require(set(rows) == {r["sha256"] for r in items}, "selection changed")
    if create:
        with path.open("x") as output:
            output.write(json.dumps(rows, indent=2) + "\n")
    return len(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--create", type=Path, help="write a new set of verified witnesses")
    args = parser.parse_args()
    print("Verified", check(args.create or WITNESSES, bool(args.create)), "source witnesses")
