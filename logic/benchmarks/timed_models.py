"""Prepare a one-shot QF_BV model request and replay exactly the reported valuation."""
import re

from holdout import TOKEN, require


def tokens(data):
    end = 0
    for match in TOKEN.finditer(data):
        require(not data[end:match.start()].strip(), "malformed token")
        end = match.end()
        if not match[0].startswith(b";"):
            yield match[0], match.start(), end
    require(not data[end:].strip(), "trailing garbage")


def commands(data):
    """Keep byte spans so comments and quoted text can never create commands."""
    depth = 0
    for token, start, end in tokens(data):
        if not depth:
            require(token == b"(", "command expected")
            begin, head = start, []
        if len(head) < 16:
            head.append(token)
        depth += (token == b"(") - (token == b")")
        if not depth:
            require(len(head) >= 3, "empty command")
            yield head, data[begin:end]
    require(not depth, "incomplete command")


def width(sort):
    if sort == [b"Bool"]:
        return 0
    require(len(sort) == 5 and sort[:3] == [b"(", b"_", b"BitVec"] and
            sort[4] == b")" and sort[3].isdigit() and int(sort[3]) > 0, "unsupported sort")
    return int(sort[3])


def prepare(data, expected):
    require(expected in ("sat", "unsat"), "missing label")
    declarations, body = {}, []
    checked = exited = False
    for head, raw in commands(data):
        op = head[1]
        require(not exited and (not checked or op == b"exit"), "commands after check-sat")
        if op == b"check-sat":
            require(len(head) == 3, "unexpected check-sat argument")
            checked = True
            continue
        if op == b"exit":
            require(checked and len(head) == 3, "unexpected exit")
            exited = True
            continue
        if op == b"set-info" and head[2] == b":status":
            require(head[3:] == [expected.encode(), b")"], "status mismatch")
            continue
        if op in (b"declare-const", b"declare-fun"):
            symbol = head[2]
            name = symbol.strip(b"|")
            require(name not in declarations, "duplicate input")
            if op == b"declare-fun":
                require(head[3:5] == [b"(", b")"], "expected nullary function")
            sort = head[5:-1] if op == b"declare-fun" else head[3:-1]
            declarations[name] = (symbol, width(sort))
        else:
            require(op in (b"set-logic", b"set-info", b"define-fun", b"define-const",
                           b"assert"), "unexpected command " + repr(op))
        body.append(raw)
    require(checked, "no check-sat")
    base = b"\n".join(body) + b"\n"
    query = b"(set-option :produce-models true)\n" + base + b"(check-sat)\n"
    if expected == "sat":
        names = b" ".join(symbol for symbol, _ in declarations.values())
        # get-value requires a nonempty list even for a closed problem.
        query += b"(get-value (" + (names or b"true") + b"))\n"
    return query, base, declarations


def value(stream, bits):
    atom = next(stream, b"")
    if not bits:
        require(atom in (b"true", b"false"), "expected Boolean")
        return atom
    if atom == b"(":
        tag, numeral, size, end = (next(stream, b"") for _ in range(4))
        require(tag == b"_" and re.fullmatch(rb"bv[0-9]+", numeral)
                and size == str(bits).encode() and end == b")", "invalid indexed value")
        number = int(numeral[2:])
        require(number.bit_length() <= bits, "oversized numeral")
        return b"#b" + format(number, f"0{bits}b").encode()
    if re.fullmatch(rb"#x[0-9a-fA-F]+", atom):
        require(4 * (len(atom) - 2) == bits, "wrong hex width")
        return b"#b" + format(int(atom[2:], 16), f"0{bits}b").encode()
    require(re.fullmatch(rb"#b[01]+", atom) and len(atom) == bits + 2, "invalid binary value")
    return atom


def constraints(output, declarations):
    """Never interpolate solver-supplied names or unparsed terms into a checker script."""
    stream = (token for token, _, _ in tokens(output))
    require(next(stream, None) == b"sat" and next(stream, None) == b"(", "expected SAT and values")
    expected = declarations or {b"true": (b"true", 0)}
    results = {}
    for _ in expected:
        require(next(stream, None) == b"(", "missing pair")
        symbol = next(stream, b"")
        name = symbol.strip(b"|")
        require(name in expected and name not in results, "unexpected or repeated term")
        results[name] = value(stream, expected[name][1])
        require(next(stream, None) == b")", "extra value")
    require(next(stream, None) == b")" and next(stream, None) is None, "extra output")
    if not declarations:
        require(results[b"true"] == b"true", "invalid closed answer")
    return b"".join(b"(assert (= " + symbol + b" " + results[name] + b"))\n"
                    for name, (symbol, _) in declarations.items())
