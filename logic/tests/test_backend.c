/* Link against a small test double instead of the real shared library.
   Every positive wire is true, including deliberately inconsistent gates. */
#include "bsat_logic.h"
#include "../src/internal.h"
#include "bsat.h"
#include <assert.h>
#include <errno.h>
#include <stdlib.h>
#include <string.h>

struct bsat { int live; };
static bsat backend;
static uint32_t expected_flags;
static const bl_cnf *original;
static size_t submitted;
static size_t batches;
static bool reversed;
int bsat_get_stats(const bsat *s, bsat_stats_v1 *stats, size_t bytes) {
    (void)s; (void)stats; (void)bytes;
    return 0;
}
static enum { NORMAL, NO_SOLVER, REJECT, OOM, ERROR, SEARCH_OOM, UNKNOWN, BAD_STATUS, NO_VALUE, BAD_VALUE } mode;

int bsat_set_query_limits(bsat *s, double time, uint32_t conflicts, uint32_t decisions) {
    (void)s; (void)time; (void)conflicts; (void)decisions;
    assert(0);
    return 0;
}

static int keep_running(void *state) {
    (void)state;
    return 0;
}

void bsat_set_terminate(bsat *s, void *state, int (*callback)(void *)) {
    assert(s->live && !state && callback == keep_running);
}

int bsat_export_query(bsat *s, const char *cnf, const char *drat) {
    (void)s; (void)cnf; (void)drat;
    assert(0);
    return 0;
}

bsat *bsat_create(uint32_t abi, uint32_t flags) {
    assert(abi == BSAT_ABI_VERSION && !backend.live);
    assert(flags == expected_flags);
    if (mode == NO_SOLVER) return NULL;
    backend.live = 1;
    return &backend;
}

void bsat_destroy(bsat *s) {
    if (s) {
        assert(s == &backend && s->live);
        s->live = 0;
    }
}

int bsat_add_clause(bsat *s, const int *row, size_t n) {
    assert(s->live && n && n <= 3);
    for (size_t i = 0; i < n; ++i) assert(row[i]);
    if (original) {
        assert(submitted < original->count);
        const int *expected = original->clauses[submitted++];
        assert(n == (expected[2] ? 3u : expected[1] ? 2u : 1u));
        for (size_t i = 0; i < n; ++i) {
            if (reversed) {
                assert((row[i] < 0) == (expected[i] < 0));
                assert((int64_t)abs(row[i]) + abs(expected[i]) == (int64_t)original->variables + 1);
            } else assert(row[i] == expected[i]);
        }
    }
#ifdef ENOMEM
    if (mode == OOM) errno = ENOMEM;
#endif
    if (mode == OOM) return 0;
    return mode != REJECT;
}

int bsat_take_clauses3(bsat *s, int (**owned)[3], size_t count) {
    assert(original && count == original->count && !submitted);
    ++batches;
    int (*rows)[3] = *owned;
    *owned = NULL;
    int ok = 1;
    for (size_t i = 0; ok && i < count; ++i)
        ok = bsat_add_clause(s, rows[i], rows[i][2] ? 3 : rows[i][1] ? 2 : 1);
    free(rows);
    return ok;
}

int bsat_error(const bsat *s) {
    assert(s->live);
    return mode == ERROR || mode == SEARCH_OOM;
}

int bsat_solve(bsat *s, const int *assumptions, size_t n) {
    assert(s->live && !assumptions && !n);
#ifdef ENOMEM
    if (mode == SEARCH_OOM) errno = ENOMEM;
#endif
    if (mode == BAD_STATUS) return 123;
    return mode == UNKNOWN ? BSAT_UNKNOWN : BSAT_SAT;
}

int bsat_value(const bsat *s, int lit) {
    assert(s->live && lit);
    if (mode == NO_VALUE) return 0;
    if (mode == BAD_VALUE) return 123;
    return lit < 0 ? -lit : lit;
}

static void folded_conflict(void) {
    bl_context *c = bl_create();
    bl_expr x = bl_bool_var(c, "x"), bad = bl_and(c, x, bl_not(c, x));
    bl_set_simplify(c, true);
    mode = NORMAL;
    uint64_t v;
    assert(bl_check(c, x) == BL_SAT && bl_value(c, x, &v));
    /* With no backend available, only the direct decision can succeed.
       Proof production must still try to construct a SAT solver. */
    mode = NO_SOLVER;
    assert(bl_check(c, bad) == BL_UNSAT && !bl_value(c, x, &v));
    expected_flags = BSAT_CERTIFICATES;
    assert(bl_check_proof(c, bad, "unused.cnf", "unused.drat") == BL_ERROR);
    expected_flags = 0;
    assert(bl_error(c) && !backend.live);
    bl_destroy(c);
}

static void half_word_witness(void) {
    /* The only possible x is 2^129 - 1. Its square is 2^258 - 2^130 + 1.
       An odd width exercises the partial limb in the second assignment. */
    const uint64_t target[] = {UINT64_MAX, UINT64_MAX, 1, 0, 0};
    const uint64_t square[] = {1, 0, UINT64_MAX - 3, UINT64_MAX, 3};
    bl_context *c = bl_create();
    bl_set_simplify(c, true);
    mode = NO_SOLVER;
    bl_expr x = bl_bv_var(c, "x", 259), product = bl_bvmul(c, x, x);
    bl_expr fixed = bl_eq(c, x, bl_bv_words(c, 259, target, 5));
    bl_expr right = bl_eq(c, product, bl_bv_words(c, 259, square, 5));
    bl_expr root = bl_and(c, fixed, right);
    uint64_t value[5];
    assert(bl_check(c, root) == BL_SAT);
    assert(bl_value_words(c, product, value, 5) && !memcmp(value, square, sizeof square));
    bl_set_limits(c, (bl_limits){.variables = 1});
    assert(bl_check(c, root) == BL_UNKNOWN && !bl_value_words(c, product, value, 5));
    bl_set_limits(c, (bl_limits){0});
    /* Missing both assignments must fall through to the unavailable backend. */
    assert(bl_check(c, bl_and(c, fixed, bl_not(c, right))) == BL_ERROR);
    assert(!strcmp(bl_error(c), "SAT backend creation failed"));
    bl_destroy(c);
}

static void division_witness(void) {
    bl_context *c = bl_create();
    bl_set_simplify(c, true);
    mode = NO_SOLVER;
    bl_expr x = bl_bv_var(c, "x", 64), y = bl_bv_var(c, "y", 64);
    bl_expr q = bl_bvudiv(c, x, y), r = bl_bvurem(c, x, y);
    bl_expr root = bl_and(c, bl_eq(c, q, bl_bv(c, 64, 1)), bl_eq(c, r, bl_bv(c, 64, 0)));
    uint64_t v;
    assert(bl_check(c, root) == BL_SAT);
    assert(bl_value(c, x, &v) && v == 2 && bl_value(c, y, &v) && v == 2);
    assert(bl_value(c, q, &v) && v == 1 && bl_value(c, r, &v) && v == 0);
    bl_set_limits(c, (bl_limits){.wires = 1});
    assert(bl_check(c, root) == BL_UNKNOWN && !bl_value(c, q, &v));
    bl_set_limits(c, (bl_limits){0});
    expected_flags = BSAT_CERTIFICATES;
    assert(bl_check_proof(c, root, "unused.cnf", "unused.drat") == BL_ERROR);
    assert(!strcmp(bl_error(c), "SAT backend creation failed"));
    expected_flags = 0;
    bl_destroy(c);
}

/* Descriptions of either arm may precede the equation that supplies
   its input. Exercise both neighboring values without a SAT backend. */
static void guarded_witness(void) {
    bl_context *c = bl_create();
    bl_set_simplify(c, true);
    mode = NO_SOLVER;
    bl_expr x = bl_bv_var(c, "x", 64), y = bl_bv_var(c, "y", 64);
    bl_expr one = bl_bv(c, 64, 1), bound = bl_bv(c, 64, UINT64_MAX - 1);
    bl_expr low = bl_bvult(c, x, bound);
    /* This assertion uses y before its guards appear. It cannot supply
       a value to y through the direct variable-equality shortcut. */
    bl_expr target = bl_eq(c, bl_bvadd(c, y, one), bl_bv(c, 64, UINT64_MAX));
    bl_expr left = bl_or(c, bl_not(c, low), bl_eq(c, y, bl_bvadd(c, x, one)));
    bl_expr right = bl_or(c, bl_eq(c, bl_bvsub(c, x, one), y), low);
    bl_expr root = bl_and(c, bl_and(c, left, right), target);
    uint64_t v;
    assert(bl_check(c, root) == BL_SAT);
    assert(bl_value(c, x, &v) && v == UINT64_MAX - 2);
    assert(bl_value(c, y, &v) && v == UINT64_MAX - 1);
    assert(bl_check(c, bl_and(c, root, bl_not(c, low))) == BL_SAT);
    assert(bl_value(c, x, &v) && v == UINT64_MAX);
    bl_set_limits(c, (bl_limits){.wires = 1});
    assert(bl_check(c, root) == BL_UNKNOWN && !bl_value(c, x, &v));
    bl_set_limits(c, (bl_limits){0});
    /* An extra contradictory equation must force normal search. */
    assert(bl_check(c, bl_and(c, root, bl_eq(c, x, y))) == BL_ERROR);
    assert(!strcmp(bl_error(c), "SAT backend creation failed"));
    bl_destroy(c);
}

/* Reject construction after checking the policy. Each check gets a fresh
   context because backend creation errors are persistent. */
static void check_policy(bl_context *c, bl_expr root, uint32_t flags) {
    mode = NO_SOLVER;
    expected_flags = flags;
    if (flags == BSAT_CERTIFICATES)
        assert(bl_check_proof(c, root, "unused.cnf", "unused.drat") == BL_ERROR);
    else
        assert(bl_check(c, root) == BL_ERROR);
    assert(!strcmp(bl_error(c), "SAT backend creation failed"));
    expected_flags = 0;
    bl_destroy(c);
}

static void forced_shift(void) {
    for (unsigned pass = 0; pass < 5; ++pass) {
        bl_context *c = bl_create();
        bl_set_simplify(c, true);
        bl_expr k = bl_bv_var(c, "k", 65), x = bl_bv_var(c, "x", 129);
        /* The shift is constructed before its count becomes known. A
           nonzero high limb and zero low limb must still shift past x. */
        bl_expr d = bl_zero_extend(c, k, 64);
        bl_expr shift = pass % 2 ? bl_bvshl(c, x, d) : bl_bvlshr(c, x, d);
        bl_expr nz = bl_not(c, bl_eq(c, bl_bv(c, 129, 0), shift));
        const uint64_t high[] = {0, 1};
        bl_expr fixed = bl_eq(c, bl_bv_words(c, 65, high, 2), k);
        bl_expr zero = bl_bv(c, 1, 0);
        bl_expr flag = bl_ite(c, fixed, bl_bv(c, 1, 1), zero);
        bl_expr root = bl_and(c, nz, bl_not(c, bl_eq(c, flag, zero)));
        mode = NO_SOLVER;
        assert(bl_check(c, root) == BL_UNSAT && !bl_error(c));
        bl_set_limits(c, (bl_limits){.wires = 1});
        assert(bl_check(c, root) == BL_UNKNOWN);
        bl_set_limits(c, (bl_limits){.variables = 1});
        assert(bl_check(c, root) == BL_UNKNOWN);
        bl_set_limits(c, (bl_limits){0});
        assert(bl_check(c, root) == BL_UNSAT);
        /* Each variant must reach backend creation. In particular the
           failed check after a prior UNSAT must use a fresh set of facts. */
        if (pass < 2) {
            bl_expr guard = bl_or(c, fixed, bl_bool_var(c, "p"));
            check_policy(c, bl_and(c, nz, guard), 0);
        } else if (pass == 2) {
            bl_set_limits(c, (bl_limits){.cancel = keep_running});
            check_policy(c, root, 0);
        } else if (pass == 3) {
            bl_set_incremental(c, true);
            check_policy(c, root, BSAT_REUSE_LEARNTS);
        } else check_policy(c, root, BSAT_CERTIFICATES);
    }
}

static void unit_scans(void) {
    /* The units arrive too late for the first pass to use either edge. */
    int chain[][3] = {{-1, 2}, {-2, 3}, {-3}, {1}};
    bl_cnf f = {.clauses = chain, .variables = 3, .count = 4};
    assert(bl_unit_conflict(&f));
    chain[2][0] = 3;
    assert(!bl_unit_conflict(&f));
    /* No units. This is UNSAT but must go on to complete search. */
    int square[][3] = {{1, 2}, {-1, 2}, {1, -2}, {-1, -2}};
    f.clauses = square;
    f.variables = 2;
    assert(!bl_unit_conflict(&f));

    /* Exhaust all ordered triples from the 85 rows of length 0..3
       over two variables. Each mask represents four truth assignments. */
    int rows[85][3] = {{0}};
    const int lits[] = {1, -1, 2, -2};
    const unsigned truth[] = {10, 5, 12, 3};
    unsigned masks[85] = {0}, used = 1;
    for (unsigned n = 1, count = 4; n <= 3; ++n, count *= 4) {
        for (unsigned i = 0; i < count; ++i, ++used) {
            for (unsigned j = 0, code = i; j < n; ++j, code /= 4) {
                rows[used][j] = lits[code % 4];
                masks[used] |= truth[code % 4];
            }
        }
    }
    int batch[3][3];
    f.clauses = batch;
    f.count = 3;
    assert(used == 85);
    for (unsigned i = 0; i < used; ++i)
        for (unsigned j = 0; j < used; ++j)
            for (unsigned k = 0; k < used; ++k) {
                memcpy(batch[0], rows[i], sizeof rows[i]);
                memcpy(batch[1], rows[j], sizeof rows[j]);
                memcpy(batch[2], rows[k], sizeof rows[k]);
                if (bl_unit_conflict(&f)) assert(!(masks[i] & masks[j] & masks[k]));
                assert(!memcmp(batch[0], rows[i], sizeof rows[i]));
                assert(!memcmp(batch[1], rows[j], sizeof rows[j]));
                assert(!memcmp(batch[2], rows[k], sizeof rows[k]));
            }
}

static void search_policies(void) {
    /* Two wide dividers with a symbolic divisor in a network of
       equations. Constant divisors still use normal SAT preprocessing. */
    for (unsigned i = 0; i < 7; ++i) {
        bl_context *c = bl_create();
        bl_set_simplify(c, i != 0);
        bl_set_incremental(c, i == 3);
        bl_expr x = bl_bv_var(c, "x", 96), y = bl_bv_var(c, "y", 96);
        bl_expr d = i == 1 ? bl_bv(c, 96, 7) : bl_bv_var(c, "d", 96);
        bl_expr q = bl_bvudiv(c, x, d), r = bl_bvurem(c, y, d);
        bl_expr sum = bl_bvadd(c, x, y);
        bl_expr root = bl_eq(c, sum, bl_ite(c, bl_bvult(c, x, y), q, r));
        for (unsigned j = 0; j < 64; ++j) {
            char name[] = "v00";
            name[1] += j / 10;
            name[2] += j % 10;
            root = bl_and(c, root, bl_eq(c, bl_bv_var(c, name, 96), x));
        }
        const uint32_t flags[] = {0, 0, BSAT_REUSE_LEARNTS, BSAT_REUSE_LEARNTS, BSAT_CERTIFICATES};
        if (i >= 5) {
            /* Failure consumes the rows too. The error cleanup must never
               attempt to free a transferred buffer a second time. */
            bl_cnf f = {0};
            assert(bl_lower(c, root, &f) && f.direct_equations);
            original = &f;
            submitted = batches = 0;
            reversed = false;
            mode = i == 5 ? REJECT : OOM;
            expected_flags = BSAT_REUSE_LEARNTS;
            assert(bl_check(c, root) == BL_ERROR && !backend.live);
            assert(batches == 1 && submitted == 1);
            assert(strstr(bl_error(c), "SAT clause submission failed"));
#ifdef ENOMEM
            assert((strstr(bl_error(c), "out of memory") != NULL) == (mode == OOM));
#endif
            original = NULL;
            bl_release(&f);
            bl_destroy(c);
            continue;
        }
        if (i == 2) {
            /* Compare every literal including the true unit, the
               introduction tautology, and the final query. */
            bl_expr shifted = bl_and(c, root, bl_bvult(c, bl_bvshl(c, x, d), y));
            for (unsigned pass = 0; pass < 4; ++pass) {
                bl_expr query = pass ? shifted : root;
                bl_cnf f = {0};
                if (pass == 3) bl_set_limits(c, (bl_limits){.cancel = keep_running});
                assert(bl_lower(c, query, &f) && f.direct_equations);
                original = &f;
                submitted = 0;
                batches = 0;
                reversed = pass == 1 || pass == 3;
                mode = UNKNOWN;
                expected_flags = pass == 2 ? BSAT_CERTIFICATES : BSAT_REUSE_LEARNTS;
                bl_result result = pass == 2 ? bl_check_proof(c, query, "unused.cnf", "unused.drat")
                                             : bl_check(c, query);
                assert(result == BL_UNKNOWN && submitted == f.count);
                assert(batches == (pass < 2));
                original = NULL;
                bl_release(&f);
            }
            bl_set_limits(c, (bl_limits){0});
            /* The two forced values contradict one another. The normal
               one-shot path must prove it without creating the backend.
               Export and cancellation still submit the complete input. */
            bl_expr zero = bl_bv(c, 96, 0), one = bl_bv(c, 96, 1);
            bl_expr clash = bl_and(c, bl_and(c, root, bl_eq(c, x, zero)), bl_eq(c, x, one));
            bl_cnf f = {0};
            assert(bl_lower(c, clash, &f) && f.direct_equations);
            assert(f.clauses[f.count - 1][0] != -1 && bl_unit_conflict(&f));
            mode = NO_SOLVER;
            expected_flags = BSAT_REUSE_LEARNTS;
            assert(bl_check(c, clash) == BL_UNSAT && !bl_error(c));
            mode = UNKNOWN;
            original = &f;
            reversed = false;
            submitted = batches = 0;
            expected_flags = BSAT_CERTIFICATES;
            assert(bl_check_proof(c, clash, "unused.cnf", "unused.drat") == BL_UNKNOWN);
            assert(!batches && submitted == f.count);
            submitted = 0;
            expected_flags = BSAT_REUSE_LEARNTS;
            bl_set_limits(c, (bl_limits){.cancel = keep_running});
            assert(bl_check(c, clash) == BL_UNKNOWN && !batches && submitted == f.count);
            bl_set_limits(c, (bl_limits){0});
            original = NULL;
            bl_release(&f);
        }
        check_policy(c, root, flags[i]);
    }
    for (unsigned i = 0; i < 4; ++i) {
        bl_context *c = bl_create();
        bl_set_simplify(c, true);
        bl_set_incremental(c, i == 2);
        bl_expr x = bl_bv_var(c, "x", 10), y = bl_bv_var(c, "y", 10);
        bl_expr xy = bl_bvmul(c, x, y), root = bl_bool(c, true);
        for (unsigned j = 0; j < (i ? 256u : 255u); ++j) {
            bl_expr prod = bl_bvmul(c, xy, bl_bv(c, 10, j + 3));
            root = bl_and(c, root, bl_bvult(c, prod, y));
        }
        const uint32_t flags[] = {0, BSAT_REUSE_LEARNTS | BSAT_NO_SHRINK,
                                  BSAT_REUSE_LEARNTS, BSAT_CERTIFICATES};
        check_policy(c, root, flags[i]);
    }
    for (unsigned i = 0; i < 5; ++i) {
        bl_context *c = bl_create();
        bl_set_simplify(c, true);
        bl_set_incremental(c, i == 3);
        bl_expr shift = bl_bv_var(c, "shift", 64), zero = bl_bv(c, 32, 0);
        bl_expr x = bl_concat(c, zero, bl_bv_var(c, "x", 32));
        bl_expr sum = bl_bv(c, 64, 0);
        for (unsigned j = 0; j < (i ? 6u : 1u); ++j) {
            char name[] = "a";
            name[0] += j;
            bl_expr y = bl_concat(c, zero, bl_bv_var(c, name, 32));
            sum = bl_bvadd(c, sum, bl_bvmul(c, x, y));
        }
        bl_expr ratio = bl_bvudiv(c, sum, i == 1 ? shift : bl_bv(c, 64, 3));
        bl_expr root = bl_bvult(c, bl_bvlshr(c, ratio, shift), x);
        /* Force both concrete division witnesses to miss so that the
           backend policy is exercised even for a satisfiable ratio. */
        root = bl_and(c, root, bl_eq(c, shift, bl_bv(c, 64, 1)));
        const uint32_t flags[] = {0, BSAT_REUSE_LEARNTS, BSAT_REUSE_LEARNTS | BSAT_VSIDS,
                                  BSAT_REUSE_LEARNTS, BSAT_CERTIFICATES};
        check_policy(c, root, flags[i]);
    }
}

int main(void) {
    unit_scans();
    search_policies();
    guarded_witness();
    half_word_witness();
    division_witness();
    forced_shift();
    folded_conflict();
    for (int i = NO_SOLVER; i <= BAD_VALUE; ++i) {
        mode = NORMAL;
        bl_context *c = bl_create();
        bl_expr x = bl_bool_var(c, "x");
        uint64_t v;
        assert(bl_check(c, x) == BL_SAT && bl_value(c, x, &v) && v == 1);
        mode = i;
#ifdef ENOMEM
        errno = ENOMEM; /* A stale error must not turn REJECT into OOM. */
#endif
        if (mode == UNKNOWN) {
            assert(bl_check(c, x) == BL_UNKNOWN && !bl_error(c));
            assert(!bl_value(c, x, &v));
            mode = NORMAL;
            assert(bl_check(c, x) == BL_SAT);
        } else {
            assert(bl_check(c, x) == BL_ERROR && bl_error(c));
            if (mode == REJECT) assert(!strcmp(bl_error(c), "SAT clause submission failed"));
            if (mode == ERROR) assert(!strcmp(bl_error(c), "SAT backend failure"));
#ifdef ENOMEM
            if (mode == OOM) assert(strstr(bl_error(c), "out of memory"));
            if (mode == SEARCH_OOM) assert(!strcmp(bl_error(c), "SAT backend failure (out of memory)"));
#endif
            assert(!bl_value(c, x, &v));
        }
        assert(!backend.live);
        bl_destroy(c);
    }

    for (int i = 0; i < 2; ++i) {
        mode = NORMAL;
        bl_context *c = bl_create();
        bl_expr x = bl_bool_var(c, "x");
        /* First a false root. Then a true root with an incorrect value
           for the XOR in the unselected branch. */
        bl_expr bad = bl_xor(c, x, x);
        bl_expr root = i ? bl_ite(c, x, x, bad) : bl_not(c, x);
        assert(bl_check(c, root) == BL_ERROR && bl_error(c) && !backend.live);
        bl_destroy(c);
    }
    puts("PASS: backend errors, UNKNOWN and retry, missing or inconsistent models");
}
