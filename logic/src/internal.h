#ifndef BL_INTERNAL_H
#define BL_INTERNAL_H
#include "bsat_logic.h"

typedef enum {
    VAR, CONSTANT, NOT, AND, OR, XOR, IMPLIES, EQ, ITE, ADD, ULT,
    BVNOT, BVAND, BVOR, BVXOR, CONCAT, EXTRACT,
    SLT, BVNEG, SUB, SHL, LSHR, ASHR, MUL, DIVREM
} bl_op;

/* Values fitting in one limb stay inline. An allocated array contains all
   the limbs (low first). Width belongs to the term, even for a zero value. */
typedef struct {
    uint64_t small, *wide;
} bl_word;

static inline size_t limbs(unsigned width) {
    return width ? (width - 1) / 64 + 1 : 1;
}
static inline uint64_t high_mask(unsigned width) {
    return UINT64_MAX >> ((64 - width % 64) % 64);
}
static inline const uint64_t *digits(const bl_word *v) {
    return v->wide ? v->wide : &v->small;
}
static inline bool bit_at(const uint64_t *v, unsigned i) {
    return (v[i / 64] >> (i % 64)) & 1;
}

/* Width zero denotes Bool, distinct from a one-bit word. Children
   always have smaller IDs than their parents. */
struct bl_term {
    bl_context *owner;
    size_t id;
    bl_op op;
    unsigned width;
    bl_expr a, b, c;
    bl_word number; /* Literal value, or the low index for EXTRACT. */
    size_t hash;
    struct bl_term *next;
    char name[];
};

typedef struct {
    bool used, ready, needed;
    unsigned char facts; /* Per-query word facts used only by lowering. */
    uint32_t upper; /* Unsigned bound during lowering, UINT32_MAX if unknown. */
    size_t offset;
    bl_word value;
} bl_slot;

struct bl_context {
    struct bl_term **terms, **buckets;
    size_t count, capacity;
    const char *error;
    bl_slot *model;
    size_t model_size;
    bool simplify;
    bool incremental;
    struct bsat *retained;
    int (*prefix)[3];
    size_t prefix_count;
    int introduced;
    bl_limits limits;
    bl_search_stats search;
    bool stopped;
};

static inline bool cancelled(bl_context *ctx) {
    if (ctx->limits.cancel && ctx->limits.cancel(ctx->limits.state)) ctx->stopped = true;
    return ctx->stopped;
}

typedef struct {
    int x, y, z, result;
    bl_op op;
} bl_gate;

typedef struct {
    bl_slot *slots;
    size_t slot_count;
    int *bits;
    int (*clauses)[3]; /* Zero padding after the last literal. */
    size_t count, capacity;
    int variables;
    bl_gate *cache;
    int *aliases;
    size_t mask;
    bool reduce_words;
    bool direct_carry; /* Use majority gates for carries and borrows. */
    bool fits_cache; /* Arithmetic or ITE circuit fits the ordinary gate table. */
} bl_cnf;

static inline unsigned bit_count(bl_expr t) { return t->width ? t->width : 1; }

void bl_free_slots(bl_slot *slots, size_t count);
/* CLI-owned contexts only. The caller must drop every reference to
   terms allocated at or after mark before reclaiming that suffix. */
void bl_rewind(bl_context *ctx, size_t mark);
void bl_fail(bl_context *ctx, const char *reason);
bool bl_lower(bl_context *ctx, bl_expr root, bl_cnf *cnf);
void bl_release(bl_cnf *cnf);
/* Complete the last model for frontend queries. Keep bl_value restricted
   to terms reachable at solve time, even after this internal extension. */
bool bl_complete_model(bl_context *ctx, const bl_expr *targets, size_t count);
/* Formal variables are fresh and consecutive, starting at first. */
bl_expr bl_instantiate(bl_context *ctx, bl_expr body, size_t first,
                       size_t arity, const bl_expr *args);
#endif
