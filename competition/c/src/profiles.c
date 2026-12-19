#include "../include/advice.h"
#include <math.h>
#include <string.h>

static const char *names[ALL_PROFILES] = {
    "competition", "structured", "coloring", "scheduling", "random",
    "neural", "adaptive", "auto", "timed", "online", "scaled", "assignment", "race", "hybrid", "general", "general-hybrid",
    "horizon", "horizon-heap", "heap-policy", "stall", "dynamic", "compact",
    "backbone", "backbone-planted", "backbone-listcolor", "backbone-random", [PACKING] = "packing", [TIMETABLE] = "timetable", [LEAN] = "lean", [WITNESS] = "witness",
    [PROFILE_WALK_NEURAL] = "walk-neural",
    [PROFILE_WALK_FUTURE] = "walk-future",
    [PROFILE_WALK_PROGRESS] = "walk-progress",
    [PROFILE_WALK_PATIENCE] = "walk-patience"
};

int profile_find(const char *name) {
    if (!strcmp(name, "default")) return PROFILE_DEFAULT;
    for (int i = 0; i < ALL_PROFILES; ++i)
        if (!strcmp(name, names[i])) return i;
    return -1;
}

void profile_list(void) {
    puts("default");
    for (int i = 0; i < ALL_PROFILES; ++i) puts(names[i]);
}

void profile_apply(Profile p, SolverOpts *o, Overrides set) {
    switch (p) {
        case PROFILE_WALK_NEURAL:
            o->witness = true;
            o->walk_policy = WALK_SIGN;
            break;
        case PROFILE_WALK_FUTURE:
            o->witness = true;
            o->walk_policy = WALK_FUTURE;
            break;
        case PROFILE_WALK_PROGRESS:
            o->witness = true;
            o->walk_policy = WALK_PROGRESS;
            break;
        case PROFILE_WALK_PATIENCE:
            o->witness = true;
            o->walk_policy = WALK_PATIENCE;
            break;
        case WITNESS:
            o->witness = true;
            break;
        case LEAN:
            o->lean = true;
            break;
        case TIMETABLE:
            o->timetable = true;
            break;
        case PACKING:
            o->packing = true;
            o->equiv = true;
            if (!set.equiv_budget) o->equiv_budget = 20000000;
            break;
        case BACKBONE:
        case BACKBONE_PLANTED:
        case BACKBONE_COLOR:
        case BACKBONE_RANDOM:
            if (!set.phase && o->phase_saving) o->backbone = 1 + p - BACKBONE;
            break;
        case COMPACT:
            if (!set.compact) o->compact_watches = true;
            break;
        case DYNAMIC:
            o->dynamic_chrono = o->chrono && !set.chrono;
            break;
        case HORIZON:
        case HORIZON_FIXED:
        case HEAP_POLICY:
        case STALL_POLICY:
            if (set.branching || !o->alternating || o->vmtf || o->lrb ||
                o->random_bursts || o->ai_bandit) break;
            o->horizon = true;
            o->horizon_heap = p == HORIZON_FIXED;
            o->heap_policy = p == HEAP_POLICY;
            o->stall_policy = p == STALL_POLICY;
            o->horizon_no_bursts = set.bursts;
            break;
        case GENERAL_HYBRID:
            o->general_policy = true;
            /* fall through */
        case GENERAL:
            o->general |= GENERAL_ALL & ~set.general;
            break;
        case HYBRID:
            if (!set.partial) o->ai_partial = true;
            if (!set.adaptive_walk) o->adaptive_walk = true;
            /* fall through */
        case ASSIGNMENT:
            if (!set.assignment_cover) o->assignment_cover = true;
            if (!set.assignment_walk) o->assignment_walk = true;
            break;
        case NEURAL:
            if (!set.phase) o->ai_phase = true;
            if (!set.order) o->ai_order = true;
            break;
        case ADAPTIVE:
            if (!set.bandit && !set.bursts) o->ai_bandit = true;
            break;
        case STRUCTURED:
            if (!set.factor) o->factor = true;
            if (!set.stable) o->stable_conflicts = true;
            break;
        case ONLINE:
            if (!o->continuation) o->continuation = CONTINUE_LEARNED;
            if (set.branching || set.alternating || o->vmtf || o->lrb ||
                o->random_bursts || o->ai_bandit)
                o->excluded_actions |= (1u << CONTINUE_VSIDS) | (1u << CONTINUE_LRB);
            if (set.bursts || set.bandit || !o->alternating || o->lrb)
                o->excluded_actions |= 1u << CONTINUE_BURSTS;
            if (set.reuse || o->ai_rank)
                o->excluded_actions |= 1u << CONTINUE_REUSE;
            /* fall through */
        case COLORING:
            if (!set.probing) o->probing = false;
            if (!set.sym) o->sym = false;
            if (p == COLORING && !set.bursts) o->random_bursts = true;
            if (!set.stable) o->stable_conflicts = true;
            break;
        case RANDOM_CNF:
            if (!set.sym) o->sym = false;
            if (!set.probing) o->probing = false;
            if (!set.alternating) o->alternating = false;
            break;
        case SCHEDULING:
            if (!set.alternating) o->alternating = false;
            break;
        default: break;
    }
}

void profile_show(Profile p, const SolverOpts *o) {
    printf("c profile %s alternating=%d sym=%d probing=%d factor=%d "
           "stable-conflicts=%d random-bursts=%d "
           "ai-phase=%d ai-order=%d ai-rank=%d ai-reuse=%d ai-bandit=%d",
           names[p], o->alternating,
           o->sym, o->probing, o->factor, o->stable_conflicts, o->random_bursts,
           o->ai_phase, o->ai_order, o->ai_rank, o->ai_reuse, o->ai_bandit);
    if (p == HORIZON || p == HORIZON_FIXED || p == HEAP_POLICY || p == STALL_POLICY) {
        printf(" horizon=%s", !o->horizon ? "off" : o->horizon_heap ? "heap" :
               o->heap_policy ? "heap-policy" : o->stall_policy ? "stall" : "learned");
        if (o->horizon_heap) printf(" heap-after=%u", o->heap_after);
        if (o->horizon_no_bursts) printf(" horizon-bursts=0");
    }
    if (p >= BACKBONE && p <= BACKBONE_RANDOM) printf(" backbone=%u", o->backbone);
    if (o->backbone_target) printf(" backbone-target=1");
    if (p == DYNAMIC) printf(" dynamic-chrono=%d", o->dynamic_chrono);
    if (o->general_policy) printf(" general-policy=1");
    if (o->general & GENERAL_PHASE) printf(" general-phase=1");
    if (o->general & GENERAL_ORDER) printf(" general-order=1");
    if (o->general & GENERAL_RETAIN) printf(" general-retain=1");
    if (o->adaptive_walk) printf(" adaptive-walk=1");
    if (o->walk_policy) printf(" walk-policy=%u", (unsigned)o->walk_policy);
    if (o->witness) printf(" witness=1");
    if (o->lean) printf(" lean=1");
    if (o->timetable) printf(" timetable=1");
    if (o->packing) printf(" packing=1");
    if (o->compact_watches) printf(" compact-watches=1");
    if (o->watch_cache) printf(" watch-cache=1");
    if (o->ai_partial) printf(" ai-partial=1");
    if (o->cover_bp == COVER_BP_DEEP) printf(" cover-bp=deep");
    else if (o->cover_bp) printf(" cover-bp=1");
    if (o->label_tables) printf(" label-tables=1");
    if (o->assignment_cover) printf(" assignment-cover=1");
    if (o->assignment_walk) printf(" assignment-walk=1");
    if (o->continuation) printf(" continuation=%s", continuation_name(o->continuation));
    putchar('\n');
}

/* All counts refer to the immutable input, before root simplification. */
void formula_features(const Solver *s, float *x) {
    double m = 0, literals = 0, binary = 0, ternary = 0, units = 0;
    double positive = 0, horn = 0, wide = 0, squares = 0;
    size_t width = 0, pos = 0;
    for (size_t i = 0; i < s->input_size; ++i) {
        Lit l = s->input[i];
        if (l) {
            ++width;
            pos += !sign(l);
        } else {
            ++m;
            literals += width;
            positive += pos;
            binary += width == 2;
            ternary += width == 3;
            units += width == 1;
            horn += pos <= 1;
            wide += width > 6;
            squares += (double)width * width;
            width = pos = 0;
        }
    }
    double count = m ? m : 1;
    x[0] = log1p(s->num_vars) / 10;
    x[1] = log1p(m) / 10;
    x[2] = log1p(m / (s->num_vars ? s->num_vars : 1)) / 4;
    x[3] = units / count;
    x[4] = binary / count;
    x[5] = ternary / count;
    x[6] = wide / count;
    x[7] = positive / (literals ? literals : 1);
    x[8] = horn / count;
    x[9] = log1p(squares / count) / 10;
}
