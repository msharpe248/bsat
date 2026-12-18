#ifndef BSAT_ADVICE_H
#define BSAT_ADVICE_H

#include "profiles.h"

Profile ai_select(const float *x, float scores[PROFILE_COUNT]);
void ai_guide(Solver *s);
float ai_rank(unsigned width, unsigned lbd, float activity);
bool ai_burst(Solver *s);
void solver_seed_priority(Solver *s, Var v, float priority);

#endif
