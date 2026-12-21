#ifndef BSAT_PROFILES_H
#define BSAT_PROFILES_H

#include "solver.h"

typedef enum {
    PROFILE_DEFAULT, STRUCTURED, COLORING, SCHEDULING, RANDOM_CNF, PROFILE_COUNT,
    NEURAL = PROFILE_COUNT, ADAPTIVE, AUTOMATIC, TIMED, ONLINE, SCALED, ASSIGNMENT, RACE, HYBRID, GENERAL, GENERAL_HYBRID,
    HORIZON, HORIZON_FIXED, HEAP_POLICY, STALL_POLICY, DYNAMIC, COMPACT,
    BACKBONE, BACKBONE_PLANTED, BACKBONE_COLOR, BACKBONE_RANDOM, PACKING, WITNESS, LEAN, TIMETABLE, PROFILE_WALK_NEURAL, PROFILE_WALK_FUTURE, PROFILE_WALK_PROGRESS, PROFILE_WALK_PATIENCE, PROFILE_ROUTER, PROFILE_ROUTER_RULES, PROFILE_RESTART_NEURAL, PROFILE_RESTART_RANDOM, PROFILE_WALK_EVOLVED, PROFILE_WALK_VECTOR, PROFILE_WALK_TABLE, PROFILE_WALK_SHORT, PROFILE_WALK_TIME, PROFILE_DIVERSE, PROFILE_DIVERSE_RULES,
    DECISION_HOLD, DECISION_BRANCH, DECISION_PHASE, DECISION_RESTART, DECISION_RULE,
    DECISION_LINEAR, DECISION_NET, DECISION_REPEAT,
    PHASE_TRANSIENT, PHASE_SPARSE, WATCH_TIGHT, WATCH_LOCAL, MODE_TIERS, EAGER_PREP, GROUP_COVER, PACKING_STATIC, FUSED_STABLE, DIVERSIFY, PACKING_VSIDS,
    PACKING_SWEEP, FACTORED, SPECIALISTS, FOCUSED_AVERAGES, PAIR_RESOLUTION, SEARCH_CLOCK, PAIRED_MODES, BINARY_COVER, MIXED, PROJECT_SCHEDULING, TIMETABLE_SEARCH, ROW_SEARCH, DIRECT_WALK, ROW_MIXED, RELATIONS, COMPETITION_AUTO, COMPETITION_SEARCH, COMPETITION_REFLECT,
    COMPETITION_SELECTIVE, COMPETITION_PACKING, COMPETITION_ADAPTIVE, ALL_PROFILES
} Profile;

typedef struct {
    unsigned general;
    bool saving, decay, rounding, inprocess, factor_limit, equiv_budget, compact, watch_cache, chrono, alternating, sym, bursts, probing, stable, factor, phase, order, bandit;
    bool mirror, chronological, tabu, restart_policy, reuse_trail, local_watches, diversify;
    bool choice_queue;
    bool fast_input, wide_matching, auto_symmetry, order_reduction, isolate_colors, adaptive_choice_walk;
    bool support_model, closure, binary_cover, branching, reuse, reuse_rank, assignment_cover, assignment_walk, partial, adaptive_walk;
} Overrides;

static inline bool competition_profile(Profile p) {
    return p == COMPETITION_AUTO || p == COMPETITION_SEARCH ||
           p == COMPETITION_REFLECT || p == COMPETITION_SELECTIVE ||
           p == COMPETITION_PACKING || p == COMPETITION_ADAPTIVE;
}

int profile_find(const char *name);
const char *profile_name(Profile p);
void profile_apply(Profile p, SolverOpts *opts, Overrides overrides);
void profile_show(Profile p, const SolverOpts *opts);
void profile_list(void);
Profile profile_specialist(Solver *s, Profile selector, Overrides set);

enum { FEATURE_COUNT = 10 };
void formula_features(const Solver *solver, float *out);

#endif
