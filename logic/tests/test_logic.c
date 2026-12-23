#include "bsat_logic.h"
#include <assert.h>
#include <limits.h>
#include <stdlib.h>
#include <string.h>

static uint64_t value(bl_context *ctx, bl_expr t) {
    uint64_t v;
    assert(bl_value(ctx, t, &v));
    return v;
}

/* Pin every input. Demand the expected outputs, then ask whether any
   alternative outputs are possible with those same inputs. */
static void check(bl_context *ctx, bl_expr inputs, bl_expr expected) {
    bl_set_simplify(ctx, false);
    assert(bl_check(ctx, bl_and(ctx, inputs, bl_not(ctx, expected))) == BL_UNSAT);
    assert(bl_check(ctx, bl_and(ctx, inputs, expected)) == BL_SAT);
    assert(value(ctx, inputs) == 1 && value(ctx, expected) == 1);
    bl_set_simplify(ctx, true);
    assert(bl_check(ctx, bl_and(ctx, inputs, bl_not(ctx, expected))) == BL_UNSAT);
    assert(bl_check(ctx, bl_and(ctx, inputs, expected)) == BL_SAT);
    assert(value(ctx, inputs) == 1 && value(ctx, expected) == 1);
}

static void booleans(void) {
    bl_context *c = bl_create();
    bl_expr x = bl_bool_var(c, "x"), y = bl_bool_var(c, "y"), z = bl_bool_var(c, "z");
    bl_expr terms[] = {bl_not(c, x), bl_and(c, x, y), bl_or(c, x, y), bl_xor(c, x, y),
                       bl_implies(c, x, y), bl_eq(c, x, y), bl_ite(c, x, y, z)};
    for (int i = 0; i < 8; ++i) {
        bool a = i & 1, b = i & 2, d = i & 4;
        bool answers[] = {!a, a && b, a || b, a != b, !a || b, a == b, a ? b : d};
        bl_expr pinned = bl_and(c, a ? x : bl_not(c, x), b ? y : bl_not(c, y));
        pinned = bl_and(c, pinned, d ? z : bl_not(c, z));
        bl_expr match = bl_bool(c, true);
        for (size_t j = 0; j < sizeof(answers) / sizeof(*answers); ++j)
            match = bl_and(c, match, answers[j] ? terms[j] : bl_not(c, terms[j]));
        check(c, pinned, match);
        assert(value(c, x) == a && value(c, y) == b && value(c, z) == d);
    }
    bl_destroy(c);
}

static void pair(unsigned w, uint64_t a, uint64_t b) {
    bl_context *c = bl_create();
    bl_expr x = bl_bv_var(c, "x", w), y = bl_bv_var(c, "y", w);
    bl_expr px = bl_eq(c, x, bl_bv(c, w, a)), py = bl_eq(c, y, bl_bv(c, w, b));
    bl_expr sum = bl_bvadd(c, x, y), less = bl_bvult(c, x, y);
    bl_expr min = bl_ite(c, less, x, y);
    uint64_t total = w == 64 ? a + b : (a + b) % (UINT64_C(1) << w);
    bl_expr match = bl_eq(c, sum, bl_bv(c, w, total));
    match = bl_and(c, match, bl_eq(c, less, bl_bool(c, a < b)));
    match = bl_and(c, match, bl_eq(c, bl_eq(c, x, y), bl_bool(c, a == b)));
    match = bl_and(c, match, bl_eq(c, min, bl_bv(c, w, a < b ? a : b)));
    uint64_t mask = UINT64_MAX >> (64 - w);
    /* Bias the unsigned order for two's-complement values, without any
       signed C overflow or implementation-defined narrowing. */
    uint64_t sign = UINT64_C(1) << (w - 1);
    uint64_t sa = a ^ sign, sb = b ^ sign;
    bl_expr comparisons[] = {bl_bvule(c, x, y), bl_bvugt(c, x, y), bl_bvuge(c, x, y),
                             bl_bvslt(c, x, y), bl_bvsle(c, x, y), bl_bvsgt(c, x, y), bl_bvsge(c, x, y)};
    bool expected[] = {a <= b, a > b, a >= b, sa < sb, sa <= sb, sa > sb, sa >= sb};
    for (size_t i = 0; i < sizeof expected / sizeof *expected; ++i)
        match = bl_and(c, match, bl_eq(c, comparisons[i], bl_bool(c, expected[i])));
    match = bl_and(c, match, bl_eq(c, bl_bvneg(c, x), bl_bv(c, w, (0 - a) & mask)));
    match = bl_and(c, match, bl_eq(c, bl_bvsub(c, x, y), bl_bv(c, w, (a - b) & mask)));
    bl_expr expected_product = bl_bv(c, w, (a * b) & mask);
    match = bl_and(c, match, bl_eq(c, bl_bvmul(c, x, y), expected_product));
    match = bl_and(c, match, bl_eq(c, bl_bvmul(c, bl_bv(c, w, a), y), expected_product));
    match = bl_and(c, match, bl_eq(c, bl_bvmul(c, x, bl_bv(c, w, b)), expected_product));
    if (w <= 4) {
        int bound = (int)sign;
        int u = (int)sa - bound, v = (int)sb - bound;
        bl_expr predicates[] = {
            bl_bvnego(c, x), bl_bvuaddo(c, x, y), bl_bvsaddo(c, x, y),
            bl_bvusubo(c, x, y), bl_bvssubo(c, x, y), bl_bvumulo(c, x, y),
            bl_bvsmulo(c, x, y), bl_bvsdivo(c, x, y)
        };
        bool overflow[] = {
            u == -bound, a + b > mask, u + v < -bound || u + v >= bound,
            a < b, u - v < -bound || u - v >= bound, a * b > mask,
            u * v < -bound || u * v >= bound, u == -bound && v == -1
        };
        for (size_t i = 0; i < sizeof overflow / sizeof *overflow; ++i)
            match = bl_and(c, match, bl_eq(c, predicates[i], bl_bool(c, overflow[i])));
        int quotient = v ? u / v : u < 0 ? 1 : -1;
        int remainder = v ? u % v : u;
        int modulus = remainder && ((u < 0) != (v < 0)) ? remainder + v : remainder;
        bl_expr division[] = {bl_bvudiv(c, x, y), bl_bvurem(c, x, y), bl_bvsdiv(c, x, y),
                              bl_bvsrem(c, x, y), bl_bvsmod(c, x, y)};
        uint64_t answers[] = {b ? a / b : mask, b ? a % b : a, (uint64_t)quotient & mask,
                              (uint64_t)remainder & mask, (uint64_t)modulus & mask};
        for (size_t i = 0; i < sizeof answers / sizeof *answers; ++i)
            match = bl_and(c, match, bl_eq(c, division[i], bl_bv(c, w, answers[i])));
    }
    uint64_t left = b >= w ? 0 : (a << b) & mask;
    uint64_t right = b >= w ? 0 : a >> b;
    uint64_t arithmetic = a & sign ? mask ^ (b >= w ? 0 : (mask ^ a) >> b) : right;
    bl_expr distances[] = {y, bl_bv(c, w, b)};
    for (size_t i = 0; i < 2; ++i) {
        bl_expr d = distances[i];
        match = bl_and(c, match, bl_eq(c, bl_bvshl(c, x, d), bl_bv(c, w, left)));
        match = bl_and(c, match, bl_eq(c, bl_bvlshr(c, x, d), bl_bv(c, w, right)));
        match = bl_and(c, match, bl_eq(c, bl_bvashr(c, x, d), bl_bv(c, w, arithmetic)));
    }
    match = bl_and(c, match, bl_eq(c, bl_bvnot(c, x), bl_bv(c, w, mask ^ a)));
    match = bl_and(c, match, bl_eq(c, bl_bvand(c, x, y), bl_bv(c, w, a & b)));
    match = bl_and(c, match, bl_eq(c, bl_bvor(c, x, y), bl_bv(c, w, a | b)));
    match = bl_and(c, match, bl_eq(c, bl_bvxor(c, x, y), bl_bv(c, w, a ^ b)));
    bl_expr joined = bl_concat(c, x, y);
    bl_expr high = bl_extract(c, joined, 2 * w - 1, w);
    bl_expr low = bl_extract(c, joined, w - 1, 0);
    assert(high != low && low == bl_extract(c, joined, w - 1, 0));
    match = bl_and(c, match, bl_and(c, bl_eq(c, high, x), bl_eq(c, low, y)));
    check(c, bl_and(c, px, py), match);
    assert(value(c, x) == a && value(c, y) == b && value(c, sum) == total);
    assert(value(c, less) == (a < b) && value(c, min) == (a < b ? a : b));
    bl_destroy(c);
}

static void overflow(unsigned width) {
    bl_context *c = bl_create();
    uint64_t maximum = UINT64_MAX >> (64 - width);
    bl_expr x = bl_bv_var(c, "x", width);
    bl_expr next = bl_bvadd(c, x, bl_bv(c, width, 1));
    bl_expr wraps = bl_bvult(c, next, x);
    bl_expr at_max = bl_eq(c, x, bl_bv(c, width, maximum));
    assert(bl_check(c, wraps) == BL_SAT);
    assert(value(c, x) == maximum && value(c, next) == 0);
    assert(bl_check(c, bl_xor(c, wraps, at_max)) == BL_UNSAT);
    bl_destroy(c);
}

static void wide_words(void) {
    bl_context *c = bl_create();
    uint64_t parts[] = {UINT64_MAX, UINT64_MAX, 0};
    bl_expr x = bl_bv_var(c, "x", 129);
    bl_expr low = bl_bv_words(c, 129, parts, 3);
    assert(low && low == bl_bv_words(c, 129, parts, 3));
    parts[2] = 1;
    bl_expr max = bl_bv_words(c, 129, parts, 3);
    assert(max && max != low);
    parts[0] = parts[1] = 0;
    bl_expr high = bl_bv_words(c, 129, parts, 3);
    bl_expr one = bl_bv(c, 129, 1);
    assert(one == bl_bv_words(c, 129, (uint64_t[]){1, 0, 0}, 3));
    bl_expr sum = bl_bvadd(c, x, one);
    bl_expr match = bl_and(c, bl_eq(c, sum, high), bl_bvult(c, x, sum));
    check(c, bl_eq(c, x, low), match);
    uint64_t got[] = {11, 22, 33};
    assert(!bl_value(c, sum, got) && !bl_value_words(c, sum, got, 2));
    assert(got[0] == 11 && got[1] == 22 && got[2] == 33);
    assert(bl_value_words(c, x, got, 3));
    assert(got[0] == UINT64_MAX && got[1] == UINT64_MAX && got[2] == 0);
    assert(bl_value_words(c, sum, got, 3) && !memcmp(got, parts, sizeof got));
    bl_expr wrapped = bl_bvadd(c, max, one);
    assert(bl_check(c, bl_eq(c, wrapped, bl_bv(c, 129, 0))) == BL_SAT);
    assert(bl_value_words(c, wrapped, got, 3) && !got[0] && !got[1] && !got[2]);
    assert(!bl_value(c, wrapped, got) && !bl_value_words(c, x, got, 3));
    bl_destroy(c);

    /* A comparator on enormous operands must fail before allocating
       the wire arrays, even though its result has just one bit. */
    c = bl_create();
    x = bl_bv_var(c, "huge", UINT_MAX);
    assert(x && bl_check(c, bl_bvult(c, x, x)) == BL_ERROR && bl_error(c));
    bl_destroy(c);
    c = bl_create();
    x = bl_bv_var(c, "x", 65536);
    bl_expr q = bl_bvudiv(c, x, x);
    assert(q && bl_check(c, bl_eq(c, q, x)) == BL_ERROR && bl_error(c));
    bl_destroy(c);
}

static void lifetime(void) {
    bl_context *c = bl_create();
    char name[] = "x";
    bl_expr x = bl_bool_var(c, name);
    name[0] = 'y';
    bl_expr y = bl_bool_var(c, name);
    bl_expr root = bl_not(c, x);
    uint64_t untouched = 42;
    assert(x != y && !bl_value(c, x, &untouched));
    assert(bl_check(c, root) == BL_SAT && !value(c, x));
    assert(!bl_value(c, y, &untouched) && !bl_value(c, root, NULL));
    bl_expr deep = x;
    for (int i = 0; i < 20000; ++i) deep = bl_not(c, deep);
    assert(x == bl_bool_var(c, "x") && root == bl_not(c, x));
    assert(!bl_value(c, deep, &untouched) && value(c, root));
    assert(bl_check(c, deep) == BL_SAT && value(c, x));
    assert(bl_check(c, y) == BL_SAT && !bl_value(c, x, &untouched));
    assert(bl_check(c, bl_bool(c, false)) == BL_UNSAT);
    assert(!bl_value(c, y, &untouched) && untouched == 42);
    assert(bl_check(c, bl_bool(c, true)) == BL_SAT);
    assert(bl_check(c, bl_bv(c, 1, 0)) == BL_ERROR && bl_error(c));
    bl_destroy(c);
}

static void reject(void) {
    bl_context *other = bl_create();
    bl_expr foreign = bl_bool(other, true);
    for (int i = 0; i < 34; ++i) {
        bl_context *c = bl_create();
        bl_expr p = bl_bool_var(c, "p"), w = bl_bv_var(c, "w", 1), v = bl_bv(c, 2, 3);
        assert(bl_check(c, p) == BL_SAT);
        bl_expr bad = p;
        switch (i) {
        case 0: bad = bl_bool_var(c, ""); break;
        case 1: bad = bl_bv_var(c, "x", 0); break;
        case 2: bad = bl_bv_words(c, 65, (uint64_t[]){1, 2}, 2); break;
        case 3: bad = bl_bv(c, 1, 2); break;
        case 4: bad = bl_bv_var(c, "p", 1); break;
        case 5: bad = bl_eq(c, p, w); break;
        case 6: bad = bl_not(c, w); break;
        case 7: bad = bl_and(c, p, foreign); break;
        case 8: bad = bl_bvult(c, v, w); break;
        case 9: bad = bl_bvadd(c, p, p); break;
        case 10: bad = bl_ite(c, w, p, p); break;
        case 11: bad = bl_ite(c, p, w, v); break;
        case 12: bad = bl_or(c, NULL, p); break;
        case 13: bad = bl_bv_words(c, 128, (uint64_t[]){1}, 1); break;
        case 14: bad = bl_bv_words(c, 65, NULL, 2); break;
        case 15: bad = bl_extract(c, v, 0, 1); break;
        case 16: bad = bl_extract(c, w, 1, 0); break;
        case 17: bad = bl_bvnot(c, p); break;
        case 18: bad = bl_concat(c, w, bl_bv_var(c, "huge", UINT_MAX)); break;
        case 19: bad = bl_bvand(c, w, v); break;
        case 20: bad = bl_concat(c, w, p); break;
        case 21: bad = bl_bvneg(c, p); break;
        case 22: bad = bl_bvsub(c, w, v); break;
        case 23: bad = bl_bvsge(c, p, p); break;
        case 24: bad = bl_bvshl(c, w, v); break;
        case 25: bad = bl_bvlshr(c, p, p); break;
        case 26: bad = bl_bvashr(c, v, foreign); break;
        case 27: bad = bl_bvmul(c, w, v); break;
        case 28: bad = bl_bvsdivo(c, v, w); break;
        case 29: bad = bl_bvnego(c, p); break;
        case 30: bad = bl_bvumulo(c, w, foreign); break;
        case 31: bad = bl_bvsdiv(c, p, p); break;
        case 32: bad = bl_bvurem(c, v, w); break;
        case 33: bad = bl_bvsmod(c, foreign, v); break;
        }
        const char *first = bl_error(c);
        uint64_t ignored;
        assert(!bad && first && !bl_value(c, p, &ignored));
        assert(!bl_not(c, p) && bl_check(c, p) == BL_ERROR && first == bl_error(c));
        bl_destroy(c);
    }
    assert(!bl_error(other));
    bl_destroy(other);
}

/* Independently enumerate all assignments to the exported DIMACS,
   including auxiliaries. Shared subterms should generate one gate each. */
static void dimacs(void) {
    bl_context *c = bl_create();
    bl_bool_var(c, "unused");
    bl_expr x = bl_bool_var(c, "x %\n"), y = bl_bool_var(c, "y");
    bl_expr shared = bl_and(c, x, y);
    assert(shared == bl_and(c, x, y));
    bl_expr root = bl_xor(c, shared, bl_or(c, shared, x));
    assert(bl_check(c, root) == BL_SAT);
    FILE *file = tmpfile();
    assert(file && bl_dimacs(c, root, file) && value(c, x) && !value(c, y));
    rewind(file);
    char line[128];
    assert(fgets(line, sizeof line, file) && !strcmp(line, "c bits 2 1 x%20%25%0A\n"));
    assert(fgets(line, sizeof line, file) && !strcmp(line, "c bits 3 1 y\n"));
    assert(fgets(line, sizeof line, file) && !strcmp(line, "p cnf 6 12\n"));
    long start = ftell(file);
    int counts[4] = {0};
    for (int mask = 0; mask < 64; ++mask) {
        assert(!fseek(file, start, SEEK_SET));
        bool valid = true;
        int lit;
        for (int j = 0; j < 12; ++j) {
            bool holds = false;
            for (;;) {
                assert(fscanf(file, "%d", &lit) == 1);
                if (!lit) break;
                assert(lit >= -6 && lit <= 6);
                bool bit = (mask >> (abs(lit) - 1)) & 1;
                if (bit == (lit > 0)) holds = true;
            }
            valid = valid && holds;
        }
        assert(fscanf(file, "%d", &lit) == EOF);
        if (valid) ++counts[(mask >> 1) & 3];
    }
    for (int xy = 0; xy < 4; ++xy) assert(counts[xy] == (xy == 1));
    fclose(file);
    bl_destroy(c);
}

static int dimacs_variables(bl_context *c, bl_expr root) {
    FILE *file = tmpfile();
    assert(file && bl_dimacs(c, root, file));
    rewind(file);
    char line[128];
    int variables = 0;
    while (fgets(line, sizeof line, file))
        if (sscanf(line, "p cnf %d", &variables) == 1) break;
    fclose(file);
    assert(variables > 0);
    return variables;
}

static void borrow_circuit(void) {
    bl_context *c = bl_create();
    bl_expr x = bl_bv_var(c, "x", 4), y = bl_bv_var(c, "y", 4);
    bl_expr lower = bl_bvult(c, x, y);
    /* A parity and selector per bit become one borrow wire per bit. */
    assert(dimacs_variables(c, lower) == 1 + 8 + 2 * 4);
    bl_set_simplify(c, true);
    assert(dimacs_variables(c, lower) == 1 + 8 + 4);
    assert(dimacs_variables(c, bl_bvslt(c, x, y)) == 1 + 8 + 4);
    /* The upper bound remains conservative even if gates can fold. */
    bl_set_limits(c, (bl_limits){.variables = 1 + 8 + 4});
    assert(bl_check(c, lower) == BL_UNKNOWN);
    bl_set_limits(c, (bl_limits){.variables = 1 + 8 + 2 * 4});
    assert(bl_check(c, lower) == BL_SAT && value(c, x) < value(c, y));
    bl_destroy(c);
}

static void shared_division(void) {
    bl_context *c = bl_create();
    bl_expr x = bl_bv_var(c, "x", 4), y = bl_bv_var(c, "y", 4);
    bl_expr q = bl_bvudiv(c, x, y), r = bl_bvurem(c, x, y);
    /* True wire + inputs + one shared divider + equality. */
    assert(dimacs_variables(c, bl_eq(c, q, r)) == 1 + 8 + 4 * 4 * 4 + 7);
    bl_destroy(c);
}

/* A padded one-bit amount and a repeated mask implement the same shift.
   The final unit should fold to false before any SAT search. */
static void shared_shift(void) {
    bl_context *c = bl_create();
    bl_set_simplify(c, true);
    bl_expr x = bl_bv_var(c, "x", 3), bit = bl_bv_var(c, "bit", 1);
    bl_expr mask = bl_bv_var(c, "mask", 3);
    bl_expr low = bl_and(c, bl_eq(c, bl_extract(c, mask, 0, 0), bit),
                         bl_eq(c, bl_extract(c, mask, 1, 1), bit));
    bl_expr high = bl_eq(c, bl_extract(c, mask, 2, 2), bit);
    bl_expr moved = bl_concat(c, bl_extract(c, x, 1, 0), bl_bv(c, 1, 0));
    bl_expr result = bl_bvor(c, bl_bvand(c, x, bl_bvnot(c, mask)), bl_bvand(c, moved, mask));
    bl_expr native = bl_bvshl(c, x, bl_concat(c, bl_bv(c, 2, 0), bit));
    bl_expr differs = bl_not(c, bl_eq(c, result, native));
    bl_expr partial = bl_and(c, low, differs), full = bl_and(c, partial, high);
    FILE *file = tmpfile();
    assert(file && bl_dimacs(c, full, file));
    rewind(file);
    char line[128] = {0};
    while (fgets(line, sizeof line, file)) {}
    assert(!ferror(file) && !strcmp(line, "-1 0\n"));
    fclose(file);

    bl_set_incremental(c, true);
    for (unsigned limit = 0; limit <= 100; limit += 100) {
        bl_set_limits(c, (bl_limits){.variables = limit});
        assert(bl_check(c, full) == BL_UNSAT);
        assert(bl_check(c, partial) == BL_SAT);
        assert(value(c, result) != value(c, native) && value(c, low));
        assert(bl_check(c, full) == BL_UNSAT);
    }
    bl_destroy(c);
}

static int stop(void *data) {
    return ++*(int *)data >= 2;
}

static void budgets_and_reuse(void) {
    bl_context *c = bl_create();
    bl_expr x = bl_bool_var(c, "x"), y = bl_bool_var(c, "y");
    bl_expr root = bl_and(c, x, y);
    bl_set_incremental(c, true);
    assert(bl_check(c, x) == BL_SAT && value(c, x));
    assert(bl_check(c, bl_not(c, x)) == BL_SAT && !value(c, x));
    assert(bl_last_search(c).reused);
    assert(bl_check(c, root) == BL_SAT && bl_last_search(c).reused);
    bl_expr z = bl_bool_var(c, "z"), extension = bl_and(c, root, z);
    assert(bl_check(c, extension) == BL_SAT && bl_last_search(c).reused);
    assert(bl_check(c, root) == BL_SAT && bl_last_search(c).reused);
    assert(bl_check(c, extension) == BL_SAT && bl_last_search(c).reused);
    assert(bl_check(c, x) == BL_SAT && bl_last_search(c).reused);
    /* The old AND output #4 now denotes a free variable. Rebuild. */
    bl_set_simplify(c, true);
    bl_expr aliases = bl_and(c, bl_eq(c, x, x), bl_and(c, bl_eq(c, y, y), z));
    assert(bl_check(c, aliases) == BL_SAT && !bl_last_search(c).reused);
    bl_set_simplify(c, false);
    uint64_t v;
    bl_set_limits(c, (bl_limits){.wires = 2});
    assert(bl_check(c, root) == BL_UNKNOWN && !bl_value(c, x, &v));
    bl_set_limits(c, (bl_limits){.variables = 3});
    assert(bl_check(c, root) == BL_UNKNOWN && !bl_error(c));
    int calls = 0;
    bl_set_limits(c, (bl_limits){.cancel = stop, .state = &calls});
    assert(bl_check(c, root) == BL_UNKNOWN && calls == 2);
    bl_set_limits(c, (bl_limits){.variables = 4, .wires = 3, .sat_ms = 1000});
    assert(bl_check(c, root) == BL_SAT && value(c, x) && value(c, y));
    bl_set_incremental(c, false);
    assert(bl_check(c, root) == BL_SAT && !bl_last_search(c).reused);
    bl_destroy(c);
}

static void wide_division_model(void) {
    bl_context *c = bl_create();
    bl_set_simplify(c, true);
    bl_set_incremental(c, true);
    bl_expr x = bl_bv_var(c, "x", 1024), y = bl_bv_var(c, "y", 1024);
    bl_expr q = bl_bvudiv(c, x, y), r = bl_bvurem(c, x, y);
    bl_expr root = bl_and(c, bl_eq(c, q, bl_bv(c, 1024, 1)),
                          bl_eq(c, r, bl_bv(c, 1024, 0)));
    uint64_t words[16];
    assert(bl_check(c, root) == BL_SAT);
    assert(bl_last_search(c).decisions == 0);
    assert(bl_value_words(c, q, words, 16) && words[0] == 1);
    for (unsigned i = 1; i < 16; ++i) assert(!words[i]);
    assert(bl_value_words(c, r, words, 16));
    for (unsigned i = 0; i < 16; ++i) assert(!words[i]);
    bl_set_limits(c, (bl_limits){.variables = 16});
    assert(bl_check(c, root) == BL_UNKNOWN && !bl_error(c));
    assert(!bl_value_words(c, x, words, 16));
    bl_set_limits(c, (bl_limits){0});
    /* A failed guess must fall through to SAT. Use a cheap divisor so
       the test also checks a real UNSAT answer without a huge encoding. */
    bl_expr one = bl_bv(c, 1024, 1);
    bl_expr obtain = bl_eq(c, bl_bvudiv(c, x, one), one);
    assert(bl_check(c, obtain) == BL_SAT && bl_value_words(c, x, words, 16));
    assert(words[0] == 1);
    assert(bl_check(c, bl_and(c, obtain, bl_not(c, bl_eq(c, x, one)))) == BL_UNSAT);
    assert(!bl_value_words(c, x, words, 16));
    assert(bl_check(c, root) == BL_SAT && value(c, root));
    bl_destroy(c);
}

int main(void) {
    wide_division_model();
    budgets_and_reuse();
    booleans();
    for (unsigned w = 1; w <= 4; ++w)
        for (unsigned a = 0; a < (1u << w); ++a)
            for (unsigned b = 0; b < (1u << w); ++b) pair(w, a, b);
    pair(63, INT64_MAX, 1);
    pair(64, UINT64_MAX, 1);
    pair(64, INT64_MAX, UINT64_C(1) << 63);
    pair(64, UINT64_MAX, UINT64_MAX);
    for (unsigned w = 1; w <= 64; ++w) overflow(w);
    wide_words();
    lifetime();
    reject();
    dimacs();
    shared_division();
    borrow_circuit();
    shared_shift();
    puts("PASS: Boolean tables, 340 small word pairs, wide boundaries, overflow at widths 1-64");
    puts("PASS: lifetime, types, DIMACS");
}
