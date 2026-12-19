#ifndef BSAT_ADVICE_H
#define BSAT_ADVICE_H

#include "profiles.h"

enum { PREFIX_CLAUSES = 128, PREFIX_FEATURES = 12, ACTIONS = CONTINUE_LEARNED - 1 };
const char *continuation_name(Continuation action);
Continuation continuation_find(const char *name);
Continuation ai_choose_continuation(const float x[PREFIX_FEATURES], unsigned excluded,
                                    float scores[ACTIONS]);
bool ai_in_range(const float x[PREFIX_FEATURES]);
void ai_continue(Solver *s);
enum { HORIZON_FIRST = 1024, HORIZON_SPAN = 8192, HORIZON_FEATURES = 18 };
void ai_horizon(Solver *s);
bool ai_stall_scores(const float features[26], float scores[4]);
void ai_partial(Solver *s);
float ai_walk_score(WalkPolicy policy, const float features[6]);
float ai_partial_score(const float x[8]);

Profile ai_diverse(const Solver *s, const float *x, bool rules, float scores[4]);
Profile ai_runtime(const Solver *s);
Profile ai_route(const Solver *s, bool rules, float logits[4]);
Profile ai_select(Profile policy, const float *x, float scores[PROFILE_COUNT]);
void backbone_guide(Solver *s);
void ai_guide(Solver *s);
void general_guide(Solver *s);
float general_rank(Solver *s, CRef cr, float activity);
float ai_rank(unsigned width, unsigned lbd, float activity);
float ai_reuse(unsigned width, unsigned lbd, float activity, unsigned used);
bool ai_burst(Solver *s);
void solver_seed_priority(Solver *s, Var v, float priority);

#endif
