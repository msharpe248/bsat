#include "../include/advice.h"

#include <assert.h>
#include <math.h>

int main(void) {
    /* Independent float32 projections of the saved PyTorch checkpoints. */
    const float x[] = {.160943791f, .160943791f, .173286796f, 0, .25f, .75f, 0,
                       .636363626f, .5f, .21690537f};
    const float expected[] = {.58514750f, -.42182809f, -.05637369f, .26306033f, .29337499f};
    float scores[PROFILE_COUNT];
    assert(ai_select(TIMED, x, scores) == PROFILE_DEFAULT);
    for (unsigned i = 0; i < PROFILE_COUNT; ++i)
        assert(fabsf(scores[i] - expected[i]) < 1e-5f);
    float scaled_input[FEATURE_COUNT];
    for (unsigned i = 0; i < FEATURE_COUNT; ++i) scaled_input[i] = (i+1)/16.f;
    const float scaled[] = {.27045047f, -.14884758f, -.41471791f, .69626892f, 1.62551022f};
    assert(ai_select(SCALED, scaled_input, scores) == RANDOM_CNF);
    for (unsigned i = 0; i < PROFILE_COUNT; ++i)
        assert(fabsf(scores[i] - scaled[i]) < 1e-5f);
    assert(fabsf(ai_reuse(14, 8, 2.3f, 0) + 2.55641699f) < 1e-5f);
    assert(fabsf(ai_reuse(6, 4, 52, 1) + .32523176f) < 1e-5f);
    assert(fabsf(ai_reuse(18, 8, 0, 0) + 2.72872305f) < 1e-5f);
    const float race[] = {1.02879488f, 1.45089996f, -2.66810155f, 2.80196857f, -.99291170f};
    assert(ai_select(RACE, scaled_input, scores) == SCHEDULING);
    for (unsigned i = 0; i < PROFILE_COUNT; ++i)
        assert(fabsf(scores[i] - race[i]) < 1e-5f);
    const float partial[] = {1, 0, 0, .875f, .25993019f, 0, .17084283f, .0078125f};
    assert(fabsf(ai_partial_score(partial) - 1.9056704f) < 1e-5f);
    float prefix[PREFIX_FEATURES], actions[ACTIONS];
    for (unsigned i = 0; i < PREFIX_FEATURES; ++i) prefix[i] = (i+1)/16.f;
    const float reference[] = {-.34353399f, .42812827f, .03426675f, .33751693f, -.49500218f};
    assert(ai_choose_continuation(prefix, 0, actions) == CONTINUE_VSIDS);
    for (unsigned i = 0; i < ACTIONS; ++i)
        assert(fabsf(actions[i] - reference[i]) < 1e-5f);
    assert(ai_choose_continuation(prefix, 1u << CONTINUE_VSIDS, actions) == CONTINUE_BURSTS);
    assert(ai_choose_continuation(prefix, ~0u, actions) == CONTINUE_KEEP);
    float typical[PREFIX_FEATURES] = {.6f, .7f, .2f, .5f, .6f, .4f, .1f, .01f, .3f, .4f, .8f, .3f};
    assert(ai_in_range(typical));
    typical[0] = 1.2f;
    assert(!ai_in_range(typical));
    typical[0] = NAN;
    assert(!ai_in_range(typical));
    prefix[0] = NAN;
    assert(ai_choose_continuation(prefix, 0, actions) == CONTINUE_KEEP);
    return 0;
}
