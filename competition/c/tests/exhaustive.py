"""Check small UNSAT instances by exhaustive splitting and unit propagation."""
import argparse
from collections import defaultdict
from pathlib import Path
import re
import subprocess
import sys


def parse(source):
    n = count = None
    clauses = []
    clause = []
    for line in source:
        line = line.strip()
        if not line or line.startswith("c"):
            continue
        if n is None:
            match = re.fullmatch(r"p\s+cnf\s+([0-9]+)\s+([0-9]+)", line)
            if not match:
                raise ValueError("missing DIMACS header")
            n, count = map(int, match.groups())
            if not (1 <= n <= 4096 and 1 <= count <= 32768):
                raise ValueError("formula outside checker bounds")
            continue
        for word in line.split():
            if not re.fullmatch(r"-?[0-9]+", word) or abs(int(word)) > n:
                raise ValueError("invalid literal")
            lit = int(word)
            if lit:
                if len(clause) >= 65 or lit in clause or -lit in clause:
                    raise ValueError("unsupported width or repeated variable")
                clause.append(lit)
            else:
                if not clause or len(clauses) >= count:
                    raise ValueError("empty or extra clause")
                clauses.append(clause)
                clause = []
    if clause or len(clauses) != count:
        raise ValueError("incomplete DIMACS")
    return n, clauses


def plan(n, clauses):
    """Suggest a permutation only. The kernel rechecks every unit and conflict."""
    ready = defaultdict(list)
    occurrence = defaultdict(list)
    unseen = [set(map(abs, row)) for row in clauses]
    for i, variables in enumerate(unseen):
        for v in variables:
            occurrence[v].append(i)
        if len(variables) == 1:
            ready[next(iter(variables))].append(i)

    def implied(v):
        # A clause containing v becomes unit when all other literals are
        # false. Estimate whether these conditions cover all local patterns.
        rows = ready[v]
        if any(len(clauses[i]) == 1 for i in rows):
            return True
        neighbours = sorted({abs(x) for i in rows for x in clauses[i]} - {v})
        if len(neighbours) > 9:
            rows = [i for i in rows if len(clauses[i]) < 5]
            neighbours = sorted({abs(x) for i in rows for x in clauses[i]} - {v})
        if len(neighbours) > 9:
            return False
        full = (1 << (1 << len(neighbours))) - 1
        left = full
        for i in rows:
            unit = full
            for x in clauses[i]:
                if abs(x) == v:
                    continue
                stride = 1 << neighbours.index(abs(x))
                zeros = full // ((1 << stride) + 1)
                unit &= zeros if x > 0 else ~zeros
            left &= ~unit
            if not left:
                return True
        return False

    todo = set(range(1, n + 1))
    queue, inputs, order = [], [], []
    while todo:
        if queue:
            v = queue.pop()
            if v not in todo:
                continue
        else:
            v = min(todo)
            if not implied(v):
                inputs.append(v)
        todo.remove(v)
        order.append(v)
        for index in occurrence[v]:
            remaining = unseen[index]
            remaining.remove(v)
            if len(remaining) == 1:
                u = next(iter(remaining))
                ready[u].append(index)
                if implied(u):
                    queue.append(u)
    return inputs, order


def encode(source):
    n, clauses = parse(source)
    inputs, order = plan(n, clauses)
    permutation = inputs + [x for x in order if x not in inputs]
    if sorted(permutation) != list(range(1, n + 1)) or len(inputs) > 32:
        raise ValueError("no bounded split order")
    ids = {v: i for i, v in enumerate(permutation, 1)}
    lines = [f"{n} {len(clauses)} {len(inputs)}\n"]
    for row in clauses:
        lines.append(" ".join(str(ids[x] if x > 0 else -ids[-x]) for x in row) + " 0\n")
    return "".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cnf", type=Path)
    parser.add_argument("--kernel", type=Path, required=True)
    args = parser.parse_args()
    try:
        with args.cnf.open(encoding="ascii") as source:
            data = encode(source)
        result = subprocess.run([args.kernel.resolve()], input=data, text=True, capture_output=True)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if result.returncode == 0 and result.stdout == "s VERIFIED UNSAT\n" and not result.stderr:
        print("s VERIFIED UNSAT")
        return 0
    print("s INCONCLUSIVE")
    return 1 if result.returncode == 1 else 2


if __name__ == "__main__":
    sys.exit(main())
