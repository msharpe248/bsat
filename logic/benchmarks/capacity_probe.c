/* Private Linux measurement build. Never linked into the public library. */
#include "bsat.c"
#include <errno.h>
#include <inttypes.h>
#include <unistd.h>

void trace_capacity(const bsat *s, const char *phase, size_t sent, size_t buffer) {
    if (!getenv("BSAT_MEASURE_CAPACITY")) return;
    int saved = errno;
    SolverMemory m = solver_memory(s->core);
    fprintf(stderr, "capacity %s %zu %zu %d %" PRIu64 " %" PRIu64 " %" PRIu64
            " %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 "\n",
            phase, sent, buffer, m.complete, m.arena, m.watches, m.input, m.variables,
            m.references, m.elimination, m.local_search, m.other, m.total);
    errno = saved;
}

/* Report the requested size of a failed allocation. A realloc request
   includes the old allocation, so this is not an estimate of extra space. */
void *__real_malloc(size_t);
void *__real_calloc(size_t, size_t);
void *__real_realloc(void *, size_t);

static void *record(void *p, const char *kind, size_t bytes) {
    if (!p && bytes && getenv("BSAT_MEASURE_CAPACITY")) {
        int saved = errno;
        fprintf(stderr, "failed %s %zu\n", kind, bytes);
        errno = saved;
    }
    return p;
}

void *__wrap_malloc(size_t n) { return record(__real_malloc(n), "malloc", n); }
void *__wrap_calloc(size_t n, size_t b) { return record(__real_calloc(n, b), "calloc", n*b); }
void *__wrap_realloc(void *p, size_t n) { return record(__real_realloc(p, n), "realloc", n); }
