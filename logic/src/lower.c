#include "internal.h"
#include <limits.h>
#include <stdlib.h>
#include <string.h>

void bl_set_simplify(bl_context *ctx, bool enabled) {
    if (ctx) ctx->simplify = enabled;
}

void bl_set_limits(bl_context *ctx, bl_limits limits) {
    if (ctx) ctx->limits = limits;
}

void bl_release(bl_cnf *cnf) {
    free(cnf->cache);
    bl_free_slots(cnf->slots, cnf->slot_count);
    free(cnf->bits);
    free(cnf->clauses);
}

static bool clause(bl_cnf *f, int x, int y, int z) {
    if (f->count == f->capacity) {
        if (f->capacity > SIZE_MAX / sizeof(*f->clauses) / 2) return false;
        size_t n = f->capacity ? 2 * f->capacity : 32;
        void *p = realloc(f->clauses, n * sizeof(*f->clauses));
        if (!p) return false;
        f->clauses = p;
        f->capacity = n;
    }
    int *row = f->clauses[f->count++];
    row[0] = x;
    row[1] = y;
    row[2] = z;
    return true;
}

/* A collision only evicts a gate. Compare the full tuple before reuse.
   Operands of AND and XOR commute. The zero third input marks a binary gate. */
static bl_gate *lookup(bl_cnf *f, bl_op op, int x, int y, int z) {
    if (!z && x > y) { int tmp = x; x = y; y = tmp; }
    uint32_t h = (uint32_t)x * 2654435761u ^ (uint32_t)y * 2246822519u ^
                 (uint32_t)z * 3266489917u ^ (uint32_t)op;
    bl_gate *g = &f->cache[(h ^ (h >> 16)) & f->mask];
    if (g->op != op || g->x != x || g->y != y || g->z != z)
        *g = (bl_gate){.op = op, .x = x, .y = y, .z = z};
    return g;
}

/* Every emitted gate defines both directions. Wire 1 is fixed true, -1
   is false. Never simplify away a zero signalling an earlier failure. */
static int conjunction(bl_cnf *f, int x, int y) {
    if (!x || !y) return 0;
    bl_gate *g = NULL;
    if (f->cache) {
        if (x == -1 || y == -1 || x == -y) return -1;
        if (x == 1 || x == y) return y;
        if (y == 1) return x;
        g = lookup(f, AND, x, y, 0);
        if (g->result) return g->result;
    }
    int z = ++f->variables;
    if (g) g->result = z;
    return clause(f, -z, x, 0) && clause(f, -z, y, 0) &&
           clause(f, z, -x, -y) ? z : 0;
}

static int parity(bl_cnf *f, int x, int y) {
    if (!x || !y) return 0;
    bl_gate *g = NULL;
    if (f->cache) {
        if (x == y) return -1;
        if (x == -y) return 1;
        if (x == 1 || x == -1) return x == 1 ? -y : y;
        if (y == 1 || y == -1) return y == 1 ? -x : x;
        g = lookup(f, XOR, x, y, 0);
        if (g->result) return g->result;
    }
    int z = ++f->variables;
    if (g) g->result = z;
    return clause(f, -z, x, y) && clause(f, -z, -x, -y) &&
           clause(f, z, -x, y) && clause(f, z, x, -y) ? z : 0;
}

static int choose(bl_cnf *f, int cond, int yes, int no) {
    if (!cond || !yes || !no) return 0;
    bl_gate *g = NULL;
    if (f->cache) {
        if (cond == 1 || yes == no) return yes;
        if (cond == -1) return no;
        if (yes == 1) return -conjunction(f, -cond, -no);
        if (yes == -1) return conjunction(f, -cond, no);
        if (no == 1) return -conjunction(f, cond, -yes);
        if (no == -1) return conjunction(f, cond, yes);
        g = lookup(f, ITE, cond, yes, no);
        if (g->result) return g->result;
    }
    int z = ++f->variables;
    if (g) g->result = z;
    return clause(f, -cond, -z, yes) && clause(f, -cond, z, -yes) &&
           clause(f, cond, -z, no) && clause(f, cond, z, -no) ? z : 0;
}

static int *wires(bl_cnf *f, bl_expr t) {
    return t ? f->bits + f->slots[t->id].offset : NULL;
}

/* ceil(log2(width)), including zero stages for a one-bit word. */
static unsigned shift_stages(unsigned width) {
    unsigned k = 0;
    for (unsigned v = width - 1; v; v >>= 1) ++k;
    return k;
}

/* Read each source before overwriting it. A constant shift only copies
   wires. A symbolic stage uses the control bit to select the new wires. */
static bool shift_stage(bl_cnf *f, int *out, unsigned n, bool left, unsigned amount,
                        int fill, int control) {
    for (unsigned j = 0; j < n; ++j) {
        unsigned i = left ? n - 1 - j : j;
        int moved = fill;
        if (left && i >= amount) moved = out[i - amount];
        if (!left && i < n - amount) moved = out[i + amount];
        out[i] = f ? choose(f, control, moved, out[i]) : moved;
        if (!out[i]) return false;
    }
    return true;
}

static bool shift(bl_cnf *f, bl_expr t, int *out, const int *a, const int *b) {
    unsigned n = t->width, k = shift_stages(n);
    int fill = t->op == ASHR ? a[n - 1] : -1;
    bool left = t->op == SHL;
    memcpy(out, a, n * sizeof(*out));
    if (t->b->op == CONSTANT) {
        unsigned amount = 0;
        for (unsigned i = 0; i < k; ++i)
            if (b[i] == 1) amount |= 1u << i;
        for (unsigned i = k; i < n; ++i)
            if (b[i] == 1) { amount = n; break; }
        return shift_stage(NULL, out, n, left, amount < n ? amount : n, fill, 0);
    }
    for (unsigned i = 0; i < k; ++i)
        if (!shift_stage(f, out, n, left, 1u << i, fill, b[i])) return false;
    /* A single set bit above the stages discards the whole input.
       For non-power-of-two widths the low stages can also do this. */
    int high = b[k];
    for (unsigned i = k + 1; i < n; ++i) {
        high = -conjunction(f, -high, -b[i]);
        if (!high) return false;
    }
    return shift_stage(f, out, n, left, n, fill, high);
}

/* A variable multiplier contributes n partial products in row zero. Each
   subsequent row of m remaining bits costs m ANDs, 2m-1 XORs and m-1
   carries. Constant rows need no ANDs and zero rows disappear entirely. */
static uint64_t product_variables(bl_expr t) {
    bl_expr multiplier = t->a->op == CONSTANT ? t->a : t->b;
    uint64_t n = t->width;
    if (n > INT_MAX) return UINT64_MAX;
    if (multiplier->op != CONSTANT) return n + 2 * (n - 1) * (n - 1);
    uint64_t total = 0;
    bool first = true;
    for (unsigned j = 0; j < n; ++j) {
        if (!bit_at(digits(&multiplier->number), j)) continue;
        if (!first) total += 3 * (n - j) - 2;
        first = false;
    }
    return total;
}

/* Add shifted partial products into out. Truncation above n bits is
   exact for modular multiplication. The first active row is a copy. */
static bool product(bl_cnf *f, bl_expr t, int *out, const int *a, const int *b) {
    bool constant = t->a->op == CONSTANT || t->b->op == CONSTANT;
    /* Preserve source order for two symbolic operands. Reordering rows
       changes propagation even for mathematically identical products. */
    if (t->a->op == CONSTANT) {
        const int *tmp = a;
        a = b;
        b = tmp;
    }
    unsigned n = t->width;
    for (unsigned i = 0; i < n; ++i) out[i] = -1;
    bool first = true;
    for (unsigned j = 0; j < n; ++j) {
        if (constant && b[j] == -1) continue;
        int carry = -1;
        for (unsigned i = j; i < n; ++i) {
            int bit = constant ? a[i - j] : conjunction(f, a[i - j], b[j]);
            if (!bit) return false;
            if (first) { out[i] = bit; continue; }
            int prior = out[i];
            int different = parity(f, prior, bit);
            out[i] = i == j ? different : parity(f, different, carry);
            if (!out[i]) return false;
            if (i + 1 < n) {
                carry = i == j ? conjunction(f, prior, bit) : choose(f, different, carry, prior);
                if (!carry) return false;
            }
        }
        first = false;
    }
    return true;
}

/* Restoring division. Append one dividend bit to the previous remainder,
   try subtracting the divisor, then keep the difference iff no borrow.
   The shifted prefix always fits in n bits because at most n dividend
   bits have been consumed. Divisor zero succeeds on every trial. */
static bool divider(bl_cnf *f, int *out, const int *a, const int *b, unsigned n) {
    if (f->cache) {
        /* For divisor 2^k, high bits give the quotient, low bits the
           remainder. A zero divisor yields all ones and the dividend. */
        unsigned k = n, i = 0;
        for (; i < n; ++i) {
            if (b[i] == -1) continue;
            if (b[i] != 1 || k != n) break;
            k = i;
        }
        if (i == n) {
            for (i = 0; i < n; ++i) {
                out[i] = i < k ? a[i] : -1;
                out[n + i] = k == n ? 1 : i < n - k ? a[i + k] : -1;
            }
            return true;
        }
    }
    int *trial = malloc(n * sizeof(*trial));
    if (!trial) return false;
    for (unsigned i = 0; i < n; ++i) out[i] = -1;
    for (unsigned j = n; j-- > 0;) {
        int carry = 1;
        for (unsigned i = 0; i < n; ++i) {
            int bit = i ? out[i - 1] : a[j];
            int different = parity(f, bit, -b[i]);
            trial[i] = parity(f, different, carry);
            carry = choose(f, different, carry, bit);
            if (!trial[i] || !carry) goto failed;
        }
        out[n + j] = carry;
        for (unsigned i = n; i-- > 0;) {
            out[i] = choose(f, carry, trial[i], i ? out[i - 1] : a[j]);
            if (!out[i]) goto failed;
        }
    }
    free(trial);
    return true;
failed:
    free(trial);
    return false;
}

/* Count fresh variables before allocating wires. Equality and comparison
   return Bool but expand in proportion to the input width. */
static uint64_t variable_count(bl_expr t) {
    switch (t->op) {
    case VAR: case ITE: case BVAND: case BVOR: case BVXOR: return bit_count(t);
    case CONSTANT: case NOT: case BVNOT: case CONCAT: case EXTRACT: return 0;
    case AND: case OR: case IMPLIES: case XOR: return 1;
    case EQ: return 2 * (uint64_t)bit_count(t->a) - 1;
    case ULT: case SLT: return 2 * (uint64_t)t->a->width;
    case ADD: case SUB: return 3 * (uint64_t)t->width - 1;
    case MUL: return product_variables(t);
    case DIVREM: return (uint64_t)t->width * t->width; /* 4n² gates, width = 2n */
    case BVNEG: return t->width == 1 ? 0 : 2 * (uint64_t)t->width - 3;
    case SHL: case LSHR: case ASHR: {
        if (t->b->op == CONSTANT) return 0;
        unsigned k = shift_stages(t->width);
        return (uint64_t)t->width * (k + 1) + (t->width - k - 1);
    }
    }
    return UINT64_MAX;
}

static bool encode(bl_cnf *f, bl_expr t) {
    int *out = wires(f, t);
    const int *a = wires(f, t->a), *b = wires(f, t->b), *c = wires(f, t->c);
    unsigned n = bit_count(t);
    switch (t->op) {
    case VAR:
        for (unsigned i = 0; i < n; ++i) out[i] = ++f->variables;
        break;
    case CONSTANT:
        for (unsigned i = 0; i < n; ++i) out[i] = bit_at(digits(&t->number), i) ? 1 : -1;
        break;
    case NOT: out[0] = -a[0]; break;
    case BVNOT:
        for (unsigned i = 0; i < n; ++i) out[i] = -a[i];
        break;
    case BVAND:
        for (unsigned i = 0; i < n; ++i) out[i] = conjunction(f, a[i], b[i]);
        break;
    case BVOR:
        for (unsigned i = 0; i < n; ++i) out[i] = -conjunction(f, -a[i], -b[i]);
        break;
    case BVXOR:
        for (unsigned i = 0; i < n; ++i) out[i] = parity(f, a[i], b[i]);
        break;
    case CONCAT:
        for (unsigned i = 0; i < t->b->width; ++i) out[i] = b[i];
        for (unsigned i = 0; i < t->a->width; ++i) out[t->b->width + i] = a[i];
        break;
    case EXTRACT:
        for (unsigned i = 0; i < n; ++i) out[i] = a[t->number.small + i];
        break;
    case AND: out[0] = conjunction(f, a[0], b[0]); break;
    case OR: out[0] = -conjunction(f, -a[0], -b[0]); break;
    case IMPLIES: out[0] = -conjunction(f, a[0], -b[0]); break;
    case XOR: out[0] = parity(f, a[0], b[0]); break;
    case EQ:
        out[0] = -parity(f, a[0], b[0]);
        for (unsigned i = 1; i < bit_count(t->a); ++i)
            out[0] = conjunction(f, out[0], -parity(f, a[i], b[i]));
        break;
    case ITE:
        for (unsigned i = 0; i < n; ++i) out[i] = choose(f, a[0], b[i], c[i]);
        break;
    case SHL: case LSHR: case ASHR: return shift(f, t, out, a, b);
    case MUL: return product(f, t, out, a, b);
    case DIVREM: return divider(f, out, a, b, t->a->width);
    case BVNEG: {
        /* ~a + 1 keeps the low bit and carries exactly when it is zero. */
        out[0] = a[0];
        int carry = -a[0];
        for (unsigned i = 1; i < n; ++i) {
            out[i] = parity(f, -a[i], carry);
            if (i + 1 < n) carry = conjunction(f, -a[i], carry);
        }
        break;
    }
    case ADD: case SUB: {
        /* Subtraction uses a + ~b + 1 with the same carry circuit. */
        int carry = t->op == SUB ? 1 : -1;
        for (unsigned i = 0; i < n; ++i) {
            int different = parity(f, a[i], t->op == SUB ? -b[i] : b[i]);
            out[i] = parity(f, different, carry);
            /* Equal inputs determine the carry. Different inputs pass it
               through. Discard the last carry for modular addition. */
            if (i + 1 < n) carry = choose(f, different, carry, a[i]);
        }
        break;
    }
    case ULT: case SLT:
        /* Process low bits first. Each more significant difference
           overrides the previous comparison with the right-hand bit. */
        out[0] = -1;
        for (unsigned i = 0; i < t->a->width; ++i) {
            /* At a differing sign bit, the operand with a one is smaller. */
            bool sign = t->op == SLT && i == t->a->width - 1;
            out[0] = choose(f, parity(f, a[i], b[i]), sign ? a[i] : b[i], out[0]);
        }
        break;
    }
    for (unsigned i = 0; i < n; ++i) if (!out[i]) return false;
    return true;
}

bool bl_lower(bl_context *ctx, bl_expr root, bl_cnf *f) {
    if (bl_error(ctx)) return false;
    ctx->stopped = false;
    if (!root || root->owner != ctx || root->width) {
        bl_fail(ctx, "expected a Boolean root in this context");
        return false;
    }
    if (cancelled(ctx)) return false;
    size_t count = root->id + 1;
    f->slots = calloc(count, sizeof(*f->slots));
    if (!f->slots) goto failed;
    f->slot_count = count;
    f->slots[root->id].used = true;
    size_t bits = 0;
    uint64_t variables = 1;
    for (size_t i = count; i-- > 0;) {
        if (!f->slots[i].used) continue;
        bl_expr t = ctx->terms[i];
        if (t->a) f->slots[t->a->id].used = true;
        if (t->b) f->slots[t->b->id].used = true;
        if (t->c) f->slots[t->c->id].used = true;
        uint64_t extra = variable_count(t);
        if ((ctx->limits.variables && (variables > ctx->limits.variables ||
             extra > ctx->limits.variables - variables)) ||
            (ctx->limits.wires && bit_count(t) > ctx->limits.wires - bits)) {
            ctx->stopped = true;
            return false;
        }
        if (extra > INT_MAX - variables || bit_count(t) > SIZE_MAX / sizeof(int) - bits)
            goto failed;
        variables += extra;
        f->slots[i].offset = bits;
        bits += bit_count(t);
    }
    f->bits = malloc(bits * sizeof(int));
    if (!f->bits) goto failed;
    if (ctx->simplify) {
        size_t n = 16;
        while (n < variables && n < 65536) n *= 2;
        f->cache = calloc(n, sizeof(*f->cache));
        if (!f->cache) goto failed;
        f->mask = n - 1;
    }
    f->variables = 1; /* A shared true wire, with -1 representing false. */
    if (!clause(f, 1, 0, 0)) goto failed;
    for (size_t i = 0; i < count; ++i) {
        if (!f->slots[i].used) continue;
        if (cancelled(ctx)) return false;
        if (!encode(f, ctx->terms[i])) goto failed;
    }
    if ((uint64_t)f->variables > variables || (!f->cache && (uint64_t)f->variables != variables)) {
        bl_fail(ctx, "unexpected SAT variable count");
        return false;
    }
    /* A folded comparison can leave the last input absent from every
       clause. Introduce its ID so BSAT supplies a value for source replay. */
    if (f->cache && f->variables > 1 &&
        !clause(f, f->variables, -f->variables, 0)) goto failed;
    if (!clause(f, wires(f, root)[0], 0, 0)) goto failed;
    return true;
failed:
    bl_fail(ctx, "CNF allocation or representation limit");
    return false;
}

bool bl_dimacs(bl_context *ctx, bl_expr root, FILE *out) {
    bl_cnf f = {0};
    if (!out) bl_fail(ctx, "missing output stream");
    if (!bl_lower(ctx, root, &f)) { bl_release(&f); return false; }
    for (size_t i = 0; i <= root->id; ++i) {
        bl_expr t = ctx->terms[i];
        if (t->op != VAR || !f.slots[i].used) continue;
        /* Quote arbitrary symbol bytes so they cannot introduce clauses. */
        fprintf(out, "c bits %d %u ", wires(&f, t)[0], bit_count(t));
        for (const unsigned char *p = (const unsigned char *)t->name; *p; ++p) {
            if (*p >= 33 && *p <= 126 && *p != '%') fputc(*p, out);
            else fprintf(out, "%%%02X", (unsigned)*p);
        }
        fputc('\n', out);
    }
    fprintf(out, "p cnf %d %zu\n", f.variables, f.count);
    for (size_t i = 0; i < f.count; ++i) {
        for (unsigned j = 0; j < 3 && f.clauses[i][j]; ++j)
            fprintf(out, "%d ", f.clauses[i][j]);
        fputs("0\n", out);
    }
    bl_release(&f);
    if (fflush(out) || ferror(out)) bl_fail(ctx, "DIMACS output failed");
    return !bl_error(ctx);
}
