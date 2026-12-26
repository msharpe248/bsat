#ifndef BSAT_DIFFERENCE_H
#define BSAT_DIFFERENCE_H
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>

enum { DL_VERTICES = 257, DL_EDGES = 8192 };

typedef struct {
    unsigned from, to;
    int64_t num, den; /* to - from <= num/den. den positive. */
    bool strict;
} dl_edge;

typedef struct {
    int64_t scale;
    int64_t values[DL_VERTICES];
} dl_model;

typedef enum { DL_UNKNOWN, DL_SAT, DL_UNSAT } dl_result;

/* Vertex zero is the origin. A model is valid only on DL_SAT. */
dl_result dl_solve(bool real, unsigned vertices, const dl_edge *edges,
                   size_t count, dl_model *model);
#endif
