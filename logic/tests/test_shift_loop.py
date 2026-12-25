"""Isolate the stop condition and data movement in an unrolled right shift."""


def loop(width, skip=0):
    sort = f"(_ BitVec {width})"
    zero, one = f"(_ bv0 {width})", f"(_ bv1 {width})"
    lines = ["(set-logic QF_BV)", f"(declare-const x {sort})", f"(declare-const k {sort})",
             f"(define-const steps {sort} (bvsub (_ bv{width} {width}) k))"]
    data, result, stop = "x", zero, "false"
    if skip:
        assert 0 < skip < width
        data = f"(bvshl x (_ bv{skip} {width}))"
        result = f"(bvlshr x (_ bv{width-skip} {width}))"
    for i in range(skip, width):
        lines.extend([
            f"(define-const hit{i} Bool (= steps (_ bv{i} {width})))",
            f"(define-const stop{i} Bool (or hit{i} (and {stop} (not hit{i}))))",
            f"(define-const moved{i} {sort} (bvshl {data} {one}))",
            f"(define-const low{i} {sort} (bvlshr moved{i} {one}))",
            f"(define-const lost{i} Bool (distinct (bvsub {data} low{i}) {zero}))",
            f"(define-const copy{i} {sort} (bvshl {result} {one}))",
            f"(define-const acc{i} {sort} (ite stop{i} {result} (ite lost{i} (bvadd copy{i} {one}) copy{i})))",
            f"(define-const data{i} {sort} (ite stop{i} {data} moved{i}))"
        ])
        data, result, stop = f"data{i}", f"acc{i}", f"stop{i}"
    lines.append(f"(define-const same Bool (= {result} (bvlshr x k)))")
    return lines


def shifts():
    for width in (2, 3, 4, 5, 8):
        code = loop(width)
        answers = []
        for k in range(1 << width):
            pin = f"(= k (_ bv{k} {width}))"
            # Leave data symbolic. At an excessive count no stop fires,
            # so the loop copies x while a logical shift returns zero.
            expected = "same" if k <= width else f"(= acc{width-1} x)"
            code.append(f"(check-sat-assuming ({pin} (not {expected})))")
            code.append(f"(check-sat-assuming ({pin} (not same)))")
            answers.extend(["unsat", "sat" if k > width else "unsat"])
        yield "\n".join(code), answers
    # Skip every possible nonempty proper prefix at four bits.
    for skip in range(1, 4):
        code = loop(4, skip)
        answers = []
        for k in range(5):
            code.append(f"(check-sat-assuming ((= k (_ bv{k} 4)) (not same)))")
            answers.append("unsat" if k <= 4 - skip else "sat")
        yield "\n".join(code), answers


def split_cases():
    # Test independently whether a *single* bad (address, count) pair
    # survives. A dropped endpoint or an unjustified alignment assumption
    # can turn the only witness into a false contradiction.
    for d, bound in ((1, 0), (2, 2), (3, 4), (6, 1), (0, 3), (2, 33)):
        lines = loop(8)
        lines.extend(["(declare-const p (_ BitVec 8))",
                      f"(define-const q (_ BitVec 8) (bvlshr (bvneg p) (_ bv{d} 8)))",
                      f"(assert (bvslt (bvadd (bvneg #x01) q) (_ bv{bound} 8)))",
                      "(assert (bvsle #x00 k))(assert (bvsle k #x03))",
                      "(define-const direct (_ BitVec 8) (bvlshr x (bvand k #x07)))",
                      "(check-sat-assuming ((distinct direct acc7)))"])
        expected = ["unsat"]
        end = (bound + 1) << d
        for raw in sorted({0, 1, end-2, end-1, end, end+1, 128, 255}):
            signed = ((raw >> d) - 1 + 128) % 256 - 128
            for count in (0, 2, 3, 4):
                bad = f"(and (= p (_ bv{(-raw) % 256} 8)) (= k (_ bv{count} 8)))"
                lines.append(f"(check-sat-assuming ((distinct direct (ite {bad} (bvnot acc7) acc7))))")
                expected.append("sat" if signed < bound and count <= 3 else "unsat")
        yield "\n".join(lines), expected

    # Negative counts still pass the signed upper bound. A masked shift
    # may then differ from the loop. Recover the original after pop.
    lines = loop(8)
    lines += ["(assert (bvsle k #x03))", "(assert (distinct acc7 (bvlshr x (bvand k #x07))))",
              "(check-sat)", "(push 1)", "(assert (bvsle #x00 k))", "(check-sat)",
              "(pop 1)", "(check-sat)"]
    yield "\n".join(lines), ["sat", "unsat", "sat"]
