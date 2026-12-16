/* Exercise the public ABI against an exhaustive set of six-variable models.
   Shared by deterministic CI histories and the coverage-guided public fuzzer.
   Keep threaded runs separate from the global fault-allocation hooks. */
#ifndef BSAT_MIXED_HISTORY_H
#define BSAT_MIXED_HISTORY_H
#include "bsat.h"
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>

static uint64_t history_literal(int lit) {
    unsigned v = (unsigned)(lit < 0 ? -lit : lit);
    uint64_t mask = 0;
    for (unsigned m = 0; m < 64; ++m)
        if (((m >> (v - 1)) & 1u) == (unsigned)(lit > 0)) mask |= UINT64_C(1) << m;
    return mask;
}

static void history_query(bsat *s, uint64_t models, const int *a, unsigned n) {
    uint64_t allowed = models;
    for (unsigned i = 0; i < n; ++i) allowed &= history_literal(a[i]);
    int result = bsat_solve(s, a, n);
    assert(!bsat_error(s) && result == (allowed ? BSAT_SAT : BSAT_UNSAT));
    if (allowed) {
        unsigned model = 0;
        for (int v = 1; v <= 6; ++v) {
            int value = bsat_value(s, v);
            assert(value == v || value == -v);
            if (value > 0) model |= 1u << (v - 1);
        }
        assert(allowed & (UINT64_C(1) << model));
    } else {
        for (unsigned i = 0; i < n; ++i)
            if (bsat_failed(s, a[i])) models &= history_literal(a[i]);
        assert(!models);
    }
}

static void mixed_history(const uint8_t *bytes, size_t len, unsigned flags, bool parallel) {
    bsat *s = bsat_create(1, flags);
    assert(s);
    if (parallel) assert(bsat_set_threads(s, 2));
    uint64_t models = UINT64_MAX;
    const uint64_t weights[] = {1, 2, 3, 4, 5};
    for (size_t i = 0; i + 1 < len; i += 2) {
        unsigned op = bytes[i] % (i ? 6 : 3), arg = bytes[i+1];
        int lits[5];
        for (unsigned j = 0; j < 5; ++j) {
            int v = 1 + (int)((j + (i ? arg : 0)) % (i ? 6 : 5));
            lits[j] = (arg >> j) & 1u ? -v : v;
        }
        unsigned bound = op == 0 ? arg & 1u : op == 1 ? 1 + arg % 3 : 4 + arg % 8;
        if (op < 3) {
            if (!op) assert(bsat_add_xor(s, lits, 5, bound));
            else if (op == 1) assert(bsat_add_atmost(s, lits, 5, bound));
            else assert(bsat_add_pb_le(s, lits, weights, 5, bound));
            for (unsigned m = 0; m < 64; ++m) {
                unsigned sum = 0;
                for (unsigned j = 0; j < 5; ++j)
                    if (history_literal(lits[j]) & (UINT64_C(1) << m))
                        sum += op == 2 ? (unsigned)weights[j] : 1;
                if (!op ? (sum & 1u) != bound : sum > bound) models &= ~(UINT64_C(1) << m);
            }
        } else if (op == 3) {
            assert(bsat_add_clause(s, lits, 2));
            models &= history_literal(lits[0]) | history_literal(lits[1]);
        } else if (op == 4) assert(bsat_checkpoint(s));
        if (!i) {
            int sixth[] = {6, -6};
            assert(bsat_add_clause(s, sixth, 2));
        }
        history_query(s, models, lits, 1 + arg % 5);
        history_query(s, models, NULL, 0);
    }
    bsat_destroy(s);
}
#endif
