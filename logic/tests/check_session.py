"""Compare a stream of BSAT exports with scoped, finite SMT-LIB queries."""
import argparse
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations, product
from pathlib import Path
import re

from check_boolean import Diagram, circuit, commands, numeral, require, scalar_evaluator


def project(diagram, root, keep):
    """Existentially eliminate all variables except the visible scalar inputs."""
    @lru_cache(None)
    def visit(n):
        if n < 2:
            return n
        var, lo, hi = diagram.nodes[n]
        a, b = visit(lo), visit(hi)
        if var[2] in keep:
            return diagram.node(var, a, b)
        return diagram.ite(a, 1, b)
    return visit(root)


def sort_width(t):
    if t == "Bool":
        return 0
    require(isinstance(t, list) and len(t) == 3 and t[:2] == ["_", "BitVec"], "scalar sort")
    n = numeral(t[2])
    require(0 < n <= 4096, "session width limit")
    return n


def width(x):
    require(isinstance(x, (int, tuple)), "scalar expected")
    return len(x) if isinstance(x, tuple) else 0


def name_of(t):
    require(isinstance(t, str) and re.fullmatch(r"[A-Za-z_][A-Za-z_0-9-]*", t)
            and t not in ("true", "false", "let", "ite", "as", "_"), "invalid name")
    return t


@dataclass(frozen=True)
class Table:
    arguments: tuple
    cells: tuple
    array: bool


class Session:
    def __init__(self):
        self.logic = None
        self.diagram = Diagram()
        self.scalar, self.boolean, _ = scalar_evaluator(self.diagram, True, {}, {})
        self.env = {}
        self.inputs = {}
        self.stack = []
        self.root = 1
        self.serial = 0
        self.hidden = 0
        self.started = False
        self.ground = False
        self.steps = 0

    def value(self, index, n):
        bit = self.diagram.input_bit
        return tuple(bit(index, n, i) for i in range(n)) if n else bit(index, 0)

    def table(self, arguments, result, array):
        # These independent variables represent *all* possible tables.
        bits = sum(n or 1 for n in arguments)
        require(bits <= 6 and (1 << bits) * (result or 1) <= 256, "finite table limit")
        cells = []
        for _ in range(1 << bits):
            self.hidden -= 1
            cells.append(self.value(self.hidden, result))
        return Table(arguments, tuple(cells), array)

    def matches(self, table, args):
        require(tuple(map(width, args)) == table.arguments, "table argument sort")
        bits = [bit for a in args for bit in (reversed(a) if isinstance(a, tuple) else [a])]
        for key in product((0, 1), repeat=len(bits)):
            match = 1
            for bit, want in zip(bits, key):
                match = self.diagram.ite(bit, match if want else 0, 0 if want else match)
            yield match

    def read(self, table, args):
        value = table.cells[0]
        for hit, cell in zip(self.matches(table, args), table.cells):
            value = self.scalar(["ite", hit, cell, value])
        return value

    def evaluate(self, t, env):
        self.steps += 1
        require(self.steps <= 250000, "session expansion limit")
        if isinstance(t, str):
            if t not in env:
                return self.scalar(t)
            v = env[t]
            require(not callable(v) and (not isinstance(v, Table) or v.array), "arguments required")
            return v
        require(t, "empty term")
        op, *parts = t
        if op == "_":
            return self.scalar(t)
        if op == "let":
            require(len(parts) == 2 and isinstance(parts[0], list) and parts[0], "let bindings")
            local = {}
            for key, expr in parts[0]:
                require(name_of(key) not in local, "duplicate binding")
                local[key] = self.evaluate(expr, env)
            return self.evaluate(parts[1], {**env, **local})
        args = [self.evaluate(p, env) for p in parts]
        if isinstance(op, str) and op in env:
            f = env[op]
            if isinstance(f, Table) and not f.array:
                return self.read(f, args)
            require(callable(f), "function expected")
            return f(args)
        if op in ("select", "store"):
            require(len(args) == (2 if op == "select" else 3) and isinstance(args[0], Table),
                    "expected memory and address")
            a, addr = args[:2]
            if op == "select":
                return self.read(a, [addr])
            require(width(args[2]) == width(a.cells[0]), "store value sort")
            cells = tuple(self.scalar(["ite", hit, args[2], old])
                          for hit, old in zip(self.matches(a, [addr]), a.cells))
            return Table(a.arguments, cells, True)
        if any(isinstance(x, Table) for x in args):
            arrays = args[1:] if op == "ite" else args
            require(len(arrays) >= 2 and all(isinstance(a, Table) for a in arrays)
                    and all(a.arguments == arrays[0].arguments for a in arrays), "array sort")
            if op == "ite":
                require(len(args) == 3, "array ite arity")
                cells = tuple(self.scalar(["ite", args[0], a, b])
                              for a, b in zip(arrays[0].cells, arrays[1].cells))
                return Table(arrays[0].arguments, cells, True)
            require(op in ("=", "distinct"), "array equality expected")
            answer = 1
            for first, second in combinations(arrays, 2):
                same = 1
                for a, b in zip(first.cells, second.cells):
                    same = self.diagram.ite(self.scalar(["=", a, b]), same, 0)
                test = same if op == "=" else self.diagram.negate(same)
                answer = self.diagram.ite(test, answer, 0)
            return answer
        return self.scalar([op, *args])

    def define(self, params, result, body):
        closure = self.env.copy()
        names = [name_of(p) for p, _ in params]
        widths = [sort_width(t) for _, t in params]
        require(len(names) == len(set(names)), "duplicate parameters")
        self.serial += len(params)  # BSAT reserves one ID per formal.
        def call(args):
            require(list(map(width, args)) == widths, "parameter sort")
            value = self.evaluate(body, {**closure, **dict(zip(names, args))})
            require(width(value) == sort_width(result), "definition result sort")
            return value
        if not params:
            return call([])
        call([(0,) * n if n else 0 for n in widths])  # Check unused bodies too.
        return call

    def declare(self, cmd):
        op, key, *parts = cmd
        require(name_of(key) not in self.env, "duplicate declaration")
        if op.startswith("define"):
            params, result, body = parts if op == "define-fun" else ([], *parts)
            self.env[key] = self.define(params, result, body)
            return
        args, result = parts if op == "declare-fun" else ([], *parts)
        require(isinstance(args, list), "parameter list required")
        array = isinstance(result, list) and result[:1] == ["Array"]
        if args or array:
            require(not self.started, "declare tables before assertions")
            if array:
                require(self.logic in ("QF_ABV", "QF_AUFBV") and not args and len(result)==3,
                        "array sort")
                args, result = [result[1]], result[2]
            else:
                require(self.logic in ("QF_UF", "QF_UFBV", "QF_AUFBV"), "function logic")
            self.ground = True
            self.env[key] = self.table(tuple(map(sort_width, args)), sort_width(result), array)
            self.serial += 2 if array else 1
        else:
            require(not (self.ground and self.started), "declare scalar inputs before ground queries")
            n = sort_width(result)
            self.inputs[self.serial] = (key, n)
            self.env[key] = self.value(self.serial, n)
            self.serial += 1

    def compare(self, query, text):
        expected = self.root
        for term in query:
            expected = self.diagram.ite(self.boolean(self.evaluate(term, self.env)), expected, 0)
        # Scalar IDs survive pops. Ground auxiliaries can have gaps or
        # disappear when a query needs no particular table entry.
        mapped = {}
        for line in text.splitlines():
            if not line.startswith("c bits "):
                break
            _, _, _, size, label = line.split()
            require(re.fullmatch(r"@[1-9][0-9]*", label), "invalid map label")
            idx = int(label[1:])-1
            require(idx not in mapped, "duplicate map label")
            if idx in self.inputs:
                mapped[idx] = self.inputs[idx][1]
            else:
                require(self.ground and 0 < numeral(size) <= 4096, "unexpected auxiliary")
                mapped[idx] = int(size)
        actual, _ = circuit(text, self.diagram, mapped)
        left = project(self.diagram, expected, self.inputs)
        right = project(self.diagram, actual, self.inputs)
        if left != right:
            names = [self.inputs.get(i, ("",))[0] for i in range(self.serial)]
            raise self.diagram.mismatch(left, right, names)
        return bool(left)


def verify_session(script, exports):
    state = Session()
    answers = []
    ended = False
    for cmd in commands(script):
        require(not ended and isinstance(cmd, list) and cmd, "invalid command sequence")
        op, *args = cmd
        if op == "set-logic":
            require(state.logic is None and len(args) == 1 and
                    args[0] in ("QF_BV", "QF_UF", "QF_ABV", "QF_UFBV", "QF_AUFBV"), "logic")
            state.logic = args[0]
        elif cmd == ["exit"]:
            ended = True
        elif cmd in (["reset"], ["reset-assertions"]):
            old = state.logic
            state = Session()
            if op == "reset-assertions":
                state.logic = old
        else:
            require(state.logic is not None, "missing logic")
            if op in ("define-const", "define-fun", "declare-const", "declare-fun"):
                state.declare(cmd)
            elif op in ("push", "pop") and len(args) == 1:
                n = numeral(args[0])
                if op == "push":
                    require(len(state.stack)+n <= 4096, "scope limit")
                    state.stack.extend([(state.env.copy(), state.inputs.copy(), state.root)] * n)
                elif n:
                    require(n <= len(state.stack), "scope underflow")
                    env, inputs, state.root = state.stack[-n]
                    state.env, state.inputs = env.copy(), inputs.copy()
                    del state.stack[-n:]
            elif op == "assert" and len(args) == 1:
                state.started = True
                cond = state.boolean(state.evaluate(args[0], state.env))
                state.root = state.diagram.ite(cond, state.root, 0)
            else:
                require(cmd == ["check-sat"] or
                        (op == "check-sat-assuming" and len(args) == 1 and isinstance(args[0], list)),
                        "unsupported session command")
                state.started = True
                require(len(answers) < len(exports), "missing export")
                answers.append(state.compare(args[0] if args else [], exports[len(answers)]))
    require(answers and len(answers) == len(exports), "wrong number of exports")
    return ["sat" if x else "unsat" for x in answers]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("stream", type=Path)
    args = parser.parse_args()
    try:
        *exports, tail = args.stream.read_text().split("unknown\n")
        require(not tail, "trailing output")
        answers = verify_session(args.source.read_text(), exports)
    except (OSError, ValueError, TypeError, RecursionError) as error:
        parser.exit(1, f"NOT VERIFIED: {error}\n")
    print("VERIFIED", *answers)
