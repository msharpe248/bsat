#include "bsat.h"
#include <assert.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int (*copy_rows(const int (*rows)[3], size_t n))[3] {
    int (*buffer)[3] = malloc(n * sizeof *buffer);
    assert(buffer);
    memcpy(buffer, rows, n * sizeof *buffer);
    return buffer;
}

static void invalid_input(void) {
    const int invalid[][3] = {{1, 0, 2}, {2, 3}, {-1, INT_MIN}, {0, 1}, {0}, {1, -1, INT_MIN}};
    for (unsigned i = 0; i < sizeof invalid / sizeof *invalid; ++i) {
        bsat *s = bsat_create(BSAT_ABI_VERSION, 0);
        /* Invalid IDs still matter after an empty row or inside a tautology. */
        size_t n = i == 1 || i == 4 ? 2 : 1;
        int (*buffer)[3] = copy_rows(invalid + i, n);
        assert(s && !bsat_take_clauses3(s, &buffer, n) && !buffer);
        assert(bsat_error(s) && bsat_solve(s, NULL, 0) == BSAT_UNKNOWN);
        buffer = copy_rows(invalid, 1);
        assert(!bsat_take_clauses3(s, &buffer, 1) && !buffer);
        bsat_destroy(s);
    }
    int (*buffer)[3] = copy_rows(invalid, 1);
    assert(!bsat_take_clauses3(NULL, &buffer, 1) && !buffer);
    bsat *s = bsat_create(BSAT_ABI_VERSION, 0);
    assert(s && !bsat_take_clauses3(s, NULL, 1) && !bsat_error(s));
    assert(!bsat_take_clauses3(s, &buffer, 1) && bsat_error(s));
    bsat_destroy(s);
}

static void load_and_retry(void) {
    const int rows[][3] = {{1, 2, 3}, {-1, 4}, {-2, 4}, {-3, 4}, {1, -1}, {2, 2, 3}};
    for (int limit = 0; limit < 3; ++limit) {
        bsat *s = bsat_create(BSAT_ABI_VERSION, BSAT_REUSE_LEARNTS);
        assert(s && bsat_set_service_limits(s, 0, limit == 2 ? 1 : limit ? 10000000 : 0));
        int (*buffer)[3] = copy_rows(rows, 1);
        assert(bsat_take_clauses3(s, &buffer, 0) && !buffer);
        assert(bsat_take_clauses3(s, &buffer, 0) && !buffer);
        buffer = copy_rows(rows, 6);
        int ok = bsat_take_clauses3(s, &buffer, 6);
        assert(!buffer);
        if (limit == 2) {
            assert(!ok && bsat_error(s) && bsat_service_limit_hit(s) == BSAT_SERVICE_CAPACITY);
        } else {
            assert(ok && bsat_solve(s, NULL, 0) == BSAT_SAT && bsat_value(s, 4) == 4);
            buffer = copy_rows(rows, 6);
            assert(!bsat_take_clauses3(s, &buffer, 6) && !buffer);
            assert(!bsat_error(s) && bsat_value(s, 4) == 4);
            int extra[] = {-4, 200}, assumption = -200;
            assert(bsat_add_clause(s, extra, 2));
            assert(bsat_checkpoint(s));
            assert(bsat_solve(s, &assumption, 1) == BSAT_UNSAT);
            assert(bsat_solve(s, NULL, 0) == BSAT_SAT && bsat_value(s, 200) == 200);
        }
        bsat_destroy(s);
    }
    const int contradiction[][3] = {{1, 2}, {0}, {-1, 3}};
    int (*buffer)[3] = copy_rows(contradiction, 3);
    bsat *s = bsat_create(BSAT_ABI_VERSION, 0);
    assert(s && bsat_take_clauses3(s, &buffer, 3) && !buffer);
    assert(bsat_checkpoint(s) && bsat_solve(s, NULL, 0) == BSAT_UNSAT);
    bsat_destroy(s);
}

/* All 1 + 6 + 36 + 216 ordered clauses, including the empty clause,
   repeated literals and complements in every pair of positions. */
static void short_clauses(void) {
    const int literals[] = {1, -1, 2, -2, 3, -3};
    unsigned cases = 1;
    for (unsigned n = 0; n <= 3; ++n, cases *= 6) {
        for (unsigned code = 0; code < cases; ++code) {
            int rows[2][3] = {{3, -3}, {0}};
            unsigned digits = code;
            for (unsigned j = 0; j < n; ++j, digits /= 6)
                rows[1][j] = literals[digits % 6];
            bsat *s = bsat_create(BSAT_ABI_VERSION, 0);
            int (*buffer)[3] = copy_rows((const int (*)[3])rows, 2);
            assert(s && bsat_take_clauses3(s, &buffer, 2) && !buffer);
            for (unsigned mask = 0; mask < 8; ++mask) {
                int a[] = {mask & 1 ? 1 : -1, mask & 2 ? 2 : -2, mask & 4 ? 3 : -3};
                int sat = 0;
                for (unsigned j = 0; j < n; ++j) {
                    int lit = rows[1][j];
                    sat |= a[abs(lit) - 1] == lit;
                }
                assert(bsat_solve(s, a, 3) == (sat ? BSAT_SAT : BSAT_UNSAT));
            }
            bsat_destroy(s);
        }
    }
}

/* Generate constraints on six variables, then independently evaluate all
   assignments before and after adding a permanent clause and rebuilding. */
static void truth_tables(void) {
    uint32_t seed = 53;
    for (unsigned trial = 0; trial < 32; ++trial) {
        int rows[13][3] = {{6, -6}}; /* Always introduce every variable. */
        for (unsigned i = 1; i < 13; ++i) {
            for (unsigned j = 0; j < 2 + i % 2; ++j) {
                seed = seed * 1664525u + 1013904223u;
                int v = 1 + (int)((seed >> 8) % 6);
                rows[i][j] = (seed >> 31) ? -v : v;
            }
        }
        int (*buffer)[3] = copy_rows((const int (*)[3])rows, 13);
        bsat *s = bsat_create(BSAT_ABI_VERSION, trial % 4);
        assert(s && bsat_take_clauses3(s, &buffer, 13) && !buffer);
        for (int stage = 0; stage < 2; ++stage) {
            if (stage) {
                int extra[] = {1, 2, 3, 4};
                assert(bsat_add_clause(s, extra, 4) && bsat_checkpoint(s));
            }
            for (unsigned mask = 0; mask < 64; ++mask) {
                int a[6];
                for (unsigned v = 0; v < 6; ++v)
                    a[v] = (mask & (1u << v)) ? (int)v + 1 : -(int)v - 1;
                int sat = !stage || (mask & 15);
                for (unsigned i = 0; i < 13; ++i) {
                    int hit = 0;
                    for (unsigned j = 0; j < 3 && rows[i][j]; ++j) {
                        int lit = rows[i][j];
                        hit |= a[abs(lit)-1] == lit;
                    }
                    sat &= hit;
                }
                assert(bsat_solve(s, a, 6) == (sat ? BSAT_SAT : BSAT_UNSAT));
                if (sat) for (int v = 1; v <= 6; ++v) assert(bsat_value(s, v) == a[v-1]);
            }
        }
        bsat_destroy(s);
    }
}

int main(void) {
    invalid_input();
    load_and_retry();
    short_clauses();
    truth_tables();
    puts("PASS: transferred rows, rejected loads, service limits, checkpoint and retry");
}
