/* Test-only instrumentation at the two sides of the SMT-to-SAT bridge.
   Compile solve.c here so we can observe the arguments sent to the real
   backend without depending on platform-specific linker interposition. */
#include "bsat_logic.h"
#include "bsat.h"
#include <errno.h>
#include <stdlib.h>

static bool trace_backend;
static bsat *live;
static size_t accepted;

static void trace_literals(const char *event, bsat *solver, const int *lits, size_t n) {
    int saved = errno;
    if (solver != live || !solver) abort();
    fputs(event, stderr);
    for (size_t i = 0; i < n; ++i) fprintf(stderr, " %d", lits[i]);
    fputc('\n', stderr);
    errno = saved;
}

static bsat *trace_create(uint32_t abi, uint32_t flags) {
    bsat *s = bsat_create(abi, flags);
    if (trace_backend && s) {
        if (live) abort();
        live = s;
        trace_literals("new", s, NULL, 0);
    }
    return s;
}

static void trace_destroy(bsat *s) {
    if (trace_backend && s) {
        trace_literals("drop", s, NULL, 0);
        live = NULL;
    }
    bsat_destroy(s);
}

static int trace_add(bsat *s, const int *lits, size_t n) {
    int ok = bsat_add_clause(s, lits, n);
    if (trace_backend && ok) {
        ++accepted;
        trace_literals("add", s, lits, n);
    }
    return ok;
}

static int trace_batch(bsat *s, int (**rows)[3], size_t n) {
    if (trace_backend) abort(); /* Incremental submissions use individual clauses. */
    return bsat_take_clauses3(s, rows, n);
}

static int trace_solve(bsat *s, const int *lits, size_t n) {
    if (trace_backend) trace_literals("solve", s, lits, n);
    return bsat_solve(s, lits, n);
}

#define bsat_create trace_create
#define bsat_destroy trace_destroy
#define bsat_add_clause trace_add
#define bsat_take_clauses3 trace_batch
#define bsat_solve trace_solve
#include "../src/solve.c"
#undef bsat_create
#undef bsat_destroy
#undef bsat_add_clause
#undef bsat_take_clauses3
#undef bsat_solve

/* The SAT backend may poll more than once. Record the first stop and
   keep returning true without calling back into the logic context. */
typedef struct { size_t after; bool fired; } stop_request;

static int stop_after(void *state) {
    stop_request *request = state;
    if (accepted < request->after) return 0;
    if (!request->fired) fprintf(stderr, "cancel %zu\n", accepted);
    request->fired = true;
    return 1;
}

static bl_result interrupt_extension(bl_context *ctx, bl_expr root, const char *after) {
    char *end;
    errno = 0;
    unsigned long n = strtoul(after, &end, 10);
    if (*after < '0' || *after > '9' || *end || errno || n > SIZE_MAX || !live) {
        bl_fail(ctx, "expected a clause count and a retained solver");
        return BL_ERROR;
    }
    stop_request request = {(size_t)n, false};
    /* Check an actual value from the preceding SAT model. */
    bl_expr input = NULL;
    uint64_t value;
    for (size_t i = 0; i < ctx->count; ++i) {
        if (ctx->terms[i]->op == VAR && bl_value(ctx, ctx->terms[i], &value)) {
            input = ctx->terms[i];
            break;
        }
    }
    if (!input) {
        bl_fail(ctx, "expected a readable model before cancellation");
        return BL_ERROR;
    }
    accepted = 0;
    bl_limits saved = ctx->limits, limits = saved;
    limits.cancel = stop_after;
    limits.state = &request;
    bl_set_limits(ctx, limits);
    bl_result result = bl_check(ctx, root);
    bl_set_limits(ctx, saved);

    value = UINT64_MAX;
    bl_search_stats stats = bl_last_search(ctx);
    /* A stop in translation has no search statistics. A stop inside
       bsat_solve must report that it used the complete extended handle. */
    bool no_search = !stats.cpu_seconds && !stats.conflicts && !stats.decisions &&
                     !stats.propagations && !stats.reused;
    if (!request.fired || result != BL_UNKNOWN || bl_error(ctx) ||
        bl_value(ctx, input, &value) || value != UINT64_MAX ||
        !(ctx->stopped ? no_search : stats.reused)) {
        bl_fail(ctx, "expected cancellation with no readable model");
        return BL_ERROR;
    }
    fputs("unknown\n", stderr);
    return result;
}

static bl_result export_query(bl_context *ctx, bl_expr root) {
    trace_backend = getenv("BSAT_TEST_TRACE_BACKEND") != NULL;
    if (trace_backend) {
        static size_t query;
        const char *after = getenv("BSAT_TEST_CANCEL_AFTER");
        if (++query == 2 && after) return interrupt_extension(ctx, root, after);
    }
    if (trace_backend || getenv("BSAT_TEST_TRACE_REUSE")) {
        bl_result result = bl_check(ctx, root);
        fputs(bl_last_search(ctx).reused ? "reused\n" : "fresh\n", stderr);
        return result;
    }
    /* UNKNOWN separates complete exports and preserves CLI teardown. */
    return bl_dimacs(ctx, root, stdout) ? BL_UNKNOWN : BL_ERROR;
}

#define bl_check export_query
#include "../src/smt/main.c"
