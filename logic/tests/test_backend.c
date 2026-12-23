/* Link against a small test double instead of the real shared library.
   Every positive wire is true, including deliberately inconsistent gates. */
#include "bsat_logic.h"
#include "bsat.h"
#include <assert.h>

struct bsat { int live; };
static bsat backend;
int bsat_get_stats(const bsat *s, bsat_stats_v1 *stats, size_t bytes) {
    (void)s; (void)stats; (void)bytes;
    return 0;
}
static enum { NORMAL, NO_SOLVER, REJECT, ERROR, UNKNOWN, BAD_STATUS, NO_VALUE, BAD_VALUE } mode;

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
    assert(abi == BSAT_ABI_VERSION && !flags && !backend.live);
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
    return mode != REJECT;
}

int bsat_error(const bsat *s) {
    assert(s->live);
    return mode == ERROR;
}

int bsat_solve(bsat *s, const int *assumptions, size_t n) {
    assert(s->live && !assumptions && !n);
    if (mode == BAD_STATUS) return 123;
    return mode == UNKNOWN ? BSAT_UNKNOWN : BSAT_SAT;
}

int bsat_value(const bsat *s, int lit) {
    assert(s->live && lit);
    if (mode == NO_VALUE) return 0;
    if (mode == BAD_VALUE) return 123;
    return lit < 0 ? -lit : lit;
}

int main(void) {
    for (int i = NO_SOLVER; i <= BAD_VALUE; ++i) {
        mode = NORMAL;
        bl_context *c = bl_create();
        bl_expr x = bl_bool_var(c, "x");
        uint64_t v;
        assert(bl_check(c, x) == BL_SAT && bl_value(c, x, &v) && v == 1);
        mode = i;
        if (mode == UNKNOWN) {
            assert(bl_check(c, x) == BL_UNKNOWN && !bl_error(c));
            assert(!bl_value(c, x, &v));
            mode = NORMAL;
            assert(bl_check(c, x) == BL_SAT);
        } else {
            assert(bl_check(c, x) == BL_ERROR && bl_error(c));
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
