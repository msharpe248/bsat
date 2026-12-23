/* Link against a small test double instead of the real shared library.
   Every positive wire is true, including deliberately inconsistent gates. */
#include "bsat_logic.h"
#include "bsat.h"
#include <assert.h>
#include <errno.h>
#include <string.h>

struct bsat { int live; };
static bsat backend;
static bool expect_certificate;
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

void bsat_set_terminate(bsat *s, void *state, int (*callback)(void *)) {
    (void)s; (void)state; (void)callback;
    assert(0);
}

int bsat_export_query(bsat *s, const char *cnf, const char *drat) {
    (void)s; (void)cnf; (void)drat;
    assert(0);
    return 0;
}

bsat *bsat_create(uint32_t abi, uint32_t flags) {
    assert(abi == BSAT_ABI_VERSION && !backend.live);
    assert(flags == (expect_certificate ? BSAT_CERTIFICATES : 0));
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
#ifdef ENOMEM
    if (mode == OOM) errno = ENOMEM;
#endif
    if (mode == OOM) return 0;
    return mode != REJECT;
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
    expect_certificate = true;
    assert(bl_check_proof(c, bad, "unused.cnf", "unused.drat") == BL_ERROR);
    expect_certificate = false;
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

int main(void) {
    half_word_witness();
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
