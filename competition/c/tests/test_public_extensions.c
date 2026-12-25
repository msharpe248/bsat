/*********************************************************************
 * Unit Tests for Extended Public ABI (bsat.h):
 *   freeze/melt, threads, proof/lrat, add_xor/atmost/pb_le,
 *   backbone, and MUS
 *********************************************************************/

#include "../include/bsat.h"
#include "../include/lrat.h"
#include <assert.h>
#include <limits.h>
#include "mixed_history.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

/* Exercise both sides of the short-clause buffer limit, including a
   remapped suffix after the XOR encoder introduces private variables. */
static void test_clause_storage(void) {
    for (int n = 15; n <= 17; ++n) {
        bsat *s = bsat_create(BSAT_ABI_VERSION, BSAT_REUSE_LEARNTS);
        int parity[] = {1, 2, 3, 4}, clause[17];
        assert(s && bsat_add_xor(s, parity, 4, 1));
        for (int i = 0; i < n; ++i) clause[i] = 5 + i;
        assert(bsat_add_clause(s, clause, n));
        for (int i = 0; i < n; ++i) clause[i] = -clause[i];
        assert(bsat_solve(s, clause, n) == BSAT_UNSAT);
        assert(bsat_solve(s, clause, n - 1) == BSAT_SAT);
        assert(bsat_value(s, n + 4) == n + 4);
        assert(bsat_add_clause(s, NULL, 0));
        assert(bsat_solve(s, NULL, 0) == BSAT_UNSAT && !bsat_error(s));
        bsat_destroy(s);
    }
    for (int n = 16; n <= 17; ++n) {
        int bad[17] = {0};
        for (int i = 0; i < n - 1; ++i) bad[i] = i + 1;
        bad[n - 1] = n == 16 ? INT_MIN : 0;
        bsat *s = bsat_create(BSAT_ABI_VERSION, 0);
        assert(s && !bsat_add_clause(s, bad, n) && bsat_error(s));
        bsat_destroy(s);
    }
}

static void test_freeze_and_threads(void) {
    bsat *s = bsat_create(BSAT_ABI_VERSION, 0);
    assert(s);
    assert(bsat_set_threads(s, 4) == 1);
    assert(bsat_set_threads(s, 0) == 0);
    assert(bsat_freeze(s, 1) == 1);
    assert(bsat_is_frozen(s, 1) == 1);
    assert(bsat_is_frozen(s, -1) == 1);
    assert(bsat_melt(s, 1) == 1);
    assert(bsat_is_frozen(s, 1) == 0);
    assert(bsat_freeze(s, 2) == 1);

    int c1[] = {1, 2}, c2[] = {-1, 3}, c3[] = {-2, 3};
    assert(bsat_add_clause(s, c1, 2) == 1);
    assert(bsat_add_clause(s, c2, 2) == 1);
    assert(bsat_add_clause(s, c3, 2) == 1);
    assert(bsat_solve(s, NULL, 0) == BSAT_SAT);
    assert(bsat_value(s, 3) == 3);
    assert(bsat_freeze(s, 3) && bsat_value(s, 3) == 3);
    assert(bsat_freeze(s, 4) && !bsat_value(s, 3));
    assert(bsat_solve(s, NULL, 0) == BSAT_SAT && bsat_value(s, 3) == 3);
    bsat_destroy(s);
}

static void test_xor_atmost_pb_via_public_api(void) {
    /* XOR UNSAT via bsat_add_xor */
    {
        bsat *s = bsat_create(BSAT_ABI_VERSION, 0);
        int x1[] = {1, 2, 3}, x2[] = {1, 2}, x3[] = {3};
        assert(bsat_add_xor(s, x1, 3, 1) == 1);
        assert(bsat_add_xor(s, x2, 2, 1) == 1);
        assert(bsat_add_xor(s, x3, 1, 1) == 1);
        assert(bsat_solve(s, NULL, 0) == BSAT_UNSAT);
        bsat_destroy(s);
    }

    /* AtMost-2 + force 3 true -> UNSAT; AtMost-2 + force 2 true -> SAT */
    {
        bsat *s = bsat_create(BSAT_ABI_VERSION, BSAT_REUSE_LEARNTS);
        int lits[] = {1, 2, 3, 4};
        assert(bsat_add_atmost(s, lits, 4, 2) == 1);
        int a_sat[] = {1, 2};
        int a_unsat[] = {1, 2, 3};
        assert(bsat_solve(s, a_sat, 2) == BSAT_SAT);
        assert(bsat_value(s, 3) == -3 && bsat_value(s, 4) == -4);
        assert(bsat_solve(s, a_unsat, 3) == BSAT_UNSAT);
        bsat_destroy(s);
    }

    /* Weighted PB: 3*x1 + 5*x2 + 2*x3 <= 6 with x1=1, x2=1 -> UNSAT; x1=1, x3=1 -> SAT */
    {
        bsat *s = bsat_create(BSAT_ABI_VERSION, BSAT_REUSE_LEARNTS);
        int lits[] = {1, 2, 3};
        uint64_t w[] = {3, 5, 2};
        assert(bsat_add_pb_le(s, lits, w, 3, 6) == 1);
        int a1[] = {1, 2};
        int a2[] = {1, 3};
        assert(bsat_solve(s, a1, 2) == BSAT_UNSAT);
        assert(bsat_solve(s, a2, 2) == BSAT_SAT);
        assert(bsat_value(s, 2) == -2);
        bsat_destroy(s);
    }
}

static void test_backbone_and_mus_via_public_api(void) {
    /* Backbone: x1 & (~x1 | x2) & (x3 | x4) => backbone = {1, 2} */
    {
        bsat *s = bsat_create(BSAT_ABI_VERSION, 0);
        int c1[] = {1}, c2[] = {-1, 2}, c3[] = {3, 4};
        assert(bsat_add_clause(s, c1, 1) == 1);
        assert(bsat_add_clause(s, c2, 2) == 1);
        assert(bsat_add_clause(s, c3, 2) == 1);
        int bb[8]; size_t cnt = 0;
        assert(bsat_backbone(s, bb, 8, &cnt) == BSAT_SAT);
        assert(cnt == 2 && bb[0] == 1 && bb[1] == 2);
        bsat_destroy(s);
    }

    /* MUS: clauses {0: (1), 1: (-1|2), 2: (-2), 3: (3|4)} => MUS = {0, 1, 2} */
    {
        bsat *s = bsat_create(BSAT_ABI_VERSION, 0);
        int c0[] = {1}, c1[] = {-1, 2}, c2[] = {-2}, c3[] = {3, 4};
        assert(bsat_add_clause(s, c0, 1) == 1);
        assert(bsat_add_clause(s, c1, 2) == 1);
        assert(bsat_add_clause(s, c2, 1) == 1);
        assert(bsat_add_clause(s, c3, 2) == 1);
        uint32_t mus[8]; size_t cnt = 0;
        assert(bsat_mus(s, mus, 8, &cnt) == BSAT_UNSAT);
        assert(cnt == 3 && mus[0] == 0 && mus[1] == 1 && mus[2] == 2);
        bsat_destroy(s);
    }
}

static void test_lrat_via_public_api(void) {
    char cnf_path[128], lrat_path[128];
    snprintf(cnf_path, sizeof cnf_path, "/tmp/bsat_pub_lrat_%d.cnf", (int)getpid());
    snprintf(lrat_path, sizeof lrat_path, "/tmp/bsat_pub_lrat_%d.blrat", (int)getpid());

    FILE *f = fopen(cnf_path, "w");
    assert(f);
    fputs("p cnf 3 5\n1 2 0\n-1 2 0\n1 -2 0\n-1 -2 3 0\n-3 0\n", f);
    fclose(f);

    for (int batch = 0; batch <= 2; ++batch) {
        bsat *s = bsat_create(BSAT_ABI_VERSION, 0);
        assert(s);
        assert(bsat_set_lrat(s, lrat_path, 1) == 1);
        if (batch) {
            const int rows[][3] = {{1, 2}, {-1, 2}, {1, -2}, {-1, -2, 3}, {-3}};
            if (batch == 1) assert(bsat_load_clauses3(s, rows, 5));
            else {
                int (*buffer)[3] = malloc(sizeof rows);
                assert(buffer);
                memcpy(buffer, rows, sizeof rows);
                assert(bsat_take_clauses3(s, &buffer, 5) && !buffer);
            }
        } else {
            int c0[] = {1, 2}, c1[] = {-1, 2}, c2[] = {1, -2}, c3[] = {-1, -2, 3}, c4[] = {-3};
            assert(bsat_add_clause(s, c0, 2) == 1);
            assert(bsat_add_clause(s, c1, 2) == 1);
            assert(bsat_add_clause(s, c2, 2) == 1);
            assert(bsat_add_clause(s, c3, 3) == 1);
            assert(bsat_add_clause(s, c4, 1) == 1);
        }
        assert(bsat_solve(s, NULL, 0) == BSAT_UNSAT);
        assert(lrat_verify_file(cnf_path, lrat_path, true));
        assert(bsat_solve(s, NULL, 0) == BSAT_UNSAT);
        bsat_destroy(s);

        assert(lrat_verify_file(cnf_path, lrat_path, true));
        assert(!unlink(lrat_path));
    }
    unlink(cnf_path);
}

static int stop_requested(void *state) { return *(int *)state; }

static void test_parallel_history(void) {
    for (unsigned flags = 0; flags <= BSAT_REUSE_LEARNTS; ++flags) {
        bsat *s = bsat_create(1, flags);
        int x = 1, nx = -1, y = 2;
        assert(s && bsat_set_threads(s, 2));
        assert(bsat_add_clause(s, &x, 1));
        assert(bsat_solve(s, &nx, 1) == BSAT_UNSAT && bsat_failed(s, nx));
        assert(bsat_solve(s, NULL, 0) == BSAT_SAT && bsat_value(s, x) == x);
        assert(!bsat_failed(s, nx));
        assert(bsat_add_clause(s, &y, 1));
        int cancel = 1;
        bsat_set_terminate(s, &cancel, stop_requested);
        assert(bsat_solve(s, NULL, 0) == BSAT_UNKNOWN && !bsat_error(s));
        cancel = 0;
        assert(bsat_solve(s, NULL, 0) == BSAT_SAT && bsat_value(s, y) == y);
        bsat_stats_v1 stats;
        assert(bsat_get_stats(s, &stats, sizeof stats) && stats.propagations > 0);
        assert(bsat_add_clause(s, &nx, 1));
        assert(bsat_solve(s, NULL, 0) == BSAT_UNSAT);
        bsat_destroy(s);
    }
}

static void test_private_variables(void) {
    for (unsigned flags = 0; flags < 4; ++flags) {
        bsat *s = bsat_create(1, flags);
        int vars[] = {1,2,3,4,5}, units[] = {-1,-2,-3,4,-5,6};
        assert(s && bsat_add_xor(s, vars, 5, 1));
        for (unsigned i = 0; i < 6; ++i) assert(bsat_add_clause(s, units+i, 1));
        assert(bsat_solve(s, NULL, 0) == BSAT_SAT);
        assert(bsat_value(s, 6) == 6 && !bsat_value(s, 7));
        int opposite = -6;
        assert(bsat_solve(s, &opposite, 1) == BSAT_UNSAT && bsat_failed(s, opposite));
        assert(bsat_checkpoint(s));
        assert(bsat_add_atmost(s, vars, 5, 2));
        assert(bsat_freeze(s, 7) && bsat_is_frozen(s, -7) && bsat_melt(s, 7));
        uint64_t weights[] = {3,5,2,1,4};
        assert(bsat_add_pb_le(s, vars, weights, 5, 6));
        int later[] = {-7,8};
        assert(bsat_add_clause(s, later, 1) && bsat_add_clause(s, later+1, 1));
        assert(bsat_solve(s, NULL, 0) == BSAT_SAT);
        assert(bsat_value(s, 7) == -7 && bsat_value(s, 8) == 8);
        int bb[8]; size_t n = 0;
        assert(bsat_backbone(s, bb, 8, &n) == BSAT_SAT && n == 8);
        for (unsigned i = 0; i < 8; ++i) assert(bb[i] == (i < 6 ? units[i] : later[i-6]));
        bsat_destroy(s);
    }
}

static void test_initial_batch(void) {
    const int rows[][3] = {{1, 2, 3}, {-1, 4}, {-2, 5}, {-3, 6}, {2, -2}, {5, 6, 5}};
    const unsigned modes[] = {0, BSAT_REUSE_LEARNTS, BSAT_REUSE_LEARNTS | BSAT_CERTIFICATES};
    for (unsigned i = 0; i < 3; ++i) {
        bsat *s = bsat_create(BSAT_ABI_VERSION, modes[i]);
        assert(s && bsat_load_clauses3(s, NULL, 0));
        assert(bsat_checkpoint(s));
        assert(bsat_load_clauses3(s, rows, 6));
        /* Exercise watch movement and repeated solves against a truth table. */
        for (unsigned mask = 0; mask < 64; ++mask) {
            int a[6];
            for (int v = 1; v <= 6; ++v) a[v-1] = (mask & (1u << (v-1))) ? v : -v;
            int sat = 1;
            for (int j = 0; j < 6; ++j) {
                int holds = 0;
                for (int k = 0; k < 3 && rows[j][k]; ++k) {
                    int lit = rows[j][k];
                    holds |= a[abs(lit)-1] == lit;
                }
                sat &= holds;
            }
            assert(bsat_solve(s, a, 6) == (sat ? BSAT_SAT : BSAT_UNSAT));
            if (sat) for (int v = 1; v <= 6; ++v) assert(bsat_value(s, v) == a[v-1]);
        }
        assert(!bsat_load_clauses3(s, rows, 6) && !bsat_error(s) && bsat_value(s, 6) == 6);
        int extra[] = {-6, 200}, force[] = {6, -200};
        assert(bsat_add_clause(s, extra, 2));
        assert(bsat_solve(s, force, 2) == BSAT_UNSAT);
        assert(bsat_checkpoint(s) && bsat_solve(s, force, 1) == BSAT_SAT);
        assert(bsat_value(s, 200) == 200);
        bsat_destroy(s);
    }

    const int contradiction[][3] = {{1}, {-1, 2, 3}, {0}, {4, 5}};
    bsat *s = bsat_create(BSAT_ABI_VERSION, 0);
    assert(s && bsat_load_clauses3(s, contradiction, 4));
    assert(bsat_solve(s, NULL, 0) == BSAT_UNSAT && !bsat_error(s));
    bsat_destroy(s);
    const int bad[][3] = {{0, 2}, {1, 0, 2}, {1, 2}, {INT_MIN}};
    for (int j = 0; j < 4; ++j) {
        s = bsat_create(BSAT_ABI_VERSION, 0);
        assert(s && !bsat_load_clauses3(s, j == 3 ? NULL : bad + j, j == 2 ? 2 : 1));
        assert(bsat_error(s) && bsat_solve(s, NULL, 0) == BSAT_UNKNOWN);
        bsat_destroy(s);
    }
    s = bsat_create(BSAT_ABI_VERSION, 0);
    assert(s && bsat_set_service_limits(s, 0, 1));
    assert(!bsat_load_clauses3(s, rows, 6) && bsat_error(s));
    assert(bsat_service_limit_hit(s) == BSAT_SERVICE_CAPACITY);
    bsat_destroy(s);
}

int main(void) {
    test_initial_batch();
    const unsigned flags[] = {0, 1, 2, 3, 6, 7};
    const unsigned policy[] = {0, BSAT_NO_SHRINK, BSAT_VSIDS, BSAT_NO_SHRINK | BSAT_VSIDS};
    for (unsigned i = 0; i < 4; ++i) {
        assert(!bsat_create(1, policy[i] | BSAT_CERTIFIED_PROBING));
        assert(!bsat_create(1, policy[i] | BSAT_CERTIFIED_PROBING | BSAT_REUSE_LEARNTS));
        assert(!bsat_create(1, policy[i] | 32u));
    }
    uint32_t seed = 20260906;
    for (unsigned i = 0; i < 96; ++i) {
        uint8_t bytes[16];
        for (size_t j = 0; j < sizeof bytes; ++j) {
            seed = seed * 1664525u + 1013904223u;
            bytes[j] = (uint8_t)(seed >> 24);
        }
        for (unsigned j = 0; j < 4; ++j)
            mixed_history(bytes, sizeof bytes, flags[i % 6] | policy[j], i % 12 < 2);
    }
    test_parallel_history();
    test_clause_storage();
    test_private_variables();
    test_freeze_and_threads();
    test_xor_atmost_pb_via_public_api();
    test_backbone_and_mus_via_public_api();
    test_lrat_via_public_api();
    puts("PASS: Extended public ABI (freeze/melt, threads, XOR/PB, backbone, MUS, native LRAT)");
    return 0;
}
