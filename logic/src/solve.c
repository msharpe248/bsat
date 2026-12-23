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
static void shift_words(bl_expr t, uint64_t *out, const uint64_t *a, const uint64_t *b) {
    size_t n = limbs(t->width);
    unsigned d = b[0] < t->width ? (unsigned)b[0] : t->width;
    for (size_t i = 1; i < n; ++i)
        if (b[i]) { d = t->width; break; }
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

static bool replay(bl_context *ctx, bl_expr root, bl_cnf *f, const bsat *solver) {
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
        if (f->reduce_words && !s->needed) {
            if (t->op == VAR || t == root) return false;
            continue;
        }
        uint64_t *value = s->value.wide ? s->value.wide : &s->value.small;
        for (unsigned j = 0; j < bit_count(t); ++j) {
            int lit = f->bits[s->offset + j];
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
    /* DIVREM packs the quotient and remainder into twice the operand width. */
    return (t->op == MUL && t->width >= 256) ||
           (t->op == DIVREM && t->a->width >= 256);
}

/* Test a concrete assignment by evaluating every reachable term.
   The second seed uses the largest number fitting in the low half of
   each word. Its square can cross the signed overflow boundary. */
static bool wide_seed(bl_context *ctx, bl_expr root, bool half) {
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
    if (!wide) goto miss;
    for (size_t i = 0; i < n; ++i) {
        if (!slots[i].used) continue;
        bl_expr t = ctx->terms[i];
        if (!evaluate(t, slots)) goto miss;
        if (t->op == VAR) {
            bl_word *v = &slots[i].value;
            uint64_t *out = v->wide ? v->wide : &v->small;
            if (half && t->width >= 2) {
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

/* A miss proves nothing. Keep the search bounded and honor explicit
   lowering limits even when a witness would be cheap. */
static bool try_wide_model(bl_context *ctx, bl_expr root) {
    if (!root || root->owner != ctx || root->width || root->id >= 16384 ||
        ctx->limits.wires || ctx->limits.variables || ctx->limits.cancel) return false;
    for (size_t i = 0; i <= root->id; ++i)
        if (wide_arithmetic(ctx->terms[i]))
            return wide_seed(ctx, root, false) || wide_seed(ctx, root, true);
    return false;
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

static bl_result check(bl_context *ctx, bl_expr root, const char *cnf, const char *drat) {
    if (bl_error(ctx)) return BL_ERROR;
    ctx->search = (bl_search_stats){0};
    bl_free_slots(ctx->model, ctx->model_size);
    ctx->model = NULL;
    ctx->model_size = 0;
    if (ctx->simplify && !cnf && try_wide_model(ctx, root)) return BL_SAT;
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
       A large fresh query can use it without retaining the handle. */
    bool lean = f.reduce_words && f.count >= 1000000;
    if (!solver) solver = bsat_create(BSAT_ABI_VERSION,
        cnf ? BSAT_CERTIFICATES : (incremental || lean) ? BSAT_REUSE_LEARNTS : 0);
    if (!solver) { bl_fail(ctx, "SAT backend creation failed"); goto done; }
    if ((ctx->limits.sat_ms || incremental) &&
        !bsat_set_query_limits(solver, ctx->limits.sat_ms / 1000.0, 0, 0)) {
        bl_fail(ctx, "SAT limit configuration failed");
        goto done;
    }
    if (ctx->limits.cancel) bsat_set_terminate(solver, ctx->limits.state, ctx->limits.cancel);
    for (size_t i = start; i < count; ++i) {
        if (!(i % 1024) && cancelled(ctx)) { answer = BL_UNKNOWN; goto done; }
        const int *row = f.clauses[i];
        size_t n = row[2] ? 3 : row[1] ? 2 : 1;
        errno = 0;
        if (!bsat_add_clause(solver, row, n)) {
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
        if (!replay(ctx, root, &f, solver)) {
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
