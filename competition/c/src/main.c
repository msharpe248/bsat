/*********************************************************************
 * BSAT Competition Solver - Main Entry Point
 *********************************************************************/

#include "../include/solver.h"
#include "../include/advice.h"
#include "../include/dimacs.h"
#include "../include/pb_enc.h"
#include "../include/maxsat.h"
#include "../include/queries.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <getopt.h>
#include <time.h>
#include <unistd.h>
#include <errno.h>
#include <math.h>
#include <sys/stat.h>
#include <signal.h>

// Set by the Makefile from the VERSION file; fallback for other build setups.
#ifndef BSAT_VERSION_STRING
#define BSAT_VERSION_STRING "unknown"
#endif

/*********************************************************************
 * Signal Handling for Progress Monitoring
 *********************************************************************/

// Global flag to request statistics dump (set by signal handler)
static volatile sig_atomic_t print_stats_requested = 0;

// Signal handler for SIGUSR1 - request statistics dump
static void sigusr1_handler(int signum) {
    (void)signum;  // Unused parameter
    print_stats_requested = 1;
}

// Install signal handler
static void install_signal_handlers(void) {
    struct sigaction sa;
    sa.sa_handler = sigusr1_handler;
    sigemptyset(&sa.sa_mask);
    sa.sa_flags = 0;
    sigaction(SIGUSR1, &sa, NULL);
}

// Print progress statistics (safe to call from main loop)
static void print_progress_stats(const Solver* s) {
    double elapsed = solver_cpu_time() - s->stats.start_time;
    fprintf(stderr, "\n");
    fprintf(stderr, "c ========== Progress Update ==========\n");
    fprintf(stderr, "c Elapsed time     : %.3f s\n", elapsed);
    fprintf(stderr, "c Decisions        : %llu\n", (unsigned long long)s->stats.decisions);
    fprintf(stderr, "c Propagations     : %llu\n", (unsigned long long)s->stats.propagations);
    fprintf(stderr, "c Conflicts        : %llu\n", (unsigned long long)s->stats.conflicts);
    fprintf(stderr, "c Restarts         : %llu\n", (unsigned long long)s->stats.restarts);
    fprintf(stderr, "c Learned clauses  : %llu\n", (unsigned long long)s->stats.learned_clauses);
    fprintf(stderr, "c Decision level   : %u\n", s->decision_level);
    fprintf(stderr, "c Trail size       : %u\n", s->trail_size);
    if (elapsed > 0) {
        fprintf(stderr, "c Conflicts/sec    : %.0f\n", s->stats.conflicts / elapsed);
        fprintf(stderr, "c Decisions/sec    : %.0f\n", s->stats.decisions / elapsed);
    }
    fprintf(stderr, "c ======================================\n");
    fprintf(stderr, "\n");
    fflush(stderr);
}

static bool cli_print_model_cb(void *ctx, const lbool *model, uint32_t num_vars, uint64_t idx) {
    bool quiet = *(const bool *)ctx;
    if (!quiet) {
        printf("c Model #%llu\n", (unsigned long long)idx);
    }
    printf("v ");
    for (Var v = 1; v <= num_vars; ++v) {
        printf("%s%u ", model[v] == TRUE ? "" : "-", v);
    }
    printf("0\n");
    return true;
}

#ifdef BSAT_SEARCH_DIAGNOSTICS
/* Sample a single CLI solve without restarting it at each CPU cutoff. */
static bool trace_search;
static void trace_sample(const Solver *s, bool final) {
    static const unsigned cutoffs[] = {5, 30, 60, 120, 300};
    static unsigned next, polls;
    if (!final && (++polls & 1023u)) return;
    double cpu = solver_cpu_time() - s->stats.start_time;
    if (!final && (next == sizeof cutoffs / sizeof *cutoffs || cpu < cutoffs[next])) return;
    fprintf(stderr, "c search-sample cpu=%.6f final=%u", cpu, (unsigned)final);
#define FIELD(group, name) fprintf(stderr, " " #name "=%llu", (unsigned long long)s->group.name)
    FIELD(stats, conflicts);
    FIELD(stats, decisions);
    FIELD(stats, propagations);
    FIELD(stats, restarts);
    FIELD(stats, reused_levels);
    FIELD(stats, learned_clauses);
    FIELD(stats, learned_literals);
    FIELD(stats, glue_clauses);
    FIELD(stats, reduces);
    FIELD(accounting, stable_decisions);
    FIELD(accounting, stable_learned);
    FIELD(accounting, stable_glue);
    FIELD(accounting, stable_restarts);
    FIELD(accounting, stable_lbd);
    FIELD(accounting, focused_lbd);
    FIELD(accounting, mode_switches);
    FIELD(accounting, learned_reason_uses);
    FIELD(accounting, use_deleted);
    FIELD(accounting, use_deleted_never);
    FIELD(accounting, use_deleted_recent_analysis);
    FIELD(rephase, rephase_count);
#undef FIELD
    fprintf(stderr, " owned=%llu propagation=%.6f simplify=%.6f preprocess=%.6f\n",
            (unsigned long long)solver_memory(s).total,
            s->accounting.seconds[ACCOUNT_PROPAGATE], s->accounting.seconds[ACCOUNT_SIMPLIFY],
            s->accounting.seconds[ACCOUNT_PREPROCESS]);
    if (!final) ++next;
}
#endif

static int cli_progress(void *state) {
#ifdef BSAT_SEARCH_DIAGNOSTICS
    if (trace_search) trace_sample(state, false);
#endif
    if(print_stats_requested) {print_stats_requested=0;print_progress_stats(state);}
    return 0;
}

/*********************************************************************
 * Usage Information
 *********************************************************************/

static void print_usage(const char* program) {
    printf("Usage: %s [OPTIONS] <input.cnf>\n", program);
    printf("\n");
    printf("  --profile competition-selective  Narrow the jump and factoring rules by binary structure\n");
    printf("  --profile competition-reflect  Automatic routing with a reflected model trial\n");
    printf("  --profile competition-search  Automatic routing with reflection, jump and factoring rules\n");
    printf("  --profile competition-auto Select search from the input clauses after fast parsing\n");
    printf("  --profile competition-packing  Automatic routing with packing VSIDS after grid placement\n");
    printf("  --profile competition-adaptive  Packing defaults with coloring and timetable search\n");
    printf("  --profile NAME            Apply defaults from a named profile\n");
    printf("  --backbone-target         Also seed stable targets in a backbone profile\n");
    printf("  --profile backbone        Seed phases from a signed graph network on CPU\n");
    printf("  --profile walk-neural     Guide witness flips with learned signs\n");
    printf("  --profile walk-future     Score flips by learned rollout outcomes\n");
    printf("  --profile walk-progress   Hand a stalled walk to CDCL using predicted progress\n");
    printf("  --profile walk-patience   Hand a stalled walk to CDCL after 16 flat windows\n");
    printf("  --profile router          Choose a model search from CNF structure\n");
    printf("  --profile router-rules    Use fixed structural routing rules\n");
    printf("  --profile restart-neural  Reseed phases at selected CDCL restarts\n");
    printf("  --profile restart-random  Randomize the same restart phase mask\n");
    printf("  --profile walk-evolved    Apply an offline-evolved flip rule\n");
    printf("  --profile walk-vector     Use a transposed rollout scorer\n");
    printf("  --profile walk-table      Use a distilled flip table\n");
    printf("  --profile walk-short      Limit the witness walk to eight flips per variable\n");
    printf("  --profile phase-transient Invert once and preserve the previous saved phase\n");
    printf("  --profile phase-sparse    Space up to four phase inversions geometrically\n");
    printf("  --profile search-clock     Start the first mode after preprocessing\n");
    printf("  --profile timetable-search    Stable conflict restarts and reuse ranking\n");
    printf("  --profile project-scheduling  Paired modes, conflict restarts, binary cover and selective closure\n");
    printf("  --profile paired-modes     Match stable work to the preceding focused phase\n");
    printf("  --[no-]binary-cover       Toggle implication coverage before search\n");
    printf("  --profile binary-cover     Derive short clauses from shared implications\n");
    printf("  --profile relations        Combine row search, automatic symmetry, wide matching and order reduction\n");
    printf("  --profile row-mixed        Add paired modes and binary cover to the row-search fallback\n");
    printf("  --profile row-search       Check signed selections and route large choices or sparse quads\n");
    printf("  --profile direct-walk      Allow assignment walks on direct binary exclusions\n");
    printf("  --[no-]order-reduction     Shorten predecessor rows with checked implications\n");
    printf("  --profile pair-resolution  Derive common consequences of binary alternatives\n");
    printf("  --profile focused-averages   Exclude stable runs from focused restart averages\n");
    printf("  --profile fused-stable    Fuse VSIDS ramp and count stable conflicts\n");
    printf("  --profile diversify       Restart from root after a focused search stall\n");
    printf("  --profile group-cover     Repair grouped positive covers before CDCL\n");
    printf("  --profile eager-prep      Allow early BVE growth and 4096 factoring variables\n");
    printf("  --profile mode-tiers      Track separate focused and stable clause reuse\n");
    printf("  --profile watch-local     Prefetch and clean only affected watch lists\n");
    printf("  --profile watch-tight     Count initial watches, grow tightly and prefetch\n");
    printf("  --profile decision-hold|decision-branch|decision-phase|decision-restart\n");
    printf("  --profile decision-linear|decision-net|decision-repeat  Score focused decisions\n");
    printf("  --profile decision-rule  Apply a fixed rule during focused search\n");
    printf("  --profile diverse         Choose a strategy by predicted elapsed cost\n");
    printf("  --profile diverse-rules   Use the fixed mixed-formula routing rule\n");
    printf("  --profile walk-time       Choose a 3-CNF walk by measured runtime\n");
    printf("  --profile witness         Try a bounded break-count walk on 3-CNF\n");
    printf("  --profile lean            Allocate initial DIMACS watches in two passes\n");
    printf("  --profile timetable       Repair room and teacher conflicts before CDCL\n");
    printf("  --profile mixed           Use specialists with paired modes and binary cover as fallback\n");
    printf("  --profile specialists     Select a conventional profile from clause structure\n");
    printf("  --profile factored        Enable clause factoring\n");
    printf("  --profile packing-sweep   Try both footprint orders before packing VSIDS\n");
    printf("  --profile packing-vsids   Packing with positive VSIDS decisions and faster decay\n");
    printf("  --profile packing-static  Use packing with inprocessing off\n");
    printf("  --profile packing         Try a bounded placement search before CDCL\n");
    printf("  --profile dynamic         Adapt chronological jump thresholds during search\n");
    printf("  --profile stall           Delayed heap with one optional change on predicted stalls\n");
    printf("  --profile heap-policy     Heap after 1024 learns with one optional learned change\n");
    printf("  --profile horizon         Revisit branching after 1024 learns, then every 8192\n");
    printf("  --profile horizon-heap    Switch to heap branching after a fixed prefix\n");
    printf("  --heap-after N            Learned clauses before horizon-heap (default 1024, 0 immediate)\n");
    printf("  --continuation NAME       Online action after 128 learned clauses\n"
           "                            learned (default), guarded, keep, vsids, lrb, bursts, reuse\n");
    printf("  --list-profiles           List profile names and exit\n");
    printf("  --show-profile            Print effective profile switches\n");
    printf("  --features                Emit formula features and exit\n");
    printf("  --[no-]adaptive-walk      Extend rephase walks on stalled search\n");
    printf("  --[no-]compact-watches    Smaller watch lists and bulk conflict-tail moves\n");
    printf("  --[no-]watch-cache        Prefetch pending watch lists\n");
    printf("  --[no-]local-watches      Clean only watch lists affected by clause deletion\n");
    printf("  --[no-]diversify          Try a short queue burst on stalled focused restarts\n");
    printf("  --[no-]choice-queue       Promote choice variables in focused search\n");
    printf("  --[no-]ai-partial         Predict phases after 128 learned clauses\n");
    printf("  --[no-]general-phase      Distilled initial polarity guidance\n");
    printf("  --[no-]general-order      Distilled initial priority guidance\n");
    printf("  --[no-]general-retain     Distilled retention guidance within LBD groups\n");
    printf("  --[no-]ai-phase           Graph-guided initial phases\n");
    printf("  --[no-]ai-order           Graph-guided initial priorities\n");
    printf("  --[no-]ai-rank            Rank eligible clauses within LBD groups\n");
    printf("  --[no-]ai-reuse           Predict next-interval use within LBD groups\n");
    printf("  --[no-]ai-bandit          Adapt bursts at focused restarts\n");
    printf("  --training-trace          Emit training observations as comments\n");
    printf("Options:\n");
    printf("  -h, --help                Show this help message\n");
    printf("  -v, --verbose             Verbose runtime diagnostics (same as BSAT_VERBOSE=1)\n");
    printf("      --debug               Debug output (same as DEBUG_CDCL=1)\n");
    printf("  -q, --quiet               Suppress all output except result\n");
    printf("  -s, --stats               Print statistics (default)\n");
    printf("\n");
    printf("Resource limits:\n");
    printf("  -c, --conflicts <n>       Maximum number of conflicts\n");
    printf("  -d, --decisions <n>       Maximum number of decisions\n");
    printf("  -t, --time <sec>          Time limit in seconds\n");
    printf("  -j, --threads <n>         Parallel clause-sharing portfolio threads (default: 1)\n");
    printf("\n");
    printf("VSIDS parameters:\n");
    printf("  --reason-bump <mode>      Extra reason priorities: activity (default), off or both (also queue)\n");
    printf("  --vsids-rounding <mode>   Decay ramp: native (default), fused or split\n");
    printf("  --var-decay <f>           Variable activity decay (default: 0.95)\n");
    printf("  --var-inc <f>             Variable activity increment (default: 1.0)\n");
    printf("\n");
    printf("Restart parameters:\n");
    printf("  --reuse-trail             Reuse high-priority restart prefixes (default: on)\n");
    printf("  --no-reuse-trail          Disable restart trail reuse\n");
    printf("  --chrono                  Enable chronological backtracking (default: on)\n");
    printf("  --no-chrono               Disable chronological backtracking\n");
    printf("  --chrono-mode <mode>      Permit chronological backtracks in both, focused or stable mode\n");
    printf("  --chrono-levels <n>       Maximum ordinary jump before chronological backtracking (100)\n");
    printf("  --restart-first <n>       First restart interval (default: 100)\n");
    printf("  --restart-inc <f>         Restart multiplier (default: 1.5)\n");
    printf("  --glucose-restart         Use Glucose adaptive restarts (EMA mode)\n");
    printf("  --glucose-restart-ema     Use LBD exponential moving averages (default)\n");
    printf("  --glucose-restart-avg     Use recent-window and cumulative LBD averages\n");
    printf("  --luby-restart            Use Luby restart sequence instead of Glucose\n");
    printf("  --no-luby-restart         Disable Luby restarts (re-enable Glucose)\n");
    printf("  --luby-unit <n>           Base unit for Luby restarts (default: 100)\n");
    printf("  --no-restarts             Disable restarts\n");
    printf("\n");
    printf("Glucose tuning (EMA and sliding-window modes):\n");
    printf("  --glucose-min-conflicts <n>  Minimum conflicts since last restart (default: 2)\n");
    printf("  --glucose-k <f>           Threshold multiplier (default: 0.909)\n");
    printf("Glucose EMA tuning:\n");
    printf("  --glucose-fast-alpha <f>  Fast MA decay factor (default: 0.970)\n");
    printf("  --glucose-slow-alpha <f>  Slow MA decay factor (default: 0.99999)\n");
    printf("\n");
    printf("Glucose AVG tuning (only with --glucose-restart-avg):\n");
    printf("  --glucose-window-size <n> Window size for short-term average (default: 50)\n");
    printf("\n");
    printf("Branching heuristic:\n");
    printf("  --[no-]periodic-branch    Paired probes with alternating fixed holds (default: off)\n");
    printf("  --[no-]adaptive-branch    Compare VSIDS and VMTF in paired samples (default: off)\n");
    printf("  --vmtf                    Use move-to-front variable queue in all modes\n");
    printf("  --lrb                     Use LRB/CHB instead of VSIDS\n");
    printf("  --vsids                   Use VSIDS (default in stable mode)\n");
    printf("\n");
    printf("Phase saving:\n");
    printf("  --[no-]phase-saving       Enable or disable phase saving\n");
    printf("  --random-bursts           Sample variables after focused restarts\n");
    printf("  --[no-]stable-saved-phases      Skip stable target polarity overrides\n");
    printf("  --[no-]stable-focused-restarts  Use focused restart triggers during stable phases\n");
    printf("  --[no-]lean-startup      Limit initial simplification on large formulas (default: off)\n");
    printf("  --[no-]adaptive-restarts Release deep trails when recent LBD worsens (default: off)\n");
    printf("  --[no-]uip-bonus         Boost VSIDS for the UIP of short low-LBD clauses (default: off)\n");
    printf("  --[no-]conflict-retention  Keep short learned conflicts for one reduction (default: off)\n");
    printf("  --[no-]adaptive-passes   Stop stalled startup subsumption and vivification (default: off)\n");
    printf("  --[no-]level-minimize    Keep the earliest literal per level after shrinking (default: off)\n");
    printf("  --[no-]decision-guard    Use VSIDS after 32 focused decisions without a conflict (default: off)\n");
    printf("  --[no-]age-glue          Rank unused nonbinary glue clauses for deletion (default: off)\n");
    printf("  --[no-]reuse-rank        Favor repeated analysis use during reduction (default: off)\n");
    printf("  --[no-]signed-rows       Verify signed row swaps before symmetry breaking (default: off)\n");
    printf("  --[no-]row-order         Seed priorities from exact-one choices (default: off)\n");
    printf("  --[no-]row-phases        Vary saved phases in positive choice rows (default: off)\n");
    printf("  --[no-]signed-choices    Include nonexclusive signed choice rows (default: off)\n");
    printf("  --[no-]mirror-choices    Try reflected models on additive choices (default: off)\n");
    printf("  --[no-]color-choices     Verify interchangeable color classes (default: off)\n");
    printf("  --[no-]isolate-colors    Exclude unsuccessful color checks from the first mode interval\n");
    printf("  --[no-]auto-symmetry     Try color conflicts and regular signed choices (default: off)\n");
    printf("  --[no-]auto-choices      Detect regular signed choices (default: off)\n");
    printf("  --[no-]relaxed-mirror    Allow mismatched reflected rows (default: off)\n");
    printf("  --[no-]partial-mirror    Leave central reflected row pairs free (default: off)\n");
    printf("  --[no-]deep-restarts      Delay stable restarts at depth >= 1024 until 1024 conflicts\n");
    printf("  --stable-conflicts        Measure stable restart intervals in conflicts\n");
    printf("  --random-phase            Enable random phase selection (default: off)\n");
    printf("  --no-random-phase         Disable random phase selection\n");
    printf("  --random-prob <f>         Probability when random phases are enabled (0.01)\n");
    printf("  --no-rephase              Disable target phase rephasing\n");
    printf("  --rephase-interval <n>    Conflicts between rephases (default: 1000)\n");
    printf("\n");
    printf("Clause management:\n");
    printf("  --max-lbd <n>             Max LBD for keeping clauses (default: 30)\n");
    printf("  --glue-lbd <n>            LBD threshold for glue clauses (default: 2)\n");
    printf("  --[no-]short-clauses      Favor short learned clauses at equal LBD (default: off)\n");
    printf("  --reduce-fraction <f>     Fraction of clauses to keep (default: 0.5)\n");
    printf("  --reduce-interval <n>     Conflicts between reductions (default: 1000)\n");
    printf("  --reduce-increment <n>    Grow interval after each reduction (default: 100)\n");
    printf("  --selective-closure       Enable binary closure only for 11-30 literals (disabled for LRAT)\n");
    printf("  --[no-]binary-closure     Follow binary chains in minimization (default: off, disabled for LRAT)\n");
    printf("  --binary-minimize         Binary-resolution minimization (default: on)\n");
    printf("  --no-binary-minimize      Disable binary-resolution minimization\n");
    printf("  --iterative-minimize      Accepted for compatibility; currently has no effect\n");
    printf("  --protect-used            Temporarily retain used learned clauses (default: on)\n");
    printf("  --no-protect-used         Disable used-clause retention\n");
    printf("  --dynamic-lbd             Refresh learned-clause LBD during analysis (default: on)\n");
    printf("  --no-dynamic-lbd          Disable dynamic LBD updates\n");
    printf("  --minimize-budget <n>     Work cap per minimization pass (10000)\n");
    printf("  --no-minimize             Disable clause minimization\n");
    printf("  --shrink                  Enable block-level all-UIP shrinking (default: on)\n");
    printf("  --no-shrink               Disable block-level all-UIP shrinking\n");
    printf("  --no-subsumption          Disable on-the-fly subsumption\n");
    printf("\n");
    printf("Preprocessing & Modes:\n");
    printf("  --bce                     Enable bounded blocked clause elimination\n");
    printf("  --alternating             Focused (VMTF) / stable (VSIDS) mode alternation (default: on)\n");
    printf("  --no-alternating          Disable focused/stable mode alternation\n");
    printf("  --portfolio <sec>        Focused CPU slice, then fresh alternating search (experimental)\n");
    printf("  --no-circular            Disable circular replacement watch search\n");
    printf("  --seed <n>               Deterministic per-solver random seed\n");
    printf("  --[no-]work-preprocess      Use only work to delay the first periodic pass (default: off)\n");
    printf("  --[no-]deferred-preprocess  Defer simplification on root-heavy inputs (default: off)\n");
    printf("  --[no-]adaptive-preprocess  Scale startup work with root assignments (default: off)\n");
    printf("  --preprocess-budget <n>  Literal-work budget (0 disables preprocessing)\n");
    printf("  --subsume-budget <n>     Subsumption candidate budget per conflict\n");
    printf("  --no-bce                  Disable blocked clause elimination\n");
    printf("  --elim                    [EXPERIMENTAL] Enable bounded variable elimination (BVE)\n");
    printf("  --no-elim                 Disable standalone BVE (default)\n");
    printf("  --elim-max-occ <n>        Max occurrences for BVE (default: 10)\n");
    printf("  --elim-grow <n>           Max clause growth for BVE (default: 0)\n");
    printf("  --equiv                  Enable binary SCC substitution\n");
    printf("  --equiv-budget <n>       SCC preprocessing work budget (1000000)\n");
    printf("  --no-congruence           Skip initial and periodic gate closure\n");
    printf("  --congruence              Run explicit AND/XOR/ITE closure after probing\n");
    printf("  --congruence-budget <n>   Gate work budget (100000000)\n");
    printf("  --no-auto-factor          Skip automatic large-input factoring\n");
    printf("  --factor                 Experimental binary/ternary clause factoring\n");
    printf("  --factor-degree           Visit high-degree factoring rows first\n");
    printf("  --factor-repeat           Rebuild the factoring graph once if budget remains\n");
    printf("  --vivify-used             Consider recently used wider learned clauses\n");
    printf("  --factor-refine           Narrow rectangles to improve net clause savings\n");
    printf("  --factor-budget <n>       Factoring work budget (100000000)\n");
    printf("  --factor-max-variables <n> Fresh-variable limit (1024)\n");
    printf("  --factor-min-gain <n>      Minimum net clause saving per rectangle (1)\n");
    printf("  --sbva                    Structured Bounded Variable Addition (default: on; skipped with --lrat)\n");
    printf("  --[no-]support-model      Check a complete signed row selection (default: off)\n");
    printf("  --support-budget <n>      Conditional support search nodes (60000000, 0 disables)\n");
    printf("  --no-circuit             Skip the bounded circuit check\n");
    printf("  --[no-]fast-input          Decode short DIMACS literals directly in the input buffer\n");
    printf("  --[no-]wide-matching       Check wide, guarded two-stage choices (default: off)\n");
    printf("  --no-matching            Skip the pigeonhole check\n");
    printf("  --no-gauss                Skip GF(2) extraction\n");
    printf("  --adaptive-gauss          Experimentally skip extraction on binary-heavy inputs\n");
    printf("  --no-sbva                 Disable Structured Bounded Variable Addition\n");
    printf("  --sym                     Exact syntactic symmetry breaking (default: on; skipped with --lrat)\n");
    printf("  --no-sym                  Disable syntactic symmetry breaking\n");
    printf("  --no-probing              Disable failed literal probing\n");
    printf("\n");
    printf("Inprocessing:\n");
    printf("  --inprocess               Enable inprocessing (default: on)\n");
    printf("  --no-inprocess            Disable inprocessing\n");
    printf("  --inprocess-interval <n>  Conflicts between inprocessing (default: 10000)\n");
    printf("\n");
    printf("Local search hybridization:\n");
    printf("  --[no-]cover-bp           Guide overlapping covers with belief propagation\n");
    printf("  --cover-bp-deep           Extend cover BP with longer message passing\n");
    printf("  --[no-]label-tables       Probe and search all-different label relations\n");
    printf("  --[no-]assignment-cover   Try exact cover on binary-linked choices\n");
    printf("  --[no-]assignment-walk    Try min-conflicts on binary-linked choices\n");
    printf("  --[no-]tabu-walk          Use tabu search when direct-walk selects uniform rows\n");
    printf("  --[no-]adaptive-choice-walk  End stalled dense choice walks early\n");
    printf("  --no-choice-walk          Skip the disjoint choice model search\n");
    printf("  --weighted-walk <n>       Sparse 3/4-CNF flips (default: 3000000 at 1024+ clauses)\n");
    printf("  --no-exact-cover         Skip the regular cover model trial\n");
    printf("  --cover-walk <n>          Override initial walk (default: 500000 on wide covers, 0 disables)\n");
    printf("  --local-search            Enable WalkSAT-style local search\n");
    printf("  --ls-interval <n>         Conflicts between local search calls (default: 5000)\n");
    printf("  --ls-max-flips <n>        Max flips per local search call (default: 100000)\n");
    printf("  --ls-save-phases          Save improved walk phases (requires phase saving)\n");
    printf("  --ls-noise <f>            WalkSAT noise parameter 0.0-1.0 (default: 0.5)\n");
    printf("\n");
    printf("Proof logging & input formats:\n");
    printf("  --proof <file>            Write DRAT proof to file\n");
    printf("  --binary-proof            Use binary DRAT format (more compact)\n");
    printf("  --lrat <file>             Write native LRAT proof directly (linearly checkable)\n");
    printf("  --binary-lrat             Use binary LRAT format (with --lrat)\n");
#ifdef BSAT_BLOCK_DIAGNOSTICS
    printf("  --preserve-wide-singletons  Skip BVE when a polarity occurs once in a long clause\n");
    printf("  --no-startup-bve           Skip startup variable elimination (non-LRAT)\n");
    printf("  --no-periodic-bve          Skip periodic variable elimination (non-LRAT)\n");
#endif
    printf("  --accounting              Report intrusive phase CPU and owned capacities\n");
    printf("  --opb                     Parse and solve input as Pseudo-Boolean (.opb) format\n");
    printf("  --maxsat                  Parse and solve input as Weighted Partial MaxSAT (.wcnf)\n");
    printf("  --models <n|all>          Enumerate up to n (or all) distinct models (AllSAT)\n");
    printf("  --project <v1,v2,...>     Project --models enumeration onto listed variables\n");
    printf("  --backbone                Compute exact global backbone literals (SAT formulas)\n");
    printf("  --mus                     Extract minimal unsatisfiable subset of clause IDs (UNSAT)\n");
    printf("\n");
    printf("Output format:\n");
    printf("  Standard DIMACS output format\n");
    printf("  s SATISFIABLE / UNSATISFIABLE / UNKNOWN\n");
    printf("  v <literals> 0  (for SAT results)\n");
    printf("  c <comments>    (for statistics)\n");
}

/*********************************************************************
 * Option Parsing
 *********************************************************************/

static struct option long_options[] = {
    {"heap-after", required_argument, 0, 0},
    {"general-phase", no_argument, 0, 0},
    {"no-general-phase", no_argument, 0, 0},
    {"general-order", no_argument, 0, 0},
    {"no-general-order", no_argument, 0, 0},
    {"general-retain", no_argument, 0, 0},
    {"no-general-retain", no_argument, 0, 0},
    {"cover-bp", no_argument, 0, 0},
    {"cover-bp-deep", no_argument, 0, 0},
    {"label-tables", no_argument, 0, 0},
    {"no-cover-bp", no_argument, 0, 0},
    {"no-label-tables", no_argument, 0, 0},
    {"assignment-cover", no_argument, 0, 0},
    {"no-assignment-cover", no_argument, 0, 0},
    {"assignment-walk", no_argument, 0, 0},
    {"no-assignment-walk", no_argument, 0, 0},
    {"tabu-walk", no_argument, 0, 0},
    {"no-tabu-walk", no_argument, 0, 0},
    {"adaptive-walk", no_argument, 0, 0},
    {"no-adaptive-walk", no_argument, 0, 0},
    {"compact-watches", no_argument, 0, 0},
    {"no-compact-watches", no_argument, 0, 0},
    {"backbone-target", no_argument, 0, 0},
    {"watch-cache", no_argument, 0, 0},
    {"no-watch-cache", no_argument, 0, 0},
    {"local-watches", no_argument, 0, 0},
    {"no-local-watches", no_argument, 0, 0},
    {"diversify", no_argument, 0, 0},
    {"no-diversify", no_argument, 0, 0},
    {"choice-queue", no_argument, 0, 0},
    {"no-choice-queue", no_argument, 0, 0},
    {"ai-partial", no_argument, 0, 0},
    {"no-ai-partial", no_argument, 0, 0},
    {"ai-phase", no_argument, 0, 0},
    {"no-ai-phase", no_argument, 0, 0},
    {"ai-order", no_argument, 0, 0},
    {"no-ai-order", no_argument, 0, 0},
    {"ai-rank", no_argument, 0, 0},
    {"no-ai-rank", no_argument, 0, 0},
    {"binary-cover", no_argument, 0, 0},
    {"no-binary-cover", no_argument, 0, 0},
    {"ai-reuse", no_argument, 0, 0},
    {"no-ai-reuse", no_argument, 0, 0},
    {"ai-bandit", no_argument, 0, 0},
    {"no-ai-bandit", no_argument, 0, 0},
    {"continuation", required_argument, 0, 'C'},
    {"profile", required_argument, 0, 'P'},
    {"list-profiles", no_argument, 0, 'L'},
    {"show-profile", no_argument, 0, 'S'},
    {"features", no_argument, 0, 'F'},
    {"training-trace", no_argument, 0, 'T'},
    {"no-random-bursts", no_argument, 0, 0},
    {"stable-saved-phases", no_argument, 0, 0},
    {"no-stable-saved-phases", no_argument, 0, 0},
    {"stable-focused-restarts", no_argument, 0, 0},
    {"no-stable-focused-restarts", no_argument, 0, 0},
    {"lean-startup", no_argument, 0, 0},
    {"no-lean-startup", no_argument, 0, 0},
    {"adaptive-restarts", no_argument, 0, 0},
    {"no-adaptive-restarts", no_argument, 0, 0},
    {"uip-bonus", no_argument, 0, 0},
    {"no-uip-bonus", no_argument, 0, 0},
    {"conflict-retention", no_argument, 0, 0},
    {"no-conflict-retention", no_argument, 0, 0},
    {"adaptive-passes", no_argument, 0, 0},
    {"no-adaptive-passes", no_argument, 0, 0},
    {"level-minimize", no_argument, 0, 0},
    {"no-level-minimize", no_argument, 0, 0},
    {"decision-guard", no_argument, 0, 0},
    {"no-decision-guard", no_argument, 0, 0},
    {"age-glue", no_argument, 0, 0},
    {"no-age-glue", no_argument, 0, 0},
    {"reuse-rank", no_argument, 0, 0},
    {"no-reuse-rank", no_argument, 0, 0},
    {"signed-rows", no_argument, 0, 0},
    {"no-signed-rows", no_argument, 0, 0},
    {"row-order", no_argument, 0, 0},
    {"no-row-order", no_argument, 0, 0},
    {"row-phases", no_argument, 0, 0},
    {"no-row-phases", no_argument, 0, 0},
    {"signed-choices", no_argument, 0, 0},
    {"no-signed-choices", no_argument, 0, 0},
    {"mirror-choices", no_argument, 0, 0},
    {"no-mirror-choices", no_argument, 0, 0},
    {"color-choices", no_argument, 0, 0},
    {"no-color-choices", no_argument, 0, 0},
    {"isolate-colors", no_argument, 0, 0},
    {"no-isolate-colors", no_argument, 0, 0},
    {"auto-symmetry", no_argument, 0, 0},
    {"no-auto-symmetry", no_argument, 0, 0},
    {"auto-choices", no_argument, 0, 0},
    {"no-auto-choices", no_argument, 0, 0},
    {"relaxed-mirror", no_argument, 0, 0},
    {"no-relaxed-mirror", no_argument, 0, 0},
    {"partial-mirror", no_argument, 0, 0},
    {"no-partial-mirror", no_argument, 0, 0},
    {"deep-restarts", no_argument, 0, 0},
    {"no-deep-restarts", no_argument, 0, 0},
    {"no-stable-conflicts", no_argument, 0, 0},
    {"no-factor", no_argument, 0, 0},
    {"probing", no_argument, 0, 0},
    {"help",            no_argument,       0, 'h'},
    {"verbose",         no_argument,       0, 'v'},
    {"debug",           no_argument,       0, 0},
    {"quiet",           no_argument,       0, 'q'},
    {"stats",           no_argument,       0, 's'},
    {"conflicts",       required_argument, 0, 'c'},
    {"decisions",       required_argument, 0, 'd'},
    {"time",            required_argument, 0, 't'},
    {"threads",         required_argument, 0, 'j'},
    {"reason-bump", required_argument, 0, 0},
    {"vsids-rounding", required_argument, 0, 0},
    {"var-decay",       required_argument, 0, 0},
    {"var-inc",         required_argument, 0, 0},
    {"restart-first",   required_argument, 0, 0},
    {"restart-inc",     required_argument, 0, 0},
    {"glucose-restart", no_argument,       0, 0},
    {"glucose-restart-ema", no_argument,   0, 0},
    {"glucose-restart-avg", no_argument,   0, 0},
    {"luby-restart",    no_argument,       0, 0},
    {"no-luby-restart", no_argument,       0, 0},
    {"luby-unit",       required_argument, 0, 0},
    {"no-restarts",     no_argument,       0, 0},
    {"glucose-fast-alpha", required_argument, 0, 0},
    {"glucose-slow-alpha", required_argument, 0, 0},
    {"glucose-min-conflicts", required_argument, 0, 0},
    {"glucose-window-size", required_argument, 0, 0},
    {"glucose-k",       required_argument, 0, 0},
    {"reuse-trail", no_argument, 0, 0},
    {"no-reuse-trail", no_argument, 0, 0},
    {"chrono", no_argument, 0, 0},
    {"no-chrono", no_argument, 0, 0},
    {"chrono-mode", required_argument, 0, 0},
    {"chrono-levels", required_argument, 0, 0},
    {"vmtf", no_argument, 0, 0},
    {"lrb",             no_argument,       0, 0},
    {"vsids",           no_argument,       0, 0},
    {"phase-saving",    no_argument,       0, 0},
    {"no-phase-saving", no_argument,       0, 0},
    {"random-bursts",   no_argument,       0, 0},
    {"stable-conflicts",no_argument,       0, 0},
    {"random-phase",    no_argument,       0, 0},
    {"no-random-phase", no_argument,       0, 0},
    {"random-prob",     required_argument, 0, 0},
    {"no-rephase",      no_argument,       0, 0},
    {"rephase-interval", required_argument, 0, 0},
    {"max-lbd",         required_argument, 0, 0},
    {"glue-lbd",        required_argument, 0, 0},
    {"periodic-branch", no_argument, 0, 0},
    {"no-periodic-branch", no_argument, 0, 0},
    {"adaptive-branch", no_argument, 0, 0},
    {"no-adaptive-branch", no_argument, 0, 0},
    {"short-clauses", no_argument, 0, 0},
    {"no-short-clauses", no_argument, 0, 0},
    {"reduce-fraction", required_argument, 0, 0},
    {"reduce-interval", required_argument, 0, 0},
    {"reduce-increment", required_argument, 0, 0},
    {"selective-closure", no_argument, 0, 0},
    {"binary-closure", no_argument, 0, 0},
    {"no-binary-closure", no_argument, 0, 0},
    {"binary-minimize", no_argument, 0, 0},
    {"no-binary-minimize", no_argument, 0, 0},
    {"iterative-minimize", no_argument, 0, 0},
    {"protect-used", no_argument, 0, 0},
    {"no-protect-used", no_argument, 0, 0},
    {"dynamic-lbd", no_argument, 0, 0},
    {"no-dynamic-lbd", no_argument, 0, 0},
    {"minimize-budget", required_argument, 0, 0},
    {"no-minimize",     no_argument,       0, 0},
    {"shrink",          no_argument,       0, 0},
    {"no-shrink",       no_argument,       0, 0},
    {"no-subsumption",  no_argument,       0, 0},
    {"bce", no_argument, 0, 0},
    {"alternating", no_argument, 0, 0},
    {"no-alternating", no_argument, 0, 0},
    {"portfolio", required_argument, 0, 0},
    {"no-circular", no_argument, 0, 0},
    {"seed", required_argument, 0, 0},
    {"work-preprocess", no_argument, 0, 0},
    {"no-work-preprocess", no_argument, 0, 0},
    {"deferred-preprocess", no_argument, 0, 0},
    {"no-deferred-preprocess", no_argument, 0, 0},
    {"adaptive-preprocess", no_argument, 0, 0},
    {"no-adaptive-preprocess", no_argument, 0, 0},
    {"preprocess-budget", required_argument, 0, 0},
    {"subsume-budget", required_argument, 0, 0},
    {"no-bce",          no_argument,       0, 0},
    {"elim",            no_argument,       0, 0},
    {"no-elim",         no_argument,       0, 0},
    {"elim-max-occ",    required_argument, 0, 0},
    {"elim-grow",       required_argument, 0, 0},
    {"equiv",           no_argument,       0, 0},
    {"equiv-budget",    required_argument, 0, 0},
    {"no-congruence", no_argument, 0, 0},
    {"congruence", no_argument, 0, 0},
    {"congruence-budget", required_argument, 0, 0},
    {"no-auto-factor", no_argument, 0, 0},
    {"factor", no_argument, 0, 0},
    {"factor-degree", no_argument, 0, 0},
    {"factor-repeat", no_argument, 0, 0},
    {"vivify-used", no_argument, 0, 0},
    {"factor-refine", no_argument, 0, 0},
    {"factor-budget", required_argument, 0, 0},
    {"factor-max-variables", required_argument, 0, 0},
    {"factor-min-gain", required_argument, 0, 0},
    {"sbva", no_argument, 0, 0},
    {"support-model", no_argument, 0, 0},
    {"no-support-model", no_argument, 0, 0},
    {"support-budget", required_argument, 0, 0},
    {"no-circuit", no_argument, 0, 0},
    {"order-reduction", no_argument, 0, 0},
    {"no-order-reduction", no_argument, 0, 0},
    {"fast-input", no_argument, 0, 0},
    {"no-fast-input", no_argument, 0, 0},
    {"wide-matching", no_argument, 0, 0},
    {"no-wide-matching", no_argument, 0, 0},
    {"no-matching", no_argument, 0, 0},
    {"no-gauss", no_argument, 0, 0},
    {"adaptive-gauss", no_argument, 0, 0},
    {"no-sbva", no_argument, 0, 0},
    {"sym", no_argument, 0, 0},
    {"no-sym", no_argument, 0, 0},
    {"no-probing",      no_argument,       0, 0},
    {"inprocess",       no_argument,       0, 0},
    {"no-inprocess",    no_argument,       0, 0},
    {"inprocess-interval", required_argument, 0, 0},
    {"adaptive-choice-walk", no_argument, 0, 0},
    {"no-adaptive-choice-walk", no_argument, 0, 0},
    {"no-choice-walk", no_argument, 0, 0},
    {"weighted-walk", required_argument, 0, 0},
    {"no-exact-cover", no_argument, 0, 0},
    {"cover-walk",      required_argument, 0, 0},
    {"local-search",    no_argument,       0, 0},
    {"ls-interval",     required_argument, 0, 0},
    {"ls-max-flips",    required_argument, 0, 0},
    {"ls-save-phases", no_argument, 0, 0},
    {"ls-noise",        required_argument, 0, 0},
    {"proof",           required_argument, 0, 0},
#ifdef BSAT_BLOCK_DIAGNOSTICS
    {"preserve-wide-singletons", no_argument, 0, 0},
    {"no-startup-bve", no_argument, 0, 0},
    {"no-periodic-bve", no_argument, 0, 0},
#endif
    {"accounting",      no_argument,       0, 0},
    {"binary-proof",    no_argument,       0, 0},
    {"lrat",            required_argument, 0, 0},
    {"binary-lrat",     no_argument,       0, 0},
    {"opb",             no_argument,       0, 0},
    {"maxsat",          no_argument,       0, 0},
    {"models",          required_argument, 0, 0},
    {"project",         required_argument, 0, 0},
    {"backbone",        no_argument,       0, 0},
    {"mus",             no_argument,       0, 0},
    {0, 0, 0, 0}
};

/*********************************************************************
 * Main Function
 *********************************************************************/

int main(int argc, char** argv) {
    // Default options
    SolverOpts opts = default_opts();
    opts.circuit = true;
    opts.matching = true;
    opts.support_budget = 60000000;
    opts.choice_walk = true;
    opts.auto_factor = true;
    opts.exact_cover = 1500000;
    opts.cover_walk = 500000;
    opts.wide_cover_only = true;
    opts.weighted_walk = 3000000;
    opts.auto_weighted_walk = true;
    // Override from environment variables
    if (getenv("BSAT_VERBOSE")) {
        opts.verbose = true;
    }
    if (getenv("DEBUG_CDCL")) {
        opts.debug = true;
    }


    double portfolio_seconds = 0;
    uint32_t num_threads = 1;
    bool opb_mode = false;
    bool maxsat_mode = false;
    bool models_mode = false;
    uint64_t models_limit = 0;
    const char *project_spec = NULL;
    bool backbone_mode = false;
    bool mus_mode = false;

    // Parse command line options
    int c;
    int option_index = 0;
    int profile = PROFILE_DEFAULT;
    Overrides overrides = {0};
    bool fixed_preprocess = false;
    bool show_profile = false, features = false, heap_after_set = false;

    while ((c = getopt_long(argc, argv, "hvqsc:d:t:j:", long_options, &option_index)) != -1) {
        if (optarg && c != 'P' && c != 'C' && !(c == 0 && (!strcmp(long_options[option_index].name, "proof") ||
                                   !strcmp(long_options[option_index].name, "lrat") ||
                                   !strcmp(long_options[option_index].name, "models") ||
                                   !strcmp(long_options[option_index].name, "chrono-mode") ||
                                   !strcmp(long_options[option_index].name, "reason-bump") ||
                                   !strcmp(long_options[option_index].name, "vsids-rounding") ||
                                   !strcmp(long_options[option_index].name, "project")))) {
            const char *name = c == 0 ? long_options[option_index].name : "";
            bool floating = c == 't' || strstr(name, "decay") || strstr(name, "alpha") ||
                !strcmp(name,"var-inc") || !strcmp(name,"restart-inc") || !strcmp(name,"glucose-k") ||
                !strcmp(name,"random-prob") || !strcmp(name,"reduce-fraction") || !strcmp(name,"ls-noise") || !strcmp(name,"portfolio");
            char *end; errno=0;
            bool valid;
            if (floating) {
                double value=strtod(optarg,&end);
                valid=!errno && end!=optarg && !*end && isfinite(value) && value>=0;
            } else {
                unsigned long long value=strtoull(optarg,&end,10);
                valid=optarg[0]>='0' && optarg[0]<='9' && !errno && end!=optarg && !*end &&
                    (!strcmp(name,"preprocess-budget") || !strcmp(name,"equiv-budget") || !strcmp(name,"congruence-budget") || !strcmp(name,"factor-budget") || value<=UINT32_MAX);
            }
            if (!valid) { fprintf(stderr,"Error: invalid numeric argument: %s\n",optarg);return 1; }
        }
        switch (c) {
            case 'C':
                opts.continuation = continuation_find(optarg);
                if (!opts.continuation) {
                    fprintf(stderr, "Error: unknown continuation '%s'\n", optarg);
                    return 1;
                }
                break;
            case 'P':
                profile = profile_find(optarg);
                if (profile < 0) {
                    fprintf(stderr, "Error: unknown profile '%s'\n", optarg);
                    return 1;
                }
                break;
            case 'L': profile_list(); return 0;
            case 'S': show_profile = true; break;
            case 'F': features = true; break;
            case 'T': opts.training_trace = true; break;
            case 'h':
                print_usage(argv[0]);
                return 0;

            case 'v':
                opts.verbose = true;
                opts.quiet = false;
                break;

            case 'q':
                opts.quiet = true;
                opts.verbose = false;
                opts.stats = false;
                break;

            case 's':
                opts.stats = true;
                break;

            case 'c':
                opts.max_conflicts = (uint32_t)atol(optarg);
                break;

            case 'd':
                opts.max_decisions = (uint32_t)atol(optarg);
                break;

            case 't':
                opts.max_time = atof(optarg);
                break;

            case 'j': {
                unsigned long nt = strtoul(optarg, NULL, 10);
                if (nt == 0 || nt > 64) {
                    fprintf(stderr, "Error: --threads must be between 1 and 64\n");
                    return 1;
                }
                num_threads = (uint32_t)nt;
                break;
            }

            case 0: {
                // Record explicit switches so profile order is immaterial.
                const char *flag = long_options[option_index].name;
                const char *key = !strncmp(flag, "no-", 3) ? flag + 3 : flag;
                if (!strcmp(key, "ai-reuse")) overrides.reuse = true;
                if (!strcmp(key, "lrb") || !strcmp(key, "vsids") || !strcmp(key, "vmtf"))
                    overrides.branching = true;
                if (!strcmp(key, "alternating")) overrides.alternating = true;
                if (!strcmp(key, "sym")) overrides.sym = true;
                if (!strcmp(key, "probing")) overrides.probing = true;
                if (!strcmp(key, "factor")) overrides.factor = true;
                if (!strcmp(key, "chrono")) overrides.chronological = true;
                if (!strcmp(key, "reuse-trail")) overrides.reuse_trail = true;
                if (strstr(key, "restart") || !strcmp(key, "luby-unit"))
                    overrides.restart_policy = true;
                if (!strcmp(key, "mirror-choices")) overrides.mirror = true;
                if (!strcmp(key, "random-bursts")) overrides.bursts = true;
                if (!strcmp(key, "inprocess")) overrides.inprocess = true;
                if (!strcmp(key, "phase-saving")) overrides.saving = true;
                if (!strcmp(key, "var-decay")) overrides.decay = true;
                if (!strcmp(key, "stable-conflicts")) overrides.stable = true;
                if (!strcmp(key, "reuse-rank")) overrides.reuse_rank = true;
                bool on = key == flag;
                if (!strcmp(key, "binary-cover")) {
                    opts.binary_cover = on;
                    overrides.binary_cover = true;
                }
                else if (!strcmp(key, "binary-closure") || !strcmp(key, "selective-closure")) {
                    overrides.closure = true;
                    opts.binary_closure = on;
                    opts.selective_closure = on && !strcmp(key, "selective-closure");
                }
                else if (!strcmp(key, "adaptive-preprocess") || !strcmp(key, "deferred-preprocess") ||
                         !strcmp(key, "work-preprocess")) {
                    if (on) opts.adaptive_preprocess = opts.deferred_preprocess = opts.work_preprocess = false;
                    if (!strcmp(key, "adaptive-preprocess")) opts.adaptive_preprocess = on;
                    else if (!strcmp(key, "deferred-preprocess")) opts.deferred_preprocess = on;
                    else opts.work_preprocess = on;
                }
                else if (!strcmp(key, "adaptive-branch")) {
                    opts.adaptive_branch = on;
                    if (on) opts.decision_guard = opts.periodic_branch = false;
                }
                else if (!strcmp(key, "periodic-branch")) {
                    opts.periodic_branch = on;
                    if (on) opts.decision_guard = opts.adaptive_branch = false;
                }
                else if (!strcmp(key, "short-clauses")) opts.short_clauses = on;
                else if (!strcmp(key, "heap-after")) {
                    opts.heap_after = (uint32_t)strtoul(optarg, NULL, 10);
                    heap_after_set = true;
                }
                else if (!strncmp(key, "general-", 8)) {
                    unsigned bit = !strcmp(key, "general-phase") ? GENERAL_PHASE :
                                   !strcmp(key, "general-order") ? GENERAL_ORDER : GENERAL_RETAIN;
                    overrides.general |= bit;
                    if (on) opts.general |= bit;
                    else opts.general &= ~bit;
                }
                else if (!strcmp(key, "ai-phase")) { overrides.phase = true; opts.ai_phase = on; }
                else if (!strcmp(key, "ai-partial")) { overrides.partial = true; opts.ai_partial = on; }
                else if (!strcmp(key, "compact-watches")) {
                    overrides.compact = true;
                    opts.compact_watches = on;
                }
                else if (!strcmp(key, "backbone-target")) opts.backbone_target = true;
                else if (!strcmp(key, "local-watches")) {
                    overrides.local_watches = true;
                    opts.local_watches = on;
                }
                else if (!strcmp(key, "diversify")) {
                    overrides.diversify = true;
                    opts.diversify = on;
                }
                else if (!strcmp(key, "choice-queue")) {
                    overrides.choice_queue = true;
                    opts.choice_queue = on;
                }
                else if (!strcmp(key, "watch-cache")) {
                    overrides.watch_cache = true;
                    opts.watch_cache = on;
                }
                else if (!strcmp(key, "adaptive-walk")) {
                    overrides.adaptive_walk = true;
                    opts.adaptive_walk = on;
                }
                else if (!strcmp(key, "cover-bp"))
                    opts.cover_bp = on ? COVER_BP_STANDARD : COVER_BP_OFF;
                else if (!strcmp(key, "cover-bp-deep")) opts.cover_bp = COVER_BP_DEEP;
                else if (!strcmp(key, "label-tables")) opts.label_tables = on;
                else if (!strcmp(key, "assignment-cover")) {
                    overrides.assignment_cover = true;
                    opts.assignment_cover = on;
                } else if (!strcmp(key, "assignment-walk")) {
                    overrides.assignment_walk = true;
                    opts.assignment_walk = on;
                }
                else if (!strcmp(key, "tabu-walk")) {
                    overrides.tabu = true;
                    opts.tabu_walk = on;
                }
                else if (!strcmp(key, "ai-order")) { overrides.order = true; opts.ai_order = on; }
                else if (!strcmp(key, "ai-rank")) opts.ai_rank = on;
                else if (!strcmp(key, "ai-reuse")) opts.ai_reuse = on;
                else if (!strcmp(key, "ai-bandit")) { overrides.bandit = true; opts.ai_bandit = on; }
                else if (!strcmp(flag, "no-factor")) opts.factor = opts.auto_factor = false;
                else if (!strcmp(flag, "probing")) opts.probing = true;
                else if (!strcmp(flag, "no-random-bursts")) opts.random_bursts = false;
                else if (!strcmp(key, "stable-saved-phases")) opts.stable_saved_phases = on;
                else if (!strcmp(key, "stable-focused-restarts")) opts.stable_focused_restarts = on;
                else if (!strcmp(key, "uip-bonus")) opts.uip_bonus = on;
                else if (!strcmp(key, "conflict-retention")) opts.conflict_retention = on;
                else if (!strcmp(key, "adaptive-passes")) opts.adaptive_passes = on;
                else if (!strcmp(key, "level-minimize")) opts.level_minimize = on;
                else if (!strcmp(key, "decision-guard")) {
                    opts.decision_guard = on;
                    if (on) opts.adaptive_branch = opts.periodic_branch = false;
                }
                else if (!strcmp(key, "age-glue")) opts.age_glue = on;
                else if (!strcmp(key, "reuse-rank")) opts.reuse_rank = on;
                else if (!strcmp(key, "signed-rows")) opts.signed_rows = on;
                else if (!strcmp(key, "row-order")) opts.row_order = on;
                else if (!strcmp(key, "row-phases")) opts.row_phases = on;
                else if (!strcmp(key, "signed-choices")) opts.signed_choices = on;
                else if (!strcmp(key, "mirror-choices")) opts.mirror_choices = on;
                else if (!strcmp(key, "color-choices")) opts.color_choices = on;
                else if (!strcmp(key, "order-reduction")) { overrides.order_reduction = true; opts.order_reduction = on; }
                else if (!strcmp(key, "fast-input")) { overrides.fast_input = true; opts.fast_input = on; }
                else if (!strcmp(key, "wide-matching")) { overrides.wide_matching = true; opts.wide_matching = on; }
                else if (!strcmp(key, "support-model")) { overrides.support_model = true; opts.support_model = on; }
                else if (!strcmp(key, "adaptive-choice-walk")) { overrides.adaptive_choice_walk = true; opts.adaptive_choice_walk = on; }
                else if (!strcmp(key, "isolate-colors")) { overrides.isolate_colors = true; opts.isolate_colors = on; }
                else if (!strcmp(key, "auto-symmetry")) { overrides.auto_symmetry = true; opts.auto_symmetry = on; }
                else if (!strcmp(key, "auto-choices")) opts.auto_choices = on;
                else if (!strcmp(key, "relaxed-mirror")) opts.relaxed_mirror = on;
                else if (!strcmp(key, "partial-mirror")) opts.partial_mirror = on;
                else if (!strcmp(key, "lean-startup")) opts.lean_startup = on;
                else if (!strcmp(key, "adaptive-restarts")) {
                    opts.adaptive_restarts = on;
                    if (on) opts.deep_restarts = false;
                }
                else if (!strcmp(key, "deep-restarts")) {
                    opts.deep_restarts = on;
                    if (on) opts.adaptive_restarts = false;
                }
                else if (!strcmp(flag, "no-stable-conflicts")) opts.stable_conflicts = false;
                else if (strcmp(long_options[option_index].name, "bce") == 0) {
                    opts.bce = true;
                } else if (strcmp(long_options[option_index].name, "alternating") == 0) {
                    opts.alternating = true;
                } else if (strcmp(long_options[option_index].name, "no-alternating") == 0) {
                    opts.alternating = false;
                } else if (strcmp(long_options[option_index].name, "congruence") == 0) {
                    opts.congruence = true;
                } else if (strcmp(long_options[option_index].name, "no-congruence") == 0) {
                    opts.no_congruence = true;
                } else if (strcmp(long_options[option_index].name, "factor") == 0) {
                    opts.factor = true;
                } else if (strcmp(long_options[option_index].name, "no-auto-factor") == 0) {
                    opts.auto_factor = false;
                } else if (!strcmp(flag, "factor-degree")) {
                    opts.factor_degree = true;
                } else if (!strcmp(flag, "factor-repeat")) {
                    opts.factor_repeat = true;
                } else if (!strcmp(flag, "vivify-used")) {
                    opts.vivify_used = true;
                } else if (!strcmp(flag, "factor-refine")) {
                    opts.factor_refine = true;
                } else if (strcmp(long_options[option_index].name, "factor-budget") == 0) {
                    opts.factor_budget = strtoull(optarg,NULL,10);
                } else if (strcmp(long_options[option_index].name, "factor-max-variables") == 0) {
                    overrides.factor_limit = true;
                    opts.factor_max_variables = strtoul(optarg,NULL,10);
                } else if (strcmp(long_options[option_index].name, "factor-min-gain") == 0) {
                    opts.factor_min_gain = strtoul(optarg,NULL,10);
                } else if (strcmp(long_options[option_index].name, "congruence-budget") == 0) {
                    opts.congruence_budget = strtoull(optarg,NULL,10);
                } else if (strcmp(long_options[option_index].name, "portfolio") == 0) {
                    portfolio_seconds = atof(optarg);
                    if (portfolio_seconds <= 0) { fprintf(stderr,"Error: portfolio slice must be positive\n");return 1; }
                } else if (strcmp(long_options[option_index].name, "no-circular") == 0) {
                    opts.circular = false;
                } else if (strcmp(long_options[option_index].name, "seed") == 0) {
                    opts.seed = (uint32_t)atol(optarg);
                } else if (strcmp(long_options[option_index].name, "preprocess-budget") == 0) {
                    fixed_preprocess = true;
                    opts.preprocess_budget = strtoull(optarg,NULL,10);
                } else if (strcmp(long_options[option_index].name, "subsume-budget") == 0) {
                    opts.subsume_budget = (uint32_t)atol(optarg);
                } else if (strcmp(long_options[option_index].name, "debug") == 0) {
                    opts.debug = true;
                } else if (!strcmp(flag, "reason-bump")) {
                    if (!strcmp(optarg, "activity")) opts.reason_bump = REASON_ACTIVITY;
                    else if (!strcmp(optarg, "off")) opts.reason_bump = REASON_OFF;
                    else if (!strcmp(optarg, "both")) opts.reason_bump = REASON_BOTH;
                    else { fprintf(stderr, "Error: invalid reason bump mode '%s'\n", optarg); return 1; }
                } else if (!strcmp(flag, "vsids-rounding")) {
                    overrides.rounding = true;
                    if (!strcmp(optarg, "native")) opts.vsids_rounding = VSIDS_NATIVE;
                    else if (!strcmp(optarg, "fused")) opts.vsids_rounding = VSIDS_FUSED;
                    else if (!strcmp(optarg, "split")) opts.vsids_rounding = VSIDS_SPLIT;
                    else { fprintf(stderr, "Error: invalid VSIDS rounding mode '%s'\n", optarg); return 1; }
                } else if (strcmp(long_options[option_index].name, "var-decay") == 0) {
                    opts.var_decay = atof(optarg);
                } else if (strcmp(long_options[option_index].name, "var-inc") == 0) {
                    opts.var_inc = atof(optarg);
                } else if (strcmp(long_options[option_index].name, "restart-first") == 0) {
                    opts.restart_first = (uint32_t)atol(optarg);
                } else if (strcmp(long_options[option_index].name, "restart-inc") == 0) {
                    opts.restart_inc = atof(optarg);
                } else if (strcmp(long_options[option_index].name, "glucose-restart") == 0) {
                    opts.glucose_restart = true;
                } else if (strcmp(long_options[option_index].name, "luby-restart") == 0) {
                    opts.luby_restart = true;
                    opts.glucose_restart = false;  // Disable Glucose when Luby enabled
                } else if (strcmp(long_options[option_index].name, "no-luby-restart") == 0) {
                    opts.luby_restart = false;
                    opts.glucose_restart = true;   // Re-enable Glucose
                } else if (strcmp(long_options[option_index].name, "luby-unit") == 0) {
                    opts.luby_unit = (uint32_t)atol(optarg);
                } else if (strcmp(long_options[option_index].name, "no-restarts") == 0) {
                    opts.restart_first = UINT32_MAX;
                } else if (strcmp(long_options[option_index].name, "glucose-fast-alpha") == 0) {
                    opts.glucose_fast_alpha = atof(optarg);
                } else if (strcmp(long_options[option_index].name, "glucose-slow-alpha") == 0) {
                    opts.glucose_slow_alpha = atof(optarg);
                } else if (strcmp(long_options[option_index].name, "glucose-min-conflicts") == 0) {
                    opts.glucose_min_conflicts = (uint32_t)atol(optarg);
                } else if (strcmp(long_options[option_index].name, "glucose-restart-ema") == 0) {
                    opts.glucose_restart = true;
                    opts.glucose_use_ema = true;
                    opts.luby_restart = false;
                } else if (strcmp(long_options[option_index].name, "glucose-restart-avg") == 0) {
                    opts.glucose_restart = true;
                    opts.glucose_use_ema = false;
                    opts.luby_restart = false;
                } else if (strcmp(long_options[option_index].name, "glucose-window-size") == 0) {
                    opts.glucose_window_size = (uint32_t)atol(optarg);
                } else if (strcmp(long_options[option_index].name, "glucose-k") == 0) {
                    opts.glucose_k = atof(optarg);
                } else if (strcmp(long_options[option_index].name, "reuse-trail") == 0) {
                    opts.reuse_trail = true;
                } else if (strcmp(long_options[option_index].name, "no-reuse-trail") == 0) {
                    opts.reuse_trail = false;
                } else if (strcmp(long_options[option_index].name, "chrono") == 0) {
                    opts.chrono = true;
                } else if (strcmp(long_options[option_index].name, "no-chrono") == 0) {
                    opts.chrono = false;
                } else if (!strcmp(key, "chrono-mode")) {
                    overrides.chronological = true;
                    if (!strcmp(optarg, "both")) opts.chrono_mode = CHRONO_BOTH;
                    else if (!strcmp(optarg, "focused")) opts.chrono_mode = CHRONO_FOCUSED;
                    else if (!strcmp(optarg, "stable")) opts.chrono_mode = CHRONO_STABLE;
                    else {
                        fprintf(stderr, "Error: --chrono-mode expects both, focused or stable\n");
                        return 1;
                    }
                } else if (strcmp(long_options[option_index].name, "chrono-levels") == 0) {
                    overrides.chrono = true;
                    opts.chrono_levels = (uint32_t)strtoul(optarg,NULL,10);
                } else if (strcmp(long_options[option_index].name, "vmtf") == 0) {
                    opts.vmtf = true;
                } else if (strcmp(long_options[option_index].name, "lrb") == 0) {
                    opts.lrb = true;
                } else if (strcmp(long_options[option_index].name, "vsids") == 0) {
                    opts.lrb = false;
                } else if (!strcmp(key, "phase-saving")) {
                    opts.phase_saving = on;
                } else if (strcmp(long_options[option_index].name, "random-bursts") == 0) {
                    opts.random_bursts = true;
                } else if (strcmp(long_options[option_index].name, "stable-conflicts") == 0) {
                    opts.stable_conflicts = true;
                } else if (strcmp(long_options[option_index].name, "random-phase") == 0) {
                    opts.random_phase = true;
                } else if (strcmp(long_options[option_index].name, "no-random-phase") == 0) {
                    opts.random_phase = false;
                } else if (strcmp(long_options[option_index].name, "random-prob") == 0) {
                    opts.random_phase_prob = atof(optarg);
                } else if (strcmp(long_options[option_index].name, "no-rephase") == 0) {
                    opts.rephase = false;
                } else if (strcmp(long_options[option_index].name, "rephase-interval") == 0) {
                    opts.rephase_interval = (uint32_t)atol(optarg);
                } else if (strcmp(long_options[option_index].name, "max-lbd") == 0) {
                    opts.max_lbd = (uint32_t)atol(optarg);
                } else if (strcmp(long_options[option_index].name, "glue-lbd") == 0) {
                    opts.glue_lbd = (uint32_t)atol(optarg);
                } else if (strcmp(long_options[option_index].name, "reduce-fraction") == 0) {
                    opts.reduce_fraction = atof(optarg);
                } else if (strcmp(long_options[option_index].name, "reduce-interval") == 0) {
                    opts.reduce_interval = (uint32_t)atol(optarg);
                } else if (strcmp(long_options[option_index].name, "reduce-increment") == 0) {
                    opts.reduce_increment = (uint32_t)strtoul(optarg, NULL, 10);
                } else if (strcmp(long_options[option_index].name, "binary-minimize") == 0) {
                    opts.binary_minimize = true;
                } else if (strcmp(long_options[option_index].name, "no-binary-minimize") == 0) {
                    opts.binary_minimize = false;
                } else if (strcmp(long_options[option_index].name, "iterative-minimize") == 0) {
                    opts.iterative_minimize = true;
                } else if (strcmp(long_options[option_index].name, "protect-used") == 0) {
                    opts.protect_used = true;
                } else if (strcmp(long_options[option_index].name, "no-protect-used") == 0) {
                    opts.protect_used = false;
                } else if (strcmp(long_options[option_index].name, "dynamic-lbd") == 0) {
                    opts.dynamic_lbd = true;
                } else if (strcmp(long_options[option_index].name, "no-dynamic-lbd") == 0) {
                    opts.dynamic_lbd = false;
                } else if (strcmp(long_options[option_index].name, "minimize-budget") == 0) {
                    opts.minimize_budget = (uint32_t)strtoul(optarg, NULL, 10);
                } else if (strcmp(long_options[option_index].name, "no-minimize") == 0) {
                    opts.minimize = false;
                } else if (strcmp(long_options[option_index].name, "shrink") == 0) {
                    opts.shrink = true;
                } else if (strcmp(long_options[option_index].name, "no-shrink") == 0) {
                    opts.shrink = false;
                } else if (strcmp(long_options[option_index].name, "no-subsumption") == 0) {
                    opts.subsumption = false;
                } else if (strcmp(long_options[option_index].name, "no-bce") == 0) {
                    opts.bce = false;
                } else if (strcmp(long_options[option_index].name, "elim") == 0) {
                    opts.elim = true;
                } else if (strcmp(long_options[option_index].name, "no-elim") == 0) {
                    opts.elim = false;
                } else if (strcmp(long_options[option_index].name, "elim-max-occ") == 0) {
                    opts.elim_max_occ = (uint32_t)atol(optarg);
                } else if (strcmp(long_options[option_index].name, "elim-grow") == 0) {
                    opts.elim_grow = (uint32_t)atol(optarg);
                } else if (strcmp(long_options[option_index].name, "equiv") == 0) {
                    opts.equiv = true;
                } else if (strcmp(long_options[option_index].name, "equiv-budget") == 0) {
                    overrides.equiv_budget = true;
                    opts.equiv_budget = strtoull(optarg, NULL, 10);
                } else if (strcmp(long_options[option_index].name, "no-probing") == 0) {
                    opts.probing = false;
                } else if (strcmp(long_options[option_index].name, "sbva") == 0) {
                    opts.sbva = true;
                } else if (strcmp(long_options[option_index].name, "support-budget") == 0) {
                    opts.support_budget = (uint32_t)strtoul(optarg, NULL, 10);
                } else if (strcmp(long_options[option_index].name, "no-circuit") == 0) {
                    opts.circuit = false;
                } else if (strcmp(long_options[option_index].name, "no-matching") == 0) {
                    opts.matching = false;
                } else if (strcmp(long_options[option_index].name, "no-gauss") == 0) {
                    opts.no_gauss = true;
                } else if (strcmp(long_options[option_index].name, "adaptive-gauss") == 0) {
                    opts.adaptive_gauss = true;
                } else if (strcmp(long_options[option_index].name, "no-sbva") == 0) {
                    opts.sbva = false;
                } else if (strcmp(long_options[option_index].name, "sym") == 0) {
                    opts.sym = true;
                } else if (strcmp(long_options[option_index].name, "no-sym") == 0) {
                    opts.sym = false;
                } else if (strcmp(long_options[option_index].name, "inprocess") == 0) {
                    opts.inprocess = true;
                } else if (strcmp(long_options[option_index].name, "no-inprocess") == 0) {
                    opts.inprocess = false;
                } else if (strcmp(long_options[option_index].name, "inprocess-interval") == 0) {
                    opts.inprocess_interval = (uint32_t)atol(optarg);
                } else if (strcmp(long_options[option_index].name, "no-choice-walk") == 0) {
                    opts.choice_walk = false;
                } else if (strcmp(long_options[option_index].name, "weighted-walk") == 0) {
                    opts.auto_weighted_walk = false;
                    opts.weighted_walk = (uint32_t)strtoul(optarg, NULL, 10);
                } else if (strcmp(long_options[option_index].name, "no-exact-cover") == 0) {
                    opts.exact_cover = 0;
                } else if (strcmp(long_options[option_index].name, "cover-walk") == 0) {
                    opts.wide_cover_only = false;
                    opts.cover_walk = (uint32_t)strtoul(optarg, NULL, 10);
                } else if (strcmp(long_options[option_index].name, "local-search") == 0) {
                    opts.local_search = true;
                } else if (strcmp(long_options[option_index].name, "ls-interval") == 0) {
                    opts.ls_interval = (uint32_t)atol(optarg);
                } else if (strcmp(long_options[option_index].name, "ls-max-flips") == 0) {
                    opts.ls_max_flips = (uint32_t)atol(optarg);
                } else if (strcmp(long_options[option_index].name, "ls-save-phases") == 0) {
                    opts.ls_save_phases = true;
                } else if (strcmp(long_options[option_index].name, "ls-noise") == 0) {
                    opts.ls_noise = atof(optarg);
                } else if (strcmp(long_options[option_index].name, "proof") == 0) {
                    opts.proof_path = optarg;
#ifdef BSAT_BLOCK_DIAGNOSTICS
                } else if (strcmp(long_options[option_index].name, "no-periodic-bve") == 0) {
                    opts.skip_periodic_bve = true;
                } else if (strcmp(long_options[option_index].name, "no-startup-bve") == 0) {
                    opts.skip_startup_bve = true;
                } else if (strcmp(long_options[option_index].name, "preserve-wide-singletons") == 0) {
                    opts.preserve_wide_singletons = true;
#endif
                } else if (strcmp(long_options[option_index].name, "accounting") == 0) {
                    opts.accounting = true;
                } else if (strcmp(long_options[option_index].name, "binary-proof") == 0) {
                    opts.binary_proof = true;
                } else if (strcmp(long_options[option_index].name, "lrat") == 0) {
                    opts.lrat_path = optarg;
                } else if (strcmp(long_options[option_index].name, "binary-lrat") == 0) {
                    opts.binary_lrat = true;
                } else if (strcmp(long_options[option_index].name, "opb") == 0) {
                    opb_mode = true;
                } else if (strcmp(long_options[option_index].name, "maxsat") == 0) {
                    maxsat_mode = true;
                } else if (strcmp(long_options[option_index].name, "models") == 0) {
                    models_mode = true;
                    if (strcmp(optarg, "all") == 0) {
                        models_limit = 0;
                    } else {
                        char *end = NULL; errno = 0;
                        unsigned long long v = strtoull(optarg, &end, 10);
                        if (errno || end == optarg || *end != '\0') {
                            fprintf(stderr, "Error: invalid --models value: %s\n", optarg);
                            return 1;
                        }
                        models_limit = (uint64_t)v;
                    }
                } else if (strcmp(long_options[option_index].name, "project") == 0) {
                    project_spec = optarg;
                } else if (strcmp(long_options[option_index].name, "backbone") == 0) {
                    backbone_mode = true;
                } else if (strcmp(long_options[option_index].name, "mus") == 0) {
                    mus_mode = true;
                }
                break;

            }
            case '?':
                // Unknown option
                return 1;
        }
    }

    if (opts.ai_rank && opts.ai_reuse) {
        fprintf(stderr, "Error: select only one of --ai-rank and --ai-reuse\n");
        return 1;
    }
#ifdef BSAT_TRAIN_HORIZON
    opts.horizon = getenv("BSAT_WINDOWS") != NULL;
#endif
    if (fixed_preprocess) opts.adaptive_passes = opts.lean_startup = opts.adaptive_preprocess = opts.deferred_preprocess = opts.work_preprocess = false;
    if (overrides.branching) opts.decision_guard = opts.adaptive_branch = opts.periodic_branch = false;
    Profile selector = (Profile)profile;
    if (profile == ASSIGNMENT) selector = TIMED;
    if (profile == HYBRID) selector = RACE;
    bool diverse = selector == PROFILE_DIVERSE || selector == PROFILE_DIVERSE_RULES;
    bool row_search = selector == ROW_SEARCH || selector == ROW_MIXED || selector == RELATIONS;
    bool competition = competition_profile(selector);
    bool specialists = selector == SPECIALISTS || selector == MIXED || row_search || competition;
    bool route = selector == PROFILE_ROUTER || selector == PROFILE_ROUTER_RULES || specialists;
    bool select_profile = selector == AUTOMATIC || selector == TIMED || selector == SCALED || selector == RACE;
    profile_apply(profile, &opts, overrides);
    if (opts.backbone_target && !opts.backbone) {
        fprintf(stderr, "Error: --backbone-target requires an active backbone profile\n");
        return 1;
    }
    if (heap_after_set && !opts.horizon_heap) {
        fprintf(stderr, "Error: --heap-after requires an active horizon-heap profile\n");
        return 1;
    }
    if (((opts.general & GENERAL_PHASE) && (opts.ai_phase || opts.backbone)) ||
        ((opts.general & GENERAL_ORDER) && opts.ai_order) ||
        ((opts.general & GENERAL_RETAIN) && (opts.ai_rank || opts.ai_reuse || profile == ONLINE))) {
        fprintf(stderr, "Error: choose only one predictor for each general head\n");
        return 1;
    }
    if ((opts.continuation && profile != ONLINE) ||
        (opts.excluded_actions & (1u << opts.continuation))) {
        fprintf(stderr, "Error: continuation requires a compatible online profile\n");
        return 1;
    }
    if (show_profile && optind == argc && !features) {
        if (opts.lrat_path) solver_configure_lrat(&opts);
        profile_show(profile, &opts);
        return 0;
    }
    // Check for input file
    if (optind >= argc) {
        fprintf(stderr, "Error: No input file specified\n");
        print_usage(argv[0]);
        return 1;
    }

    const char* input_file = argv[optind];
    if (!opb_mode && !maxsat_mode) {
        size_t flen = strlen(input_file);
        if (flen >= 4 && strcmp(input_file + flen - 4, ".opb") == 0) {
            opb_mode = true;
        } else if (flen >= 5 && strcmp(input_file + flen - 5, ".wcnf") == 0) {
            maxsat_mode = true;
        }
    }

    struct stat input_stat, proof_stat;
    if (opts.proof_path && !stat(input_file,&input_stat) && !stat(opts.proof_path,&proof_stat) &&
        input_stat.st_dev==proof_stat.st_dev && input_stat.st_ino==proof_stat.st_ino) {
        fprintf(stderr,"Error: input and proof must be different files\n");return 1;
    }

    if (opts.lrat_path && !stat(input_file,&input_stat) && !stat(opts.lrat_path,&proof_stat) &&
        input_stat.st_dev==proof_stat.st_dev && input_stat.st_ino==proof_stat.st_ino) {
        fprintf(stderr,"Error: input and lrat proof must be different files\n");return 1;
    }

    if (num_threads > 1 && (opts.proof_path || opts.lrat_path)) {
        fprintf(stderr, "Error: --proof/--lrat is not supported with --threads > 1\n");
        return 1;
    }

    /* Validate modes before any constructor can truncate a proof file. */
    int queries = models_mode + backbone_mode + mus_mode;
    bool proof = opts.proof_path || opts.lrat_path;
    if ((opts.no_congruence && opts.congruence) || (opts.no_gauss && opts.adaptive_gauss) ||
        (profile == ONLINE && (queries || opb_mode || maxsat_mode || num_threads > 1 || portfolio_seconds)) ||
        ((features || opts.training_trace || show_profile || route || diverse || selector == PROFILE_WALK_TIME || select_profile) && (opb_mode || maxsat_mode)) ||
        (opts.training_trace && (num_threads > 1 || portfolio_seconds || queries)) ||
        queries + opb_mode + maxsat_mode > 1 || (project_spec && !models_mode) ||
        (opts.proof_path && opts.lrat_path) ||
        ((proof || num_threads > 1 || portfolio_seconds) && (queries || opb_mode || maxsat_mode)) ||
        (opts.lrat_path && portfolio_seconds) ||
        (num_threads > 1 && portfolio_seconds)) {
        fprintf(stderr, "Error: incompatible input, query, portfolio or proof modes\n");
        return 1;
    }

    if (maxsat_mode) {
        MaxSatInstance inst;
        if (!maxsat_parse_file(&inst, input_file)) {
            fprintf(stderr, "Error parsing WCNF file: %s\n", input_file);
            return 1;
        }
        MaxSatResult res = maxsat_solve(&inst, &opts);
        int exit_code = 0;
        if (res.status == TRUE) {
            printf("%s\n", res.optimum ? "s OPTIMUM FOUND" : "s SATISFIABLE");
            if (res.model) {
                printf("v ");
                for (Var v = 1; v <= inst.num_vars; ++v) {
                    putchar(res.model[v] == TRUE ? '1' : '0');
                }
                putchar('\n');
            }
            if (opts.stats && !opts.quiet) {
                printf("c MaxSAT cost=%llu lower_bound=%llu cores=%u solves=%u\n",
                       (unsigned long long)res.cost, (unsigned long long)res.lower_bound,
                       res.cores, res.solves);
            }
            exit_code = res.optimum ? 30 : 10;
        } else if (res.status == FALSE) {
            printf("s UNSATISFIABLE\n");
            exit_code = 20;
        } else {
            printf("s UNKNOWN\n");
            exit_code = 0;
        }
        maxsat_result_free(&res);
        maxsat_instance_free(&inst);
        return exit_code;
    }

    if (opb_mode) {
        PbInstance inst;
        if (!pb_parse_opb_file(&inst, input_file)) {
            fprintf(stderr, "Error parsing OPB file: %s\n", input_file);
            return 1;
        }
        PbSolveResult res = pb_solve_opb(&inst, &opts);
        int exit_code = 0;
        if (res.status == TRUE) {
            printf("%s\n", (inst.has_objective && res.optimum) ? "s OPTIMUM FOUND" : "s SATISFIABLE");
            if (res.best_model) {
                printf("v ");
                for (Var v = 1; v <= inst.num_vars; ++v) {
                    printf("%sx%u ", res.best_model[v] == TRUE ? "" : "-", v);
                    if (v % 20 == 0 && v < inst.num_vars) printf("\nv ");
                }
                printf("\n");
            }
            exit_code = (inst.has_objective && res.optimum) ? 30 : 10;
        } else if (res.status == FALSE) {
            printf("s UNSATISFIABLE\n");
            exit_code = 20;
        } else {
            printf("s UNKNOWN\n");
            exit_code = 0;
        }
        pb_solve_result_free(&res);
        pb_instance_free(&inst);
        return exit_code;
    }

    // Print header
    if (!opts.quiet) {
        printf("c BSAT Competition Solver v%s\n", BSAT_VERSION_STRING);
        printf("c PID: %d (send SIGUSR1 for progress: kill -USR1 %d)\n", getpid(), getpid());
        printf("c Reading from %s\n", input_file);
    }

    // Create solver
    Solver* solver = solver_new_with_opts(&opts);
    if (!solver) {
        fprintf(stderr, "Error: Failed to create solver\n");
        return 1;
    }

    // Parse input file (supports standard DIMACS CNF and CryptoMiniSat XOR-CNF "x ... 0")
    uint32_t header_vars = 0;
    DimacsError err = dimacs_parse_file_xor(solver, input_file, &header_vars);
    if (err != DIMACS_OK) {
        fprintf(stderr, "Error parsing DIMACS file: %s\n", dimacs_error_string(err));
        solver_free(solver);
        return 1;
    }

    float x[FEATURE_COUNT];
    if (features || opts.training_trace || diverse || select_profile)
        formula_features(solver, x);
    if (diverse) {
        float scores[4] = {0};
        profile = ai_diverse(solver, x, selector == PROFILE_DIVERSE_RULES, scores);
        if (opts.training_trace && selector == PROFILE_DIVERSE)
            printf("c diverse-logits %.9g %.9g %.9g %.9g\n",
                   scores[0], scores[1], scores[2], scores[3]);
        if (opts.stats && !opts.quiet) {
            printf("c diverse-choice %s\n", profile == ASSIGNMENT ? "assignment" :
                   profile == RANDOM_CNF ? "random" :
                   profile == PROFILE_ROUTER_RULES ? "router-rules" : "default");
            fflush(stdout);
        }
        /* Reuse each profile's ordinary second-stage selector and CLI overrides. */
        profile_apply(profile, &solver->opts, overrides);
        if (opts.lrat_path) solver_configure_lrat(&solver->opts);
        route = profile == PROFILE_ROUTER_RULES;
        select_profile = profile == ASSIGNMENT;
        selector = select_profile ? TIMED : (Profile)profile;
    }
    if (select_profile) {
        float scores[PROFILE_COUNT];
        profile = ai_select(selector, x, scores);
        profile_apply(profile, &solver->opts, overrides);
        if (opts.lrat_path) solver_configure_lrat(&solver->opts);
        if (opts.training_trace) {
            printf("c logits");
            for (unsigned i = 0; i < PROFILE_COUNT; ++i) printf(" %.9g", scores[i]);
            puts("");
        }
    }
    if (selector == PROFILE_WALK_TIME) {
        profile = ai_runtime(solver);
        profile_apply(profile, &solver->opts, overrides);
        if (opts.lrat_path) solver_configure_lrat(&solver->opts);
    }
    if (route) {
        float logits[4] = {0};
        profile = specialists ? profile_specialist(solver, selector, overrides) :
                  ai_route(solver, selector == PROFILE_ROUTER_RULES, logits);
        /* Keep the row checks when the automatic entry selects a
           direct walk. The route is the extra pass, as in relations. */
        if (competition && profile == DIRECT_WALK)
            profile_apply(RELATIONS, &solver->opts, overrides);
        if ((selector == MIXED || selector == ROW_MIXED) && profile == PROFILE_DEFAULT &&
            solver->opts.preprocess_budget &&
            !solver->opts.lrat_path && !solver->lrat) {
            profile = PAIRED_MODES;
            profile_apply(BINARY_COVER, &solver->opts, overrides);
        }
        if (competition && profile == GROUP_COVER)
            solver->opts.cover_squares = true;
        /* Grid recovery is common to all competition profiles. */
        if (competition && profile == PACKING_SWEEP) {
            if ((selector == COMPETITION_PACKING || selector == COMPETITION_ADAPTIVE)
                && solver_recognizes_packing(solver))
                profile_apply(PACKING_SWEEP, &solver->opts, overrides);
            solver->opts.packing = true;
            solver->opts.packing_sweep = true;
            solver->opts.packing_grid = true;
        } else profile_apply(profile, &solver->opts, overrides);
        /* The constructor copied the decay before DIMACS classification. */
        if (specialists) solver->order.var_decay = solver->opts.var_decay;
        if (opts.lrat_path) solver_configure_lrat(&solver->opts);
        if (opts.training_trace && !specialists)
            printf("c route-logits %.9g %.9g %.9g %.9g\n",
                   logits[0], logits[1], logits[2], logits[3]);
        if (opts.stats && !opts.quiet) {
            printf("c route %s\n", profile_name(profile));
            fflush(stdout);
        }
    }
    if (show_profile) {
        profile_show(profile, &solver->opts);
        if (competition && selector != COMPETITION_AUTO && selector != COMPETITION_PACKING)
            printf("c search mirror-choices=%d chrono=%d factor-max-variables=%u\n",
                   solver->opts.mirror_choices, solver->opts.chrono, solver->opts.factor_max_variables);
    }
    if (features || opts.training_trace) {
        printf("c features");
        for (unsigned i = 0; i < FEATURE_COUNT; ++i) printf(" %.9g", x[i]);
        puts("");
        if (features) { solver_free(solver); return 0; }
    }
    if (!opts.quiet) {
        printf("c Variables: %u\n", solver->num_vars);
        printf("c Clauses:   %u\n", solver->num_clauses);
        printf("c\n");
    }

    if (opts.accounting && !opts.quiet) {
        puts("c Accounting checkpoint: parsed");
        solver_print_accounting(solver);
    }

    if (models_mode) {
        Var *pvars = NULL;
        uint32_t npvars = 0, pcap = 0;
        if (project_spec) {
            const char *p = project_spec;
            while (*p) {
                while (*p == ',' || *p == ' ') p++;
                if (!*p) break;
                char *end = NULL; errno = 0;
                unsigned long v = strtoul(p, &end, 10);
                if (errno || end == p || v == 0 || v > solver->num_vars || (*end && *end != ',' && *end != ' ')) {
                    fprintf(stderr, "Error: invalid variable in --project: %s\n", project_spec);
                    free(pvars); solver_free(solver); return 1;
                }
                if (npvars == pcap) {
                    uint32_t nc = pcap ? pcap * 2u : 16u;
                    Var *nv = realloc(pvars, (size_t)nc * sizeof *nv);
                    if (!nv) { free(pvars); solver_free(solver); return 1; }
                    pvars = nv; pcap = nc;
                }
                pvars[npvars++] = (Var)v;
                p = end;
            }
        }
        bool qflag = opts.quiet;
        AllSatResult ar = bsat_enumerate_models(solver, header_vars ? header_vars : solver->num_vars,
                                                pvars, npvars, models_limit, &opts,
                                                cli_print_model_cb, &qflag);
        free(pvars);
        if (ar.status == TRUE) {
            printf("s SATISFIABLE\n");
            printf("c Models enumerated: %llu (%s, solves=%u)\n",
                   (unsigned long long)ar.count, ar.complete ? "complete" : "partial", ar.solves);
            solver_free(solver);
            return 10;
        } else if (ar.status == FALSE) {
            printf("s UNSATISFIABLE\n");
            solver_free(solver);
            return 20;
        }
        printf("s UNKNOWN\n");
        solver_free(solver);
        return 0;
    }

    if (backbone_mode) {
        BackboneResult br = bsat_compute_backbone(solver, header_vars ? header_vars : solver->num_vars, &opts);
        int rc = 0;
        if (br.status == TRUE) {
            printf("s SATISFIABLE\n");
            printf("b ");
            for (uint32_t i = 0; i < br.size; ++i) printf("%d ", toDimacs(br.lits[i]));
            printf("0\n");
            if (!opts.quiet) {
                printf("c Backbone size: %u (%s, solves=%u, flip_dropped=%u)\n",
                       br.size, br.complete ? "exact" : "partial", br.solves, br.flip_dropped);
            }
            rc = 10;
        } else if (br.status == FALSE) {
            printf("s UNSATISFIABLE\n");
            rc = 20;
        } else {
            printf("s UNKNOWN\n");
        }
        bsat_backbone_result_free(&br);
        solver_free(solver);
        return rc;
    }

    if (mus_mode) {
        MusResult mr = bsat_compute_mus(solver, header_vars ? header_vars : solver->num_vars, &opts);
        int rc = 0;
        if (mr.status == FALSE) {
            printf("s UNSATISFIABLE\n");
            printf("m ");
            for (uint32_t i = 0; i < mr.size; ++i) printf("%u ", mr.clause_ids[i] + 1u); /* 1-based clause IDs */
            printf("0\n");
            if (!opts.quiet) {
                printf("c MUS size: %u / %u clauses (%s, solves=%u, rotated=%u)\n",
                       mr.size, mr.orig_clauses, mr.minimal ? "minimal" : "partial", mr.solves, mr.rotated);
            }
            rc = 20;
        } else if (mr.status == TRUE) {
            printf("s SATISFIABLE\n");
            rc = 10;
        } else {
            printf("s UNKNOWN\n");
        }
        bsat_mus_result_free(&mr);
        solver_free(solver);
        return rc;
    }

    // The executable owns its progress signal; the library never installs it.
#ifdef BSAT_SEARCH_DIAGNOSTICS
    trace_search = opts.accounting && num_threads == 1 && !portfolio_seconds &&
                   getenv("BSAT_TRACE_SEARCH") != NULL;
#endif
    install_signal_handlers();
    solver_set_terminate(solver,solver,cli_progress);
    // Solve
    double start_time = (double)clock() / CLOCKS_PER_SEC;
    lbool result = (num_threads > 1)
        ? solver_solve_parallel(solver, num_threads)
        : (portfolio_seconds ? solver_solve_portfolio(solver, portfolio_seconds) : solver_solve(solver));
    double solve_time = (double)clock() / CLOCKS_PER_SEC - start_time;

#ifdef BSAT_SEARCH_DIAGNOSTICS
    if (trace_search && !solver->error) trace_sample(solver, true);
#endif
    if (solver->error) fprintf(stderr, "Error: solver allocation, certificate, or model validation failure\n");
    // Print result
    if (result == TRUE) {
        printf("s SATISFIABLE\n");

        // Print model
        printf("v ");
        int vars_per_line = 0;
        Var model_vars = solver->factor_original_vars ? solver->factor_original_vars : solver->num_vars;
        if (header_vars && header_vars < model_vars) model_vars = header_vars;
        for (Var v = 1; v <= model_vars; v++) {
            lbool val = solver_model_value(solver, v);
            if (val == TRUE) {
                printf("%u ", v);
            } else if (val == FALSE) {
                printf("-%u ", v);
            } else {
                // Variable doesn't appear in formula - set to false
                printf("-%u ", v);
            }

            vars_per_line++;
            if (vars_per_line >= 20) {
                printf("\nv ");
                vars_per_line = 0;
            }
        }
        printf("0\n");
    } else if (result == FALSE) {
        printf("s UNSATISFIABLE\n");
    } else {
        printf("s UNKNOWN\n");
    }

    // Print statistics
    if (opts.training_trace) {
        printf("c finish %.9f\n", solve_time);
        printf("c activity");
        for (Var v = 1; v <= solver->num_vars; ++v) printf(" %.8g", (double)solver->vars[v].activity);
        puts("");
    }
    if (opts.stats && !opts.quiet) {
        printf("c\n");
        printf("c CPU time:         %.3f s\n", solve_time);
        solver_print_stats(solver);
        if (opts.accounting) {
            puts("c Accounting checkpoint: final");
            solver_print_accounting(solver);
        }
    }

    // Clean up
    bool failed = solver->error;
    solver_free(solver);
    if (failed) return 1;

    return (result == TRUE || result == FALSE) ? 10 + (result == TRUE ? 0 : 10) : 0;
}
