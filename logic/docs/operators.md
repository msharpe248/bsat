# QF_BV operator coverage

The inventory below covers the 43 word operators and predicates in
the Boolean and fixed-size word fragment. It counts each indexed family
once and lists literals and Core separately. These are the reference
revisions used for the inventory on 2026-12-22.

| Reference | Revision |
|---|---|
| [SMT-LIB language 2.7](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf) | 2026-09-09 |
| [Core](https://smt-lib.org/theories-Core.shtml) | 2024-07-21 |
| [FixedSizeBitVectors](https://smt-lib.org/theories-FixedSizeBitVectors.shtml) | 2025-09-09 |
| [QF_BV](https://smt-lib.org/logics-all.shtml#QF_BV) | 2025-02-25 |

The QF_BV notes also list `ubv_to_int`, `sbv_to_int` and `int_to_bv`.
The formal theory conditions these conversions on the presence of the
integer theory. `bsat-smt` does not support Int or these conversions.
The [difference executable](99-difference.md) has its own narrower input language.
Operator coverage alone leaves syntax, session behavior, resource limits
and conformance testing open. The [command audit](commands.md)
tracks frontend support separately.

Here B means Bool and W(n) means an n-bit word for positive n. A plus
after an argument count means at least that many arguments. The C API
uses binary calls for associative operators. The CLI expands longer
applications. Follow the links to the [C declarations](../include/bsat_logic.h),
[compiler](../src/smt/compile.c), [constructors](../src/terms.c),
[encoding](../src/lower.c) and [replay](../src/solve.c).

The [input projection tests](74-projection.md) exercise each word operator
at widths one through four. For each input assignment, they check the
exported clauses with a separate Boolean solver. Word results are
observed one bit at a time. A separate [symbolic checker](86-word-check.md)
compares bitwise operations, concatenation, extraction, equality and
conditional selection with their DIMACS translations. It also checks
[all eight order predicates and both extensions](87-order-check.md),
[modular addition, subtraction and negation](88-carry-check.md),
[their five overflow predicates](89-overflow-check.md),
[all three shifts](90-shift-check.md),
[rotations and repetition](91-rotate-check.md),
[products and overflow](92-product-check.md),
[unsigned division](93-unsigned-check.md) and
[signed division, residues and overflow](94-signed-check.md).

The single-query checker recognizes **all 43** word operators
and predicates below. This count describes
the checker's vocabulary. A particular export must still pass the
[mapping and diagram checks](85-boolean-check.md).

## Compatibility extensions

The CLI accepts `bvredand`, `bvredor` and `bvredxor` on a single word.
They combine all input bits with AND, OR or XOR and return a one-bit
word. In `(bvite c x y)`, c is a one-bit word and both branches are
words of the same width. A one selects x. These extensions are counted
separately from the 43 operators. A one-bit word still cannot serve as
the Boolean condition of `ite`. See [the regression tests](../tests/test_theories.py).

## Implemented Boolean and shared operators

[Lesson 1](01-foundations.md) explains the sorts. [Lesson 2](02-bit-blasting.md)
explains the gates. [Lesson 5](05-sessions.md) covers the frontend.

| SMT-LIB | Input → result | C or translation | Test |
|---|---|---|---|
| `true`, `false` | literal → B | `bl_bool`, signed constant wire | [Truth tables](../tests/test_logic.c) |
| `not` | B → B | `bl_not`, negate a wire | [Truth tables](../tests/test_logic.c) |
| `and` | 2+ B → B | `bl_and`, conjunction | [Truth tables](../tests/test_logic.c) |
| `or` | 2+ B → B | `bl_or`, De Morgan's law | [Truth tables](../tests/test_logic.c) |
| `xor` | 2+ B → B | `bl_xor`, parity | [Truth tables](../tests/test_logic.c) |
| `=>` | 2+ B → B | `bl_implies`, right associative | [Associativity](../tests/test_smt.py) |
| `=` | 2+ same sort → B | `bl_eq`, chain adjacent equalities | [Equality](../tests/test_logic.c) |
| `distinct` | 2+ same sort → B | pairwise disequality, false if too many distinct values are required | [Distinctness](../tests/test_smt.py) |
| `ite` | B and matching branches → branch sort | `bl_ite`, one selector per bit | [Minimum](../tests/wide_cases.py) |

## Implemented word operations

[Lesson 2](02-bit-blasting.md) covers addition and order.
[Lesson 6](06-wide-words.md) covers representation and bit positions.
[Lesson 7](07-signed-arithmetic.md) covers signed order, subtraction and shifts.
[Lesson 8](08-division.md) covers multiplication, division and exceptional inputs.
Derived operators expand into existing expressions before encoding and
replay. Each test checks both the expected result and the impossibility
of an alternative result for the same inputs.

| SMT-LIB | Input → result | C or translation | Test |
|---|---|---|---|
| `#b…`, `#x…`, `(_ bvN n)` | literal → W(n) | `bl_bv`, `bl_bv_words`, exact fit | [Literals](../tests/wide_cases.py) |
| `bvadd` | 2+ W(n) → W(n) | `bl_bvadd`, discard carry above n | [Carries](../tests/wide_cases.py) |
| `bvneg` | W(n) → W(n) | `bl_bvneg`, complement and increment | [Negation](../tests/test_logic.c) |
| `bvsub` | 2 W(n) → W(n) | `bl_bvsub`, complement second operand and add carry | [Borrow](../tests/wide_cases.py) |
| `bvmul` | 2+ W(n) → W(n) | `bl_bvmul`, truncate partial products | [Products](../tests/wide_cases.py) |
| `bvudiv` | 2 W(n) → W(n) | `bl_bvudiv`, unsigned quotient | [Divider](../tests/test_logic.c) |
| `bvurem` | 2 W(n) → W(n) | `bl_bvurem`, unsigned remainder | [Divider](../tests/test_logic.c) |
| `bvsdiv` | 2 W(n) → W(n) | `bl_bvsdiv`, signed quotient truncated toward zero | [Quotients](../tests/wide_cases.py) |
| `bvsrem` | 2 W(n) → W(n) | `bl_bvsrem`, remainder with dividend sign | [Remainders](../tests/wide_cases.py) |
| `bvsmod` | 2 W(n) → W(n) | `bl_bvsmod`, nonzero modulus follows nonzero divisor | [Modulus](../tests/wide_cases.py) |
| `bvshl` | 2 W(n) → W(n) | `bl_bvshl`, left shift, zero fill | [Distances](../tests/wide_cases.py) |
| `bvlshr` | 2 W(n) → W(n) | `bl_bvlshr`, right shift, zero fill | [Distances](../tests/wide_cases.py) |
| `bvashr` | 2 W(n) → W(n) | `bl_bvashr`, right shift, sign fill | [Distances](../tests/wide_cases.py) |
| `bvult` | 2 W(n) → B | `bl_bvult`, unsigned comparison | [Ordering](../tests/wide_cases.py) |
| `bvule` | 2 W(n) → B | `bl_bvule`, unsigned ≤ | [Ordering](../tests/test_logic.c) |
| `bvugt` | 2 W(n) → B | `bl_bvugt`, unsigned > | [Ordering](../tests/test_logic.c) |
| `bvuge` | 2 W(n) → B | `bl_bvuge`, unsigned ≥ | [Ordering](../tests/test_logic.c) |
| `bvslt` | 2 W(n) → B | `bl_bvslt`, signed < | [Ordering](../tests/test_logic.c) |
| `bvsle` | 2 W(n) → B | `bl_bvsle`, signed ≤ | [Ordering](../tests/test_logic.c) |
| `bvsgt` | 2 W(n) → B | `bl_bvsgt`, signed > | [Ordering](../tests/test_logic.c) |
| `bvsge` | 2 W(n) → B | `bl_bvsge`, signed ≥ | [Ordering](../tests/test_logic.c) |
| `bvnego` | W(n) → B | `bl_bvnego`, signed minimum | [Overflow](../tests/test_logic.c) |
| `bvuaddo` | 2 W(n) → B | `bl_bvuaddo`, unsigned carry | [Overflow](../tests/test_logic.c) |
| `bvsaddo` | 2 W(n) → B | `bl_bvsaddo`, signed sum out of range | [Overflow](../tests/test_logic.c) |
| `bvusubo` | 2 W(n) → B | `bl_bvusubo`, unsigned borrow | [Overflow](../tests/test_logic.c) |
| `bvssubo` | 2 W(n) → B | `bl_bvssubo`, signed difference out of range | [Overflow](../tests/test_logic.c) |
| `bvumulo` | 2 W(n) → B | `bl_bvumulo`, unsigned product out of range | [Overflow](../tests/test_logic.c) |
| `bvsmulo` | 2 W(n) → B | `bl_bvsmulo`, signed product out of range | [Overflow](../tests/test_logic.c) |
| `bvsdivo` | 2 W(n) → B | `bl_bvsdivo`, signed minimum divided by −1 | [Overflow](../tests/test_logic.c) |
| `bvnot` | W(n) → W(n) | `bl_bvnot`, reverse literal signs | [Complement](../tests/wide_cases.py) |
| `bvand` | 2+ W(n) → W(n) | `bl_bvand`, per-bit AND | [Small pairs](../tests/test_logic.c) |
| `bvor` | 2+ W(n) → W(n) | `bl_bvor`, per-bit OR | [Small pairs](../tests/test_logic.c) |
| `bvxor` | 2+ W(n) → W(n) | `bl_bvxor`, per-bit XOR | [Small pairs](../tests/test_logic.c) |
| `bvnand` | 2 W(n) → W(n) | complement of AND | [NAND](../tests/wide_cases.py) |
| `bvnor` | 2 W(n) → W(n) | complement of OR | [NOR](../tests/wide_cases.py) |
| `bvxnor` | 2 W(n) → W(n) | complement of XOR | [XNOR](../tests/wide_cases.py) |
| `bvcomp` | 2 W(n) → W(1) | equality selecting #b1 or #b0 | [Word result](../tests/wide_cases.py) |
| `concat` | 2+ words → sum of widths | Binary `bl_concat`, high operand first. The CLI folds longer lists from the left. | [Join](../tests/wide_cases.py) |
| `(_ extract h l)` | W(n) → W(h−l+1) | `bl_extract`, 0 ≤ l ≤ h < n | [Slice](../tests/wide_cases.py) |
| `(_ repeat k)` | W(n) → W(kn) | `bl_repeat`, k ≥ 1, shared doubling | [Repeat](../tests/wide_cases.py) |
| `(_ zero_extend k)` | W(n) → W(n+k) | `bl_zero_extend`, prefix zeros | [Extension](../tests/wide_cases.py) |
| `(_ sign_extend k)` | W(n) → W(n+k) | `bl_sign_extend`, copy high bit | [Extension](../tests/wide_cases.py) |
| `(_ rotate_left k)` | W(n) → W(n) | `bl_rotate_left`, join slices | [Rotate](../tests/wide_cases.py) |
| `(_ rotate_right k)` | W(n) → W(n) | `bl_rotate_right`, join slices | [Rotate](../tests/wide_cases.py) |

## Limits to check before use

Widths must fit in a positive C `unsigned`. Division and multiplication
overflow tests use double-width terms. The current multiplier and divider
can require quadratically many gates. A valid term can exceed the
representation or memory available for one query. See the
[validation record](04-validation.md) and [roadmap](../PLAN.md).
