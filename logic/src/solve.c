#include "internal.h"
#include "bsat.h"
#include <errno.h>
#include <stdlib.h>
#include <string.h>

/* Arithmetic replay operates on whole limbs, independently of the SAT
   circuit. The second addition may itself wrap when carry is one. */
static void add_words(uint64_t *out, const uint64_t *a, const uint64_t *b, unsigned width) {
    size_t n = limbs(width);
    uint64_t carry = 0;
    for (size_t i = 0; i < n; ++i) {
        uint64_t sum = a[i] + b[i];
        out[i] = sum + carry;
        carry = (sum < a[i]) || (out[i] < sum);
    }
    out[n - 1] &= high_mask(width);
}

/* Direct unsigned borrow, including the case of an incoming borrow on
   equal limbs. A missing minuend represents zero for unary negation. */
static void subtract_words(uint64_t *out, const uint64_t *a, const uint64_t *b, unsigned width) {
    size_t n = limbs(width);
    uint64_t borrow = 0;
    for (size_t i = 0; i < n; ++i) {
        uint64_t x = a ? a[i] : 0;
        out[i] = x - b[i] - borrow;
        borrow = x < b[i] || (x == b[i] && borrow);
    }
    out[n - 1] &= high_mask(width);
}

/* Schoolbook multiplication in base 2^32. One digit product, the old
   digit and a carry fit in 64 bits even when all three are maximal. */
static uint64_t digit32(const uint64_t *words, size_t index) {
    return (words[index / 2] >> (32 * (index % 2))) & UINT32_MAX;
}

static void multiply_words(uint64_t *out, const uint64_t *a, const uint64_t *b, unsigned width) {
    size_t n = (width - 1) / 32 + 1;
    for (size_t i = 0; i < n; ++i) {
        uint64_t x = digit32(a, i), carry = 0;
        if (!x) continue;
        for (size_t j = 0; j < n - i; ++j) {
            size_t k = i + j;
            uint64_t sum = x * digit32(b, j) + digit32(out, k) + carry;
            unsigned shift = 32 * (unsigned)(k % 2);
            out[k / 2] &= ~((uint64_t)UINT32_MAX << shift);
            out[k / 2] |= (sum & UINT32_MAX) << shift;
            carry = sum >> 32;
        }
    }
    out[limbs(width) - 1] &= high_mask(width);
}

static bool less_than(bl_expr t, const uint64_t *a, const uint64_t *b) {
    unsigned width = t->a->width;
    if (t->op == SLT && bit_at(a, width - 1) != bit_at(b, width - 1))
        return bit_at(a, width - 1);
    size_t n = limbs(width);
    while (n-- > 0) {
        if (a[n] != b[n]) return a[n] < b[n];
    }
    return false;
}

/* The distance is unsigned, even for arithmetic right shift. Clamp it
   before converting to a host index. Whole limbs move before residual bits. */
static unsigned shift_distance(bl_expr t, const uint64_t *b) {
    for (size_t i = 1; i < limbs(t->width); ++i)
        if (b[i]) return t->width;
    return b[0] < t->width ? (unsigned)b[0] : t->width;
}

static void shift_words(bl_expr t, uint64_t *out, const uint64_t *a, const uint64_t *b) {
    size_t n = limbs(t->width);
    unsigned d = shift_distance(t, b);
    size_t whole = d / 64;
    unsigned bits = d % 64;
    for (size_t i = whole; i < n; ++i) {
        if (t->op == SHL) {
            out[i] = a[i - whole] << bits;
            if (bits && i > whole) out[i] |= a[i - whole - 1] >> (64 - bits);
        } else {
            out[i - whole] = a[i] >> bits;
            if (bits && i + 1 < n) out[i - whole] |= a[i + 1] << (64 - bits);
        }
    }
    if (t->op == ASHR && d && bit_at(a, t->width - 1)) {
        unsigned first = t->width - d;
        out[first / 64] |= UINT64_MAX << (first % 64);
        for (size_t i = first / 64 + 1; i < n; ++i) out[i] = UINT64_MAX;
    }
    out[n - 1] &= high_mask(t->width);
}

/* Shift whole limbs plus the residual bits. The separate zero-shift
   branch avoids shifting a 64-bit C value by exactly 64. */
static void concatenate(bl_expr t, uint64_t *out, const uint64_t *high, const uint64_t *low) {
    size_t offset = t->b->width / 64, n = limbs(t->width);
    unsigned shift = t->b->width % 64;
    memcpy(out, low, limbs(t->b->width) * sizeof(*low));
    for (size_t i = 0; i < limbs(t->a->width); ++i) {
        out[offset + i] |= high[i] << shift;
        if (shift && offset + i + 1 < n) out[offset + i + 1] = high[i] >> (64 - shift);
    }
}

/* Native unsigned division checks small words. Wider words use a limb
   comparison before subtracting, independent of the circuit's carry. */
static bool divide_words(bl_expr t, uint64_t *out, const uint64_t *a, const uint64_t *b) {
    unsigned width = t->a->width;
    if (width <= 64) {
        uint64_t q = *b ? *a / *b : high_mask(width);
        uint64_t r = *b ? *a % *b : *a;
        concatenate(t, out, &q, &r);
        return true;
    }
    size_t n = limbs(width);
    uint64_t *r = calloc(n, 2 * sizeof(*r));
    if (!r) return false;
    uint64_t *q = r + n;
    for (unsigned j = width; j-- > 0;) {
        uint64_t carry = bit_at(a, j);
        for (size_t i = 0; i < n; ++i) {
            uint64_t next = r[i] >> 63;
            r[i] = (r[i] << 1) | carry;
            carry = next;
        }
        if (!less_than(t, r, b)) {
            subtract_words(r, r, b, width);
            q[j / 64] |= UINT64_C(1) << (j % 64);
        }
    }
    concatenate(t, out, q, r);
    free(r);
    return true;
}

static void extract(bl_expr t, uint64_t *out, const uint64_t *a) {
    size_t offset = (size_t)t->number.small / 64, n = limbs(t->width);
    unsigned shift = (unsigned)(t->number.small % 64);
    for (size_t i = 0; i < n; ++i) {
        out[i] = a[offset + i] >> shift;
        if (shift && offset + i + 1 < limbs(t->a->width))
            out[i] |= a[offset + i + 1] << (64 - shift);
    }
    out[n - 1] &= high_mask(t->width);
}

static bool evaluate(bl_expr t, bl_slot *slots) {
    bl_slot *slot = &slots[t->id];
    if (slot->ready) return true;
    size_t n = limbs(t->width);
    uint64_t *out = &slot->value.small;
    if (n > 1) {
        slot->value.wide = calloc(n, sizeof(uint64_t));
        if (!slot->value.wide) return false;
        out = slot->value.wide;
    }
    const uint64_t *a = t->a ? digits(&slots[t->a->id].value) : NULL;
    const uint64_t *b = t->b ? digits(&slots[t->b->id].value) : NULL;
    switch (t->op) {
    case VAR: break; /* Zero until assigned by the SAT model. */
    case CONSTANT: memcpy(out, digits(&t->number), n * sizeof(*out)); break;
    case NOT: *out = !*a; break;
    case AND: *out = *a && *b; break;
    case OR: *out = *a || *b; break;
    case IMPLIES: *out = !*a || *b; break;
    case XOR: *out = *a != *b; break;
    case EQ: *out = !memcmp(a, b, limbs(t->a->width) * sizeof(*a)); break;
    case ITE: memcpy(out, *a ? b : digits(&slots[t->c->id].value), n * sizeof(*out)); break;
    case ADD: add_words(out, a, b, t->width); break;
    case MUL: multiply_words(out, a, b, t->width); break;
    case DIVREM:
        if (!divide_words(t, out, a, b)) return false;
        break;
    case SUB: subtract_words(out, a, b, t->width); break;
    case BVNEG: subtract_words(out, NULL, a, t->width); break;
    case ULT: case SLT: *out = less_than(t, a, b); break;
    case SHL: case LSHR: case ASHR: shift_words(t, out, a, b); break;
    case BVNOT:
        for (size_t i = 0; i < n; ++i) out[i] = ~a[i];
        out[n - 1] &= high_mask(t->width);
        break;
    case BVAND:
        for (size_t i = 0; i < n; ++i) out[i] = a[i] & b[i];
        break;
    case BVOR:
        for (size_t i = 0; i < n; ++i) out[i] = a[i] | b[i];
        break;
    case BVXOR:
        for (size_t i = 0; i < n; ++i) out[i] = a[i] ^ b[i];
        break;
    case CONCAT: concatenate(t, out, a, b); break;
    case EXTRACT: extract(t, out, a); break;
    }
    slot->ready = true;
    return true;
}

bool bl_complete_model(bl_context *ctx, const bl_expr *targets, size_t count) {
    if (bl_error(ctx) || !ctx->model) return false;
    size_t limit = 0;
    for (size_t i = 0; i < count; ++i)
        if (targets[i]->id >= limit) limit = targets[i]->id + 1;
    if (limit > SIZE_MAX / sizeof(bl_slot)) return false;
    if (limit > ctx->model_size) {
        bl_slot *p = realloc(ctx->model, limit * sizeof(bl_slot));
        if (!p) return false;
        ctx->model = p;
        for (size_t i = ctx->model_size; i < limit; ++i) p[i] = (bl_slot){0};
        ctx->model_size = limit;
    }
    /* Only requested terms need storage. In particular, a large definition
       from a popped scope must not be evaluated by an unrelated get-value. */
    for (size_t i = 0; i < count; ++i) ctx->model[targets[i]->id].needed = true;
    for (size_t i = limit; i-- > 0;) {
        if (!ctx->model[i].needed || ctx->model[i].ready) continue;
        bl_expr t = ctx->terms[i];
        if (t->a) ctx->model[t->a->id].needed = true;
        if (t->b) ctx->model[t->b->id].needed = true;
        if (t->c) ctx->model[t->c->id].needed = true;
    }
    /* A variable absent from the assertions can be assigned zero. Terms
       created by get-value then follow from that same fixed assignment. */
    for (size_t i = 0; i < limit; ++i)
        if (ctx->model[i].needed && !evaluate(ctx->terms[i], ctx->model)) return false;
    return true;
}

/* The initial focused queue visits high IDs first. Reversing a fresh
   circuit puts earlier inputs ahead of their derived gates. This signed
   permutation is its own inverse. Subtract first to avoid INT_MAX + 1. */
static int reversed_literal(int lit, int variables) {
    int id = variables - abs(lit) + 1;
    return lit < 0 ? -id : id;
}

static bool replay(bl_context *ctx, bl_expr root, bl_cnf *f, const bsat *solver, bool reverse) {
    for (size_t i = 0; i <= root->id; ++i) {
        bl_slot *s = &f->slots[i];
        if (!s->used) continue;
        bl_expr t = ctx->terms[i];
        if (!evaluate(t, f->slots)) {
            bl_fail(ctx, "model allocation failed");
            return false;
        }
        /* A bypassed intermediate still has a source value. All inputs
           and the root retain their SAT wires and must agree with replay. */
        if (s->priority_tail || (f->reduce_words && !s->needed)) {
            if (t->op == VAR || t == root) return false;
            continue;
        }
        uint64_t *value = s->value.wide ? s->value.wide : &s->value.small;
        for (unsigned j = 0; j < bit_count(t); ++j) {
            int lit = f->bits[s->offset + j];
            if (reverse) lit = reversed_literal(lit, f->variables);
            int result = bsat_value(solver, lit);
            if (result != lit && result != -lit) return false;
            bool bit = result == lit;
            if (t->op == VAR) {
                if (bit) value[j / 64] |= UINT64_C(1) << (j % 64);
            } else if (bit != bit_at(value, j)) return false;
        }
    }
    return f->slots[root->id].value.small == 1;
}

void bl_set_incremental(bl_context *ctx, bool enabled) {
    if (!ctx) return;
    ctx->incremental = enabled;
    if (!enabled) {
        bsat_destroy(ctx->retained);
        ctx->retained = NULL;
        free(ctx->prefix);
        ctx->prefix = NULL;
        ctx->prefix_count = 0;
        ctx->introduced = 0;
    }
}

/* Gate outputs increase strictly and each occurs in every clause of
   its definition. After a complete matching prefix, the largest ID of
   the next clause is the first extra output. If it exceeds all current
   IDs, every current assignment extends through the leftover gates. */
static bool compatible(bl_context *ctx, bl_cnf *f, size_t count) {
    size_t common = count < ctx->prefix_count ? count : ctx->prefix_count;
    if (memcmp(ctx->prefix, f->clauses, common * sizeof(*f->clauses))) return false;
    if (count >= ctx->prefix_count) return true;
    for (int i = 0; i < 3; ++i)
        if (abs(ctx->prefix[count][i]) > f->variables) return true;
    return false;
}

static bool wide_arithmetic(bl_expr t) {
    /* Even a single 64-bit symbolic division can need thousands of
       gates. Test the operand width, not the packed DIVREM result. */
    return (t->op == MUL && t->width >= 256) ||
           (t->op == DIVREM && t->a->width >= 64);
}

/* Test a concrete assignment by evaluating every reachable term.
   The second seed uses the largest number fitting in the low half of
   each word. Its square can cross the signed overflow boundary. */
static bool arithmetic_seed(bl_context *ctx, bl_expr root, bool half, bl_expr count) {
    size_t n = root->id + 1, bits = 0;
    bool wide = false;
    bl_slot *slots = calloc(n, sizeof(*slots));
    if (!slots) return false;
    slots[n - 1].used = true;
    for (size_t i = n; i-- > 0;) {
        if (!slots[i].used) continue;
        bl_expr t = ctx->terms[i];
        if (t->width > 4096 || (bits += bit_count(t)) > 65536) goto miss;
        if (wide_arithmetic(t)) wide = true;
        if (t->a) slots[t->a->id].used = true;
        if (t->b) slots[t->b->id].used = true;
        if (t->c) slots[t->c->id].used = true;
    }
    if (count ? !slots[count->id].used : !wide) goto miss;
    for (size_t i = 0; i < n; ++i) {
        if (!slots[i].used) continue;
        bl_expr t = ctx->terms[i];
        if (!evaluate(t, slots)) goto miss;
        if (t->op == VAR) {
            bl_word *v = &slots[i].value;
            uint64_t *out = v->wide ? v->wide : &v->small;
            if (half && t != count && t->width >= 2) {
                unsigned low = t->width / 2;
                for (unsigned j = 0; j < low / 64; ++j) out[j] = UINT64_MAX;
                if (low % 64) out[low / 64] = high_mask(low);
            } else out[0] = t->width >= 2 ? 2 : 1;
        }
    }
    if (!slots[n - 1].value.small) goto miss;
    ctx->model = slots;
    ctx->model_size = n;
    ctx->stopped = false;
    return true;
miss:
    bl_free_slots(slots, n);
    return false;
}

/* Look for a short chain of shift-and-add equalities leading to
   a known target. These are proposals only. The equalities can
   occur in arbitrary branches and need not be true together. */
typedef struct {
    bl_expr expr;
    unsigned left, right;
} shift_choice;

static bl_expr shift_pair(bl_expr eq, bl_expr var) {
    if (eq->op != EQ) return NULL;
    bl_expr t = eq->a == var ? eq->b : eq->b == var ? eq->a : NULL;
    if (!t || (t->op != ADD && t->op != SUB && t->op != BVOR)) return NULL;
    if (t->a->op != SHL || t->b->op != SHL ||
        t->a->b->op != VAR || t->b->b->op != VAR) return NULL;
    return t;
}

/* Prefer candidates with no discarded bits, positive differences,
   and a larger first shift on repeated inputs. Dropping candidates
   here can only send the query back to the ordinary SAT path. */
static unsigned shift_value(bl_expr t, unsigned x, unsigned y, unsigned i, unsigned j) {
    unsigned a = x << i, b = y << j, limit = 1u << t->width;
    if (t->a->a == t->b->a && i <= j) return limit;
    return t->op == ADD ? a + b : t->op == SUB ? a - b : a | b;
}

typedef struct {
    bl_expr var[2];
    unsigned value;
} shift_goal;

typedef struct {
    shift_choice first, last[2];
} shift_row;

/* A target may be assigned to either of two outputs. */
static bl_expr fixed_output(bl_expr t, unsigned *value) {
    if (t->op != EQ || !t->a->width || t->a->width > 12) return NULL;
    bl_expr x = t->a, y = t->b;
    if (y->op == VAR) { x = t->b; y = t->a; }
    if (x->op != VAR || y->op != CONSTANT) return NULL;
    *value = (unsigned)y->number.small;
    return x;
}

static bool shift_target(bl_expr t, shift_goal *goal) {
    bool either = t->op == OR;
    goal->var[0] = fixed_output(either ? t->a : t, &goal->value);
    if (!goal->var[0]) return false;
    if (!either) return true;
    unsigned value;
    goal->var[1] = fixed_output(t->b, &value);
    return goal->var[1] && value == goal->value &&
           goal->var[1]->width == goal->var[0]->width;
}

static void set_shifts(bl_slot *slots, shift_choice c) {
    slots[c.expr->a->b->id].value.small = c.left;
    slots[c.expr->b->b->id].value.small = c.right;
}

/* Enumerate possible intermediates once. Join output choices on the
   intermediate value, keeping just one witness per row. Earlier
   outputs may also be operands of a later operation. */
static bool shift_chain(bl_context *ctx, bl_expr root, bl_slot *slots,
                        shift_goal *goals, unsigned count, unsigned *budget) {
    bl_expr first = goals[0].var[0], middle = NULL;
    size_t n = root->id + 1;
    unsigned w = first->width, limit = 1u << w;
    for (size_t i = 0; i < n; ++i) {
        if (!slots[i].used) continue;
        bl_expr t = shift_pair(ctx->terms[i], first);
        if (!t) continue;
        if (t->a->a->op == VAR) middle = t->a->a;
        if (t->b->a->op == VAR) middle = t->b->a;
        if (middle) break;
    }
    if (!middle || middle == first) return false;
    shift_row *table = calloc(limit, sizeof(*table));
    if (!table) return false;
    bool found = false;
    for (size_t i = 0; i < n; ++i) {
        if (!slots[i].used) continue;
        bl_expr t = shift_pair(ctx->terms[i], middle);
        if (!t || t->a->a->op != CONSTANT || t->b->a->op != CONSTANT) continue;
        unsigned x = (unsigned)t->a->a->number.small, y = (unsigned)t->b->a->number.small;
        for (unsigned l = 0; l < w && (x << l) < limit; ++l)
            for (unsigned r = 0; r < w && (y << r) < limit; ++r) {
                if (!*budget) goto done;
                --*budget;
                unsigned v = shift_value(t, x, y, l, r);
                if (v < limit && !table[v].first.expr) table[v].first = (shift_choice){t, l, r};
            }
    }
    for (unsigned j = 0; j < count; ++j) {
        for (size_t i = 0; i < n; ++i) {
            if (!slots[i].used) continue;
            bl_expr t = shift_pair(ctx->terms[i], goals[j].var[0]);
            if (!t) continue;
            bl_expr a = t->a->a, b = t->b->a;
            if (a != middle && b != middle) continue;
            if (a != middle && a->op != CONSTANT && (!j || a != first)) continue;
            if (b != middle && b->op != CONSTANT && (!j || b != first)) continue;
            for (unsigned v = 0; v < limit; ++v) {
                if (!*budget) goto done;
                --*budget;
                shift_row *row = &table[v];
                if (!row->first.expr || row->last[j].expr || (j && !row->last[0].expr)) continue;
                unsigned x = a == middle ? v : a == first ? goals[0].value : (unsigned)a->number.small;
                unsigned y = b == middle ? v : b == first ? goals[0].value : (unsigned)b->number.small;
                for (unsigned l = 0; l < w && (x << l) < limit; ++l)
                    for (unsigned r = 0; r < w && (y << r) < limit; ++r) {
                        if (!*budget) goto done;
                        --*budget;
                        if (shift_value(t, x, y, l, r) == goals[j].value)
                            row->last[j] = (shift_choice){t, l, r};
                    }
            }
        }
    }
    unsigned trials = 16;
    for (unsigned v = 0; v < limit && trials; ++v) {
        shift_row *row = &table[v];
        if (!row->last[count - 1].expr) continue;
        --trials;
        for (size_t i = 0; i < n; ++i) {
            slots[i].ready = false;
            slots[i].value.small = 0;
        }
        slots[middle->id].value.small = v;
        set_shifts(slots, row->first);
        for (unsigned j = 0; j < count; ++j) {
            slots[goals[j].var[0]->id].value.small = goals[j].value;
            set_shifts(slots, row->last[j]);
        }
        /* Replay the entire original graph, including guards, shared
           amounts and any other constraints omitted from the table. */
        for (size_t i = 0; i < n; ++i)
            if (slots[i].used && !evaluate(ctx->terms[i], slots)) goto done;
        if (slots[n - 1].value.small) { found = true; break; }
    }
done:
    free(table);
    return found;
}

static bool shift_model(bl_context *ctx, bl_expr root) {
    size_t n = root->id + 1;
    bl_slot *slots = calloc(n, sizeof(*slots));
    if (!slots) return false;
    shift_goal goals[2] = {0};
    unsigned count = 0, budget = 8000000;
    slots[n - 1].used = slots[n - 1].needed = true;
    for (size_t i = n; i-- > 0;) {
        if (!slots[i].used) continue;
        bl_expr t = ctx->terms[i];
        if (t->width > 64) goto miss;
        if (t->a) slots[t->a->id].used = true;
        if (t->b) slots[t->b->id].used = true;
        if (t->c) slots[t->c->id].used = true;
        if (!slots[i].needed) continue;
        if (t->op == AND) slots[t->a->id].needed = slots[t->b->id].needed = true;
        shift_goal g = {0};
        if (!shift_target(t, &g)) continue;
        if (count == 2) goto miss;
        goals[count++] = g;
    }
    if (!count) goto miss;
    if (count == 2) {
        if (!goals[0].var[1] || goals[0].var[0] != goals[1].var[0] ||
            goals[0].var[1] != goals[1].var[1]) goto miss;
        goals[1].var[0] = goals[0].var[1];
    }
    unsigned attempts = goals[0].var[1] ? 2 : 1;
    for (unsigned i = 0; i < attempts; ++i) {
        if (shift_chain(ctx, root, slots, goals, count, &budget)) {
            ctx->model = slots;
            ctx->model_size = n;
            ctx->stopped = false;
            return true;
        }
        if (count == 1) {
            goals[0].var[0] = goals[0].var[1];
            continue;
        }
        unsigned tmp = goals[0].value;
        goals[0].value = goals[1].value;
        goals[1].value = tmp;
    }
miss:
    bl_free_slots(slots, n);
    return false;
}

/* A required (guard or x = value) suggests a value for x when the
   guard is false. Assign each variable at most once, so no previously
   evaluated expression can become stale. */
static bool guess_equality(bl_slot *slots, bl_expr eq) {
    if (eq->op != EQ) return false;
    bl_expr x = eq->a, y = eq->b;
    if (slots[x->id].ready) { x = eq->b; y = eq->a; }
    if (x->op != VAR || x->width > 64 || slots[x->id].ready || !slots[y->id].ready)
        return false;
    slots[x->id].value.small = slots[y->id].value.small;
    slots[x->id].ready = true;
    return true;
}

static bool guarded_value(bl_context *ctx, bl_expr root, bl_expr input, uint64_t value) {
    size_t n = root->id + 1;
    bl_slot *s = calloc(n, sizeof(*s));
    if (!s) return false;
    s[root->id].used = true;
    s[root->id].needed = true;
    for (size_t i = n; i-- > 0;) {
        if (!s[i].used) continue;
        bl_expr t = ctx->terms[i];
        if (t->width > 128) goto miss;
        if (t->a) s[t->a->id].used = true;
        if (t->b) s[t->b->id].used = true;
        if (t->c) s[t->c->id].used = true;
        if (s[i].needed && t->op == AND)
            s[t->a->id].needed = s[t->b->id].needed = true;
    }
    if (!s[input->id].used) goto miss;
    s[input->id].ready = true;
    s[input->id].value.small = value;
    /* Terms preceding a defining equality may become evaluable on the
       next pass. Missing values or cycles just abandon this proposal. */
    for (unsigned pass = 0; pass < 4; ++pass) {
        bool progress = false;
        for (size_t i = 0; i < n; ++i) {
            if (!s[i].used || s[i].ready) continue;
            bl_expr t = ctx->terms[i];
            if (t->op == VAR) continue;
            if (s[i].needed && t->op == OR) {
                if (s[t->a->id].ready && !s[t->a->id].value.small)
                    progress |= guess_equality(s, t->b);
                if (s[t->b->id].ready && !s[t->b->id].value.small)
                    progress |= guess_equality(s, t->a);
            } else if (s[i].needed) progress |= guess_equality(s, t);
            if ((t->a && !s[t->a->id].ready) || (t->b && !s[t->b->id].ready) ||
                (t->c && !s[t->c->id].ready)) continue;
            if (!evaluate(t, s)) goto miss;
            progress = true;
        }
        if (s[root->id].ready || !progress) break;
    }
    /* Only the original root can certify a model. No guess is a lemma. */
    if (!s[root->id].ready || !s[root->id].value.small) goto miss;
    ctx->model = s;
    ctx->model_size = n;
    ctx->stopped = false;
    return true;
miss:
    bl_free_slots(s, n);
    return false;
}

/* A comparison may occur under a negation or in either arm of a
   choice. Try both neighbors of its constant without assuming polarity. */
static bool guarded_model(bl_context *ctx, bl_expr root) {
    unsigned tried = 0;
    for (size_t i = 0; i <= root->id && tried < 4; ++i) {
        bl_expr t = ctx->terms[i];
        if (t->op != ULT) continue;
        bl_expr x = t->a, c = t->b;
        if (x->op == CONSTANT) { x = t->b; c = t->a; }
        if (x->op != VAR || x->width > 64 || c->op != CONSTANT) continue;
        uint64_t bound = c->number.small;
        ++tried;
        if (bound && guarded_value(ctx, root, x, bound - 1)) return true;
        if (bound < high_mask(x->width) && guarded_value(ctx, root, x, bound + 1)) return true;
    }
    return false;
}

/* Try one bit per mask, using the first position not taken by an earlier
   neighbor. Treating a BVAND as an exclusion is only a guess. The source
   evaluator checks the entire formula, including any other uses of it. */
static bool mask_model(bl_context *ctx, bl_expr root) {
    enum { COLORS = 256 };
    size_t n = root->id + 1;
    bl_slot *s = calloc(n, sizeof(*s));
    if (!s) return false;
    s[root->id].used = true;
    for (size_t i = n; i-- > 0;) {
        if (!s[i].used) continue;
        bl_expr t = ctx->terms[i];
        if (t->width > COLORS) goto miss;
        switch (t->op) {
        case VAR: case CONSTANT: case AND: case EQ: case NOT: case EXTRACT:
            break;
        case BVAND: {
            if (t->a->op != VAR || t->b->op != VAR || t->a == t->b) goto miss;
            /* Each edge belongs to its later endpoint. A binary term
               always has a positive ID, leaving zero as the list end. */
            size_t later = t->a->id > t->b->id ? t->a->id : t->b->id;
            s[i].offset = s[later].offset;
            s[later].offset = i;
            break;
        }
        default: goto miss;
        }
        if (t->a) s[t->a->id].used = true;
        if (t->b) s[t->b->id].used = true;
    }
    for (size_t i = 0; i < n; ++i) {
        if (!s[i].used) continue;
        bl_expr t = ctx->terms[i];
        if (!evaluate(t, s)) goto miss;
        if (t->op != VAR || !t->width) continue;
        bool taken[COLORS] = {0};
        for (size_t j = s[i].offset; j; j = s[j].offset) {
            bl_expr edge = ctx->terms[j];
            bl_expr earlier = edge->a == t ? edge->b : edge->a;
            taken[s[earlier->id].color] = true;
        }
        unsigned bit = 0;
        while (bit < t->width && taken[bit]) ++bit;
        if (bit == t->width) goto miss;
        s[i].color = bit;
        bl_word *v = &s[i].value;
        uint64_t *out = v->wide ? v->wide : &v->small;
        out[bit / 64] = UINT64_C(1) << (bit % 64);
    }
    if (!s[root->id].value.small) goto miss;
    ctx->model = s;
    ctx->model_size = n;
    ctx->stopped = false;
    return true;
miss:
    bl_free_slots(s, n);
    return false;
}

/* A miss proves nothing. Keep the search bounded and honor explicit
   lowering limits even when a witness would be cheap. */
static bool try_model(bl_context *ctx, bl_expr root) {
    if (!root || root->owner != ctx || root->width ||
        ctx->limits.wires || ctx->limits.variables || ctx->limits.cancel) return false;
    if (root->op == AND && root->id < 262144 && root->b->op == EQ &&
        (root->b->a->op == BVAND || root->b->b->op == BVAND) && mask_model(ctx, root))
        return true;
    if (root->id >= 65536) return false;
    bool shifts = false, guarded = false, product = false;
    bl_expr count = NULL;
    for (size_t i = 0; i <= root->id; ++i) {
        bl_expr t = ctx->terms[i];
        if (wide_arithmetic(t) && root->id < 16384)
            return arithmetic_seed(ctx, root, false, NULL) || arithmetic_seed(ctx, root, true, NULL);
        if (t->op == MUL) product = true;
        if (t->op == SHL && t->b->op == VAR) count = t->b;
        if (t->op == OR && (t->a->op == EQ || t->b->op == EQ)) guarded = true;
        if (t->op == SHL && t->width <= 12 && t->b->op == VAR) shifts = true;
    }
    /* A small shift count and a dense low half can expose discarded
       bits in a product. Accept only after evaluating the whole query. */
    if (root->id < 128 && product && count && arithmetic_seed(ctx, root, true, count)) return true;
    if (guarded && root->op == AND && root->id < 32768 && guarded_model(ctx, root)) return true;
    return shifts && shift_model(ctx, root);
}

/* Return the expression required to be nonzero by (not (= x 0)).
   Inspect all limbs, including for zero written on the left. */
static bl_expr nonzero_operand(bl_expr t) {
    if (t->op != NOT || t->a->op != EQ) return NULL;
    bl_expr x = t->a->a, z = t->a->b;
    if (x->op == CONSTANT) { x = t->a->b; z = t->a->a; }
    if (z->op != CONSTANT || !z->width || z->width > 4096) return NULL;
    for (size_t i = 0; i < limbs(z->width); ++i)
        if (digits(&z->number)[i]) return NULL;
    return x;
}

enum { REQUIRED = 1, NONZERO_SHIFT = 2 };

/* Propagate requirements only through conjunction and exact Bool/BV1
   conversions. Mark value dependencies separately: a subexpression
   needed to compute a count need not itself be true. */
static bool mark_shift_inputs(bl_context *ctx, bl_slot *s, size_t n) {
    size_t bits = 0;
    bool target = false;
    s[n - 1].facts = REQUIRED;
    for (size_t i = n; i-- > 0;) {
        bl_expr t = ctx->terms[i];
        if (s[i].facts & REQUIRED) {
            if (t->op == AND) {
                s[t->a->id].facts |= REQUIRED;
                s[t->b->id].facts |= REQUIRED;
            } else if (t->op == EQ && (t->a->op == VAR || t->b->op == VAR)) {
                s[t->a->id].needed = true;
                s[t->b->id].needed = true;
            } else {
                bl_expr x = nonzero_operand(t);
                if (x && x->op == ITE && x->width == 1 &&
                    x->b->op == CONSTANT && x->b->number.small == 1 &&
                    x->c->op == CONSTANT && x->c->number.small == 0)
                    s[x->a->id].facts |= REQUIRED;
                if (x && (x->op == SHL || x->op == LSHR) && x->width >= 64) {
                    s[x->id].facts |= NONZERO_SHIFT;
                    s[x->b->id].needed = true;
                    target = true;
                }
            }
        }
        if (!s[i].needed) continue;
        if (t->width > 4096 || (bits += bit_count(t)) > 65536) return false;
        if (t->op == MUL || t->op == DIVREM) continue;
        if (t->a) s[t->a->id].needed = true;
        if (t->b) s[t->b->id].needed = true;
        if (t->c) s[t->c->id].needed = true;
    }
    return target;
}

/* Only evaluate terms with fixed inputs. A required equality transfers
   a known value to a variable, never the other way around from a guess.
   Cycles without a known value stay unresolved. */
static bool fixed_value(bl_expr t, bl_slot *s) {
    if ((s[t->id].facts & REQUIRED) && t->op == EQ) {
        bl_expr x = t->a, y = t->b;
        if (s[x->id].ready) { x = t->b; y = t->a; }
        if (x->op == VAR && !s[x->id].ready && s[y->id].ready) {
            if (!evaluate(x, s)) return false;
            bl_word *v = &s[x->id].value;
            memcpy(v->wide ? v->wide : &v->small, digits(&s[y->id].value),
                   limbs(x->width) * sizeof(uint64_t));
        }
    }
    if (!s[t->id].needed || s[t->id].ready || t->op == VAR || t->op == MUL ||
        t->op == DIVREM || (t->a && !s[t->a->id].ready) ||
        (t->b && !s[t->b->id].ready) || (t->c && !s[t->c->id].ready)) return true;
    return evaluate(t, s);
}

/* A logical shift by at least the word width is zero for every data
   input. Prove this before building a potentially expensive data path.
   Arithmetic right shift can fill with ones and is excluded above. */
static bool forced_shift_conflict(bl_context *ctx, bl_expr root) {
    if (!root || root->owner != ctx || root->width || root->op != AND ||
        root->id >= 16384 || ctx->incremental || ctx->limits.wires ||
        ctx->limits.variables || ctx->limits.cancel) return false;
    size_t n = root->id + 1;
    bool candidate = false, conflict = false;
    for (size_t i = 0; i < n; ++i) {
        bl_expr t = ctx->terms[i];
        if ((t->op == SHL || t->op == LSHR) && t->width >= 64) { candidate = true; break; }
    }
    if (!candidate) return false;
    bl_slot *s = calloc(n, sizeof(*s));
    if (!s) return false;
    if (!mark_shift_inputs(ctx, s, n)) goto done;
    /* A count can precede the equality fixing its input. Revisit
       unresolved terms once. A miss leaves normal lowering intact. */
    for (unsigned pass = 0; pass < 2; ++pass) {
        for (size_t i = 0; i < n; ++i) {
            if (!s[i].needed && !s[i].facts) continue;
            bl_expr t = ctx->terms[i];
            if (!fixed_value(t, s)) goto done;
            if (!(s[i].facts & NONZERO_SHIFT)) continue;
            bl_slot *count = &s[t->b->id];
            if (count->ready && shift_distance(t, digits(&count->value)) == t->width) {
                conflict = true;
                goto done;
            }
        }
    }
done:
    bl_free_slots(s, n);
    return conflict;
}

/* The SAT ABI has a generic error flag. Some platforms also report
   ENOMEM. Clear stale errors before the call and sample it immediately.
   Never use errno to decide whether the operation succeeded. */
static bool reported_oom(void) {
#ifdef ENOMEM
    return errno == ENOMEM;
#else
    return false;
#endif
}

/* Definitions usually precede their uses, but the query unit comes last.
   Scan in both directions before building the full implication machinery.
   Every assignment follows from a clause with just one open occurrence.
   Repeated unknowns can hide a unit, which only makes the test incomplete. */
bool bl_unit_conflict(const bl_cnf *f) {
    signed char *values = calloc((size_t)f->variables + 1, sizeof *values);
    if (!values) return false;
    for (unsigned pass = 0; pass < 2; ++pass) {
        for (size_t i = 0; i < f->count; ++i) {
            const int *row = f->clauses[pass ? f->count - 1 - i : i];
            int unit = 0;
            bool skip = false;
            for (unsigned j = 0; j < 3 && row[j]; ++j) {
                int lit = row[j], value = values[abs(lit)];
                if (value) {
                    if ((lit > 0) != (value > 0)) continue;
                } else if (!unit) {
                    unit = lit;
                    continue;
                }
                /* Already satisfied or at least two unknowns. */
                skip = true;
                break;
            }
            if (skip) continue;
            if (!unit) {
                free(values);
                return true;
            }
            values[abs(unit)] = unit > 0 ? 1 : -1;
        }
    }
    free(values);
    return false;
}

static bl_result check(bl_context *ctx, bl_expr root, const char *cnf, const char *drat) {
    if (bl_error(ctx)) return BL_ERROR;
    ctx->search = (bl_search_stats){0};
    bl_free_slots(ctx->model, ctx->model_size);
    ctx->model = NULL;
    ctx->model_size = 0;
    if (ctx->simplify && !cnf && try_model(ctx, root)) return BL_SAT;
    if (ctx->simplify && !cnf && forced_shift_conflict(ctx, root)) {
        ctx->stopped = false;
        return BL_UNSAT;
    }
    bl_cnf f = {0};
    bsat *solver = NULL;
    bl_result answer = BL_ERROR;
    bool incremental = ctx->incremental && !cnf;
    size_t count = 0, start = 0;
    if (!bl_lower(ctx, root, &f)) {
        if (ctx->stopped) answer = BL_UNKNOWN;
        goto done;
    }
    /* Wire 1 is fixed true. A final unit -1 already contradicts it.
       Keep the complete clause stream for proof export and prefix reuse. */
    if (ctx->simplify && !cnf && !incremental && f.clauses[f.count - 1][0] == -1) {
        answer = BL_UNSAT;
        goto done;
    }
    /* Keep proof exports, retained prefixes and cancellation polling on
       their ordinary paths. A miss leaves the entire batch unchanged. */
    bool batch = !cnf && !incremental && !ctx->limits.cancel && f.direct_equations;
    if (batch && bl_unit_conflict(&f)) {
        answer = BL_UNSAT;
        goto done;
    }
    /* Only definitions are permanent. The final unit becomes the sole
       assumption. Ignore the optional variable-introduction tautology
       when testing for prefix compatibility. No SAT ID may change its
       meaning under the previously submitted clauses. */
    count = f.count;
    if (incremental) {
        count -= 1 + (ctx->simplify && f.variables > 1);
        if (ctx->retained && !compatible(ctx, &f, count)) {
            bl_set_incremental(ctx, false);
            ctx->incremental = true;
        }
        start = ctx->prefix_count;
        solver = ctx->retained;
        ctx->retained = NULL;
    }
    /* The reusable SAT configuration skips full-database inprocessing.
       A large fresh query can use it without retaining the handle.
       With a proven product bound, binary exclusions already provide
       direct propagation between the operands. */
    bool lean = f.bounded_product || f.counters || f.dense_products ||
                (f.symbolic_dividers >= 2 && f.count >= 65536) ||
                (f.reduce_words && f.count >= 1000000) ||
                (f.narrow >= 3 && f.count >= 65536);
    if (!solver) {
        uint32_t flags = cnf ? BSAT_CERTIFICATES : (incremental || lean) ? BSAT_REUSE_LEARNTS : 0;
        /* A fresh handle can specialize search to this circuit. Keep
           certificate and retained handles on their existing policies. */
        if (!cnf && !incremental) {
            if (f.dense_products) flags |= BSAT_NO_SHRINK;
            if (f.scaled_ratio && lean) flags |= BSAT_VSIDS;
        }
        solver = bsat_create(BSAT_ABI_VERSION, flags);
    }
    if (!solver) { bl_fail(ctx, "SAT backend creation failed"); goto done; }
    if ((ctx->limits.sat_ms || incremental) &&
        !bsat_set_query_limits(solver, ctx->limits.sat_ms / 1000.0, 0, 0)) {
        bl_fail(ctx, "SAT limit configuration failed");
        goto done;
    }
    if (ctx->limits.cancel) bsat_set_terminate(solver, ctx->limits.state, ctx->limits.cancel);
    /* Only the private one-shot solver sees the permutation. Proofs and
       retained clause prefixes must use the original DIMACS numbers. */
    bool reverse = !cnf && !incremental && f.direct_equations && f.scaled && lean;
    for (size_t i = start; i < count; ++i) {
        if (!(i % 1024) && cancelled(ctx)) { answer = BL_UNKNOWN; goto done; }
        int *row = f.clauses[i];
        size_t n = row[2] ? 3 : row[1] ? 2 : 1;
        if (reverse)
            for (size_t j = 0; j < n; ++j) row[j] = reversed_literal(row[j], f.variables);
        if (batch) continue;
        errno = 0;
        if (!bsat_add_clause(solver, row, n)) {
            bl_fail(ctx, reported_oom() ? "SAT clause submission failed (out of memory)" :
                                         "SAT clause submission failed");
            goto done;
        }
    }
    if (batch) {
        errno = 0;
        if (!bsat_take_clauses3(solver, &f.clauses, count)) {
            bl_fail(ctx, reported_oom() ? "SAT clause submission failed (out of memory)" :
                                         "SAT clause submission failed");
            goto done;
        }
    }
    if (incremental && f.variables > ctx->introduced) {
        int intro[] = {f.variables, -f.variables};
        if (!bsat_add_clause(solver, intro, 2)) {
            bl_fail(ctx, "SAT variable introduction failed");
            goto done;
        }
        ctx->introduced = f.variables;
    }
    /* Only incremental queries need the original rows for prefix reuse.
       The backend already owns its input, including proof queries. */
    if (!incremental) {
        free(f.clauses);
        f.clauses = NULL;
        f.capacity = 0;
    }
    errno = 0;
    int status = incremental ? bsat_solve(solver, f.clauses[f.count - 1], 1)
                             : bsat_solve(solver, NULL, 0);
    bool oom = reported_oom();
    bsat_stats_v1 stats;
    if (bsat_get_stats(solver, &stats, sizeof stats))
        ctx->search = (bl_search_stats){stats.cpu_seconds, stats.conflicts,
                                       stats.decisions, stats.propagations, start != 0};
    if (bsat_error(solver)) bl_fail(ctx, oom ? "SAT backend failure (out of memory)" :
                                             "SAT backend failure");
    else if (status == BSAT_SAT) {
        if (!replay(ctx, root, &f, solver, reverse)) {
            bl_fail(ctx, "model failed source replay");
            goto done;
        }
        ctx->model = f.slots;
        ctx->model_size = root->id + 1;
        f.slots = NULL;
        answer = BL_SAT;
    } else if (status == BSAT_UNSAT) {
        if (cnf && !bsat_export_query(solver, cnf, drat))
            bl_fail(ctx, "SAT proof export failed");
        else answer = BL_UNSAT;
    } else if (status == BSAT_UNKNOWN) answer = BL_UNKNOWN;
    else bl_fail(ctx, "unexpected SAT backend status");
done:
    if (incremental && solver && answer != BL_ERROR && !ctx->stopped) {
        bsat_set_terminate(solver, NULL, NULL);
        ctx->retained = solver;
        solver = NULL;
        if (count > ctx->prefix_count) {
            free(ctx->prefix);
            ctx->prefix = realloc(f.clauses, count * sizeof(*f.clauses));
            if (!ctx->prefix) ctx->prefix = f.clauses;
            ctx->prefix_count = count;
            f.clauses = NULL;
        }
    } else if (incremental && solver) {
        /* Abandoned part-way through an extension. Rebuild on retry. */
        bl_set_incremental(ctx, false);
        ctx->incremental = true;
    }
    bsat_destroy(solver);
    bl_release(&f);
    return answer;
}

bl_search_stats bl_last_search(const bl_context *ctx) {
    return ctx ? ctx->search : (bl_search_stats){0};
}

bl_result bl_check(bl_context *ctx, bl_expr root) {
    return check(ctx, root, NULL, NULL);
}

bl_result bl_check_proof(bl_context *ctx, bl_expr root, const char *cnf, const char *drat) {
    if (!cnf || !drat || !*cnf || !*drat || !strcmp(cnf, drat)) {
        bl_fail(ctx, "expected distinct CNF and DRAT paths");
        return BL_ERROR;
    }
    return check(ctx, root, cnf, drat);
}

bool bl_value_words(const bl_context *ctx, bl_expr t, uint64_t *out, size_t count) {
    if (bl_error(ctx) || !t || t->owner != ctx || !out || t->id >= ctx->model_size ||
        !ctx->model[t->id].used || count != limbs(t->width)) return false;
    memcpy(out, digits(&ctx->model[t->id].value), count * sizeof(*out));
    return true;
}

bool bl_value(const bl_context *ctx, bl_expr t, uint64_t *out) {
    return bl_value_words(ctx, t, out, 1);
}
