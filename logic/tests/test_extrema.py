"""Construct interval scans and near misses for the optional word rules."""
from itertools import product


def check_identity():
    # Enumerate the original interval pairs. The directional maxima may
    # require different witnesses. Compute the outer OR by enumeration too.
    for w in range(1, 6):
        n = 1 << w
        upper = [[max(x | y for x in range(p+1) for y in range(q+1))
                  for q in range(n)] for p in range(n)]
        intervals = [range(a, b+1) for a in range(n) for b in range(a, n)]
        for xs, ys in product(intervals, repeat=2):
            p = max(x & ~y for x in xs for y in ys)
            q = max(~x & y for x in xs for y in ys)
            assert upper[p][q] == max(x ^ y for x in xs for y in ys)
            if w <= 4:
                p = min(x & ~y for x in xs for y in ys)
                q = min(~x & y for x in xs for y in ys)
                assert p | q == min(x ^ y for x in xs for y in ys)


def shared_program(w, objective, change=""):
    sort = f"(_ BitVec {w})"
    mask = (1 << w) - 1
    code = ["(set-logic QF_BV)"] + [f"(declare-const {v} {sort})" for v in "abcdxy"]

    def bv(v):
        return f"(_ bv{v & mask} {w})"

    def define(name, expr, kind=sort):
        code.append(f"(define-const {name} {kind} {expr})")
        return name

    def scan(tag, mode, left, u, right, v):
        enable = "true"
        for i in reversed(range(w)):
            name = f"{tag}{i}"
            m = 1 << i
            dual = mode in ("min", "minand", "minxor")
            top = i == w-1

            def trial(p, bound, side):
                if mode in ("or", "xor"):
                    step = -3*m if change == "delta" and i == w-2 and side == "l" else -m
                    lo = m - 1 if change != "mask" or not top else 0
                    term = f"(bvor (bvadd {p} {bv(step)}) {bv(lo)})"
                else:
                    term = f"(bvor (bvand {p} {bv(-2*m)}) {bv(m if dual else m-1)})"
                value = define(side + name, term)
                args = f"{bound} {value}" if dual else f"{value} {bound}"
                ok = define("ok" + side + name, f"(not (bvult {args}))", "Bool")
                return ok, f"(ite {ok} {value} {p})"

            def bit(x, y):
                return f"(= #b1 ((_ extract {i} {i}) (bvand {x} {y})))"

            first, p = trial(u, left, "l")
            second, q = trial(v, right, "r")
            if mode in ("or", "xor", "minand", "maxor"):
                guard = bit(neg(u), neg(v)) if dual else bit(u, v)
                if change == "guard" and top:
                    guard = bit(u, neg(v))
                if mode == "xor":
                    valid = second if change == "priority" and top else first
                    a = f"(ite {guard} {p} {u})"
                    b = f"(ite {guard} (ite {valid} {v} {q}) {v})"
                else:
                    if change == "initial" and top and mode != "maxor":
                        enable = "false"
                    mid = define("mid" + name, f"(and {enable} (not (and {guard} {first})))", "Bool")
                    a = f"(ite (not {enable}) {u} (ite {guard} {p} {u}))"
                    stop = enable if change == "mid" and top else mid
                    b = f"(ite (not {stop}) {v} (ite {guard} {q} {v}))"
                    enable = define("go" + name, f"(and {mid} (not (and {guard} {second})))", "Bool")
                    if change == "chain" and top and mode != "maxor":
                        enable = "false"
            else:
                g, h = bit(u, f"(bvnot {v})"), bit(v, f"(bvnot {u})")
                if dual:
                    g, h = h, g
                a, b = f"(ite {g} {p} {u})", f"(ite {g} {v} (ite {h} {q} {v}))"
            u, v = define("u" + name, a), define("v" + name, b)
        if mode in ("min", "maxor"):
            return f"(bvand (bvnot {u}) (bvnot {v}))"
        op = {"and": "bvand", "xor": "bvxor", "or": "bvor", "minand": "bvand", "minxor": "bvxor"}[mode]
        return f"({op} {u} {v})"

    def neg(v):
        return f"(bvnot {v})"

    args = "abcd"
    bounds = [f"(not (bvult {s}))" for s in ("b a", "d c")]
    if objective in ("xor", "or"):
        word = scan("s", objective, *args)
        better = f"(bvult {word} (bv{objective} x y))"
        bounds = [f"(not (bvult {s}))" for s in ("x a", "b x", "y c", "d y")]
        return code, bounds, better, word
    if objective == "minand":
        lhs = scan("a", "minand", "b", "a", "d", "c")
        rhs = scan("b", "maxor", neg("b"), neg("a"), neg("d"), neg("d" if change == "complement" else "c"))
    elif objective == "minxor":
        lhs = scan("s", "minxor", "b", "a", "d", "c")
        p = scan("p", "minand", "b", "a", neg("c"), neg("c" if change == "left" else "d"))
        q = scan("q", "minand", neg("a"), neg("a" if change == "right" else "b"), "d", "c")
        rhs = f"(bvor {p} {q})"
    elif objective == "dual":
        lhs = scan("a", "and", *args)
        last = neg("d" if change == "complement" else "c")
        rhs = scan("b", "min", neg("a"), neg("b"), last, neg("d"))
    else:
        lhs = scan("s", "xor", *args)
        p = scan("p", "and", "a", "b", neg("d"), neg("d" if change == "left" else "c"))
        q = scan("q", "and", neg("b"), neg("b" if change == "right" else "a"), "c", "d")
        floor = bv(mask if change == "floor" else 0)
        rhs = scan("r", "or", floor, p, floor, q)
    return code, bounds, f"(not (= {lhs} {rhs}))", lhs


def shared_checks():
    mutations = {"or": ["initial", "mid", "chain", "guard", "delta", "mask"],
                 "xor": ["priority", "guard", "delta", "mask"],
                 "combined": ["left", "right", "floor"], "dual": ["complement"],
                 "minxor": ["left", "right", "guard", "initial", "chain"],
                 "minand": ["complement", "guard", "initial", "chain"]}
    for objective, changes in mutations.items():
        for w in range(1, 5):
            code, bounds, bad, _ = shared_program(w, objective)
            yield "".join(code + ["(assert (and " + " ".join(bounds + [bad]) + "))(check-sat)"]), ["unsat"]
        for mutation in changes:
            code, bounds, bad, _ = shared_program(3, objective, mutation)
            yield "".join(code + ["(assert (and " + " ".join(bounds + [bad]) + "))(check-sat)"]), ["sat"]
        if objective == "dual":
            continue
        code, bounds, bad, word = shared_program(3, objective)
        answers = []
        for j in range(len(bounds) if objective != "minand" else 0):
            terms = [f"(or true {b})" if i == j else b for i, b in enumerate(bounds)]
            code.append("(check-sat-assuming (" + " ".join(terms + [bad]) + "))")
            answers.append("sat")
        if objective != "combined":
            ranges = [range(a, b+1) for a in range(8) for b in range(a, 8)]
            for xs, ys in product(ranges, repeat=2):
                if objective.startswith("min"):
                    best = min((x ^ y if objective == "minxor" else x & y) for x in xs for y in ys)
                else:
                    best = max((x ^ y if objective == "xor" else x | y) for x in xs for y in ys)
                pins = " ".join(f"(= {c} (_ bv{v} 3))" for c, v in
                                zip("abcd", (xs[0], xs[-1], ys[0], ys[-1])))
                code.append(f"(check-sat-assuming ({pins} (distinct {word} (_ bv{best} 3))))")
                answers.append("unsat")
        yield "".join(code), answers
