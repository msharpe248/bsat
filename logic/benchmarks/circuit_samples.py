"""Two deterministic QF_BV generators with constructive positive controls."""

WIDTHS = (7, 12, 16, 24, 31, 32, 48, 64, 96, 128)


def bv(number, width):
    return f"(_ bv{number} {width})"


def arbiter(width, faulty):
    """Compare priority from a fixed starting lane to a wraparound scan."""
    pivot = width // 3
    mask = (1 << width) - 1
    high = mask ^ ((1 << pivot) - 1)
    zero = bv(0, width)
    # Enumerate in reverse priority order so the first request is outermost.
    scan = zero
    for offset in reversed(range(width)):
        bit = bv(1 << ((pivot + offset) % width), width)
        scan = f"(ite (= (bvand x {bit}) {bit}) {bit} {scan})"
    # A faulty priority mask skips the starting lane if a higher one is set.
    if faulty:
        high ^= 1 << pivot
    return [
        f"(define-fun upper () W (bvand x {bv(high, width)}))",
        f"(define-fun eligible () W (ite (= upper {zero}) x upper))",
        "(define-fun grant () W (bvand eligible (bvneg eligible)))",
        f"(assert (distinct grant {scan}))",
    ]


def gray(width, faulty):
    """Adjacent reflected Gray codes differ in one bit, including at wrap."""
    one = bv(1, width)
    zero = bv(0, width)
    mask = (1 << width) - 1
    if faulty:
        mask ^= 1 << (width // 2)
    return [
        f"(define-fun gray ((v W)) W (bvxor v (bvlshr v {one})))",
        f"(define-fun change () W (bvxor (gray x) (gray (bvadd x {one}))))",
        f"(define-fun observed () W (bvand change {bv(mask, width)}))",
        f"(assert (or (= observed {zero}) (distinct (bvand observed (bvsub observed {one})) {zero})))",
    ]


def generate():
    for family, generator in (("Arbiter", arbiter), ("Gray", gray)):
        for width in WIDTHS:
            for faulty in (False, True):
                expected = "sat" if faulty else "unsat"
                lines = ["(set-logic QF_BV)", f"(set-info :status {expected})",
                         "(declare-const x W)",
                         *generator(width, faulty), "(check-sat)"]
                # Keep the declaration sort explicit for the timed model reader.
                text = "\n".join(lines)
                text = text.replace(" W", f" (_ BitVec {width})")
                name = f"generated/{family}/{family.lower()}-{width}-{'fault' if faulty else 'correct'}.smt2"
                yield name, family, expected, (text + "\n").encode("ascii")
