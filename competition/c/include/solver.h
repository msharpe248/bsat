/*********************************************************************
 * BSAT Competition Solver - Main Solver Interface
 *
 * Core CDCL solver with all modern optimizations.
 *********************************************************************/

#ifndef BSAT_SOLVER_H
#define BSAT_SOLVER_H

#include "types.h"
#include "branch_window.h"
#include "arena.h"
#include "watch.h"
#include "elim.h"
#include "gauss.h"
#include "lrat.h"
#include "sbva.h"
#include "symmetry.h"
#include "portfolio.h"
#include "local_search.h"
#include <time.h>
#include <stdio.h>

/*********************************************************************
 * Solver Options
 *********************************************************************/

typedef enum {
    CONTINUE_OFF, CONTINUE_KEEP, CONTINUE_VSIDS, CONTINUE_LRB, CONTINUE_BURSTS,
    CONTINUE_REUSE, CONTINUE_LEARNED, CONTINUE_GUARDED
} Continuation;

typedef enum { COVER_BP_OFF, COVER_BP_STANDARD, COVER_BP_DEEP } CoverBPMode;

enum { GENERAL_PHASE = 1, GENERAL_ORDER = 2, GENERAL_RETAIN = 4, GENERAL_ALL = 7 };

typedef enum { HORIZON_KEEP, HORIZON_HEAP, HORIZON_QUEUE, HORIZON_BURST,
               HORIZON_ACTIONS } HorizonAction;

typedef struct {
    uint64_t decisions, propagations, width, glue, restarts, work;
    uint64_t counts[HORIZON_ACTIONS];
    float previous[11]; /* Window features 3..13 for the stall profile. */
    HorizonAction action;
    double seconds;
} HorizonState;

typedef enum { WALK_BASE, WALK_SIGN, WALK_FUTURE, WALK_PROGRESS, WALK_PATIENCE, WALK_EVOLVED,
               WALK_VECTOR, WALK_TABLE, WALK_SHORT } WalkPolicy;

typedef enum { REASON_ACTIVITY, REASON_OFF, REASON_BOTH } ReasonBump;
typedef enum { CHRONO_BOTH, CHRONO_FOCUSED, CHRONO_STABLE } ChronoMode;
typedef enum { VSIDS_NATIVE, VSIDS_FUSED, VSIDS_SPLIT } VsidsRounding;

enum { STABLE_RESTART_BASE = 1024 };

typedef struct SolverOpts {
    bool horizon, horizon_heap, horizon_no_bursts, heap_policy, stall_policy;
    uint32_t heap_after;
    unsigned general;
    bool general_policy;
    Continuation continuation;
    unsigned excluded_actions;
    bool uip_bonus;           // Extra VSIDS credit for the asserting variable
    bool row_order;           // Seed branching priorities during symmetry detection
    bool row_phases;          // Choose one positive phase per disjoint choice row
    bool partial_mirror;      // Omit central pairs in a private reflected trial
    bool relaxed_mirror;      // Allow a bounded number of row exceptions
    bool mirror_choices;      // Private model trial on additive choice sequences
    bool color_choices;       // Align signs across graph and hypergraph color classes
    bool isolate_colors;      // Exclude unsuccessful color checks from the first mode interval
    bool auto_symmetry;       // Try certified color conflicts before automatic signed choices
    bool auto_choices;        // Detect regular choice rows before signed swaps
    bool signed_choices;      // Also verify rows with single-use choice literals
    bool signed_rows;         // Align exact-one choices across opposite literal signs
    bool age_glue;            // Let unused nonbinary glue enter the reduction ranking
    bool reuse_rank;          // Reward repeated analysis use in the reduction sort key
    bool conflict_retention;  // Give recent short conflicts one reduction of protection
    bool short_clauses;       // Break equal LBD ties by clause length before activity
    bool mode_tiers;          // Learn retention cutoffs per search mode
    bool early_elim;          // Allow bounded growth in early elimination rounds
    bool diversify;           // Restart from root with a short burst after a stall
    bool choice_queue;        // Prefer variables from positive and guarded choices
    bool local_watches;       // Sweep only lists touched by learned-clause deletion
    bool training_trace, ai_partial, adaptive_walk, watch_cache, compact_watches;
    unsigned decision_policy;  // Optional focused search intervention
    bool restart_advice;  // Apply backbone guidance at selected restarts only
    bool backbone_target;  // Seed stable-mode targets as well as saved polarities
    unsigned backbone;  // 0 off, 1 pooled, 2 planted, 3 list coloring, 4 random control
    bool ai_phase, ai_order, ai_rank, ai_reuse, ai_bandit;
    // Core parameters
    uint32_t max_conflicts;      // Conflict limit (0 = unlimited)
    uint32_t max_decisions;      // Decision limit (0 = unlimited)
    double   max_time;           // Time limit in seconds (0 = unlimited)
    bool     equiv;              // Opt-in binary SCC substitution
    uint64_t equiv_budget;       // Independent preprocessing work budget
    bool     no_congruence;      // Skip initial and periodic gate closure
    bool     congruence;         // Experimental AND/XOR/ITE gate congruence
    uint64_t congruence_budget;  // Independent gate extraction/derivation budget
    bool auto_factor;           // CLI only, dense short clauses beyond the SBVA limit
    bool factor;                // Opt-in proof-producing binary/ternary BVA
    bool support_model;         // Check complete signed row selections on the input
    uint32_t support_budget;    // Node limit on conditional support search
    bool circuit;               // Exhaust small functional circuits after a CDCL warmup
    bool fast_input;            // Decode short DIMACS literals in the input buffer
    bool wide_matching;         // Extend guarded matching to wider signed rows
    bool matching;              // Check positive clauses for a pigeonhole contradiction
    bool no_gauss, adaptive_gauss; /* experimental extraction policies */
    bool sbva;                  // Structured Bounded Variable Addition (non-proof mode)
    bool sym;                   // Exact syntactic symmetry breaking (non-proof mode)
    uint64_t factor_budget;
    bool factor_repeat;          // Rebuild the factoring graph once within the same limits
    bool factor_degree;          // Visit dense literal rows first
    bool factor_refine;          // Trade columns for rows when net savings grow
    uint32_t factor_max_variables;
    uint32_t factor_min_gain;    // Minimum net clauses removed per rectangle

    // Branching heuristic
    bool     periodic_branch;    // Same probes, hold the first order regardless of score
    bool     decision_guard;     // Switch long focused decision runs to the heap
    bool     adaptive_branch;    // Compare VSIDS and VMTF during search
    bool     vmtf;              // Experimental move-to-front variable queue
    bool     lrb;                // Use LRB/CHB instead of VSIDS (false)
    ReasonBump reason_bump;    // Extra priorities from short reasons after minimization
    VsidsRounding vsids_rounding; // Rounding during the initial VSIDS decay ramp
    double   var_decay;          // Variable activity decay for VSIDS (0.95)
    double   var_inc;            // Variable activity increment (1.0)
    double   clause_decay;       // Clause activity decay (0.999)
    double   lrb_step_min;       // Minimum step size for LRB (0.06)
    double   lrb_step_max;       // Maximum step size for LRB (0.4)

    // Restart parameters
    uint32_t restart_first;      // First restart interval (100)
    double   restart_inc;        // Restart interval increment (1.5)
    bool     glucose_restart;    // Use Glucose-style adaptive restarts
    bool     restart_assumptions; // Retain established assumption prefix at restarts
    bool     reuse_trail;       // Experimental priority-based restart prefix reuse
    bool     dynamic_chrono;   // Opt-in decision-window tuning of the jump threshold
    bool     chrono;            // Experimental chronological backtracking
    ChronoMode chrono_mode;     // Restrict prefix retention without changing reason levels
    uint32_t chrono_levels;     // Maximum ordinary jump before keeping the prefix
    bool     luby_restart;       // Use Luby restart sequence (vs geometric/glucose)
    uint32_t luby_unit;          // Luby unit size (conflicts per Luby unit, default 512)
    uint32_t restart_postpone;   // Min trail growth to postpone restart (10%)

    // Glucose EMA parameters (for --glucose-restart-ema)
    bool     glucose_use_ema;    // Use EMA (true) vs sliding window (false)
    double   glucose_fast_alpha; // Glucose fast MA decay factor (0.8)
    double   glucose_slow_alpha; // Glucose slow MA decay factor (0.9999)
    uint32_t glucose_min_conflicts; // Min conflicts before Glucose restarts (100)

    // Glucose sliding window parameters (for --glucose-restart-avg)
    uint32_t glucose_window_size; // Window size for short-term average (50)
    double   glucose_k;          // Threshold multiplier (0.8)

    // Phase saving parameters
    bool     phase_saving;       // Enable phase saving (true)
    uint32_t phase_reset_period; // Reset saved phases periodically (10000)
    bool     random_bursts;      // Diversify variable order after focused restarts
    bool     search_clock;       // Start the first mode after preprocessing
    bool     paired_modes;       // Match stable work to the preceding focused phase
    bool     focused_averages;   // Learn restart averages only during focused search
    bool     stable_saved_phases; // Use normal decision signs even in stable phases
    bool     stable_focused_restarts; // Use focused restart triggers even in stable phases
    bool     adaptive_restarts; // Use observed LBD to end deep restart protection
    bool     deep_restarts;      // Protect deep stable trails during short conflict intervals
    bool     stable_conflicts;   // Count conflicts for stable restart intervals
    bool     random_phase;       // Use random phase selection (false)
    double   random_phase_prob;  // Probability of random phase (0.01)
    bool     adaptive_random;    // Enable when stuck (true)
    bool     rephase;            // Enable periodic rephasing (true)
    uint32_t rephase_interval;   // Conflicts between rephases (1000)

    // Clause management
    uint32_t max_lbd;           // Max LBD for keeping learned clauses (30)
    uint32_t glue_lbd;          // LBD threshold for glue clauses (2)
    double   reduce_fraction;   // Fraction of learned clauses to keep (0.5)
    uint32_t reduce_interval;   // Conflicts between reductions (2000)
    uint32_t reduce_increment;  // Add to interval after each reduction (0: fixed)
    bool     selective_closure; // Restrict extended resolution to 11-30 literals
    bool     binary_closure;  // Follow implications from retained learned literals
    bool     binary_minimize; // Bounded binary-resolution pass on short low-LBD clauses
    bool     iterative_minimize; // Set by --iterative-minimize; not read by the solver (no effect)
    bool     level_minimize;    // Keep the earliest literal of each shrunk level
    bool     shrink;            // Block-level all-UIP learned-clause shrinking
    bool     protect_used;      // Tier-2 retention for recently used LBD <= 6 clauses
    bool     dynamic_lbd;       // Re-evaluate learned-clause quality during analysis
    uint32_t minimize_budget;   // Work cap per minimization pass (0 disables)
    bool     minimize;          // Enable clause minimization (true)
    bool     assumption_lbd;    // Exclude query-fixed levels from LBD scoring

    // Preprocessing
    bool     bce;               // Enable blocked clause elimination (true)
    bool     probing;           // Enable failed literal probing (true)
    bool     probe_on_change;   // Reuse handles: probe once per permanent input revision

    // Bounded Variable Elimination (BVE) - SatELite-style preprocessing
    bool     elim;              // Enable BVE preprocessing (false - opt-in)
    uint32_t elim_max_occ;      // Max occurrences to consider for elimination (10)
    uint32_t elim_grow;         // Max clause growth allowed (0 = no growth)

    // DRAT / LRAT Proof Logging
    const char* proof_path;     // Path to DRAT proof file (NULL = disabled)
    bool     binary_proof;      // Use binary DRAT format (false)
    const char* lrat_path;      // Path to native LRAT proof file (NULL = disabled)
    bool     binary_lrat;       // Use binary LRAT format (false)

    // Inprocessing
    bool     inprocess;         // Enable inprocessing (false)
    uint32_t inprocess_interval; // Conflicts between inprocessing (10000)
    bool     subsumption;       // Enable subsumption (true)
    bool     var_elim;          // Enable variable elimination (true)

    // Local search hybridization
    CoverBPMode cover_bp;          // Guide overlapping choices with belief propagation
    bool label_tables;          // Probe functional relations between choice rows
    bool assignment_cover;      // Try an exact cover of inferred choice groups
    WalkPolicy walk_policy;
    bool witness;  // Try a bounded break-count walk on 3-CNF
    bool lean;  // Allocate initial DIMACS watches in two passes
    bool binary_cover; // Infer short clauses from shared binary implications
    bool order_reduction;      // Try checked elimination of predecessor alternatives
    bool pair_resolution; // Derive short clauses from binary alternatives
    bool cover_squares;  // Derive exclusions in disjoint square covers
    bool group_cover;  // Repair grouped positive covers before CDCL
    bool timetable;  // Repair room and teacher conflicts before CDCL
    bool packing_grid;          // Recover rectangular cell order for packing
    bool packing_sweep;         // Try both footprint orders within the packing budget
    bool packing;               // Search disjoint placements before CDCL
    bool direct_walk;           // Also allow pure binary exclusions in the assignment walk
    bool tabu_walk;             // Use tabu search on uniform direct-choice rows
    bool graph_tabu;            // Require matching exclusions between neighboring rows
    bool assignment_walk;       // Min-conflicts over binary implication closures
    bool adaptive_choice_walk;  // Yield stalled dense tuple walks to CDCL
    bool choice_walk;           // Search disjoint choices with forbidden tuples
    uint32_t weighted_walk;     // Initial weighted walk flip limit (0 disables)
    uint32_t exact_cover;       // Conflict limit for the private exact-cover trial
    bool cover_trial;     // Count stable intervals in conflicts in the trial
    uint32_t cover_walk;        // Initial walk flip limit for covers with exclusions (0 disables)
    bool     auto_weighted_walk; // Skip small formulas in the CLI default
    bool     wide_cover_only;   // Restrict the initial walk to positive clauses of width >= 16
    bool     local_search;      // Enable local search (false - opt-in)
    uint32_t ls_interval;       // Conflicts between local search calls (5000)
    uint32_t ls_max_flips;      // Max flips per local search call (100000)
    bool     ls_save_phases;    // Experimental feedback from improved walks
    double   ls_noise;          // Noise parameter for WalkSAT (0.5)

    bool     vivify_used;         // Include recently used wider learned clauses
    bool     adaptive_passes;     // Stop startup passes after a window without edits
    bool     lean_startup;        // Limit the initial pass budgets on large formulas
    bool     work_preprocess;     // Wait for the full work delay without a conflict threshold
    bool     deferred_preprocess; // Also wait for search conflicts before the first periodic pass
    bool     adaptive_preprocess; // Choose startup work after root propagation
    uint64_t preprocess_budget; // Literal inspections per preprocessing pass
    uint32_t subsume_budget;    // Candidate clauses per learned clause
    bool alternating;          // Experimental focused/stable schedule
    bool circular;             // Circular replacement watch search
    uint32_t seed;
    bool reuse_learnts;         // Opt-in safe repeated-call fast path
#ifdef BSAT_BLOCK_DIAGNOSTICS
    bool skip_periodic_bve, skip_startup_bve, preserve_wide_singletons;
#endif
    bool accounting;           // Opt-in intrusive phase CPU diagnostics
    // Output options
    bool     verbose;           // Verbose output (false) - same as BSAT_VERBOSE
    bool     debug;             // Debug output (false) - same as DEBUG_CDCL
    bool     quiet;             // Suppress all output (false)
    bool     stats;             // Print statistics (true)
} SolverOpts;

// Get default options
SolverOpts default_opts(void);
void solver_configure_lrat(SolverOpts *opts);

// Diagnostics belong to each instance.
#define IS_VERBOSE(s) ((s)->opts.verbose)
#define IS_DEBUG(s) ((s)->opts.debug)

/*********************************************************************
 * Variable Information
 *********************************************************************/

typedef struct VarInfo {
    // VSIDS/LRB activity - first for 8-byte alignment and cache-friendly heap access
    double   activity;       // Variable activity score

    // Assignment metadata; hot truth values live in Solver.values.
    Level    level;          // Decision level
    CRef     reason;         // Reason clause (INVALID_CLAUSE for decisions)
    uint32_t trail_pos;      // Position in trail

    // Less frequently accessed
    uint32_t heap_pos;       // Position in VSIDS heap

    // Phase saving - 1 byte, naturally packs at end with padding
    bool     polarity;       // Saved polarity
    bool     choice;         // Eligible for focused queue promotion on choice inputs
} VarInfo;

/*********************************************************************
 * Trail Entry
 *********************************************************************/

/* Assignment levels live in vars[var(lit)].level; trail_lims bounds levels. */
typedef struct Trail {
    Lit      lit;           // Assigned literal
} Trail;

/*********************************************************************
 * Main Solver Structure
 *********************************************************************/

typedef struct VmtfNode {
    Var prev, next;
    uint64_t stamp;
} VmtfNode;

typedef enum {
    ACCOUNT_PARSE, ACCOUNT_PROPAGATE, ACCOUNT_ANALYZE, ACCOUNT_REDUCE,
    ACCOUNT_GC, ACCOUNT_PREPROCESS, ACCOUNT_SIMPLIFY, ACCOUNT_RECONSTRUCT,
    ACCOUNT_MODEL, ACCOUNT_PROOF, ACCOUNT_SEARCH,
    /* Initial preprocessing only. Included in ACCOUNT_PREPROCESS. */
    ACCOUNT_PRE_CONGRUENCE, ACCOUNT_PRE_PROBING, ACCOUNT_PRE_ROOT, ACCOUNT_PRE_GAUSS,
    ACCOUNT_PRE_HBR, ACCOUNT_PRE_NARY, ACCOUNT_PRE_SCC, ACCOUNT_PRE_SWEEP,
    ACCOUNT_PRE_SUBSUME, ACCOUNT_PRE_BVE, ACCOUNT_PRE_TRANSITIVE, ACCOUNT_PRE_VIVIFY,
    ACCOUNT_PRE_SYMMETRY, ACCOUNT_PRE_COVER_WALK, ACCOUNT_PRE_WEIGHTED_WALK,
    /* Full periodic passes only. Included in ACCOUNT_SIMPLIFY. */
    ACCOUNT_PERIODIC_ROOT, ACCOUNT_PERIODIC_GAUSS, ACCOUNT_PERIODIC_HBR,
    ACCOUNT_PERIODIC_CONGRUENCE, ACCOUNT_PERIODIC_NARY, ACCOUNT_PERIODIC_BACKBONE,
    ACCOUNT_PERIODIC_SCC, ACCOUNT_PERIODIC_SWEEP, ACCOUNT_PERIODIC_SUBSUME,
    ACCOUNT_PERIODIC_BVE, ACCOUNT_PERIODIC_TRANSITIVE, ACCOUNT_PERIODIC_VIVIFY,
    ACCOUNT_PERIODIC_WALK,
    ACCOUNT_PHASES
} AccountPhase;
/* Compile out detailed search counters in ordinary release/debug builds. */
#ifdef BSAT_SEARCH_DIAGNOSTICS
#define SEARCH_DIAGNOSTICS(s) ((s)->opts.accounting)
#else
#define SEARCH_DIAGNOSTICS(s) false
#endif

typedef struct PassStats {
    uint64_t work, additions, deletions, units, unchanged;
} PassStats;

typedef struct SolverAccounting {
    PassStats passes[ACCOUNT_PHASES];
    uint64_t congruence_temporary_peak, rebuild_overlap_peak;
    uint64_t symmetry_clauses, initial_nary_merges;
    uint64_t binary_visits, long_visits, blocker_hits, first_hits;
    uint64_t replacement_scans, replacement_moves, long_units, long_conflicts;
    uint64_t diagnostic_conflicts; /* Monotone across retained incremental queries. */
    uint64_t original_scans, learned_scans, scan_age_0_99, scan_age_100_999, scan_age_1000_plus;
    uint64_t scans_before_unit_or_analysis, scans_after_unit_or_analysis;
    uint64_t scan_size_3, scan_size_4_8, scan_size_9_plus;
    uint64_t learned_reason_uses, learned_reason_lbd_sum;
    uint64_t reduced_candidates, deleted_without_analysis_use;
#ifdef BSAT_BLOCK_DIAGNOSTICS
    uint64_t auxiliary_decisions;
    uint64_t lower_decision, lower_auxiliary, lower_represented, lower_binary_edge, lower_ternary_edge;
    uint64_t lower_cached, lower_no_reason, lower_level_absent, lower_traversal, bve_skipped;
    uint64_t block_capacity, lower_blocked, periodic_bve_calls, startup_bve_calls;
#endif
#ifdef BSAT_SEARCH_DIAGNOSTICS
    uint64_t stable_decisions, stable_learned, stable_glue, stable_restarts;
    uint64_t stable_lbd, focused_lbd, mode_switches;
    uint64_t learned_scans_eligible_size, learned_scans_oversize, learned_scans_unlocked;
    uint64_t vivify_attempts, vivify_replaced, vivify_removed_literals, vivify_work;
    uint64_t strengthened_scans;
    uint64_t use_lbd_checks;
    uint64_t use_lbd_lower;
    uint64_t use_lbd_to_glue;
    uint64_t use_binary_units;
    uint64_t use_learned_conflicts;
    uint64_t use_reduction_visits;
    uint64_t use_kept;
    uint64_t use_deleted;
    uint64_t use_deleted_never;
    uint64_t use_deleted_recent;
    uint64_t use_deleted_recent_analysis;
    uint64_t use_deleted_recent_high_lbd;
    uint64_t use_kept_recent_analysis;
    uint64_t use_deleted_scans;
    uint64_t use_deleted_never_scans;
    uint64_t use_deleted_age_sum;
    uint64_t use_deleted_recent_high_lbd_scans;
    uint64_t use_kept_unused;
    uint64_t use_kept_unused_scans;
#endif
    double seconds[ACCOUNT_PHASES];
    uint64_t calls[ACCOUNT_PHASES];
} SolverAccounting;
typedef struct SolverMemory {
    uint64_t arena, watches, input, variables, references, elimination, local_search;
    uint64_t other, total;
    bool complete; /* False for partial allocation failures; excludes transient/allocator costs. */
} SolverMemory;

typedef struct {
    double reward[2];
    uint64_t count[2], work, glue;
    unsigned arm;
    bool active;
} BurstPolicy;

typedef struct Solver {
    // Problem size
    uint32_t num_vars;
    uint32_t var_capacity;    // Allocated capacity for variable arrays
    uint32_t num_clauses;
    uint32_t num_original;    // Number of original clauses

    // Core data structures
    Arena*        arena;       // Clause allocator
    WatchManager* watches;     // Watch lists
    uint64_t*     lrb_last_conflict; // Optional recency timestamps for LRB only
    VarInfo*      vars;        // Variable information, separate from hot values
    uint8_t*      values;      // One authoritative UNDEF/FALSE/TRUE byte per variable
    uint8_t*      frozen;      // Non-zero for variables protected from elimination/substitution
    uint8_t*      lit_values;  // Literal-indexed UNDEF/FALSE/TRUE shadow array for hot BCP
    bool          lit_values_live; // True only inside solve_internal's CDCL search loop

    // Trail (assignment stack)
    Trail*   trail;           // Assignment trail
    uint32_t trail_size;      // Current trail size
    uint32_t trail_lim;       // Next decision position
    uint32_t qhead;           // Propagation queue head
    Level*   trail_lims;      // Decision level limits
    Level    decision_level;  // Current decision level

    // Clause database
    CRef*    clauses;         // All clauses
    uint32_t num_learnts;     // Number of learned clauses
    CRef*    learnts;         // Learned clauses
    uint32_t learnts_size;    // Size of learned clause array

    // VSIDS heap
    struct {
        Var*     heap;        // Binary max-heap of variables
        uint32_t size;        // Current heap size
        double   var_inc;     // Activity increment
        double   var_decay;   // Activity decay factor
    } order;

    struct {
        VmtfNode *nodes;
        Var head, tail, search;
        uint32_t count, capacity, pending;
        uint64_t stamp;
        bool choices;
    } vmtf;

    // Conflict analysis
    uint8_t* seen;            // Seen flags for conflict analysis
    Var*     minimize_touched; // Unique scratch marks to clear after minimization
    Lit*     analyze_stack;   // Temporary stack for analysis
    uint32_t analyze_toclear; // Number of seen variables to clear
    Lit      binary_conflict_lits[2]; // Literals from binary clause conflict
    Lit*     binary_reasons;  // binary_reasons[v] = other literal if propagated by binary, LIT_UNDEF otherwise
    CRef     otfs_crefs[8];   // Pending on-the-fly self-subsumed clauses
    Lit      otfs_pivots[8];  // Pivot literal to remove from each OTFS clause
    uint32_t otfs_count;      // Number of pending OTFS strengthenings

    SolverAccounting accounting;
    BurstPolicy policy;
    size_t trail_limits_capacity;
    // Statistics
    struct {
        uint64_t decisions;
        uint64_t propagations;
        uint64_t probing_calls, probing_work;
        uint64_t stall_restarts;
        uint64_t uip_bonuses, conflict_retentions;
        uint64_t glue_candidates, glue_deleted;
        uint64_t restart_releases;  // Early releases due to rising LBD
        uint64_t deep_restart_delays;  // Due checks postponed, including repeated checks
        uint64_t burst_decisions, guided, ranked;
        HorizonState horizon;
        uint64_t general_scored, general_phases, general_ordered, general_ranked;
        double general_seconds;
        unsigned partial_scored, partial_changes;
        unsigned switch_best, switch_walks, switch_updates, switch_keep;
        Continuation chosen;
        uint64_t mirror_pairs, mirror_conflicts, relaxed_conflicts, partial_conflicts;
        unsigned mirror_limit, mirror_mismatches;
        bool mirror_found;
        unsigned color_core;       // Colors in a verified deficient matching
        bool choices_selected;
        uint64_t row_priorities, row_phases, signed_swaps, signed_exclusions;
        uint64_t choice_moves, assignment_moves;
        bool choice_stalled;
        unsigned cover_bp_decisions, cover_bp_nodes;
        bool cover_bp_found;
        uint64_t label_nodes;
        unsigned label_relations;
        bool label_found;
        uint64_t assignment_cover_nodes;
        uint64_t witness_moves;
        bool witness_found;
        unsigned walk_windows;
        bool walk_cut;
        uint64_t binary_covers;
        uint64_t order_reductions;
        uint64_t pair_resolvents;
        uint64_t group_moves;
        uint64_t cover_exclusions;
        bool group_found;
        uint64_t timetable_moves;
        bool timetable_found;
        uint64_t packing_nodes;
        bool packing_found;
        bool assignment_found, assignment_cover_found, tabu_used;
        BranchOrder branch_order;
        uint64_t guarded_decisions, reuse_promotions;
        uint64_t branch_heap, branch_queue;
        uint64_t startup_budget, startup_delay, startup_conflicts;
        uint64_t periodic_passes, first_pass_conflicts;
        uint64_t subsume_stops, vivify_stops;
        uint64_t startup_work, periodic_work, search_work;
        uint64_t cover_conflicts;
        unsigned matching_width;
        uint64_t support_nodes;
        bool support_model_found;
        uint64_t conflicts;
        uint64_t restarts;
        uint64_t reused_levels;
        uint64_t reduces;
        uint64_t learned_clauses;
        uint64_t learned_literals;
        uint64_t deleted_clauses;
        uint64_t subsumed_clauses;   // Clauses removed by on-the-fly subsumption
        uint64_t minimized_literals; // Literals removed by clause minimization
        uint64_t minimize_inspections;
        uint64_t binary_minimize_checks;
        uint64_t binary_minimize_removed;
        uint64_t closure_calls;
        uint64_t closure_skipped;
        uint64_t closure_checks;
        uint64_t closure_removed;
        uint64_t minimize_binary_steps;
        uint64_t minimize_cache_hits;
        uint64_t analyzed_literals, shrink_inspections, shrink_removed, final_literals;
        uint64_t shrink_attempts, shrink_successes, recursive_removed;
        uint64_t analyzed_clauses, final_lbd_sum, final_low_lbd;
        uint64_t level_skips;
        uint64_t minimize_budget_hits;
        uint64_t equiv_work;
        uint64_t equiv_variables;
        uint64_t equiv_clauses;
        uint64_t equiv_conflicts;
        uint64_t equiv_binaries;
        uint64_t congruence_work, congruence_gates, congruence_merges, congruence_clauses;
        uint64_t congruence_seeds;
        uint64_t congruence_strengthened, congruence_units;
        uint64_t gauss_skips;
        uint64_t factor_work, factor_added, factor_deleted;
        uint64_t factor_candidates, factor_pruned;
        uint32_t factor_variables;
        uint64_t dynamic_windows, dynamic_picks[4];
        uint64_t chronological, chrono_retained, chrono_rewatched, chrono_lower_conflicts;
        uint64_t lbd_updates;
        uint64_t clock_checks;      // Actual CPU deadline clock reads
        uint64_t target_copied, target_cleared;
        uint64_t blocked_clauses;    // Clauses removed by blocked clause elimination
        uint64_t max_lbd;
        uint64_t glue_clauses;
        double   start_time;
    } stats;

    // Restart state
    struct {
        uint32_t conflicts_since;     // Conflicts since last restart
        uint32_t threshold;           // Current restart threshold
        uint32_t luby_index;         // Current position in Luby sequence

        // Glucose EMA state
        double   slow_ma;            // Slow moving average (Glucose EMA)
        double   fast_ma;            // Fast moving average (Glucose EMA)
        double   trail_ma;           // Slow moving average of trail size (blocking restarts)
        uint64_t next_burst;
        unsigned burst_left;
        uint64_t reluctant_u;        // Reluctant doubling state u
        uint64_t reluctant_v;        // Reluctant doubling state v
        uint64_t reluctant_countdown; // Remaining polls or conflict interval in a cover trial

        // Glucose sliding window state
        uint32_t *recent_lbds;       // Circular buffer of recent LBDs
        uint32_t recent_lbds_count;  // Number of LBDs in buffer
        uint32_t recent_lbds_head;   // Head index for circular buffer
        uint64_t lbd_sum;            // Sum of all LBDs (for long-term average)
        uint64_t lbd_count;          // Count of all LBDs

        uint32_t stuck_conflicts;    // Conflicts without progress
    } restart;

    // Options
    SolverOpts opts;
    int (*terminate)(void *);
    void *terminate_state;
    void (*learn_callback)(void *, int *);
    void *learn_state;
    uint32_t learn_max_length;
    void (*share_export_callback)(void *, const Lit *, uint32_t, uint32_t);
    void *share_export_state;
    uint32_t share_export_max_len;
    uint32_t share_export_max_lbd;
    void (*import_callback)(struct Solver *, void *);
    void *import_state;

    // Variable Elimination (BVE)
    ElimState* elim;          // Elimination state (NULL if not using BVE)

    // In-search Dynamic GF(2) Gaussian Elimination
    GaussState* gauss;
    LratState* lrat;
    CRef lrat_root_conflict;        // Active GF(2) XOR matrices (NULL if none)
    uint64_t gauss_proof_merges; // Cumulative proof-mode pivot chain merges across solve

    // DRAT Proof Logging
    FILE* proof_file;         // Owned ordinary proof output
    FILE* proof_journal;      // Borrowed append-only RUP journal; no deletions
    uint64_t journal_bytes, journal_limit;
    Var proof_aux_base;       // Base of monotonically allocated proof-only aux vars
    Var proof_aux_next;       // Next unused proof-only aux var ID (never reused!)

    // Rephasing state (Kissat-style separated best + target phases)
    struct {
        uint8_t* best_phase;        // Global best trail assignment (UNDEF/FALSE/TRUE)
        uint32_t best_trail_size;   // Trail size when best assignment was saved
        bool best_prefix_valid;     // Saved best is still a prefix of the current trail
        uint8_t* target_phase;      // Active Stable-mode target phases (reset on every rephase)
        uint32_t target_trail_size; // Longest trail since last rephase
        bool target_prefix_valid;   // Saved target is still a prefix of the current trail
        uint32_t conflicts_since;   // Conflicts since last rephase
        uint32_t rephase_count;     // Number of rephases performed
    } rephase;

    // Local search state
    struct {
        LocalSearchState* state;      // Local search state (NULL until first use)
        uint64_t weighted_flips;
        uint64_t cover_flips;         // Temporary initial walk, not the periodic walk
        uint64_t conflicts_since;     // Conflicts since last local search
        uint32_t calls;               // Number of local search calls
        uint32_t successes;           // Number of successful local search calls
    } local_search;

    /* Immutable input, used for model checking and safe incremental rebuilds. */
    uint8_t *level_seen;
    uint32_t levels_capacity, random_state;
    Lit *conflict_clause;
    uint32_t conflict_size;
    Lit *input;
    bool defer_watches;
    size_t input_size, input_capacity;
    float *general_credit;
    Var general_limit;
    uint32_t input_clauses, clauses_capacity;
    bool uniform_gc;  // Charge a fixed header cost on long-clause inputs
    uint32_t last_assumptions;
    uint32_t lbd_assumption_levels; /* Transient boundary, zero between queries. */
    Var factor_original_vars; // Auxiliary variables are discarded on rebuild
    uint64_t reused_solves;
    size_t probed_input_size;
    bool probed_input;
    bool internal_add, has_solved, error, interrupted;
    bool replaying_input; /* Register original LRAT IDs when borrowing the input buffer. */
    bool parallel_model; /* Worker values have no corresponding master trail. */
    bool base_unsat; // Permanent root inconsistency, separate from assumption failure
    bool clock_initialized, cancelled; // Explicit cancellation is not a CPU timeout
    uint32_t clock_polls;
    uint64_t clock_work, clock_minimize;
    uint64_t work, work_limit, last_vivify, mode_limit;
    uint64_t garbage_collections, lbd_samples, recent_lbd_sum;
    uint64_t reduce_limit, reduce_span, reduce_conflict_offset;
    uint64_t next_rephase, mode_ticks_span, next_mode_ticks;
    uint64_t focus_start_work, focus_span;
    uint64_t next_inprocess_ticks, inprocess_ticks_span;
    uint32_t inprocess_rounds, proof_root_units;
    uint64_t tier_used[2][65];
    uint32_t tier1_lbd[2], tier2_lbd[2];
    CRef     ignore_clause;
    double   clause_inc;
    uint32_t subsume_cursor, vivify_cursor;
    bool stable_mode;
    /* Portfolio diagnostics: ordinary stats describe the final attempt. */
    unsigned portfolio_attempts;
    uint64_t portfolio_first_conflicts, portfolio_first_decisions;
    // Result
    lbool result;             // SAT/UNSAT/UNKNOWN
} Solver;

/*********************************************************************
 * Solver API
 *********************************************************************/

/* Supported embedding contract: ../API_CONTRACT.md. Exposed internal helpers
   and structure layout do not constitute a stable binary interface. */
double solver_account_begin(const Solver *s);
void solver_account_end(Solver *s, AccountPhase phase, double start);
SolverMemory solver_memory(const Solver *s);
void solver_print_accounting(const Solver *s);

// Create a new solver
Solver* solver_new(void);

// Create solver with options
Solver* solver_new_with_opts(const SolverOpts* opts);

// Free solver and all resources
void solver_free(Solver* s);
/* Discard derived state by rebuilding permanent input, respecting cancellation. */
bool solver_reset_learning(Solver *s);

// Add a variable (returns variable index)
Var solver_new_var(Solver* s);

// Freeze/melt a variable so BVE/BCE/SCC/symmetry never eliminates or substitutes it
void solver_freeze(Solver* s, Var v);
void solver_melt(Solver* s, Var v);
bool solver_is_frozen(const Solver* s, Var v);

// Copies literals. False means a contradiction or error; inspect Solver.error.
bool solver_add_clause(Solver* s, const Lit* lits, uint32_t size);
void solver_replay_watches(Solver *s);

// Main solve function
lbool solver_solve(Solver* s);

/* Experimental focused search for focused_seconds CPU seconds, then fresh
   alternating search. max_time/conflicts/decisions bound the whole call.
   No assumptions; a proof stream requires opts.proof_path so it can be reset.
   Ordinary stats describe the final attempt; options are restored on return. */
lbool solver_solve_portfolio(Solver* s, double focused_seconds);

/* Root-only preprocessing helpers. Derived clauses never enter immutable input. */
bool solver_add_rup_clause(Solver* s, const Lit* lits, uint32_t size);
uint32_t solver_congruence(Solver* s);
uint32_t solver_congruence_inproc(Solver* s);
bool solver_circuit_conflict(Solver *s);
bool solver_matching_conflict(Solver *s);
void solver_cover_squares(Solver *s);
/* Terminal DRAT only. Caller has verified cols+1 required rows with
   pairwise exclusions in each column. Zero denotes a missing choice. */
bool solver_emit_matching_proof(Solver *s, unsigned cols, const Lit *const *columns);
bool solver_choice_walk(Solver *s);
bool solver_witness(Solver *s);
void solver_binary_cover(Solver *s);
void solver_reduce_order(Solver *s);
void solver_pair_resolution(Solver *s);
bool solver_group_cover(Solver *s);
bool solver_timetable(Solver *s);
bool solver_packing(Solver *s);
bool solver_recognizes_packing(Solver *s);
bool solver_assignment_walk(Solver *s);
bool solver_try_exact_cover(Solver *s);
bool solver_try_mirror(Solver *s);
bool solver_cover_bp(Solver *s);
bool solver_label_tables(Solver *s);
bool solver_probe_literals(Solver *s, const Lit *choices, unsigned count);
lbool solver_support_search(Solver *s);
uint32_t solver_factor(Solver* s);
/* Internal conflict preparation for chronological search.
   False means a root conflict or a resource/error stop; inspect solver flags. */
bool solver_normalize_conflict(Solver* s, CRef conflict);

// Solve with assumptions
lbool solver_solve_with_assumptions(Solver* s, const Lit* assumps, uint32_t n_assumps);

// Read only after a successful SAT solve and before any mutation/next solve.
lbool solver_model_value(const Solver* s, Var v);

// Get a nonminimal clause of negated failed assumptions (empty for base UNSAT).
// Valid until the next solve or mutation.
const Lit* solver_conflict(const Solver* s, uint32_t* size);

// Print statistics
void solver_print_stats(const Solver* s);

/*********************************************************************
 * Internal Functions (for testing/debugging)
 *********************************************************************/

/* Callbacks execute synchronously on the solving thread; never reenter. */
void solver_set_terminate(Solver *s, void *state, int (*terminate)(void *));
double solver_cpu_time(void);
bool solver_budget_exhausted(Solver* s);
/* Fresh CPU reading for callers that already throttle expensive checkpoints. */
bool solver_budget_exhausted_now(Solver* s);
Var solver_vmtf_pick(Solver *s);
void solver_vmtf_bump(Solver *s, Var v);
void solver_vmtf_bump_batch(Solver *s, Var *vars, uint32_t count);
void solver_vmtf_unassign(Solver *s, Var v);
void solver_maybe_save_best_phases(Solver* s);
uint32_t solver_substitute_equivalences(Solver* s);
bool solver_check_model(const Solver* s);
void solver_collect_garbage(Solver* s);
void solver_delete_clause(Solver* s, CRef cref);
void proof_add_clause(Solver* s, const Lit* lits, uint32_t size);
void proof_delete_clause(Solver* s, const Lit* lits, uint32_t size);
// Unit propagation
CRef solver_propagate(Solver* s);

// Minimize an asserting clause while its reason graph is still assigned.
uint32_t solver_shrink_clause(Solver *s, Lit *learnt, uint32_t *size);
uint32_t solver_minimize_binary(Solver *s, Lit *learnt, uint32_t *size, uint32_t lbd);
uint32_t solver_minimize_clause(Solver* s, Lit* learnt, uint32_t* size);

// Analyze conflict and learn clause
// Pass NULL for bt_level if the caller minimizes before selecting the second watch.
void solver_analyze(Solver* s, CRef conflict, Lit* learnt, uint32_t* learnt_size, Level* bt_level);

// Make a decision
bool solver_decide(Solver* s);

// Backtrack to level
void solver_backtrack(Solver* s, Level level);

// Reduce learned clause database
void solver_reduce_db(Solver* s);
bool solver_should_reduce(Solver* s);

// Check if should restart
bool solver_should_restart(Solver* s);
Level solver_restart_level(Solver* s);

// Simplify clause database
bool solver_simplify(Solver* s);

// Import a globally-entailed shared clause at decision level 0 (for parallel portfolio).
bool solver_import_clause(Solver* s, const Lit* lits, uint32_t size);

#endif // BSAT_SOLVER_H
