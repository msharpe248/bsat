#include "advice.h"
#include <math.h>
#include <assert.h>

static void check(WalkPolicy policy) {
    /* Each polarity pattern forbids exactly one of eight assignments. */
    unsigned repairs = 0;
    for (unsigned mask = 1; mask <= 255; ++mask) {
        SolverOpts o = default_opts();
        o.seed = mask;
        o.witness = true;
        o.walk_policy = policy;
        Solver *s = solver_new_with_opts(&o);
        assert(s);
        for (Var v = 1; v <= 3; ++v) assert(solver_new_var(s));
        for (unsigned i = 0; i < 8; ++i) {
            if (!(mask & (1u << i))) continue;
            Lit c[] = {mkLit(1, !!(i&1)), mkLit(2, !!(i&2)), mkLit(3, !!(i&4))};
            assert(solver_add_clause(s, c, 3));
        }
        assert(solver_solve(s) == (mask == 255 ? FALSE : TRUE));
        if (mask < 255) assert(solver_check_model(s));
        else assert(!s->stats.witness_found);
        repairs += s->stats.witness_found && s->stats.witness_moves;
        solver_free(s);
    }
    assert(repairs);
}

int main(void) {
    const float x[6] = {1, .25f, .125f, .25f, .5625f, .375f};
    assert(fabsf(ai_walk_score(WALK_SIGN, x) + 5.6706028f) < .00001f);
    check(WALK_BASE);
    check(WALK_SIGN);
    assert(fabsf(ai_walk_score(WALK_FUTURE, x) - 5.9308276f) < .00001f);
    check(WALK_FUTURE);
    check(WALK_VECTOR);
    check(WALK_TABLE);
    check(WALK_SHORT);
    assert(ai_walk_score(WALK_EVOLVED, x) == 1);
    check(WALK_EVOLVED);
    const float state[] = {.1875f, .1875f, 0, 0, 0, 1};
    assert(fabsf(ai_walk_score(WALK_PROGRESS, state) - 7.50764f) < .00001f);
    check(WALK_PROGRESS);
    check(WALK_PATIENCE);
    return 0;
}
