"""Independently compare a single Boolean or bit-vector SMT-LIB query and a BSAT DIMACS export."""
import argparse
from pathlib import Path
import re

DEFAULT_LIMIT = 250000
COMPLEMENT = {"bvnand": "bvand", "bvnor": "bvor", "bvxnor": "bvxor"}
ORDER = {"bvult", "bvule", "bvugt", "bvuge", "bvslt", "bvsle", "bvsgt", "bvsge"}
OVERFLOW = {"bvuaddo", "bvsaddo", "bvusubo", "bvssubo", "bvnego"}
SHIFTS = {"bvshl", "bvlshr", "bvashr"}
DIVISION = {"bvudiv", "bvurem", "bvsdiv", "bvsrem", "bvsmod", "bvsdivo"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


class Mismatch(ValueError):
    """One assignment on which the two query functions disagree."""

    def __init__(self, source_value, export_value, path, inputs):
        super().__init__(f"source={source_value}, export={export_value} for " +
                         (", ".join(path) or "all inputs"))
        self.source_value = source_value
        self.export_value = export_value
        self.inputs = inputs  # Declaration order, skipped bits set to zero.


class Diagram:
    """Reduced ordered binary decision diagram shared by both interpretations.

    Nodes 0 and 1 are leaves. Test Booleans first, then direct shift
    counts, then other words. Within each group interleave words from
    the highest bit down, breaking ties by declaration order.
    Interning equal triples makes equivalent roots identical.
    """

    def __init__(self, limit=DEFAULT_LIMIT):
        self.nodes = [None, None]
        self.unique = {}
        self.cache = {}
        self.limit = limit
        self.counts = set()

    def input_bit(self, index, width, bit=0):
        group = 0 if not width else 1 if index in self.counts else 2
        return self.node((group, -bit, index), 0, 1)

    def node(self, var, low, high):
        if low == high:
            return low
        key = var, low, high
        if key not in self.unique:
            require(len(self.unique) < self.limit, "decision diagram node limit")
            self.unique[key] = len(self.nodes)
            self.nodes.append(key)
        return self.unique[key]

    def split(self, roots):
        # At least one argument is a nonterminal. An argument that skips
        # this variable is unchanged in both branches.
        var = min(self.nodes[n][0] for n in roots if n > 1)
        pairs = [self.nodes[n][1:] if n > 1 and self.nodes[n][0] == var else (n, n)
                 for n in roots]
        low, high = zip(*pairs)
        return var, low, high

    def ite(self, cond, yes, no):
        if cond < 2:
            return yes if cond else no
        if yes == no:
            return yes
        if yes == 1 and no == 0:
            return cond
        key = cond, yes, no
        if key not in self.cache:
            var, low, high = self.split(key)
            result = self.node(var, self.ite(*low), self.ite(*high))
            require(len(self.cache) < self.limit, "decision diagram operation limit")
            self.cache[key] = result
        return self.cache[key]

    def negate(self, term):
        return self.ite(term, 0, 1)

    def mismatch(self, left, right, names):
        values = []
        inputs = [0] * len(names)
        while left > 1 or right > 1:
            var, low, high = self.split((left, right))
            take_high = low[0] == low[1]
            word, position, index = var
            if take_high:
                inputs[index] |= 1 << -position
            label = names[index] + (f"[{-position}]" if word else "")
            values.append(f"{label}={int(take_high)}")
            left, right = high if take_high else low
        return Mismatch(left, right, values, inputs)


def commands(text):
    """Read just the unquoted ASCII subset. Reject every unconsumed token."""
    stack = [[]]
    for token in re.findall(r";[^\r\n]*|[()]|[^(); \r\n\t]+", text):
        if token.startswith(";"):
            continue
        if token == "(":
            stack.append([])
        elif token == ")":
            require(len(stack) > 1, "unmatched closing parenthesis")
            term = stack.pop()
            stack[-1].append(term)
        else:
            stack[-1].append(token)
    require(len(stack) == 1, "unclosed expression")
    return stack[0]


def numeral(t, modulus=None):
    require(isinstance(t, str) and re.fullmatch(r"0|[1-9][0-9]*", t), "invalid numeral")
    if modulus is not None:
        # Rotation indices can exceed the interpreter's decimal parsing
        # limit. Only their residue affects the permutation.
        value = 0
        for digit in t:
            value = (10 * value + int(digit)) % modulus
        return value
    return int(t)


def shift_counts(script):
    # Find direct count operands before building any nodes. Testing
    # the selector after all data bits can require 2**width paths.
    pending = list(script)
    while pending:
        term = pending.pop()
        if not isinstance(term, list):
            continue
        if (len(term) == 3 and isinstance(term[0], str) and term[0] in SHIFTS
                and isinstance(term[2], str)):
            yield term[2]
        pending.extend(term)


def scalar_evaluator(diagram, words, symbols, used):
    ite = diagram.ite
    neg = diagram.negate

    # A Boolean is one node ID. A word is a tuple of node IDs, low bit
    # first, even at width one. Never coerce a one-bit word to Bool.
    def boolean(value):
        require(isinstance(value, int), "expected Bool")
        return value

    def width(n):
        require(words and n > 0, "expected a positive QF_BV width")
        require(n <= diagram.limit, "word width limit")
        return n

    def literal(value, n):
        require(value.bit_length() <= width(n), "word constant out of range")
        return tuple((value >> i) & 1 for i in range(n))

    def equal(x, y):
        if isinstance(x, int):
            return ite(x, y, neg(y))
        result = 1
        for a, b in zip(x, y):
            result = ite(ite(a, b, neg(b)), result, 0)
        return result

    def compare(op, x, y):
        # Bias two's-complement order into unsigned order by toggling
        # both sign bits. Reverse the operands for > and >=.
        if op.startswith("bvs"):
            x = x[:-1] + (neg(x[-1]),)
            y = y[:-1] + (neg(y[-1]),)
        if op.endswith(("gt", "ge")):
            x, y = y, x
        # Build the lexicographic decision from the bottom up. If the
        # current bits agree, the less significant bits decide the tie.
        result = int(op.endswith("e"))
        for a, b in zip(x, y):
            result = ite(a, ite(b, result, 0), ite(b, 1, result))
        return result

    def combine(op, x, y):
        if op == "and":
            return ite(x, y, 0)
        if op == "or":
            return ite(x, 1, y)
        if op == "xor":
            return ite(x, neg(y), y)
        raise ValueError(f"unsupported bit operation: {op}")

    def arithmetic(x, y, subtract):
        # Compute a borrow directly for x - y. It is set when b plus
        # the incoming borrow exceeds a, i.e. a majority of ~a, b, in.
        result = []
        incoming = 0
        for a, b in zip(x, y):
            result.append(combine("xor", combine("xor", a, b), incoming))
            if len(result) < len(x):
                vote = neg(a) if subtract else a
                incoming = ite(vote, ite(b, 1, incoming), ite(b, incoming, 0))
        return tuple(result)

    def choose(cond, yes, no):
        return tuple(ite(cond, a, b) for a, b in zip(yes, no))

    def negative(x):
        return arithmetic((0,) * len(x), x, True)

    def multiply(x, y):
        # Sum shifted rows, discarding columns beyond the result width.
        if x.count(0) > y.count(0):
            x, y = y, x
        require(len(x) * (len(y) - y.count(0)) <= 8 * diagram.limit, "product work limit")
        result = (0,) * len(x)
        for i, bit in enumerate(y):
            if bit:
                row = tuple(ite(bit, a, 0) for a in x[:len(x)-i])
                result = result[:i] + arithmetic(result[i:], row, False)
        return result

    def divide(op, x, y):
        n = len(x)
        zero = (0,) * n
        if op == "bvsdivo":
            return ite(equal(x, zero[:-1] + (1,)), equal(y, (1,) * n), 0)
        require(n*n <= 8 * diagram.limit, "division work limit")
        sx, sy = (x[-1], y[-1]) if op.startswith("bvs") else (0, 0)
        dividend = choose(sx, negative(x), x) if sx else x
        divisor = choose(sy, negative(y), y) if sy else y
        # Append one dividend bit at a time. Comparing against zero
        # always succeeds and subtracting it leaves the prefix intact.
        quotient = []
        remainder = zero
        for bit in reversed(dividend):
            prefix = (bit,) + remainder
            extended = divisor + (0,)
            take = compare("bvuge", prefix, extended)
            quotient.append(take)
            remainder = choose(take, arithmetic(prefix, extended, True), prefix)[:n]
        opposite = combine("xor", sx, sy)
        if op in ("bvudiv", "bvsdiv"):
            q = tuple(reversed(quotient))
            return choose(opposite, negative(q), q) if opposite else q
        r = choose(sx, negative(remainder), remainder) if sx else remainder
        if op == "bvsmod":
            # A nonzero modulus follows the divisor, a remainder the dividend.
            adjust = ite(equal(r, zero), 0, opposite)
            return choose(adjust, arithmetic(r, y, False), r)
        return r

    def overflow(op, args):
        # One extra bit suffices for the exact signed result. For
        # unsigned subtraction a negative difference sets that bit.
        if op == "bvnego":
            x, y = (0,) * len(args[0]), args[0]
        else:
            x, y = args
        signed = op in ("bvsaddo", "bvssubo", "bvnego")
        x += (x[-1] if signed else 0,)
        y += (y[-1] if signed else 0,)
        result = arithmetic(x, y, subtract=op in ("bvusubo", "bvssubo", "bvnego"))
        # A representable signed result retains its sign when narrowed.
        return combine("xor", result[-1], result[-2]) if signed else result[-1]

    def shift(op, word, distance):
        # The count is unsigned even for arithmetic right shift. Work
        # from larger to smaller slices, retaining the original sign.
        fill = word[-1] if op == "bvashr" else 0
        stages = (len(word) - 1).bit_length()
        for bit in reversed(range(stages)):
            if distance[bit] == 0:
                continue
            step = 1 << bit
            padding = (fill,) * step
            moved = padding + word[:-step] if op == "bvshl" else word[step:] + padding
            word = tuple(ite(distance[bit], a, b) for a, b in zip(moved, word))
        # Every remaining count bit alone discards the entire input.
        # This includes bit zero for a one-bit word.
        large = 0
        for bit in distance[stages:]:
            large = ite(bit, 1, large)
        return tuple(ite(large, fill, bit) for bit in word)

    def evaluate(t):
        # Session evaluation can supply already evaluated operands.
        # The text parser itself produces only strings and lists.
        if isinstance(t, (int, tuple)):
            return t
        if isinstance(t, str):
            if t in ("true", "false"):
                return int(t == "true")
            if re.fullmatch(r"#b[01]+", t):
                return literal(int(t[2:], 2), len(t)-2)
            if re.fullmatch(r"#x[0-9a-fA-F]+", t):
                return literal(int(t[2:], 16), 4*(len(t)-2))
            require(t in symbols, f"unknown atom {t}")
            index, n = symbols[t]
            used[index] = n
            if not n:
                return diagram.input_bit(index, n)
            return tuple(diagram.input_bit(index, n, i) for i in range(n))
        require(t, "empty expression")
        op, *terms = t
        if isinstance(op, list):
            require(len(terms) == 1, "indexed operation needs one word")
            x = evaluate(terms[0])
            require(isinstance(x, tuple), "indexed operation needs one word")
            if len(op) == 3 and op[0] == "_":
                if op[1] in ("rotate_left", "rotate_right"):
                    # Low bits first. A left rotation moves input j to
                    # j + distance, so output i reads i - distance.
                    distance = numeral(op[2], len(x))
                    if op[1] == "rotate_right":
                        distance = -distance
                    return tuple(x[(i - distance) % len(x)] for i in range(len(x)))
                if op[1] == "repeat":
                    count = numeral(op[2])
                    width(len(x) * count)  # Check before materializing copies.
                    return x * count
                if op[1] in ("zero_extend", "sign_extend"):
                    count = numeral(op[2])
                    width(len(x) + count)
                    fill = x[-1] if op[1] == "sign_extend" else 0
                    return x + (fill,) * count
            require(len(op) == 4 and op[:2] == ["_", "extract"], "unsupported indexed operation")
            hi, lo = map(numeral, op[2:])
            require(lo <= hi < len(x), "invalid extraction")
            return x[lo:hi+1]
        if op == "_":
            require(len(terms) == 2 and isinstance(terms[0], str) and terms[0].startswith("bv"),
                    "expected indexed constant")
            return literal(numeral(terms[0][2:]), numeral(terms[1]))
        args = [evaluate(x) for x in terms]
        if op == "ite":
            require(len(args) == 3, "expected three ite arguments")
            cond = boolean(args.pop(0))
        require(args, "missing operand")
        lengths = [len(x) if isinstance(x, tuple) else 0 for x in args]
        if op == "concat":
            require(len(args) >= 2 and all(lengths), "expected words for concat")
            width(sum(lengths))
            return tuple(bit for word in reversed(args) for bit in word)
        require(len(set(lengths)) == 1, "operand sort mismatch")
        if op == "ite":
            if lengths[0]:
                return tuple(ite(cond, a, b) for a, b in zip(*args))
            return ite(cond, *args)
        if op == "=" and len(args) >= 2:
            result = 1
            for x in args[:-1]:
                result = ite(equal(x, args[-1]), result, 0)
            return result
        if op == "distinct" and len(args) == 2:
            return neg(equal(*args))
        if op in ORDER:
            require(lengths[0] and len(args) == 2, "comparison needs two words")
            return compare(op, *args)
        if op in SHIFTS:
            require(lengths[0] and len(args) == 2, "shift needs two words")
            return shift(op, *args)
        if op in DIVISION:
            require(lengths[0] and len(args) == 2, "division needs two words")
            return divide(op, *args)
        if op in ("bvumulo", "bvsmulo"):
            require(lengths[0] and len(args) == 2, "product overflow needs two words")
            n = lengths[0]
            width(2*n)
            signed = op == "bvsmulo"
            full = multiply(*(a + (a[-1] if signed else 0,) * n for a in args))
            return neg(equal(full[n:], (full[n-1] if signed else 0,) * n))
        if op in OVERFLOW:
            require(lengths[0] and len(args) == (1 if op == "bvnego" else 2),
                    "invalid overflow operands")
            return overflow(op, args)
        if lengths[0]:
            if op == "bvmul" and len(args) >= 2:
                result = args[0]
                for word in args[1:]:
                    result = multiply(result, word)
                return result
            if op == "bvneg" and len(args) == 1:
                return negative(args[0])
            if op == "bvsub" and len(args) == 2:
                return arithmetic(*args, subtract=True)
            if op == "bvadd" and len(args) >= 2:
                result = args[0]
                for word in args[1:]:
                    result = arithmetic(result, word, False)
                return result
            if op == "bvnot" and len(args) == 1:
                return tuple(map(neg, args[0]))
            if op == "bvcomp" and len(args) == 2:
                return (equal(*args),)
            if op in COMPLEMENT:
                require(len(args) == 2, "expected two words")
            base = COMPLEMENT.get(op, op)
            require(base in ("bvand", "bvor", "bvxor") and len(args) >= 2,
                    f"unsupported word operation or arity: {op}")
            result = args[0]
            for word in args[1:]:
                result = tuple(combine(base[2:], a, b) for a, b in zip(result, word))
            return tuple(map(neg, result)) if op in COMPLEMENT else result
        if op == "not" and len(args) == 1:
            return neg(args[0])
        require(op in ("and", "or", "xor", "=>") and len(args) >= 2,
                f"unsupported Boolean operation or arity: {op}")
        result = args[-1]
        for x in reversed(args[:-1]):
            result = ite(x, result, 1) if op == "=>" else combine(op, x, result)
        return result

    return evaluate, boolean, width


def source(text, diagram):
    script = commands(text)
    require(len(script) >= 2 and script[0] in (["set-logic", "QF_BV"], ["set-logic", "QF_UF"]),
            "expected QF_BV or QF_UF")
    words = script[0][1] == "QF_BV"
    counts = set(shift_counts(script))
    symbols, used = {}, {}
    ite = diagram.ite
    evaluate, boolean, width = scalar_evaluator(diagram, words, symbols, used)
    root = 1
    for cmd in script[1:-1]:
        require(isinstance(cmd, list) and cmd, "expected command")
        if cmd[0] == "assert" and len(cmd) == 2:
            root = ite(root, boolean(evaluate(cmd[1])), 0)
            continue
        require((cmd[0] == "declare-const" and len(cmd) == 3) or
                (cmd[0] == "declare-fun" and len(cmd) == 4 and cmd[2] == []),
                "only scalar declarations and assertions are supported")
        name, sort = cmd[1], cmd[-1]
        require(isinstance(name, str) and re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9-]*", name)
                and name not in symbols and name not in ("true", "false", "not", "and", "or",
                                                        "xor", "ite", "distinct", "_", "let"),
                "invalid or duplicate input name")
        n = 0
        if sort != "Bool":
            require(isinstance(sort, list) and len(sort) == 3 and sort[:2] == ["_", "BitVec"],
                    "expected Boolean or bit-vector sort")
            n = width(numeral(sort[2]))
        if name in counts:
            diagram.counts.add(len(symbols))
        symbols[name] = len(symbols), n
    query = script[-1]
    if query != ["check-sat"]:
        require(isinstance(query, list) and len(query) == 2 and query[0] == "check-sat-assuming"
                and isinstance(query[1], list), "expected one final check")
        for t in query[1]:
            root = ite(root, boolean(evaluate(t)), 0)
    return root, list(symbols), used


def gate(diagram, wires, output, clauses):
    """Derive the function from the clauses, without assuming a gate template."""
    inputs = sorted({abs(x) for row in clauses for x in row} - {output})
    require(len(inputs) <= 3, f"gate {output} has more than three inputs")
    assignment = {}

    def build(i):
        if i < len(inputs):
            wire = inputs[i]
            assignment[wire] = False
            low = build(i+1)
            assignment[wire] = True
            high = build(i+1)
            return diagram.ite(wires[wire], high, low)
        # Both possible output values must be tested, including for
        # combinations of predecessors unreachable in the whole circuit.
        allowed = []
        for value in (0, 1):
            assignment[output] = value
            if all(any(assignment[abs(x)] == (x > 0) for x in row) for row in clauses):
                allowed.append(value)
        require(len(allowed) == 1, f"gate {output} permits {len(allowed)} outputs")
        return allowed[0]

    return build(0)


def number(token):
    # int() alone accepts non-DIMACS spellings such as 1_0.
    require(re.fullmatch(r"0|-?[1-9][0-9]*", token), "invalid DIMACS integer")
    return int(token)


def circuit(text, diagram, used):
    lines = iter(text.splitlines())
    inputs = {}
    previous = 1
    for index, width in sorted(used.items()):
        count = width or 1
        fields = next(lines, "").split()
        require(len(fields) == 5 and fields[:2] == ["c", "bits"] and
                fields[3:] == [str(count), f"@{index+1}"], f"expected input @{index+1}")
        wire = number(fields[2])
        require(wire > 1 and wire not in inputs, "overlapping input mapping")
        require(wire > previous, "out-of-order input mapping")
        previous = wire + count - 1
        for bit in range(count):
            inputs[wire+bit] = diagram.input_bit(index, width, bit)
    header = next(lines, "").split()
    require(len(header) == 4 and header[:2] == ["p", "cnf"], "expected DIMACS header")
    size, count = map(number, header[2:])
    require(size >= 1 and count >= 2 and all(w <= size for w in inputs), "invalid DIMACS bounds")
    rows = []
    for line in lines:
        row = list(map(number, line.split()))
        require(2 <= len(row) <= 4 and row[-1] == 0 and
                all(0 < abs(x) <= size for x in row[:-1]), "invalid clause")
        rows.append(row[:-1])
    require(len(rows) == count and rows[0] == [1] and len(rows[-1]) == 1,
            "wrong clause count, true unit or query unit")
    root = rows.pop()[0]
    if rows[-1] == [size, -size]:
        rows.pop()  # Optional variable introduction in simplified exports.
    # A simplified assertion (x & y) = 0 can constrain primary inputs
    # directly. These clauses are part of the query, not gate definitions.
    constraints = 1
    gates = []
    for row in rows[1:]:
        if len(row) == 2 and all(-lit in inputs for lit in row):
            x, y = (inputs[-lit] for lit in row)
            constraints = diagram.ite(diagram.ite(x, y, 0), 0, constraints)
        else:
            gates.append(row)
    rows = gates
    wires = {1: 1}
    pos = 0
    for wire in range(2, size + 1):
        if wire in inputs:
            wires[wire] = inputs[wire]
            continue
        start = pos
        # Every gate clause contains its output, which is newer than
        # every operand. This also checks that dependencies are acyclic.
        while pos < len(rows) and max(map(abs, rows[pos])) == wire:
            pos += 1
        require(pos > start, f"missing definition of gate {wire}")
        wires[wire] = gate(diagram, wires, wire, rows[start:pos])
    require(pos == len(rows), "unexpected clause outside a gate definition")
    value = wires[abs(root)]
    if root < 0:
        value = diagram.negate(value)
    return diagram.ite(constraints, value, 0), size - len(inputs) - 1


def check(script, dimacs, limit=DEFAULT_LIMIT):
    diagram = Diagram(limit)
    expected, names, used = source(script, diagram)
    actual, gates = circuit(dimacs, diagram, used)
    if expected != actual:
        raise diagram.mismatch(expected, actual, names)
    return len(used), gates, len(diagram.unique)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("dimacs", type=Path)
    args = parser.parse_args()
    try:
        result = check(args.source.read_text(), args.dimacs.read_text())
    except (OSError, ValueError, RecursionError) as error:
        parser.exit(1, f"NOT VERIFIED: {error}\n")
    labels = ("input", "gate", "decision node")
    print("VERIFIED", ", ".join(f"{n} {label}{'' if n == 1 else 's'}"
                               for n, label in zip(result, labels)))
