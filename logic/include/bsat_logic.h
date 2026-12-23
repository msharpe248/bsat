#ifndef BSAT_LOGIC_H
#define BSAT_LOGIC_H

#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Experimental source API. One context owns its terms and last model.
   Serialize calls and never use a term after destroying its owner. */
typedef struct bl_context bl_context;
typedef const struct bl_term *bl_expr;
typedef enum { BL_ERROR = -1, BL_UNKNOWN = 0, BL_SAT = 10, BL_UNSAT = 20 } bl_result;

bl_context *bl_create(void);
void bl_destroy(bl_context *ctx);
/* Optional simplification during translation. Leaves source terms intact.
   Defaults to false. Applies to both checking and DIMACS export. */
void bl_set_simplify(bl_context *ctx, bool enabled);
/* Reuse an exact prefix of permanent gate definitions across checks.
   Disabled by default. Disabling releases all retained solver state. */
void bl_set_incremental(bl_context *ctx, bool enabled);
/* Zero disables a limit. Wire slots count reachable source bits. The
   variable ceiling uses the conservative unsimplified gate estimate.
   CPU milliseconds apply to SAT search. The borrowed callback must not
   reenter the context. A stopped check returns UNKNOWN and can be retried. */
typedef struct {
    size_t wires;
    uint64_t variables;
    uint32_t sat_ms;
    int (*cancel)(void *);
    void *state;
} bl_limits;
void bl_set_limits(bl_context *ctx, bl_limits limits);
/* SAT search portion of the last check. Zero before a search or if the
   backend cannot provide a snapshot. */
typedef struct {
    double cpu_seconds;
    uint64_t conflicts, decisions, propagations;
    bool reused;
} bl_search_stats;
bl_search_stats bl_last_search(const bl_context *ctx);
/* NULL on success. The first error persists until destruction. */
const char *bl_error(const bl_context *ctx);

/* Nonempty names are copied. Reusing a name requires the same sort.
   Constructors return NULL on error. Bit-vector widths must be positive.
   Constants must fit their requested width. bl_bv zero-extends for widths
   above 64. Allocation and SAT representation limits still apply. */
bl_expr bl_bool_var(bl_context *ctx, const char *name);
bl_expr bl_bv_var(bl_context *ctx, const char *name, unsigned width);
bl_expr bl_bool(bl_context *ctx, bool value);
bl_expr bl_bv(bl_context *ctx, unsigned width, uint64_t value);
/* Exactly ceil(width / 64) limbs, least significant first. Unused high
   bits must be zero. The context copies the supplied array. */
bl_expr bl_bv_words(bl_context *ctx, unsigned width, const uint64_t *words, size_t count);
bl_expr bl_not(bl_context *ctx, bl_expr a);
bl_expr bl_and(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_or(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_xor(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_implies(bl_context *ctx, bl_expr a, bl_expr b);
/* Equality needs matching sorts. The condition of ite is Boolean. */
bl_expr bl_eq(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_ite(bl_context *ctx, bl_expr condition, bl_expr yes, bl_expr no);
/* Equal-width words. Arithmetic wraps modulo 2^width. */
bl_expr bl_bvadd(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvneg(bl_context *ctx, bl_expr a);
bl_expr bl_bvsub(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvmul(bl_context *ctx, bl_expr a, bl_expr b);
/* Signed division truncates toward zero. Nonzero signed remainder follows
   the dividend, modulus follows the divisor. Division by zero follows
   SMT-LIB word semantics. Quotient and remainder share a double-width term. */
bl_expr bl_bvudiv(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvurem(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvsdiv(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvsrem(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvsmod(bl_context *ctx, bl_expr a, bl_expr b);
/* Boolean overflow predicates, using the indicated signed or unsigned
   interpretation. Product checks use a double-width intermediate. */
bl_expr bl_bvnego(bl_context *ctx, bl_expr a);
bl_expr bl_bvuaddo(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvsaddo(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvusubo(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvssubo(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvumulo(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvsmulo(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvsdivo(bl_context *ctx, bl_expr a, bl_expr b);
/* Comparisons return Bool. Signed order uses two's complement. */
bl_expr bl_bvult(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvule(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvugt(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvuge(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvslt(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvsle(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvsgt(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvsge(bl_context *ctx, bl_expr a, bl_expr b);
/* The distance is an unsigned word of the same width as a. Distances
   at or above that width give all fill bits (the sign bit for bvashr). */
bl_expr bl_bvshl(bl_context *ctx, bl_expr a, bl_expr distance);
bl_expr bl_bvlshr(bl_context *ctx, bl_expr a, bl_expr distance);
bl_expr bl_bvashr(bl_context *ctx, bl_expr a, bl_expr distance);
/* Bitwise operations preserve word width. */
bl_expr bl_bvnot(bl_context *ctx, bl_expr a);
bl_expr bl_bvand(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvor(bl_context *ctx, bl_expr a, bl_expr b);
bl_expr bl_bvxor(bl_context *ctx, bl_expr a, bl_expr b);
/* Concatenation places high above low. Extraction includes both endpoints,
   with bit 0 the least significant. A one-bit slice is still a word. */
bl_expr bl_concat(bl_context *ctx, bl_expr high, bl_expr low);
bl_expr bl_extract(bl_context *ctx, bl_expr a, unsigned high, unsigned low);
/* Repeat requires a positive count. Extension adds bits on the left.
   Rotations preserve width and reduce the distance modulo that width. */
bl_expr bl_repeat(bl_context *ctx, bl_expr a, unsigned count);
bl_expr bl_zero_extend(bl_context *ctx, bl_expr a, unsigned extra);
bl_expr bl_sign_extend(bl_context *ctx, bl_expr a, unsigned extra);
bl_expr bl_rotate_left(bl_context *ctx, bl_expr a, unsigned distance);
bl_expr bl_rotate_right(bl_context *ctx, bl_expr a, unsigned distance);

/* Each check replaces the previous query. Only a Boolean root is valid.
   SAT includes a successful source-level replay. UNSAT is uncertified. */
bl_result bl_check(bl_context *ctx, bl_expr root);
/* A conclusive UNSAT check exports the exact SAT query and binary DRAT
   to two new files for independent checking. Export errors are sticky
   and may leave partial files. SAT and UNKNOWN write nothing. */
bl_result bl_check_proof(bl_context *ctx, bl_expr root, const char *cnf, const char *drat);
/* Returns false without modifying *out if the term is outside the last
   SAT query, there is no model or the arguments are invalid. Bool is 0/1.
   bl_value rejects widths above 64 even when the result fits. */
bool bl_value(const bl_context *ctx, bl_expr term, uint64_t *out);
/* Same order and exact count as bl_bv_words. Bool uses one limb.
   Returns false without writing anything on failure. */
bool bl_value_words(const bl_context *ctx, bl_expr term, uint64_t *out, size_t count);
/* Export the same lowering without a solve. The caller owns the stream. */
bool bl_dimacs(bl_context *ctx, bl_expr root, FILE *out);

#ifdef __cplusplus
}
#endif
#endif
