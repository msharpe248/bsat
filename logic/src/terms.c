#include "internal.h"
#include <assert.h>
#include <limits.h>
#include <stdlib.h>
#include <string.h>

bl_context *bl_create(void) { return calloc(1, sizeof(bl_context)); }

void bl_free_slots(bl_slot *slots, size_t count) {
    if (!slots) return;
    for (size_t i = 0; i < count; ++i) free(slots[i].value.wide);
    free(slots);
}

/* All edges point towards smaller IDs. New entries go at the head of
   their bucket, including when grow() rehashes in ascending ID order.
   Remove newest first. Retained SAT clauses contain integers, no terms. */
void bl_rewind(bl_context *ctx, size_t mark) {
    assert(mark <= ctx->count);
    while (ctx->model_size > mark)
        free(ctx->model[--ctx->model_size].value.wide);
    while (ctx->count > mark) {
        struct bl_term *t = ctx->terms[--ctx->count];
        size_t k = t->hash % ctx->capacity;
        assert(ctx->buckets[k] == t);
        ctx->buckets[k] = t->next;
        free(t->number.wide);
        free(t);
    }
}

void bl_destroy(bl_context *ctx) {
    if (!ctx) return;
    bl_set_incremental(ctx, false);
    for (size_t i = 0; i < ctx->count; ++i) {
        free(ctx->terms[i]->number.wide);
        free(ctx->terms[i]);
    }
    free(ctx->terms);
    free(ctx->buckets);
    bl_free_slots(ctx->model, ctx->model_size);
    free(ctx);
}

void bl_fail(bl_context *ctx, const char *reason) {
    if (ctx && !ctx->error) ctx->error = reason;
}

const char *bl_error(const bl_context *ctx) {
    return ctx ? ctx->error : "missing context";
}

/* Resizing moves the index and chains, never a published term. */
static bool grow(bl_context *ctx) {
    if (ctx->capacity > SIZE_MAX / 2 / sizeof(*ctx->terms)) return false;
    size_t n = ctx->capacity ? 2 * ctx->capacity : 32;
    struct bl_term **buckets = calloc(n, sizeof(*buckets));
    if (!buckets) return false;
    struct bl_term **terms = realloc(ctx->terms, n * sizeof(*terms));
    if (!terms) { free(buckets); return false; }
    for (size_t i = 0; i < ctx->count; ++i) {
        struct bl_term *t = terms[i];
        size_t k = t->hash % n;
        t->next = buckets[k];
        buckets[k] = t;
    }
    free(ctx->buckets);
    ctx->terms = terms;
    ctx->buckets = buckets;
    ctx->capacity = n;
    return true;
}

static size_t mix(size_t h, size_t n) {
    return (h ^ n) * 16777619u;
}

static bl_expr intern(bl_context *ctx, bl_op op, unsigned width, const uint64_t *number,
                      const char *name, bl_expr a, bl_expr b, bl_expr c) {
    if (bl_error(ctx)) return NULL;
    if (op == VAR && (!name || !*name)) {
        bl_fail(ctx, "empty symbol");
        return NULL;
    }
    /* Names alone identify variables, so a different sort is an error.
       For operators a hash hit still requires an exact structural match. */
    size_t n = op == CONSTANT ? limbs(width) : op == EXTRACT ? 1 : 0;
    size_t h = mix(2166136261u, op);
    if (name) {
        for (const unsigned char *p = (const unsigned char *)name; *p; ++p) h = mix(h, *p);
    } else {
        h = mix(h, width);
        for (size_t i = 0; i < n; ++i)
            h = mix(mix(h, (size_t)number[i]), (size_t)(number[i] >> 32));
        if (a) h = mix(h, a->id);
        if (b) h = mix(h, b->id);
        if (c) h = mix(h, c->id);
    }
    if (ctx->count == ctx->capacity && !grow(ctx)) {
        bl_fail(ctx, "term table allocation failed");
        return NULL;
    }
    size_t k = h % ctx->capacity;
    for (bl_expr t = ctx->buckets[k]; t; t = t->next) {
        if (t->hash != h || t->op != op) continue;
        if (name) {
            if (strcmp(t->name, name)) continue;
            if (t->width != width) {
                bl_fail(ctx, "symbol already has another sort");
                return NULL;
            }
            return t;
        }
        if (t->width == width &&
            (!n || !memcmp(digits(&t->number), number, n * sizeof(*number))) &&
            t->a == a && t->b == b && t->c == c) return t;
    }
    size_t len = name ? strlen(name) + 1 : 0;
    struct bl_term *t = len > SIZE_MAX - sizeof(*t) ? NULL : malloc(sizeof(*t) + len);
    if (!t) { bl_fail(ctx, "term allocation failed"); return NULL; }
    *t = (struct bl_term){.owner = ctx, .id = ctx->count, .op = op, .width = width,
                          .a = a, .b = b, .c = c, .hash = h, .next = ctx->buckets[k]};
    if (n == 1) t->number.small = *number;
    else if (n > 1) {
        t->number.wide = calloc(n, sizeof(*number));
        if (!t->number.wide) {
            free(t);
            bl_fail(ctx, "constant allocation failed");
            return NULL;
        }
        memcpy(t->number.wide, number, n * sizeof(*number));
    }
    if (name) memcpy(t->name, name, len);
    ctx->terms[ctx->count++] = ctx->buckets[k] = t;
    return t;
}

bl_expr bl_bool_var(bl_context *ctx, const char *name) {
    return intern(ctx, VAR, 0, NULL, name, NULL, NULL, NULL);
}

bl_expr bl_bv_var(bl_context *ctx, const char *name, unsigned width) {
    if (!width) bl_fail(ctx, "zero-width bit-vector");
    return intern(ctx, VAR, width, NULL, name, NULL, NULL, NULL);
}

bl_expr bl_bool(bl_context *ctx, bool value) {
    uint64_t bit = value;
    return intern(ctx, CONSTANT, 0, &bit, NULL, NULL, NULL, NULL);
}

bl_expr bl_bv_words(bl_context *ctx, unsigned width, const uint64_t *words, size_t count) {
    if (bl_error(ctx)) return NULL;
    if (!width || !words || count != limbs(width) || count > SIZE_MAX / sizeof(*words) ||
        words[count - 1] > high_mask(width)) {
        bl_fail(ctx, "invalid bit-vector constant");
        return NULL;
    }
    return intern(ctx, CONSTANT, width, words, NULL, NULL, NULL, NULL);
}

bl_expr bl_bv(bl_context *ctx, unsigned width, uint64_t value) {
    if (width <= 64) return bl_bv_words(ctx, width, &value, 1);
    if (bl_error(ctx)) return NULL;
    size_t n = limbs(width);
    uint64_t *words = calloc(n, sizeof(*words));
    if (!words) { bl_fail(ctx, "constant allocation failed"); return NULL; }
    words[0] = value;
    bl_expr result = bl_bv_words(ctx, width, words, n);
    free(words);
    return result;
}

static bool owned(bl_context *ctx, bl_expr t) {
    if (bl_error(ctx)) return false;
    if (t && t->owner == ctx) return true;
    bl_fail(ctx, "missing term or wrong context");
    return false;
}

bl_expr bl_not(bl_context *ctx, bl_expr a) {
    if (!owned(ctx, a)) return NULL;
    if (a->width) bl_fail(ctx, "not needs Bool");
    return intern(ctx, NOT, 0, NULL, NULL, a, NULL, NULL);
}

static bl_expr binary(bl_context *ctx, bl_op op, bl_expr a, bl_expr b) {
    if (!owned(ctx, a) || !owned(ctx, b)) return NULL;
    bool comparison = op == ULT || op == SLT;
    bool words = comparison || op == ADD || op == SUB || op == MUL || op == SHL || op == LSHR ||
                 op == ASHR || op == BVAND || op == BVOR || op == BVXOR;
    if (a->width != b->width || (op != EQ && words != (a->width != 0))) {
        bl_fail(ctx, "operand sort mismatch");
        return NULL;
    }
    return intern(ctx, op, words && !comparison ? a->width : 0, NULL, NULL, a, b, NULL);
}

bl_expr bl_and(bl_context *c, bl_expr a, bl_expr b) { return binary(c, AND, a, b); }
bl_expr bl_or(bl_context *c, bl_expr a, bl_expr b) { return binary(c, OR, a, b); }
bl_expr bl_xor(bl_context *c, bl_expr a, bl_expr b) { return binary(c, XOR, a, b); }
bl_expr bl_implies(bl_context *c, bl_expr a, bl_expr b) { return binary(c, IMPLIES, a, b); }
bl_expr bl_eq(bl_context *c, bl_expr a, bl_expr b) { return binary(c, EQ, a, b); }
bl_expr bl_bvadd(bl_context *c, bl_expr a, bl_expr b) { return binary(c, ADD, a, b); }
bl_expr bl_bvsub(bl_context *c, bl_expr a, bl_expr b) { return binary(c, SUB, a, b); }
bl_expr bl_bvmul(bl_context *c, bl_expr a, bl_expr b) { return binary(c, MUL, a, b); }
bl_expr bl_bvshl(bl_context *c, bl_expr a, bl_expr b) { return binary(c, SHL, a, b); }
bl_expr bl_bvlshr(bl_context *c, bl_expr a, bl_expr b) { return binary(c, LSHR, a, b); }
bl_expr bl_bvashr(bl_context *c, bl_expr a, bl_expr b) { return binary(c, ASHR, a, b); }
/* Reversing arguments and negating preserve sharing between predicates. */
bl_expr bl_bvult(bl_context *c, bl_expr a, bl_expr b) { return binary(c, ULT, a, b); }
bl_expr bl_bvule(bl_context *c, bl_expr a, bl_expr b) { return bl_not(c, bl_bvult(c, b, a)); }
bl_expr bl_bvugt(bl_context *c, bl_expr a, bl_expr b) { return bl_bvult(c, b, a); }
bl_expr bl_bvuge(bl_context *c, bl_expr a, bl_expr b) { return bl_not(c, bl_bvult(c, a, b)); }
bl_expr bl_bvslt(bl_context *c, bl_expr a, bl_expr b) { return binary(c, SLT, a, b); }
bl_expr bl_bvsle(bl_context *c, bl_expr a, bl_expr b) { return bl_not(c, bl_bvslt(c, b, a)); }
bl_expr bl_bvsgt(bl_context *c, bl_expr a, bl_expr b) { return bl_bvslt(c, b, a); }
bl_expr bl_bvsge(bl_context *c, bl_expr a, bl_expr b) { return bl_not(c, bl_bvslt(c, a, b)); }
bl_expr bl_bvand(bl_context *c, bl_expr a, bl_expr b) { return binary(c, BVAND, a, b); }
bl_expr bl_bvor(bl_context *c, bl_expr a, bl_expr b) { return binary(c, BVOR, a, b); }
bl_expr bl_bvxor(bl_context *c, bl_expr a, bl_expr b) { return binary(c, BVXOR, a, b); }

bl_expr bl_bvnot(bl_context *ctx, bl_expr a) {
    if (!owned(ctx, a)) return NULL;
    if (!a->width) bl_fail(ctx, "bvnot needs a word");
    return intern(ctx, BVNOT, a->width, NULL, NULL, a, NULL, NULL);
}

bl_expr bl_bvneg(bl_context *ctx, bl_expr a) {
    if (!owned(ctx, a)) return NULL;
    if (!a->width) bl_fail(ctx, "bvneg needs a word");
    return intern(ctx, BVNEG, a->width, NULL, NULL, a, NULL, NULL);
}

static bool word_pair(bl_context *ctx, bl_expr a, bl_expr b) {
    if (!owned(ctx, a) || !owned(ctx, b)) return false;
    if (a->width && a->width == b->width) return true;
    bl_fail(ctx, "expected equal-width words");
    return false;
}

static bl_expr sign_bit(bl_context *ctx, bl_expr a) {
    if (!a) return NULL;
    return bl_extract(ctx, a, a->width - 1, a->width - 1);
}

/* Intern one unsigned divider with quotient above remainder. The public
   results are slices so asking for both still builds just one circuit. */
static bl_expr divide(bl_context *ctx, bl_expr a, bl_expr b, bool quotient) {
    if (!word_pair(ctx, a, b)) return NULL;
    unsigned w = a->width;
    if (w > UINT_MAX / 2) { bl_fail(ctx, "divider exceeds width limit"); return NULL; }
    bl_expr pair = intern(ctx, DIVREM, w * 2, NULL, NULL, a, b, NULL);
    return quotient ? bl_extract(ctx, pair, 2 * w - 1, w) : bl_extract(ctx, pair, w - 1, 0);
}

bl_expr bl_bvudiv(bl_context *ctx, bl_expr a, bl_expr b) { return divide(ctx, a, b, true); }
bl_expr bl_bvurem(bl_context *ctx, bl_expr a, bl_expr b) { return divide(ctx, a, b, false); }

static bl_expr signed_divide(bl_context *ctx, bl_expr a, bl_expr b, bool quotient) {
    if (!word_pair(ctx, a, b)) return NULL;
    bl_expr one = bl_bv(ctx, 1, 1);
    bl_expr neg_a = bl_eq(ctx, sign_bit(ctx, a), one);
    bl_expr neg_b = bl_eq(ctx, sign_bit(ctx, b), one);
    bl_expr mag_a = bl_ite(ctx, neg_a, bl_bvneg(ctx, a), a);
    bl_expr mag_b = bl_ite(ctx, neg_b, bl_bvneg(ctx, b), b);
    bl_expr magnitude = divide(ctx, mag_a, mag_b, quotient);
    bl_expr negative = quotient ? bl_xor(ctx, neg_a, neg_b) : neg_a;
    return bl_ite(ctx, negative, bl_bvneg(ctx, magnitude), magnitude);
}

bl_expr bl_bvsdiv(bl_context *ctx, bl_expr a, bl_expr b) { return signed_divide(ctx, a, b, true); }
bl_expr bl_bvsrem(bl_context *ctx, bl_expr a, bl_expr b) { return signed_divide(ctx, a, b, false); }

bl_expr bl_bvsmod(bl_context *ctx, bl_expr a, bl_expr b) {
    bl_expr rem = bl_bvsrem(ctx, a, b);
    if (!rem) return NULL;
    bl_expr zero = bl_eq(ctx, rem, bl_bv(ctx, a->width, 0));
    bl_expr same = bl_eq(ctx, sign_bit(ctx, a), sign_bit(ctx, b));
    return bl_ite(ctx, bl_or(ctx, zero, same), rem, bl_bvadd(ctx, rem, b));
}

bl_expr bl_bvnego(bl_context *ctx, bl_expr a) {
    if (!word_pair(ctx, a, a)) return NULL;
    /* Only zero and the signed minimum are their own modular negatives. */
    bl_expr negative = bl_eq(ctx, sign_bit(ctx, a), bl_bv(ctx, 1, 1));
    return bl_and(ctx, negative, bl_eq(ctx, a, bl_bvneg(ctx, a)));
}

bl_expr bl_bvuaddo(bl_context *ctx, bl_expr a, bl_expr b) {
    return bl_bvult(ctx, bl_bvadd(ctx, a, b), a);
}

bl_expr bl_bvusubo(bl_context *ctx, bl_expr a, bl_expr b) {
    return bl_bvult(ctx, a, b);
}

static bl_expr signed_overflow(bl_context *ctx, bl_expr a, bl_expr b, bool subtract) {
    if (!word_pair(ctx, a, b)) return NULL;
    bl_expr result = subtract ? bl_bvsub(ctx, a, b) : bl_bvadd(ctx, a, b);
    bl_expr sign = sign_bit(ctx, a);
    bl_expr same = bl_eq(ctx, sign, sign_bit(ctx, b));
    bl_expr changed = bl_not(ctx, bl_eq(ctx, sign, sign_bit(ctx, result)));
    return bl_and(ctx, subtract ? bl_not(ctx, same) : same, changed);
}

bl_expr bl_bvsaddo(bl_context *ctx, bl_expr a, bl_expr b) {
    return signed_overflow(ctx, a, b, false);
}

bl_expr bl_bvssubo(bl_context *ctx, bl_expr a, bl_expr b) {
    return signed_overflow(ctx, a, b, true);
}

static bl_expr product_overflow(bl_context *ctx, bl_expr a, bl_expr b, bool sign) {
    if (!word_pair(ctx, a, b)) return NULL;
    unsigned w = a->width;
    if (w > UINT_MAX / 2) { bl_fail(ctx, "double-width product exceeds width limit"); return NULL; }
    bl_expr (*widen)(bl_context *, bl_expr, unsigned) = sign ? bl_sign_extend : bl_zero_extend;
    bl_expr product = bl_bvmul(ctx, widen(ctx, a, w), widen(ctx, b, w));
    bl_expr low = bl_extract(ctx, product, w - 1, 0);
    return bl_not(ctx, bl_eq(ctx, product, widen(ctx, low, w)));
}

bl_expr bl_bvumulo(bl_context *ctx, bl_expr a, bl_expr b) {
    return product_overflow(ctx, a, b, false);
}

bl_expr bl_bvsmulo(bl_context *ctx, bl_expr a, bl_expr b) {
    return product_overflow(ctx, a, b, true);
}

bl_expr bl_bvsdivo(bl_context *ctx, bl_expr a, bl_expr b) {
    if (!word_pair(ctx, a, b)) return NULL;
    /* The sole overflowing signed quotient is the minimum divided by -1. */
    bl_expr minus_one = bl_bvnot(ctx, bl_bv(ctx, b->width, 0));
    return bl_and(ctx, bl_bvnego(ctx, a), bl_eq(ctx, b, minus_one));
}

bl_expr bl_concat(bl_context *ctx, bl_expr high, bl_expr low) {
    if (!owned(ctx, high) || !owned(ctx, low)) return NULL;
    if (!high->width || !low->width || high->width > UINT_MAX - low->width) {
        bl_fail(ctx, "invalid concatenation widths");
        return NULL;
    }
    return intern(ctx, CONCAT, high->width + low->width, NULL, NULL, high, low, NULL);
}

bl_expr bl_extract(bl_context *ctx, bl_expr a, unsigned high, unsigned low) {
    if (!owned(ctx, a)) return NULL;
    if (low > high || high >= a->width) {
        bl_fail(ctx, "invalid extraction bounds");
        return NULL;
    }
    uint64_t index = low;
    return intern(ctx, EXTRACT, high - low + 1, &index, NULL, a, NULL, NULL);
}

/* Express indexed operators using slices and joins. Repeated doubling
   gives a logarithmic number of shared nodes for even very long runs. */
bl_expr bl_repeat(bl_context *ctx, bl_expr a, unsigned count) {
    if (!owned(ctx, a)) return NULL;
    if (!a->width || !count || count > UINT_MAX / a->width) {
        bl_fail(ctx, "invalid repetition width");
        return NULL;
    }
    bl_expr result = NULL;
    while (count) {
        if (count & 1) result = result ? bl_concat(ctx, a, result) : a;
        count >>= 1;
        if (count) a = bl_concat(ctx, a, a);
    }
    return bl_error(ctx) ? NULL : result;
}

static bl_expr extend(bl_context *ctx, bl_expr a, unsigned extra, bool sign) {
    if (!owned(ctx, a)) return NULL;
    if (!a->width || extra > UINT_MAX - a->width) {
        bl_fail(ctx, "invalid extension width");
        return NULL;
    }
    if (!extra) return a;
    unsigned top = a->width - 1;
    bl_expr bit = sign ? bl_extract(ctx, a, top, top) : bl_bv(ctx, 1, 0);
    return bl_concat(ctx, bl_repeat(ctx, bit, extra), a);
}

bl_expr bl_zero_extend(bl_context *ctx, bl_expr a, unsigned extra) {
    return extend(ctx, a, extra, false);
}

bl_expr bl_sign_extend(bl_context *ctx, bl_expr a, unsigned extra) {
    return extend(ctx, a, extra, true);
}

static bl_expr rotate(bl_context *ctx, bl_expr a, unsigned distance, bool left) {
    if (!owned(ctx, a)) return NULL;
    if (!a->width) { bl_fail(ctx, "rotation needs a word"); return NULL; }
    distance %= a->width;
    if (!distance) return a;
    unsigned split = left ? a->width - distance : distance;
    bl_expr low = bl_extract(ctx, a, split - 1, 0);
    bl_expr high = bl_extract(ctx, a, a->width - 1, split);
    return bl_concat(ctx, low, high);
}

bl_expr bl_rotate_left(bl_context *ctx, bl_expr a, unsigned distance) {
    return rotate(ctx, a, distance, true);
}

bl_expr bl_rotate_right(bl_context *ctx, bl_expr a, unsigned distance) {
    return rotate(ctx, a, distance, false);
}

bl_expr bl_ite(bl_context *ctx, bl_expr cond, bl_expr yes, bl_expr no) {
    if (!owned(ctx, cond) || !owned(ctx, yes) || !owned(ctx, no)) return NULL;
    if (cond->width || yes->width != no->width) bl_fail(ctx, "ill-sorted conditional");
    return intern(ctx, ITE, yes->width, NULL, NULL, cond, yes, no);
}

/* Substitute by node identity. A caller's local symbols cannot capture a
   name in the definition. All nodes older than the fresh parameters are
   independent of them. Rebuild only the reachable portion of the body. */
bl_expr bl_instantiate(bl_context *ctx, bl_expr body, size_t first,
                       size_t arity, const bl_expr *args) {
    if (body->id < first) return body;
    size_t n = body->id - first + 1;
    bl_expr *map = calloc(n, sizeof(*map));
    if (!map) { bl_fail(ctx, "definition allocation failed"); return NULL; }
    map[n - 1] = body;
    for (size_t i = n; i-- > arity;) {
        bl_expr t = map[i];
        if (!t) continue;
        bl_expr children[] = {t->a, t->b, t->c};
        for (size_t j = 0; j < 3; ++j) {
            bl_expr child = children[j];
            if (child && child->id >= first) map[child->id - first] = child;
        }
    }
    for (size_t i = 0; i < n; ++i) {
        bl_expr t = map[i];
        if (!t) continue;
        if (i < arity) { map[i] = args[i]; continue; }
        bl_expr children[] = {t->a, t->b, t->c};
        bool changed = false;
        for (size_t j = 0; j < 3; ++j) {
            bl_expr child = children[j];
            if (child && child->id >= first) {
                children[j] = map[child->id - first];
                changed |= children[j] != child;
            }
        }
        if (changed) {
            map[i] = intern(ctx, t->op, t->width, digits(&t->number), NULL,
                            children[0], children[1], children[2]);
            if (!map[i]) break;
        }
    }
    bl_expr result = map[n - 1];
    free(map);
    return bl_error(ctx) ? NULL : result;
}
