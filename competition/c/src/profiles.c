#include "../include/advice.h"
#include "../include/assignment.h"
#include "../ai/models/router.h"
#include "../ai/models/runtime.h"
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
    [PROFILE_WALK_PATIENCE] = "walk-patience",
    [PROFILE_ROUTER] = "router",
    [PROFILE_ROUTER_RULES] = "router-rules",
    [PROFILE_RESTART_NEURAL] = "restart-neural",
    [PROFILE_RESTART_RANDOM] = "restart-random",
    [PROFILE_WALK_EVOLVED] = "walk-evolved",
    [PROFILE_WALK_VECTOR] = "walk-vector",
    [PROFILE_WALK_TABLE] = "walk-table",
    [PROFILE_WALK_SHORT] = "walk-short",
    [PROFILE_WALK_TIME] = "walk-time",
    [PROFILE_DIVERSE] = "diverse",
    [PROFILE_DIVERSE_RULES] = "diverse-rules",
    [DECISION_HOLD] = "decision-hold",
    [DECISION_BRANCH] = "decision-branch",
    [DECISION_PHASE] = "decision-phase",
    [DECISION_RESTART] = "decision-restart",
    [DECISION_RULE] = "decision-rule",
    [DECISION_LINEAR] = "decision-linear",
    [DECISION_NET] = "decision-net",
    [DECISION_REPEAT] = "decision-repeat",
    [PHASE_TRANSIENT] = "phase-transient",
    [PHASE_SPARSE] = "phase-sparse",
    [WATCH_TIGHT] = "watch-tight",
    [WATCH_LOCAL] = "watch-local",
    [MODE_TIERS] = "mode-tiers",
    [EAGER_PREP] = "eager-prep",
    [GROUP_COVER] = "group-cover",
    [PACKING_STATIC] = "packing-static",
    [FUSED_STABLE] = "fused-stable",
    [DIVERSIFY] = "diversify",
    [PACKING_VSIDS] = "packing-vsids",
    [PACKING_SWEEP] = "packing-sweep",
    [FACTORED] = "factored",
    [SPECIALISTS] = "specialists",
    [MIXED] = "mixed",
    [TIMETABLE_SEARCH] = "timetable-search",
    [PROJECT_SCHEDULING] = "project-scheduling",
    [SEARCH_CLOCK] = "search-clock",
    [PAIRED_MODES] = "paired-modes",
    [BINARY_COVER] = "binary-cover",
    [COMPETITION_AUTO] = "competition-auto",
    [COMPETITION_PACKING] = "competition-packing",
    [COMPETITION_ADAPTIVE] = "competition-adaptive",
    [COMPETITION_SELECTIVE] = "competition-selective",
    [COMPETITION_REFLECT] = "competition-reflect",
    [COMPETITION_SEARCH] = "competition-search",
    [RELATIONS] = "relations",
    [ROW_MIXED] = "row-mixed",
    [ROW_SEARCH] = "row-search",
    [DIRECT_WALK] = "direct-walk",
    [PAIR_RESOLUTION] = "pair-resolution",
    [FOCUSED_AVERAGES] = "focused-averages"
};

int profile_find(const char *name) {
    if (!strcmp(name, "default")) return PROFILE_DEFAULT;
    for (int i = 0; i < ALL_PROFILES; ++i)
        if (!strcmp(name, names[i])) return i;
    return -1;
}

const char *profile_name(Profile p) {
    return p == PROFILE_DEFAULT ? "default" : names[p];
}

void profile_list(void) {
    puts("default");
    for (int i = 0; i < ALL_PROFILES; ++i) puts(names[i]);
}

void profile_apply(Profile p, SolverOpts *o, Overrides set) {
    switch (p) {
        case TIMETABLE_SEARCH:
            if (!set.stable) o->stable_conflicts = true;
            if (!set.reuse_rank) o->reuse_rank = true;
            break;
        case PROJECT_SCHEDULING:
            profile_apply(PAIRED_MODES, o, set);
            profile_apply(BINARY_COVER, o, set);
            if (!set.stable) o->stable_conflicts = true;
            if (!set.closure) o->binary_closure = o->selective_closure = true;
            break;
        case SEARCH_CLOCK:
        case PAIRED_MODES:
            o->search_clock = o->alternating && o->restart_first != UINT32_MAX;
            o->paired_modes = o->search_clock && p == PAIRED_MODES;
            break;
        case BINARY_COVER:
            if (!set.binary_cover) o->binary_cover = true;
            break;
        case COMPETITION_SELECTIVE:
        case COMPETITION_REFLECT:
        case COMPETITION_SEARCH:
        case COMPETITION_PACKING:
        case COMPETITION_ADAPTIVE:
        case COMPETITION_AUTO:
            if (!set.fast_input) o->fast_input = true;
            break;
        case RELATIONS:
            if (!set.adaptive_choice_walk) o->adaptive_choice_walk = true;
            if (!set.isolate_colors) o->isolate_colors = true;
            if (!set.auto_symmetry) o->auto_symmetry = true;
            if (!set.wide_matching) o->wide_matching = true;
            if (!set.order_reduction) o->order_reduction = true;
            /* fall through */
        case ROW_MIXED:
        case ROW_SEARCH:
            if (!set.support_model) o->support_model = true;
            break;
        case DIRECT_WALK:
            if (!set.assignment_walk) o->assignment_walk = true;
            o->direct_walk = o->assignment_walk;
            break;
        case PAIR_RESOLUTION:
            o->pair_resolution = true;
            break;
        case FOCUSED_AVERAGES:
            o->focused_averages = o->alternating && o->glucose_restart &&
                                  !o->luby_restart && o->restart_first != UINT32_MAX;
            break;
        case FUSED_STABLE:
            if (!set.rounding) o->vsids_rounding = VSIDS_FUSED;
            if (!set.stable) o->stable_conflicts = true;
            break;
        case DIVERSIFY:
            if (set.diversify) break;
            o->diversify = o->alternating && !set.branching && !set.bursts &&
                           o->restart_first != UINT32_MAX;
            break;
        case GROUP_COVER:
            o->group_cover = true;
            break;
        case EAGER_PREP:
            if (!set.factor_limit) o->factor_max_variables = 4096;
            o->early_elim = o->var_elim && o->inprocess && o->preprocess_budget;
            break;
        case MODE_TIERS:
            o->mode_tiers = o->protect_used && o->glue_lbd == 2;
            break;
        case WATCH_LOCAL:
            if (!set.local_watches) o->local_watches = true;
            if (!set.watch_cache) o->watch_cache = true;
            break;
        case WATCH_TIGHT:
            o->lean = true;
            if (!set.compact) o->compact_watches = true;
            if (!set.watch_cache) o->watch_cache = true;
            break;
        case PHASE_TRANSIENT:
        case PHASE_SPARSE:
        case DECISION_HOLD:
        case DECISION_BRANCH:
        case DECISION_PHASE:
        case DECISION_RESTART:
        case DECISION_RULE:
        case DECISION_LINEAR:
        case DECISION_NET:
        case DECISION_REPEAT:
            if (!set.branching && !set.bursts && !set.phase)
                o->decision_policy = p;
            break;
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
        case PROFILE_ROUTER:
            /* The CLI applies the selected profile after parsing. */
            break;
        case PROFILE_ROUTER_RULES:
            /* The CLI applies the selected profile after parsing. */
            break;
        case PROFILE_RESTART_NEURAL:
            if (!set.phase && o->phase_saving) {
                o->restart_advice = true;
                o->backbone_target = true;
                o->backbone = 1;
            }
            break;
        case PROFILE_RESTART_RANDOM:
            if (!set.phase && o->phase_saving) {
                o->restart_advice = true;
                o->backbone_target = true;
                o->backbone = 4;
            }
            break;
        case PROFILE_WALK_EVOLVED:
            o->witness = true;
            o->walk_policy = WALK_EVOLVED;
            break;
        case PROFILE_WALK_VECTOR:
            o->witness = true;
            o->walk_policy = WALK_VECTOR;
            break;
        case PROFILE_WALK_TABLE:
            o->witness = true;
            o->walk_policy = WALK_TABLE;
            break;
        case PROFILE_WALK_SHORT:
            o->witness = true;
            o->walk_policy = WALK_SHORT;
            break;
        case PROFILE_DIVERSE:
        case PROFILE_DIVERSE_RULES:
        case PROFILE_WALK_TIME:
            /* Applied after the CLI reads the CNF. */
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
        case PACKING_SWEEP:
        case PACKING_VSIDS:
        case PACKING_STATIC:
        case PACKING:
            if (p != PACKING && !set.inprocess) o->inprocess = false;
            if (p == PACKING_VSIDS || p == PACKING_SWEEP) {
                o->packing_sweep = p == PACKING_SWEEP;
                if (!set.alternating) o->alternating = false;
                if (!set.saving) o->phase_saving = false;
                if (!set.decay) o->var_decay = 0.70;
            }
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
        case FACTORED:
            if (!set.factor) o->factor = true;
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

/* Select from the original clauses, independently of filenames and labels.
   These tests only set search defaults. Each model finder still validates
   its own encoding and the candidate assignment. */
Profile profile_specialist(Solver *s, Profile selector, Overrides set) {
    bool entry = competition_profile(selector);
    bool row_search = selector == ROW_SEARCH || selector == ROW_MIXED || selector == RELATIONS;
    if (entry && (s->opts.max_conflicts || s->opts.max_decisions || s->opts.reuse_learnts))
        return PROFILE_DEFAULT;
    bool large = selector == COMPETITION_ADAPTIVE && s->num_vars >= 65536;
    if (!s->input_size || s->input_size > (large ? 12000000u : 10000000u) ||
        !s->opts.preprocess_budget || s->lrat || s->opts.lrat_path ||
        s->num_vars > 500000) return PROFILE_DEFAULT;
    /* Avoid sweeping the whole watch table for a small reduction.
       This does not enable speculative prefetch on the propagation path. */
    if (large && !set.local_watches) s->opts.local_watches = true;
    bool timetable = large &&
                     s->input_clauses >= 2*s->num_vars && !set.chronological &&
                     !set.chrono && !set.restart_policy && !set.stable &&
                     s->opts.alternating && !s->opts.stable_conflicts;
    bool extended = s->num_vars > 250000 || s->input_size > 10000000;
    if (extended && !timetable) return PROFILE_DEFAULT;
    unsigned units = 0, exclusions = 0, links = 0, rows = 0, width = 0;
    unsigned triples[4] = {0}, binaries = 0, quads = 0, signed_quads = 0;
    bool uniform = true, signed_long = false;
    unsigned longest = 0;
    for (size_t i = 0; i < s->input_size;) {
        unsigned n = 0, neg = 0;
        while (s->input[i]) {
            neg += sign(s->input[i++]);
            if (++n > (entry ? 192u : 128u)) return PROFILE_DEFAULT;
        }
        ++i;
        if (!n) return PROFILE_DEFAULT;
        if (n > longest) longest = n;
        if (n == 2) ++binaries;
        if (n == 4) ++quads;
        if (n == 1) ++units;
        else if (n == 2 && neg == 2) ++exclusions;
        else if (n == 2 && neg == 1) ++links;
        else if (n == 3) ++triples[neg];
        else if (n == 4 && neg) ++signed_quads;
        else if (neg) {
            if (!entry) return PROFILE_DEFAULT;
            signed_long = true;
        } else {
            if (rows && n != width) uniform = false;
            width = n;
            ++rows;
        }
    }
    if (timetable && units && longest >= 16 && 2*links > binaries) {
        unsigned clauses = s->input_clauses;
        unsigned ternary = triples[0] + triples[1] + triples[2] + triples[3];
        if (3*binaries >= clauses && 2*binaries <= clauses && 2*ternary >= clauses) {
            /* Implication-rich timetables benefit from deep stable trails. */
            s->opts.deep_restarts = true;
            s->opts.chrono = false;
        } else if (6*binaries >= clauses && 4*binaries <= clauses &&
                   3*ternary >= 2*clauses && !set.reuse_trail &&
                   !set.branching && !set.bursts) {
            /* Discard the focused restart prefix. Allow the existing
               bounded queue burst only when trail progress stalls. */
            s->opts.reuse_trail = false;
            s->opts.chrono = false;
            if (!set.choice_queue) s->opts.choice_queue = true;
            profile_apply(DIVERSIFY, &s->opts, set);
        }
    }
    /* All other selectors retain the original scan limit. */
    if (extended) return PROFILE_DEFAULT;
    /* The private trial checks the additive sequence and its model. */
    bool selective = selector == COMPETITION_SELECTIVE;
    bool search = selective || selector == COMPETITION_SEARCH;
    if ((selector == COMPETITION_REFLECT || search) &&
        !set.mirror && s->num_vars <= 4096 && s->input_size <= 300000 &&
        rows + triples[0] >= 16 && triples[3] >= 3*(rows + triples[0]))
        s->opts.mirror_choices = true;
    if (search) {
        unsigned clauses = s->input_clauses;
        unsigned ternary = triples[0] + triples[1] + triples[2] + triples[3];
        unsigned longer = clauses - units - binaries - ternary;
        /* Keep ordinary jumps on large mixed-width formulas where few
           binary implications constrain the early decision levels.
           The selective variant also requires mixed signs to dominate. */
        if ((!selective || 2*links > binaries) &&
            !set.chronological && !set.chrono && s->num_vars >= 4096 &&
            4*binaries <= clauses && 4*ternary >= clauses && 4*longer >= clauses)
            s->opts.chrono = false;
        /* Only raise the variable ceiling for dense binary inputs.
           Limit the average incidence per signed literal in selective
           mode, since the common-neighbor scan visits pairs of edges. */
        if ((!selective || binaries < 64*s->num_vars) &&
            !set.factor_limit && s->opts.auto_factor && s->opts.inprocess &&
            clauses > 250000 && clauses <= 1500000 &&
            clauses >= 32*s->num_vars && 8*binaries >= 7*clauses)
            s->opts.factor_max_variables = 2048;
    }
    /* Two binary premises can produce four clauses with a common
       two-literal consequence. Restrict this trial to sparse encodings
       with root units and no other clause widths. */
    if (signed_quads) {
        if (units && binaries && quads >= 4*binaries &&
            units + binaries + quads == s->input_clauses &&
            s->input_clauses <= 400000 && s->input_clauses <= 3*s->num_vars &&
            !s->opts.max_conflicts && !s->opts.max_decisions && !s->opts.reuse_learnts)
            return PAIR_RESOLUTION;
        if (!entry) return PROFILE_DEFAULT;
    }
    unsigned choices = rows + triples[0];
    Profile fallback = PROFILE_DEFAULT;
    if (entry) {
        /* A binary-linked row system, sparse signed choices, or a
           dense set of forbidden triples warrants the relation checks.
           The underlying passes validate every proposed deduction. */
        unsigned nonbinary = s->input_clauses - units - binaries;
        bool linked = binaries && nonbinary >= 2 &&
                      (nonbinary <= s->num_vars / 3 || (!units && longest >= 4) ||
                       (exclusions && choices >= 2 && !links && !triples[1] && !triples[2]));
        if (linked) fallback = RELATIONS;
        if (signed_quads || signed_long || longest > 128) return fallback;
        if (!binaries && choices >= 2 && triples[3] >= 32u * choices &&
            units + choices + triples[3] == s->input_clauses)
            return RELATIONS;
    }
    bool positive_rows = exclusions && !links && !triples[1] && !triples[2] && !triples[3];
    bool cover = positive_rows && rows && uniform && width >= 4 && !units && !triples[0] &&
                 width <= 96 && rows <= 2048 && s->num_vars <= 4096;
    /* Prefer cover repair when at least one variable must occur in
       multiple rows. Disjoint rows can use the direct walk instead. */
    if (entry && cover && rows * width > s->num_vars) return GROUP_COVER;
    if (row_search || entry) {
        if (positive_rows && choices >= 2 && s->input_size <= DIRECT_WALK_LIMIT &&
            (units || choices > 64 || s->num_vars > 4096 || s->input_size > 400000)) {
            /* The walk checks disjointness and the actual conflict pattern. */
            if (selector == COMPETITION_ADAPTIVE && !set.tabu && !units &&
                (!set.assignment_walk || s->opts.assignment_walk) &&
                !triples[0] && uniform && width >= 4 && rows * width == s->num_vars)
                s->opts.graph_tabu = true;
            return DIRECT_WALK;
        }
        if (row_search) return PROFILE_DEFAULT;
    }
    if (!exclusions || !rows) return fallback;
    /* Scheduling choices plus paired ternary transitions and forbidden triples. */
    if (units && !links && triples[1] && triples[1] == triples[2] &&
        triples[3] >= triples[1] && triples[3] >= s->num_vars) {
        /* Keep activity-based branching throughout the factored search.
           An explicit branch policy or disabling factoring takes priority. */
        if (selector == COMPETITION_ADAPTIVE && !set.alternating && !set.branching &&
            !set.bursts && !s->opts.diversify && (!set.factor || s->opts.factor))
            s->opts.alternating = false;
        return FACTORED;
    }
    if (!uniform || width < 4 || triples[0] || triples[1] || triples[2] || triples[3])
        return fallback;
    if (links && rows <= 128 && rows * width == s->num_vars &&
        exclusions >= (uint64_t)rows * width * (width-1) / 2)
        return PACKING_SWEEP;
    if (!entry && cover) return GROUP_COVER;
    return fallback;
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
    if (o->restart_advice) printf(" restart-advice=%u", o->backbone);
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
    if (o->reason_bump != REASON_ACTIVITY)
        printf(" reason-bump=%s", o->reason_bump == REASON_OFF ? "off" : "both");
    if (o->vsids_rounding != VSIDS_NATIVE)
        printf(" vsids-rounding=%s", o->vsids_rounding == VSIDS_FUSED ? "fused" : "split");
    if (o->search_clock) printf(" search-clock=1");
    if (o->paired_modes) printf(" paired-modes=1");
    if (o->focused_averages) printf(" focused-averages=1");
    if (o->diversify) printf(" diversify=1");
    if (o->choice_queue) printf(" choice-queue=1");
    if (!o->reuse_trail) printf(" reuse-trail=0");
    if (o->binary_closure) printf(" binary-closure=1");
    if (o->binary_closure && o->selective_closure) printf(" selective-closure=1");
    if (o->binary_cover) printf(" binary-cover=1");
    if (o->pair_resolution) printf(" pair-resolution=1");
    if (o->cover_squares) printf(" cover-squares=1");
    if (o->group_cover) printf(" group-cover=1");
    if (o->timetable) printf(" timetable=1");
    if (p == PACKING_VSIDS || p == PACKING_SWEEP)
        printf(" phase-saving=%d var-decay=%.6g", o->phase_saving, o->var_decay);
    if (o->packing) printf(" packing=1 inprocess=%d", o->inprocess);
    if (o->packing_grid) printf(" packing-grid=1");
    if (o->factor_degree) printf(" factor-degree=1");
    if (o->factor_repeat) printf(" factor-repeat=1");
    if (o->vivify_used) printf(" vivify-used=1");
    if (o->factor_refine) printf(" factor-refine=1");
    if (o->compact_watches) printf(" compact-watches=1");
    if (p == EAGER_PREP) printf(" early-elim=%d factor-max-variables=%u", o->early_elim,
                                o->factor_max_variables);
    if (o->work_preprocess) printf(" work-preprocess=1");
    if (o->deferred_preprocess) printf(" deferred-preprocess=1");
    if (o->adaptive_preprocess) printf(" adaptive-preprocess=1");
    if (o->lean_startup) printf(" lean-startup=1");
    if (o->adaptive_restarts) printf(" adaptive-restarts=1");
    if (o->uip_bonus) printf(" uip-bonus=1");
    if (o->conflict_retention) printf(" conflict-retention=1");
    if (o->adaptive_passes) printf(" adaptive-passes=1");
    if (o->level_minimize) printf(" level-minimize=1");
    if (o->decision_guard) printf(" decision-guard=1");
    if (o->age_glue) printf(" age-glue=1");
    if (o->reuse_rank) printf(" reuse-rank=1");
    if (o->signed_rows) printf(" signed-rows=1");
    if (o->row_order) printf(" row-order=1");
    if (o->row_phases) printf(" row-phases=1");
    if (o->signed_choices) printf(" signed-choices=1");
    if (o->mirror_choices) printf(" mirror-choices=1");
    if (o->color_choices) printf(" color-choices=1");
    if (o->order_reduction) printf(" order-reduction=1");
    if (o->fast_input) printf(" fast-input=1");
    if (o->wide_matching) printf(" wide-matching=1");
    if (o->support_model) printf(" support-model=1");
    if (o->adaptive_choice_walk) printf(" adaptive-choice-walk=1");
    if (o->isolate_colors) printf(" isolate-colors=1");
    if (o->auto_symmetry) printf(" auto-symmetry=1");
    if (o->auto_choices) printf(" auto-choices=1");
    if (o->relaxed_mirror) printf(" relaxed-mirror=1");
    if (o->partial_mirror) printf(" partial-mirror=1");
    if (o->deep_restarts) printf(" deep-restarts=1");
    if (o->stable_saved_phases) printf(" stable-saved-phases=1");
    if (o->stable_focused_restarts) printf(" stable-focused-restarts=1");
    if (o->periodic_branch) printf(" periodic-branch=1");
    if (o->adaptive_branch) printf(" adaptive-branch=1");
    if (o->short_clauses) printf(" short-clauses=1");
    if (o->mode_tiers) printf(" mode-tiers=1");
    if (o->local_watches) printf(" local-watches=1");
    if (o->watch_cache) printf(" watch-cache=1");
    if (o->ai_partial) printf(" ai-partial=1");
    if (o->cover_bp == COVER_BP_DEEP) printf(" cover-bp=deep");
    else if (o->cover_bp) printf(" cover-bp=1");
    if (o->label_tables) printf(" label-tables=1");
    if (o->assignment_cover) printf(" assignment-cover=1");
    if (o->direct_walk) printf(" direct-walk=1");
    if (o->direct_walk && o->tabu_walk) printf(" tabu-walk=1");
    if (o->direct_walk && o->graph_tabu) printf(" graph-tabu=1");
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

/* Structural classification only. The rule control uses the same scan.
   A low-confidence or incompatible prediction leaves CDCL unchanged. */
Profile ai_route(const Solver *s, bool rules, float logits[4]) {
    if (!s->input_size || s->input_size > 12000000 || !s->input_clauses ||
        s->num_vars > 250000 || !s->opts.preprocess_budget) return PROFILE_DEFAULT;
    uint32_t count[8] = {0};
    for (size_t i = 0; i < s->input_size;) {
        const Lit *c = s->input+i;
        unsigned negs = 0, n = 0;
        while (s->input[i]) {
            negs += sign(s->input[i++]);
            ++n;
        }
        ++i;
        if (!n) return PROFILE_DEFAULT;
        count[0] += n == 3;
        count[1] += n == 2 && negs == 2;
        count[2] += n > 3 && !negs;
        count[3] += n == 2 && negs == 1;
        count[4] += n == 4 && negs == 3 && !sign(c[3]);
        count[5] += n == 4 && negs == 3 && !sign(c[2]);
        count[6] += n == 1;
        count[7] += n == 3 && !negs;
    }
    bool triples = count[0] == s->input_clauses && s->num_vars <= 65536;
    bool packing = count[1] && count[2] && count[3] && !count[4] && !count[5] &&
                   s->num_vars <= 16384;
    bool school = count[4] && count[5];
    if (rules) return triples ? WITNESS : school ? TIMETABLE : packing ? PACKING : PROFILE_DEFAULT;
    const float scale[] = {1, 1, 8, 64, 16, 16, 64, 4};
    float x[8], h[12];
    for (unsigned j = 0; j < 8; ++j)
        x[j] = fminf(1, (float)count[j]*scale[j]/s->input_clauses);
    for (unsigned i = 0; i < 12; ++i) {
        float z = ai_router_0_bias[i];
        for (unsigned j = 0; j < 8; ++j) z += x[j]*ai_router_0_weight[8*i+j];
        h[i] = fmaxf(0, z);
    }
    unsigned best = 0;
    for (unsigned i = 0; i < 4; ++i) {
        float z = ai_router_2_bias[i];
        for (unsigned j = 0; j < 12; ++j) z += h[j]*ai_router_2_weight[12*i+j];
        logits[i] = z;
        if (z > logits[best]) best = i;
    }
    float denom = 0;
    for (unsigned i = 0; i < 4; ++i) denom += expf(logits[i]-logits[best]);
    if (denom > 1.25f) return PROFILE_DEFAULT;  /* confidence < 80% */
    if (best == 1 && triples) return WITNESS;
    if (best == 2 && packing) return PACKING;
    if (best == 3 && school) return TIMETABLE;
    return PROFILE_DEFAULT;
}

/* Match runtime_pack.features on triples. The eight features all come
   from the original CNF and require no speculative solver runs. */
static bool runtime_features(const Solver *s, float x[8]) {
    uint32_t n = s->num_vars, m = s->input_clauses;
    if (!n || n > 65536 || !m || m > 8*n || s->input_size != 4*m ||
        !s->opts.preprocess_budget || s->opts.max_decisions || s->opts.max_conflicts ||
        s->opts.reuse_learnts || s->lrat || s->proof_journal) return false;
    uint32_t *occ = calloc(2*n+2, sizeof *occ);
    if (!occ) return false;
    for (size_t i = 0; i < s->input_size; i += 4) {
        const Lit *c = s->input+i;
        if (!c[0] || !c[1] || !c[2] || c[3]) {
            free(occ);
            return false;
        }
        for (unsigned j = 0; j < 3; ++j) ++occ[c[j]];
    }
    double imbalance = 0;
    unsigned pure = 0, tied = 0, hist[4] = {0};
    for (Var v = 1; v <= n; ++v) {
        unsigned a = occ[mkLit(v, false)], b = occ[mkLit(v, true)];
        double d = (double)a-b;
        imbalance += d*d/MAX(1u, a+b);
        pure += !a || !b;
        tied += a == b;
    }
    for (size_t i = 0; i < s->input_size; i += 4) {
        unsigned count = 0;
        for (unsigned j = 0; j < 3; ++j) {
            Lit l = s->input[i+j];
            count += occ[l] > occ[neg(l)] || (occ[l] == occ[neg(l)] && !sign(l));
        }
        ++hist[count];
    }
    free(occ);
    x[0] = log2(n)/15;
    x[1] = (double)m/n-4.25;
    x[2] = imbalance/n-1;
    x[3] = (float)pure/n;
    x[4] = (float)tied/n;
    x[5] = (float)hist[0]/m;
    x[6] = (float)hist[1]/m;
    x[7] = (float)hist[3]/m;
    return true;
}

Profile ai_runtime(const Solver *s) {
    /* Keep this order in sync with COST_MODES in ai/study.py. */
    static const Profile actions[] = {PROFILE_DEFAULT, WITNESS, PROFILE_WALK_SHORT,
                                     PROFILE_WALK_VECTOR, PROFILE_WALK_TABLE};
    unsigned best = 0;
    float x[8], hidden[12], scores[5];
    if (runtime_features(s, x)) {
        for (unsigned i = 0; i < 12; ++i) {
            float z = ai_runtime_0_bias[i];
            for (unsigned j = 0; j < 8; ++j) z += x[j]*ai_runtime_0_weight[8*i+j];
            hidden[i] = fmaxf(z, 0);
        }
        for (unsigned i = 0; i < 5; ++i) {
            float z = ai_runtime_2_bias[i];
            for (unsigned j = 0; j < 12; ++j) z += hidden[j]*ai_runtime_2_weight[12*i+j];
            scores[i] = z;
            if (z > scores[best]) best = i;
        }
        if (s->opts.training_trace)
            printf("c time-logits %.9g %.9g %.9g %.9g %.9g\n",
                   scores[0], scores[1], scores[2], scores[3], scores[4]);
    }
    if (s->opts.stats && !s->opts.quiet) {
        printf("c time-choice %s\n", best ? names[actions[best]] : "default");
        fflush(stdout);
    }
    return actions[best];
}
