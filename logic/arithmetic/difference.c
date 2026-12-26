#include "difference.h"

static int64_t gcd(int64_t a, int64_t b) {
    while (b) {
        int64_t r = a % b;
        a = b;
        b = r;
    }
    return a;
}

dl_result dl_solve(bool real, unsigned vertices, const dl_edge *edges,
                   size_t count, dl_model *model) {
    if (!vertices || vertices > DL_VERTICES || count > DL_EDGES ||
        !model || (count && !edges)) return DL_UNKNOWN;
    /* Convert rational constants to integer ticks. After clearing
       denominators a positive cycle weighs at least one. A simple cycle
       visits at most vertices edges, so subdividing each tick into
       vertices+1 parts lets us subtract one part per strict edge.
       A zero cycle with a strict edge then becomes negative. */
    int64_t scale = real ? (int64_t)vertices + 1 : 1;
    int64_t common = 1, weight[DL_EDGES];
    for (size_t i = 0; i < count; ++i) {
        const dl_edge e = edges[i];
        if (e.from >= vertices || e.to >= vertices || e.den <= 0 ||
            (!real && e.den != 1)) return DL_UNKNOWN;
        if (__builtin_mul_overflow(common / gcd(common, e.den), e.den, &common))
            return DL_UNKNOWN;
    }
    if (__builtin_mul_overflow(scale, common, &scale)) return DL_UNKNOWN;
    for (size_t i = 0; i < count; ++i) {
        const dl_edge e = edges[i];
        if (__builtin_mul_overflow(e.num, scale / e.den, &weight[i]) ||
            (e.strict && __builtin_sub_overflow(weight[i], 1, &weight[i])))
            return DL_UNKNOWN;
    }
    /* Starting every potential at zero reaches disconnected components. */
    int64_t dist[DL_VERTICES] = {0};
    for (unsigned pass = 0; pass < vertices; ++pass) {
        bool changed = false;
        for (size_t i = 0; i < count; ++i) {
            const dl_edge e = edges[i];
            int64_t bound;
            if (__builtin_add_overflow(dist[e.from], weight[i], &bound))
                return DL_UNKNOWN;
            if (dist[e.to] > bound) {
                dist[e.to] = bound;
                changed = true;
            }
        }
        if (changed) continue;
        model->scale = scale;
        for (unsigned i = 0; i < vertices; ++i)
            if (__builtin_sub_overflow(dist[i], dist[0], &model->values[i]))
                return DL_UNKNOWN;
        return DL_SAT;
    }
    return DL_UNSAT;
}
