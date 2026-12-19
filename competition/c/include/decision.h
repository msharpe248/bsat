#ifndef BSAT_DECISION_H
#define BSAT_DECISION_H

#include "profiles.h"

enum { DECISION_INPUTS = 16, DECISION_STRIDE = 256, DECISION_LIMIT = 8 };
typedef enum { KEEP_PICK, CHANGE_VAR, FLIP_SIGN, ROOT_RESTART } DecisionAction;

typedef struct {
    Var first, alternate;
    float x[DECISION_INPUTS];
} DecisionPoint;

bool decision_point(Solver *s, DecisionPoint *p);
DecisionAction decision_action(const Solver *s, const DecisionPoint *p);

#endif
