/* For independent certification, stop at the first check in a single-query
   script and print the ordinary lowering before SAT preprocessing. */
#include "../src/smt/theory.h"
#include <stdlib.h>

static bl_result export_root(bl_context *ctx, bl_expr root) {
    exit(bl_dimacs(ctx, root, stdout) ? EXIT_SUCCESS : EXIT_FAILURE);
}

#define bl_check export_root
#include "../src/smt/main.c"
