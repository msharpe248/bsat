"""Exercise the assumptions behind full-product bounds and zero high slices."""
from itertools import product


def product_checks():
    for w in range(2, 5):
        n = 1 << w
        code = ["(set-logic QF_BV)"] + [f"(declare-const {v} (_ BitVec {w}))" for v in "xy"]
        code.append(f"(define-const p (_ BitVec {2*w}) "
                    f"(bvmul ((_ zero_extend {w}) x) ((_ zero_extend {w}) y)))")
        answers = []

        def bit(name, i):
            return f"((_ extract {i} {i}) {name})"

        def signed(v):
            return v if v < n//2 else v-n

        # Omit one comparison or keep all. A weakened premise can
        # admit an overlapping pair of bits or a signed overflow.
        for omitted, change in product(range(w, 2*w+1), (False, True)):
            tests = [f"(= {bit('p', i)} {bit('p', w-1)})" for i in range(w, 2*w)]
            if omitted < 2*w:
                tests[omitted-w] = f"(or true {tests[omitted-w]})"
            a = "zero_extend" if change else "sign_extend"
            q = f"(bvmul ((_ {a} 1) x) ((_ sign_extend 1) y))"
            wrong = f"(distinct {bit(q, w)} {bit(q, w-1)})"
            overlap = [f"(and (= {bit('x', i)} #b1) (= {bit('y', j)} #b1))"
                       for i in range(w) for j in range(w-1-i, w)]
            for test in (wrong, "(or " + " ".join(overlap) + ")"):
                code.append("(check-sat-assuming (" + " ".join(tests + [test]) + "))")

                def witness(x, y):
                    p = x*y
                    if any(((p >> i) ^ (p >> (w-1))) & 1 for i in range(w, 2*w) if i != omitted):
                        return False
                    if test == wrong:
                        v = (x if change else signed(x)) * signed(y)
                        return bool(((v >> w) ^ (v >> (w-1))) & 1)
                    return bool(x and y and x.bit_length() + y.bit_length() > w)
                answers.append("sat" if any(witness(x, y) for x, y in product(range(n), repeat=2)) else "unsat")

        # Force every input pair. Compare a true high-slice test with a
        # reversed conversion and with a test that is merely optional.
        for x, y in product(range(n), repeat=2):
            pins = f"(= x (_ bv{x} {w})) (= y (_ bv{y} {w})) (= p (_ bv{x*y} {2*w}))"
            zero = f"(= ((_ extract {w-1} 1) x) (_ bv0 {w-1}))"
            pos = f"(ite {zero} #b1 #b0)"
            neg = f"(ite {zero} #b0 #b1)"
            for word, ok in [(pos, x < 2), (neg, x >= 2), (f"(bvor {pos} #b1)", True)]:
                code.append(f"(check-sat-assuming ({pins} (not (= (bvand {word} #b1) #b0))))")
                answers.append("sat" if ok else "unsat")
        yield "\n".join(code), answers
