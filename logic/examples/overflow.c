#include "bsat_logic.h"
#include <inttypes.h>
#include <string.h>

int main(int argc, char **argv) {
    if (argc > 2 || (argc == 2 && strcmp(argv[1], "--dimacs"))) {
        fprintf(stderr, "usage: %s [--dimacs]\n", argv[0]);
        return 2;
    }
    bl_context *ctx = bl_create();
    bl_expr x = bl_bv_var(ctx, "x", 8);
    bl_expr next = bl_bvadd(ctx, x, bl_bv(ctx, 8, 1));
    bl_expr wraps = bl_bvult(ctx, next, x);
    int result = 1;

    if (argc == 2) {
        if (!bl_dimacs(ctx, wraps, stdout)) goto done;
    } else {
        uint64_t input, output;
        if (bl_check(ctx, wraps) != BL_SAT || !bl_value(ctx, x, &input) ||
            !bl_value(ctx, next, &output) || input != 255 || output != 0) goto done;
        printf("sat   x = %" PRIu64 ", x + 1 = %" PRIu64 "\n", input, output);

        /* Could any other input wrap? Each check takes the entire query. */
        bl_expr maximum = bl_eq(ctx, x, bl_bv(ctx, 8, 255));
        bl_expr another = bl_and(ctx, wraps, bl_not(ctx, maximum));
        if (bl_check(ctx, another) != BL_UNSAT) goto done;
        puts("unsat when x != 255");
    }
    result = 0;
done:
    if (result) fprintf(stderr, "%s\n", bl_error(ctx) ? bl_error(ctx) : "unexpected result");
    bl_destroy(ctx);
    return result;
}
