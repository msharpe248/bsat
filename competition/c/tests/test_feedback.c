#include "../include/advice.h"

#include <assert.h>
#include <math.h>

int main(void) {
    /* Independent float32 projections of the two saved PyTorch checkpoints. */
    const float x[] = {.160943791f, .160943791f, .173286796f, 0, .25f, .75f, 0,
                       .636363626f, .5f, .21690537f};
    const float expected[] = {.58514750f, -.42182809f, -.05637369f, .26306033f, .29337499f};
    float scores[PROFILE_COUNT];
    assert(ai_select(TIMED, x, scores) == PROFILE_DEFAULT);
    for (unsigned i = 0; i < PROFILE_COUNT; ++i)
        assert(fabsf(scores[i] - expected[i]) < 1e-5f);
    assert(fabsf(ai_reuse(14, 8, 2.3f, 0) + 2.55641699f) < 1e-5f);
    assert(fabsf(ai_reuse(6, 4, 52, 1) + .32523176f) < 1e-5f);
    assert(fabsf(ai_reuse(18, 8, 0, 0) + 2.72872305f) < 1e-5f);
    return 0;
}
