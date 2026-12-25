/*********************************************************************
 * BSAT Competition Solver - Arena Memory Allocator
 *
 * Efficient memory management for clauses using a single contiguous
 * memory region. This improves cache locality and reduces fragmentation.
 *********************************************************************/

#ifndef BSAT_ARENA_H
#define BSAT_ARENA_H

#include "types.h"
#include <stdlib.h>
#include <string.h>

/*********************************************************************
 * Arena Structure
 *********************************************************************/

typedef struct Arena {
    uint32_t records, deleted_records; // Include tombstones until collection
    bool verbose;
    uint32_t* memory;      // Contiguous memory block
    size_t    size;        // Current size in uint32_t units
    size_t    capacity;    // Total capacity in uint32_t units
    size_t    wasted;      // Wasted space from deletions
    uint32_t  num_growths; // Number of times arena was expanded
    size_t    peak_size;   // Peak size reached (for stats)
} Arena;

/*********************************************************************
 * Clause Header Structure
 *
 * Stored inline before clause literals in arena.
 * Compact representation to minimize memory overhead.
 *********************************************************************/

typedef struct ClauseHeader {
    uint32_t size     : 28;  // Number of literals (max 268M)
    uint32_t flags    : 4;   // Clause flags (learned, deleted, etc.)
    uint32_t search;         // Circular watch search cursor
    uint32_t lbd      : 28;  // Literal Block Distance score
    uint32_t used     : 2;   // Use credit (0..2), or 3 for a single conflict reprieve
    uint32_t vivified : 1;   // Already vivified marker
    uint32_t hyper    : 1;   // Reserved / hyper-binary flag
    float    activity;       // Clause activity for deletion
#ifdef BSAT_SEARCH_DIAGNOSTICS
    /* Arena records are only 4-byte aligned: do not put uint64_t here. */
#ifdef BSAT_TRAIN_REUSE
    /* A snapshot travels with its clause through arena compaction. */
    uint32_t sample_size, sample_lbd, sample_used;
    float sample_activity;
#endif
    uint32_t born_lo, born_hi;
    uint32_t scans, units, analyses;
    uint32_t conflicts, recent_use; /* Bits: propagation=1, analysis=2, conflict=4. */
    uint32_t strengthened; /* Diagnostic lineage, preserved by arena GC. */
#endif
} ClauseHeader;

// Get clause header from CRef
#define CLAUSE_HEADER(arena, cref) ((ClauseHeader*)&(arena)->memory[cref])

// Get literals array from CRef
#define CLAUSE_LITS(arena, cref) ((Lit*)&(arena)->memory[cref + sizeof(ClauseHeader)/sizeof(uint32_t)])

// Get clause size from CRef
#define CLAUSE_SIZE(arena, cref) (CLAUSE_HEADER(arena, cref)->size)

// Calculate total memory needed for a clause
static inline size_t clause_bytes(uint32_t size) {
    return sizeof(ClauseHeader) + size * sizeof(Lit);
}

/*********************************************************************
 * Arena Operations
 *********************************************************************/

// Estimate good initial arena size based on problem size
size_t estimate_arena_size(uint32_t num_clauses, uint32_t num_vars);

// Initialize arena with initial capacity
Arena* arena_init(size_t initial_capacity);

// Reserve capacity to avoid repeated growth (like std::vector::reserve)
bool arena_reserve(Arena* arena, size_t min_capacity);

/* Fresh input includes one terminator per row. Replace each terminator
   with a full header and include the invalid word at offset zero.
   Normalization can discard rows, so fall back to ordinary growth if
   this upper bound exceeds the arena limit or the previous capacity. */
static inline bool arena_reserve_input(Arena *arena, size_t words, uint32_t rows, size_t ceiling) {
    uint64_t headers = (uint64_t)rows * (sizeof(ClauseHeader) / sizeof(uint32_t) - 1);
    if (words >= ceiling || headers >= ceiling - words) return true;
    return arena_reserve(arena, 1 + words + (size_t)headers);
}

// Free arena and all its memory
void arena_free(Arena* arena);

// Allocate space for a new clause
// Returns INVALID_CLAUSE on failure
CRef arena_alloc(Arena* arena, const Lit* lits, uint32_t size, bool learned);

// Mark clause as deleted (doesn't free memory immediately)
void arena_delete(Arena* arena, CRef cref);

// Relocation requires all solver references; see solver_collect_garbage().

// Get current memory usage statistics
typedef struct {
    size_t total_bytes;     // Total allocated memory
    size_t used_bytes;      // Currently used memory
    size_t wasted_bytes;    // Wasted from deletions
    uint32_t num_clauses;   // Number of active clauses
} ArenaStats;

ArenaStats arena_stats(const Arena* arena);

/*********************************************************************
 * Inline Helper Functions
 *********************************************************************/

// Check if clause is deleted
static inline bool clause_deleted(const Arena* arena, CRef cref) {
    return (CLAUSE_HEADER(arena, cref)->flags & CLAUSE_DELETED) != 0;
}

// Check if clause is learned
static inline bool clause_learned(const Arena* arena, CRef cref) {
    return (CLAUSE_HEADER(arena, cref)->flags & CLAUSE_LEARNED) != 0;
}

// Get clause LBD
static inline uint32_t clause_lbd(const Arena* arena, CRef cref) {
    return CLAUSE_HEADER(arena, cref)->lbd;
}

// Set clause LBD
static inline void set_clause_lbd(Arena* arena, CRef cref, uint32_t lbd) {
    CLAUSE_HEADER(arena, cref)->lbd = lbd > ((1u << 28) - 1) ? ((1u << 28) - 1) : lbd;
}

// Get clause activity
static inline float clause_activity(const Arena* arena, CRef cref) {
    return CLAUSE_HEADER(arena, cref)->activity;
}

// Bump clause activity
static inline void bump_clause_activity(Arena* arena, CRef cref, float inc) {
    CLAUSE_HEADER(arena, cref)->activity += inc;
}

#endif // BSAT_ARENA_H
