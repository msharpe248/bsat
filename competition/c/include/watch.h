/*********************************************************************
 * BSAT Competition Solver - Watch Lists for Two-Watched Literals
 *
 * Efficient implementation of the two-watched literal scheme for
 * unit propagation. Uses blocking literals for cache optimization.
 *********************************************************************/

#ifndef BSAT_WATCH_H
#define BSAT_WATCH_H

#include "types.h"
#include "arena.h"

/*********************************************************************
 * Watch Structure
 *
 * Compact representation of a watched clause with blocking literal.
 * The blocking literal optimization avoids unnecessary clause visits.
 *********************************************************************/

typedef struct Watch {
    CRef cref;        // Clause reference
    Lit  blocker;     // Blocking literal (satisfied => skip clause)
} Watch;

/*********************************************************************
 * Watch List Structure
 *
 * Dynamic array of watches for each literal.
 * Indexed by literal value (toInt(lit)).
 *********************************************************************/

typedef struct WatchList {
    Watch*   watches;     // Dynamic array of watches
    uint32_t size;        // Current number of watches
    uint32_t capacity;    // Allocated capacity
} WatchList;

/*********************************************************************
 * Watch Manager
 *
 * Manages all watch lists for the solver.
 *********************************************************************/

typedef struct WatchManager {
    WatchList* lists;     // Array of watch lists (2 * num_vars)
    uint32_t   num_vars;  // Number of variables
    bool compact;        // Use smaller initial lists and 1.5x growth
    bool tight;            // Limit slack in large lists after two-pass allocation
    bool failed;         // Allocation failure must propagate as UNKNOWN
    /* Initial slices share one allocation. A list that outgrows its
       slice moves to independent storage without moving its neighbors. */
    Watch *pool;
    uint8_t *pooled;
    uint32_t pool_lists;
    size_t pool_size;
    uint64_t   updates;   // Statistics: watch updates
    uint64_t   visits;    // Statistics: clause visits
    uint64_t   skipped;   // Statistics: skipped by blocker
} WatchManager;

/*********************************************************************
 * Watch Manager Operations
 *********************************************************************/

// Initialize watch manager for given number of variables
WatchManager* watch_init(uint32_t num_vars);

// Resize watch manager to handle more variables (in-place, preserves existing watches)
bool watch_resize(WatchManager* wm, uint32_t new_num_vars);
bool watch_allocate_pool(WatchManager *wm);
bool watch_detach(WatchManager *wm, WatchList *wl, uint32_t capacity);

// Free watch manager and all watch lists
void watch_free(WatchManager* wm);

// Clear all watches (for restart/cleanup)
void watch_clear(WatchManager* wm);

// Add a watch for literal lit watching clause cref
// The blocker should be another literal in the clause
void watch_add(WatchManager* wm, Lit lit, CRef cref, Lit blocker);

// Remove all watches for a clause (when deleting clause)
void watch_remove_clause(WatchManager* wm, Arena* arena, CRef cref);

// Get watch list for a literal
static inline WatchList* watch_list(WatchManager* wm, Lit lit) {
    return &wm->lists[toInt(lit)];
}

/*********************************************************************
 * Watch List Operations
 *********************************************************************/

// Ensure watch list has capacity for at least one more watch
static inline bool watchlist_reserve_next(WatchManager *wm, WatchList* wl) {
    if (wl->size >= wl->capacity) {
        uint64_t cap = wl->capacity;
        uint64_t next = wm->compact ? (cap ? cap+(cap+1)/2 : 2) : (cap ? 2*cap : 4);
        if (wm->tight && cap >= 32) next = cap + (cap+3)/4;
        if (next > UINT32_MAX || next > SIZE_MAX / sizeof(Watch)) return false;
        uint32_t new_cap = (uint32_t)next;
        if (wm->pool && (size_t)(wl-wm->lists) < wm->pool_lists && wm->pooled[wl-wm->lists])
            return watch_detach(wm, wl, new_cap);
        Watch* new_watches = (Watch*)realloc(wl->watches, new_cap * sizeof(Watch));
        if (!new_watches) return false;
        wl->watches = new_watches;
        wl->capacity = new_cap;
    }
    return true;
}

// Remove watch at index i (swap with last and shrink)
static inline void watchlist_remove(WatchList* wl, uint32_t i) {
    ASSERT(i < wl->size);
    wl->watches[i] = wl->watches[--wl->size];
}

// Clear a watch list
static inline void watchlist_clear(WatchList* wl) {
    wl->size = 0;
}

/*********************************************************************
 * Binary Clause Optimization
 *
 * Binary clauses don't need full watch structure.
 * Store them implicitly in watch lists for faster propagation.
 *********************************************************************/

// Check if watch represents a binary clause
static inline bool is_binary_watch(Watch w) {
    return w.cref == INVALID_CLAUSE;
}

/* Arena references occupy at most 30 bits (MAX_CLAUSES). Keep the exact reason
   for learned binaries while dispatching them without inspecting the header. */
#define ARENA_BINARY_TAG (1u << 31)
_Static_assert(MAX_CLAUSES < ARENA_BINARY_TAG, "arena references must leave the binary tag free");

static inline bool is_arena_binary_watch(Watch w) {
    return w.cref != INVALID_CLAUSE && (w.cref & ARENA_BINARY_TAG) != 0;
}

static inline CRef watch_clause(Watch w) {
    return is_arena_binary_watch(w) ? w.cref & ~ARENA_BINARY_TAG : w.cref;
}

static inline CRef arena_binary_watch_ref(CRef cr) {
    ASSERT(cr < MAX_CLAUSES);
    return cr | ARENA_BINARY_TAG;
}

// Create binary watch (cref = INVALID_CLAUSE, blocker = other literal)
static inline Watch make_binary_watch(Lit other) {
    return (Watch){INVALID_CLAUSE, other};
}

// Get the implied literal from binary watch
static inline Lit binary_other(Watch w) {
    ASSERT(is_binary_watch(w));
    return w.blocker;
}

/*********************************************************************
 * Watch Statistics
 *********************************************************************/

typedef struct {
    uint64_t total_watches;   // Total number of watches
    uint64_t binary_watches;  // Number of binary clause watches
    uint64_t updates;         // Total watch updates
    uint64_t visits;          // Total clause visits
    uint64_t skipped;         // Clauses skipped by blocker
    double   skip_rate;       // Percentage of skipped visits
} WatchStats;

WatchStats watch_stats(const WatchManager* wm);

#endif // BSAT_WATCH_H
