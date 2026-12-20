/*********************************************************************
 * BSAT C Solver - DIMACS I/O Unit Tests
 *
 * Tests for DIMACS parsing, writing, and round-trip conversion.
 *********************************************************************/

#include "../include/dimacs.h"
#include "../include/solver.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>

// Test counter
static int tests_run = 0;
static int tests_passed = 0;

#define TEST(name) \
    do { \
        printf("Testing %s... ", name); \
        tests_run++; \
    } while (0)

#define PASS() \
    do { \
        printf("✅ PASS\n"); \
        tests_passed++; \
    } while (0)

#define FAIL(msg) \
    do { \
        printf("❌ FAIL: %s\n", msg); \
        exit(1); \
    } while (0)

/*********************************************************************
 * Test Cases
 *********************************************************************/

static void compare_input(const char *data, size_t len, DimacsError expected) {
    Solver *a = solver_new(), *b = solver_new();
    if (!a || !b) FAIL("Allocation failure");
    b->opts.fast_input = true;
    FILE *file = tmpfile();
    if (!file || fwrite(data, 1, len, file) != len) FAIL("Temporary input");
    rewind(file);
    DimacsError regular = dimacs_parse_stream_xor(a, file, NULL);
    rewind(file);
    DimacsError fast = dimacs_parse_stream_xor(b, file, NULL);
    fclose(file);
    if (regular != expected || fast != regular || a->num_vars != b->num_vars ||
        a->input_size != b->input_size ||
        (a->input_size && memcmp(a->input, b->input, a->input_size * sizeof(Lit))))
        FAIL("Different DIMACS input streams");
    solver_free(a);
    solver_free(b);
}

static void test_fast_input(void) {
    TEST("buffered DIMACS literals, malformed tokens and refill boundaries");
    const char *valid[] = {
        "c test\np cnf 10 2\n-10 02 +3 0\nc interleaved\n  4\t-6\r\n-0",
        "p cnf 3 2\n00000000000001 2 0 -3 1 0\n",
        "p cnf 4 2\nx 1 -2 3 0\n-4 3 2 0\n",
        "p cnf 3 1\n1 -2 3 0"
    };
    for (unsigned i = 0; i < sizeof valid / sizeof *valid; ++i)
        compare_input(valid[i], strlen(valid[i]), DIMACS_OK);
    const char *bad[] = {
        "p cnf 4 1\n- 2 3 4 1 2 3 4 0\n",
        "p cnf 4 1\n1-2 3 4 2 4 0\n",
        "p cnf 4 1\n2 999999999 0\n",
        "p cnf 4 1\n-12345678912345678912345 0\n",
        "p cnf 4 1\n1 -2 3 4 1 2 3 "
    };
    for (unsigned i = 0; i < sizeof bad / sizeof *bad; ++i)
        compare_input(bad[i], strlen(bad[i]), DIMACS_ERROR_FORMAT);
    const char nul[] = "p cnf 2 1\n1\0 2 1 -2 -1 0\n";
    compare_input(nul, sizeof nul - 1, DIMACS_ERROR_FORMAT);
    char buf[65536 + 128];
    const char *header = "p cnf 123 2\nc";
    for (unsigned k = 0; k < 16; ++k) {
        memset(buf, ' ', sizeof buf);
        memcpy(buf, header, strlen(header));
        size_t off = 65536 - k;
        const char *body = "\n-123 17 0 122 -9 7 11 0\n";
        memcpy(buf + off, body, strlen(body));
        compare_input(buf, off + strlen(body), DIMACS_OK);
    }
    PASS();
}

void test_trivial_sat(void) {
    TEST("trivial_sat.cnf");

    Solver* s = solver_new();
    DimacsError err = dimacs_parse_file(s, "../tests/fixtures/unit/trivial_sat.cnf");

    if (err != DIMACS_OK) {
        FAIL("Failed to parse file");
    }

    // Note: Clause counts may change due to BCE preprocessing
    // Focus on correctness of SAT/UNSAT result

    lbool result = solver_solve(s);
    if (result != TRUE) {
        FAIL("Expected SAT");
    }

    solver_free(s);
    PASS();
}

void test_trivial_unsat(void) {
    TEST("trivial_unsat.cnf");

    Solver* s = solver_new();
    DimacsError err = dimacs_parse_file(s, "../tests/fixtures/unit/trivial_unsat.cnf");

    if (err != DIMACS_OK) {
        FAIL("Failed to parse file");
    }

    lbool result = solver_solve(s);
    if (result != FALSE) {
        FAIL("Expected UNSAT");
    }

    solver_free(s);
    PASS();
}

void test_empty(void) {
    TEST("empty.cnf");

    Solver* s = solver_new();
    DimacsError err = dimacs_parse_file(s, "../tests/fixtures/unit/empty.cnf");

    if (err != DIMACS_OK) {
        FAIL("Failed to parse file");
    }

    lbool result = solver_solve(s);
    if (result != TRUE) {
        FAIL("Empty CNF should be SAT");
    }

    solver_free(s);
    PASS();
}

void test_parse_with_comments(void) {
    TEST("Parse with comments");

    const char* dimacs_str =
        "c This is a comment\n"
        "c Another comment\n"
        "p cnf 2 1\n"
        "c Comment between clauses\n"
        "1 2 0\n";

    Solver* s = solver_new();
    DimacsError err = dimacs_parse_string(s, dimacs_str);

    if (err != DIMACS_OK) {
        FAIL("Failed to parse string with comments");
    }

    if (s->num_vars != 2 || s->num_clauses != 1) {
        FAIL("Incorrect parsing with comments");
    }

    solver_free(s);
    PASS();
}

void test_parse_unit_clauses(void) {
    TEST("Parse unit clauses");

    const char* dimacs_str =
        "p cnf 2 2\n"
        "1 0\n"
        "-2 0\n";

    Solver* s = solver_new();
    DimacsError err = dimacs_parse_string(s, dimacs_str);

    if (err != DIMACS_OK) {
        FAIL("Failed to parse unit clauses");
    }

    lbool result = solver_solve(s);
    if (result != TRUE) {
        FAIL("Unit clauses should be satisfiable");
    }

    solver_free(s);
    PASS();
}

void test_parse_empty_lines(void) {
    TEST("Parse with empty lines");

    const char* dimacs_str =
        "p cnf 2 1\n"
        "\n"
        "1 2 0\n"
        "\n";

    Solver* s = solver_new();
    DimacsError err = dimacs_parse_string(s, dimacs_str);

    if (err != DIMACS_OK) {
        FAIL("Failed to parse with empty lines");
    }

    // Just verify it parses and solves correctly
    lbool result = solver_solve(s);
    if (result != TRUE) {
        FAIL("Should be SAT");
    }

    solver_free(s);
    PASS();
}

void test_malformed_input(void) {
    TEST("Malformed input error handling");

    Solver* s = solver_new();
    if (dimacs_parse_string(s, "p cnf 1 1\n1") != DIMACS_ERROR_FORMAT)
        FAIL("Unterminated clause must be rejected");
    solver_free(s);
    PASS();
}

void test_unit_propagation(void) {
    TEST("unit_propagation.cnf");

    Solver* s = solver_new();
    DimacsError err = dimacs_parse_file(s, "../tests/fixtures/unit/unit_propagation.cnf");

    if (err != DIMACS_OK) {
        FAIL("Failed to parse file");
    }

    lbool result = solver_solve(s);
    if (result != FALSE) {
        FAIL("Expected UNSAT (conflict after unit propagation)");
    }

    solver_free(s);
    PASS();
}

void test_simple_sat_3(void) {
    TEST("simple_sat_3.cnf");

    Solver* s = solver_new();
    DimacsError err = dimacs_parse_file(s, "../tests/fixtures/unit/simple_sat_3.cnf");

    if (err != DIMACS_OK) {
        FAIL("Failed to parse file");
    }

    lbool result = solver_solve(s);
    if (result != TRUE) {
        FAIL("Expected SAT");
    }

    solver_free(s);
    PASS();
}

void test_simple_unsat_3(void) {
    TEST("simple_unsat_3.cnf");

    Solver* s = solver_new();
    DimacsError err = dimacs_parse_file(s, "../tests/fixtures/unit/simple_unsat_3.cnf");

    if (err != DIMACS_OK) {
        FAIL("Failed to parse file");
    }

    lbool result = solver_solve(s);
    if (result != FALSE) {
        FAIL("Expected UNSAT");
    }

    solver_free(s);
    PASS();
}

void test_horn_sat(void) {
    TEST("horn_sat.cnf");

    Solver* s = solver_new();
    DimacsError err = dimacs_parse_file(s, "../tests/fixtures/unit/horn_sat.cnf");

    if (err != DIMACS_OK) {
        FAIL("Failed to parse file");
    }

    lbool result = solver_solve(s);
    if (result != TRUE) {
        FAIL("Expected SAT");
    }

    solver_free(s);
    PASS();
}

void test_horn_unsat(void) {
    TEST("horn_unsat.cnf");

    Solver* s = solver_new();
    DimacsError err = dimacs_parse_file(s, "../tests/fixtures/unit/horn_unsat.cnf");

    if (err != DIMACS_OK) {
        FAIL("Failed to parse file");
    }

    lbool result = solver_solve(s);
    if (result != FALSE) {
        FAIL("Expected UNSAT");
    }

    solver_free(s);
    PASS();
}

/*********************************************************************
 * Main Test Runner
 *********************************************************************/

int main(void) {
    printf("========================================\n");
    printf("BSAT DIMACS I/O Unit Tests\n");
    printf("========================================\n\n");

    // Parsing tests
    test_fast_input();
    test_trivial_sat();
    test_trivial_unsat();
    test_empty();
    test_parse_with_comments();
    test_parse_unit_clauses();
    test_parse_empty_lines();
    test_malformed_input();

    // Fixture tests
    test_unit_propagation();
    test_simple_sat_3();
    test_simple_unsat_3();
    test_horn_sat();
    test_horn_unsat();

    printf("\n========================================\n");
    printf("Results: %d/%d tests passed\n", tests_passed, tests_run);
    printf("========================================\n");

    return (tests_passed == tests_run) ? 0 : 1;
}
