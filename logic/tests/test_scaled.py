"""Exercise the scaled arithmetic path with an independent integer oracle."""
from pathlib import Path


def scaled():
    example = Path(__file__).parents[1] / "examples/narrow-division.smt2"
    yield example.read_text(), ["unsat", "unsat", "sat", "unsat"]
    for w, k in ((4, 1), (4, 2), (4, 3), (4, 4), (6, 3), (8, 4), (66, 33)):
        limit = 1 << w
        half = w // 2
        lines = [f"""(set-logic QF_BV)
(declare-const x (_ BitVec {w}))
(declare-const y (_ BitVec {k}))
(define-const b (_ BitVec {w}) ((_ zero_extend {w-k}) y))
(define-const a (_ BitVec {w}) ((_ zero_extend {half}) ((_ extract {half-1} 0) x)))
(define-const p (_ BitVec {w}) (bvmul a b))
(define-const q (_ BitVec {w}) (bvudiv x b))
(define-const r (_ BitVec {w}) (bvurem x b))
(define-const smaller Bool (bvult (bvlshr x b) b))"""]
        expected = []
        xs = range(limit) if w <= 6 else (0, 1, limit//2, limit-2, limit-1, (1 << (k+1))-3)
        ys = range(1 << k) if k <= 4 else (0, 1, 2, (1 << k)-1, (1 << (k-1))+1)
        for x in xs:
            for y in ys:
                q, r = divmod(x, y) if y else (limit-1, x)
                p = ((x % (1 << half)) * y) % limit
                less = "smaller" if (0 if y >= w else x >> y) < y else "(not smaller)"
                pins = f"(= x (_ bv{x} {w})) (= y (_ bv{y} {k}))"
                ok = f"(and (= q (_ bv{q} {w})) (= r (_ bv{r} {w})) (= p (_ bv{p} {w})) {less})"
                for check in (ok, f"(not {ok})"):
                    lines.append(f"(check-sat-assuming ({pins} {check}))")
                expected.extend(["sat", "unsat"])
        yield "\n".join(lines), expected
