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
    free(cnf->aliases);
    free(cnf->cache);
    bl_free_slots(cnf->slots, cnf->slot_count);
    free(cnf->bits);
    free(cnf->clauses);
}

static bool clause(bl_cnf *f, int x, int y, int z) {
    if (f->symbolic) return true;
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
    size_t pos = (h ^ (h >> 16)) & f->mask;
    bl_gate *g = &f->cache[pos];
    /* The second implementation of a shift may appear thousands of
       gates later. Probe a bounded cluster, evicting the first on overflow. */
    if (f->aliases || f->fits_cache || f->reduce_words) {
        for (unsigned i = 0; i < 128; ++i) {
            bl_gate *p = &f->cache[(pos + i) & f->mask];
            if (!p->result || (p->op == op && p->x == x && p->y == y && p->z == z)) {
                g = p;
                break;
            }
        }
    }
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

/* Each agreeing pair fixes the majority output. The six implications
   also let a known output and one opposing vote force both other votes.
   A carry or borrow can use this directly without a selector gate. */
static int majority(bl_cnf *f, int x, int y, int w) {
    if (!x || !y || !w) return 0;
    if (x == y || x == w || y == -w) return x;
    if (y == w || x == -w) return y;
    if (x == -y) return w;
    if (x == -1) return conjunction(f, y, w);
    if (x == 1) return -conjunction(f, -y, -w);
    if (y == -1) return conjunction(f, x, w);
    if (y == 1) return -conjunction(f, -x, -w);
    if (w == -1) return conjunction(f, x, y);
    if (w == 1) return -conjunction(f, -x, -y);
    int z = ++f->variables;
    return clause(f, -x, -y, z) && clause(f, -x, -w, z) && clause(f, -y, -w, z) &&
           clause(f, x, y, -z) && clause(f, x, w, -z) && clause(f, y, w, -z) ? z : 0;
}

static int *wires(bl_cnf *f, bl_expr t) {
    return t && !f->slots[t->id].priority_tail && (!f->reduce_words || f->slots[t->id].needed)
        ? f->bits + f->slots[t->id].offset : NULL;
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

/* Compare equal-size halves, selecting the low half only when the high
   halves match. Pad to a power of two with zeros. If b is absent the
   second operand is the width (the exclusive limit for a shift). */
static int sliced_less(bl_cnf *f, const int *a, const int *b, unsigned n) {
    unsigned width = 1u << shift_stages(n);
    int *x = malloc(2 * width * sizeof(int));
    if (!x) return 0;
    int *y = x + width;
    for (unsigned i = 0; i < width; ++i) {
        x[i] = i < n ? a[i] : -1;
        y[i] = b ? (i < n ? b[i] : -1) :
               (i < sizeof(n) * CHAR_BIT && ((n >> i) & 1) ? 1 : -1);
    }
    int less = 0;
    for (unsigned half = width / 2; half; half /= 2) {
        int same = 1;
        for (unsigned i = half; i < 2 * half; ++i)
            same = conjunction(f, same, -parity(f, x[i], y[i]));
        if (!same) goto done;
        for (unsigned i = 0; i < half; ++i) {
            x[i] = choose(f, same, x[i], x[i + half]);
            y[i] = choose(f, same, y[i], y[i + half]);
            if (!x[i] || !y[i]) goto done;
        }
    }
    less = conjunction(f, -x[0], y[0]);
done:
    free(x);
    return less;
}

/* Logical shifts saturate at zero. On a negative word, arithmetic right
   shift is complement(logical right shift(complement(word))). */
static bool sliced_shift(bl_cnf *f, bl_expr t, int *out, const int *a, const int *b) {
    unsigned n = t->width;
    int valid = sliced_less(f, b, NULL, n);
    if (!valid) return false;
    int *other = NULL;
    if (t->op == ASHR) {
        other = malloc(n * sizeof(int));
        if (!other) return false;
        for (unsigned i = 0; i < n; ++i) other[i] = -a[i];
    }
    bool ok = false;
    unsigned stages = shift_stages(n);
    for (unsigned i = 0; i < stages; ++i) {
        if (!shift_stage(f, out, n, t->op == SHL, 1u << i, -1, b[i])) goto done;
        if (other && !shift_stage(f, other, n, false, 1u << i, -1, b[i])) goto done;
    }
    for (unsigned i = 0; i < n; ++i) {
        out[i] = conjunction(f, valid, out[i]);
        if (other) out[i] = choose(f, a[n - 1], -conjunction(f, valid, other[i]), out[i]);
        if (!out[i]) goto done;
    }
    ok = true;
done:
    free(other);
    return ok;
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
    if (f->aliases) return sliced_shift(f, t, out, a, b);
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
    /* In a chain of scaled products, use the first operand to select
       rows when both inputs fit in half the output. Direct carries let
       any two agreeing inputs force a carry without resolving an XOR. */
    bool padded = f->scaled && !constant && !(t->width % 2);
    for (unsigned i = t->width / 2; padded && i < t->width; ++i)
        if (a[i] != -1 || b[i] != -1) padded = false;
    if (padded) ++f->narrow;
    if (t->a->op == CONSTANT || padded) {
        const int *tmp = a;
        a = b;
        b = tmp;
    }
    unsigned n = t->width;
    for (unsigned i = 0; i < n; ++i) out[i] = -1;
    if (f->cache && constant) {
        /* A suffix of ones represents -2^k. Negate only the n-k
           contributing bits, then shift, instead of adding dense rows. */
        unsigned k = 0;
        while (k < n && b[k] == -1) ++k;
        unsigned end = k;
        while (end < n && b[end] == 1) ++end;
        if (end == n && k < n) {
            out[k] = a[0];
            int carry = -a[0];
            for (unsigned i = 1; i < n - k; ++i) {
                out[k+i] = parity(f, -a[i], carry);
                if (!out[k+i]) return false;
                if (i + 1 < n - k) carry = conjunction(f, -a[i], carry);
            }
            return true;
        }
    }
    /* p and q live low bits give a product strictly below 2^(p+q).
       The high output bits were initialized to false above. */
    if (f->cache && !constant && a[n-1] == -1 && b[n-1] == -1) {
        unsigned p = n, q = n;
        while (p && a[p-1] == -1) --p;
        while (q && b[q-1] == -1) --q;
        if (p < n - q) n = p + q;
    }
    bool first = true;
    for (unsigned j = 0; j < n; ++j) {
        if ((constant || f->cache) && b[j] == -1) continue;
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
                if (i == j) carry = conjunction(f, prior, bit);
                else if (padded || (f->dense_products && t->b->op != MUL)) carry = majority(f, prior, bit, carry);
                else carry = choose(f, different, carry, prior);
                if (!carry) return false;
            }
        }
        first = false;
    }
    return true;
}

/* After k significant dividend bits, the shifted remainder fits in k
   bits. Subtraction succeeds iff there is no borrow in those k bits
   AND all higher divisor bits are zero. Keep the latter condition in
   its future quotient slot. Skipped leading zeros yield quotient bits
   equal to the full zero test, including when the dividend is zero. */
static bool divisor_guards(bl_cnf *f, int *q, const int *b, unsigned n, unsigned bits) {
    int zero = 1;
    for (unsigned i = n; i-- > 0;) {
        if (i < bits) q[bits - 1 - i] = zero;
        if (!i && bits == n) break; /* No skipped quotient bits. */
        zero = conjunction(f, zero, -b[i]);
        if (!zero) return false;
    }
    for (unsigned i = bits; i < n; ++i) q[i] = zero;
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
    /* For nonzero b < 2^width the remainder stays below b. Its
       shifted prefix needs one extra bit. If set, subtraction always
       succeeds and the low width bits of the difference suffice.
       For b = 0 every subtraction succeeds and the low bits just shift
       in the dividend. Restore its high bits separately below. */
    bool symbolic = false;
    if (f->cache && n >= 32)
        for (unsigned j = 0; j < n; ++j)
            if (abs(b[j]) > 1) { symbolic = true; break; }
    if (f->direct_equations && symbolic) ++f->symbolic_dividers;
    unsigned full = n;
    if (f->cache)
        while (n > 1 && a[n - 1] == -1 && b[n - 1] == -1) --n;
    unsigned width = n;
    if (f->scaled)
        while (width > 1 && b[width - 1] == -1) --width;
    /* Keep fixed and narrow divisors on their existing circuits.
       When both inputs are wide the growing prefix cuts the number
       of subtractor cells from n*n to at most n*(n+1)/2. */
    bool prefix = symbolic && n >= 64 && width == n;
    if (prefix) {
        unsigned high = n;
        while (high && b[high - 1] == -1) --high;
        prefix = high > n / 2;
    }
    unsigned bits = n;
    int *q = out + full;
    if (prefix) {
        while (bits && a[bits - 1] == -1) --bits;
        if (!divisor_guards(f, q, b, n, bits)) return false;
    }
    if (prefix || width < n) ++f->narrow;
    int *trial = malloc(width * sizeof(*trial));
    if (!trial) return false;
    for (unsigned i = 0; i < width; ++i) out[i] = -1;
    for (unsigned j = bits; j-- > 0;) {
        unsigned active = prefix ? bits - j : width;
        int carry = 1;
        for (unsigned i = 0; i < active; ++i) {
            int bit = i ? out[i - 1] : a[j];
            int different = parity(f, bit, -b[i]);
            trial[i] = parity(f, different, carry);
            carry = width < n ? majority(f, bit, -b[i], carry) : choose(f, different, carry, bit);
            if (!trial[i] || !carry) goto failed;
        }
        if (width < n) carry = -conjunction(f, -carry, -out[width - 1]);
        if (prefix) carry = conjunction(f, q[j], carry);
        if (!carry) goto failed;
        q[j] = carry;
        for (unsigned i = active; i-- > 0;) {
            out[i] = choose(f, carry, trial[i], i ? out[i - 1] : a[j]);
            if (!out[i]) goto failed;
        }
    }
    if (width < full) {
        int zero = 1;
        for (unsigned i = 0; i < width; ++i) {
            zero = conjunction(f, zero, -b[i]);
            if (!zero) goto failed;
        }
        for (unsigned i = width; i < n; ++i) {
            out[i] = conjunction(f, zero, a[i]);
            if (!out[i]) goto failed;
        }
        /* Skipped zero prefixes leave a zero remainder. Each skipped
           quotient bit is one exactly when subtracting zero. */
        for (unsigned i = n; i < full; ++i) {
            out[i] = -1;
            out[full + i] = zero;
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

/* Only direct, positive conjuncts may justify replacing a name. A
   collision drops an opportunity. Always check the actual variable, and
   expand one step at a time since simultaneous equations can be cyclic. */
enum { DEFINITION_SLOTS = 64 };
typedef struct {
    bl_expr var, value;
} definition;

static bl_expr resolve(const definition *defs, bl_expr t) {
    if (!defs || t->op != VAR) return t;
    const definition *d = &defs[t->id % DEFINITION_SLOTS];
    return d->var == t ? d->value : t;
}

/* Bounded multiset matching, with multiplicity. Stop expanding a shared
   DAG after 16 leaves. Failure just falls back to ordinary equality. */
static unsigned flatten(bl_expr t, bl_expr *items, const definition *defs) {
    unsigned count = 1;
    items[0] = t;
    for (unsigned i = 0; i < count; ++i)
        while (items[i]->op == t->op) {
            if (count == 16) return 0;
            items[count++] = resolve(defs, items[i]->b);
            items[i] = resolve(defs, items[i]->a);
        }
    return count;
}

static bool same_operands(bl_expr a, bl_expr b, const definition *defs) {
    if (a->op != b->op || (a->op != MUL && a->op != ADD)) return false;
    bl_expr left[16], right[16];
    unsigned n = flatten(a, left, defs);
    if (!n || n != flatten(b, right, defs)) return false;
    for (unsigned i = 0; i < n; ++i) {
        unsigned j = i;
        while (j < n && left[i] != right[j]) ++j;
        if (j == n) return false;
        right[j] = right[i];
    }
    return true;
}

static bool factors(bl_expr t, bl_expr a, bl_expr b) {
    return t->op == MUL && ((t->a == a && t->b == b) || (t->a == b && t->b == a));
}

static bool distributed(bl_expr sum, bl_expr factor, bl_expr terms, const definition *defs) {
    terms = resolve(defs, terms);
    if (terms->op != ADD) return false;
    bl_expr x = resolve(defs, sum->a), y = resolve(defs, sum->b);
    return (factors(x, factor, terms->a) && factors(y, factor, terms->b)) ||
           (factors(y, factor, terms->a) && factors(x, factor, terms->b));
}

/* In the ring modulo 2^width, x << k contributes a factor 2^k,
   including when k >= width. Keep counts distinct from ordinary
   factors. Never cancel a factor or expand a right shift. */
typedef struct {
    bl_expr term[16];
    bool exponent[16], negative;
    unsigned count, visits;
} monomial;

static bool collect_product(monomial *m, bl_expr t, bool exponent) {
    if (++m->visits > 40 || m->count == 16) return false;
    if (!exponent) {
        if (t->op == BVNEG) {
            m->negative = !m->negative;
            return collect_product(m, t->a, false);
        }
        if (t->op == MUL || t->op == SHL)
            return collect_product(m, t->a, false) && collect_product(m, t->b, t->op == SHL);
    }
    m->term[m->count] = t;
    m->exponent[m->count++] = exponent;
    return true;
}

static bool same_product(bl_expr a, bl_expr b) {
    if (a->op != MUL && b->op != MUL && a->op != BVNEG && b->op != BVNEG &&
        a->op != SHL && b->op != SHL) return false;
    monomial x = {0}, y = {0};
    if (!collect_product(&x, a, false) || !collect_product(&y, b, false) ||
        x.negative != y.negative || x.count != y.count) return false;
    for (unsigned i = 0; i < x.count; ++i) {
        unsigned j = 0;
        while (j < y.count && (x.term[i] != y.term[j] || x.exponent[i] != y.exponent[j])) ++j;
        if (j == y.count) return false;
        y.term[j] = NULL;
    }
    return true;
}

static bool identity(bl_expr a, bl_expr b, const definition *defs) {
    a = resolve(defs, a);
    b = resolve(defs, b);
    if (same_operands(a, b, defs)) return true;
    if (same_product(a, b)) return true;
    if (a->op == b->op && (a->op == BVAND || a->op == BVOR || a->op == BVXOR ||
                           a->op == SHL || a->op == LSHR || a->op == ASHR) &&
        ((a->a == b->a && same_product(a->b, b->b)) ||
         (a->b == b->b && same_product(a->a, b->a)))) return true;
    if (a->op == MUL) { bl_expr tmp = a; a = b; b = tmp; }
    return a->op == ADD && b->op == MUL &&
           (distributed(a, b->a, b->b, defs) || distributed(a, b->b, b->a, defs));
}

/* Match full quotient or remainder projections of the packed divider. */
static bool projection(bl_expr t, bool quotient) {
    return t->op == EXTRACT && t->a->op == DIVREM &&
           t->width == t->a->a->width && t->number.small == (quotient ? t->width : 0);
}

static bool padded(bl_cnf *f, bl_expr narrow, bl_expr wide) {
    int *x = wires(f, narrow), *y = wires(f, wide);
    if (narrow->width >= wide->width) return false;
    for (unsigned i = 0; i < wide->width; ++i)
        if (y[i] != (i < narrow->width ? x[i] : -1)) return false;
    return true;
}

/* Low bits of a zero-extended unsigned division agree even for divisor
   zero: the quotient is all ones at both widths, the remainder unchanged. */
static bool same_division(bl_cnf *f, bl_expr a, bl_expr b) {
    if (b->op != EXTRACT || b->number.small) return false;
    if (!(projection(a, false) && projection(b->a, false)) &&
        !(projection(a, true) && projection(b->a, true))) return false;
    return padded(f, a->a->a, b->a->a->a) && padded(f, a->a->b, b->a->a->b);
}

/* Compare conditional words under all assignments to at most three
   control literals. A shared budget bounds recursion and work even on
   deeply nested or heavily shared expressions. */
typedef struct {
    bl_cnf *cnf;
    int literals[3], missing;
    unsigned count, budget;
} cases;

static int condition(cases *c, bl_expr t) {
    if (!c->budget) return 0;
    --c->budget;
    if (t->op == NOT) return -condition(c, t->a);
    if (t->op == AND || t->op == OR || t->op == XOR) {
        int a = condition(c, t->a), b = condition(c, t->b);
        if (!a || !b) return 0;
        if (t->op == AND) return a > 0 && b > 0 ? 1 : -1;
        if (t->op == OR) return a > 0 || b > 0 ? 1 : -1;
        return a != b ? 1 : -1;
    }
    int lit = wires(c->cnf, t)[0];
    if (abs(lit) == 1) return lit;
    for (unsigned i = 0; i < c->count; ++i) {
        if (lit == c->literals[i]) return 1;
        if (lit == -c->literals[i]) return -1;
    }
    c->missing = lit;
    return 0;
}

static bool same_branch(cases *c, bl_expr a, bl_expr b) {
    if (a == b) return true;
    if (!c->budget || a->width != b->width) return false;
    --c->budget;
    if (a->op == ITE || b->op == ITE) {
        if (a->op != ITE) { bl_expr tmp = a; a = b; b = tmp; }
        int sign = condition(c, a->a);
        return sign && same_branch(c, sign > 0 ? a->b : a->c, b);
    }
    if (a->op != b->op) return false;
    switch (a->op) {
    case EXTRACT:
        return a->number.small == b->number.small && same_branch(c, a->a, b->a);
    case BVNEG: case BVNOT:
        return same_branch(c, a->a, b->a);
    case ADD: case SUB: case MUL: case DIVREM:
        return same_branch(c, a->a, b->a) && same_branch(c, a->b, b->b);
    default: return false;
    }
}

static bool all_cases(cases *c, bl_expr a, bl_expr b) {
    c->missing = 0;
    if (same_branch(c, a, b)) return true;
    if (!c->missing || c->count == 3 || !c->budget) return false;
    unsigned i = c->count++;
    c->literals[i] = c->missing;
    bool ok = all_cases(c, a, b);
    c->literals[i] = -c->literals[i];
    if (ok) ok = all_cases(c, a, b);
    --c->count;
    return ok;
}

/* A remainder is strictly smaller than a nonzero divisor. For zero,
   equality to the divisor holds exactly when the dividend is also zero. */
static bool remainder_test(bl_expr a, bl_expr b) {
    return projection(a, false) && a->a->b == b;
}

static int both_zero(bl_cnf *f, bl_expr pair) {
    int *a = wires(f, pair->a), *b = wires(f, pair->b);
    int result = 1;
    for (unsigned i = 0; i < pair->a->width; ++i)
        result = conjunction(f, result, conjunction(f, -a[i], -b[i]));
    return result;
}

/* Each edge maps a positive variable to a signed, smaller literal.
   Zero means root. Compress paths while preserving polarity. */
static int representative(int *aliases, int lit) {
    int root = lit;
    while (aliases[abs(root)])
        root = root < 0 ? -aliases[-root] : aliases[root];
    while (lit != root) {
        int next = aliases[abs(lit)];
        aliases[abs(lit)] = lit < 0 ? -root : root;
        lit = lit < 0 ? -next : next;
    }
    return root;
}

static void join_bits(bl_cnf *f, bl_expr t) {
    const int *a = wires(f, t->a), *b = wires(f, t->b);
    for (unsigned i = 0; i < bit_count(t->a); ++i) {
        int x = representative(f->aliases, a[i]);
        int y = representative(f->aliases, b[i]);
        /* Opposite signs on one root contradict the asserted equality.
           Leave the contradiction to the original constraints. */
        if (abs(x) == abs(y)) continue;
        if (abs(x) < abs(y)) { int tmp = x; x = y; y = tmp; }
        f->aliases[abs(x)] = x < 0 ? -y : y;
    }
}

/* A pair of complementary masks selects one bit from each branch.
   Resolve previously asserted slice equations to reuse barrel shifter
   gates. The original AND terms remain available for other uses. */
static bool masked_choice(bl_cnf *f, bl_expr t, int *out) {
    if (t->a->op != BVAND || t->b->op != BVAND) return false;
    bl_expr left[] = {t->a->a, t->a->b}, right[] = {t->b->a, t->b->b};
    for (unsigned i = 0; i < 2; ++i) {
        for (unsigned j = 0; j < 2; ++j) {
            bool flip = left[i]->op == BVNOT && left[i]->a == right[j];
            if (!flip && !(right[j]->op == BVNOT && right[j]->a == left[i])) continue;
            const int *c = wires(f, flip ? right[j] : left[i]);
            const int *a = wires(f, left[1 - i]), *b = wires(f, right[1 - j]);
            for (unsigned k = 0; k < t->width; ++k) {
                int x = representative(f->aliases, a[k]);
                int y = representative(f->aliases, b[k]);
                out[k] = choose(f, representative(f->aliases, c[k]), flip ? y : x, flip ? x : y);
            }
            return true;
        }
    }
    return false;
}

static int canonical(bl_cnf *f, int lit) {
    return f->aliases ? representative(f->aliases, lit) : lit;
}

enum { ASSERTED = 1, SPARSE = 2, NONZERO = 4, SHARED = 8, DISJOINT = 64, REQUIRED = 128,
       SINGLE = SPARSE | NONZERO };

static bool literal_word(bl_expr t, uint64_t value) {
    if (t->op != CONSTANT || !t->width || digits(&t->number)[0] != value) return false;
    for (size_t i = 1; i < limbs(t->width); ++i)
        if (digits(&t->number)[i]) return false;
    return true;
}

/* Trace required true bits through conversions between Bool and BV1.
   Keep this separate from ASSERTED, which denotes Boolean conjuncts.
   A required zero high slice fixes the corresponding input bits. */
static void zero_prefixes(bl_context *ctx, bl_cnf *f) {
    for (size_t i = f->slot_count; i-- > 0;) {
        if (!(f->slots[i].facts & (ASSERTED | REQUIRED))) continue;
        bl_expr t = ctx->terms[i];
        if (t->op == NOT && t->a->op == EQ && t->a->a->width == 1 &&
            literal_word(t->a->b, 0)) {
            f->slots[t->a->a->id].facts |= REQUIRED;
        } else if (t->op == BVAND && t->width == 1) {
            f->slots[t->a->id].facts |= REQUIRED;
            f->slots[t->b->id].facts |= REQUIRED;
        } else if (t->op == ITE && t->width == 1 &&
                   literal_word(t->b, 1) && literal_word(t->c, 0)) {
            f->slots[t->a->id].facts |= REQUIRED;
        } else if (t->op == EQ && t->a->op == EXTRACT && t->a->a->op == VAR &&
                   t->a->number.small && t->a->number.small + t->a->width == t->a->a->width &&
                   literal_word(t->b, 0)) {
            /* The span field is otherwise unused on variables. Leave
               bit zero intact for the DIMACS input mapping. */
            f->slots[t->a->a->id].span = t->a->width;
        }
    }
}

/* A full unsigned n-by-n product whose top n+1 bits agree is below
   2^(n-1). The all-ones alternative exceeds (2^n-1)^2. Thus no
   partial product can start at or above n-1. Either one input is
   zero or both are nonnegative as signed n-bit words, so the product
   of the sign-extended inputs also fits in n signed bits. */
static bool product_bound(bl_context *ctx, bl_cnf *f) {
    enum { LIMIT = 256 };
    bool covered[LIMIT] = {false};
    bl_expr full = NULL;
    unsigned n = 0, count = 0;
    for (size_t i = 0; i < f->slot_count; ++i) {
        if (!(f->slots[i].facts & (ASSERTED | REQUIRED))) continue;
        bl_expr t = ctx->terms[i];
        if (t->op != EQ || t->a->op != EXTRACT || t->a->width != 1 ||
            t->b->op != EXTRACT || t->a->a != t->b->a) continue;
        bl_expr m = t->a->a;
        unsigned w = m->width / 2;
        if (m->op != MUL || m->width % 2 || w > LIMIT || (full && full != m) ||
            t->a->number.small < w || t->b->number.small != w - 1) continue;
        full = m;
        n = w;
        unsigned k = (unsigned)t->a->number.small - n;
        if (!covered[k]) { covered[k] = true; ++count; }
    }
    if (!full || count != n) return true;
    const int *x = wires(f, full->a), *y = wires(f, full->b);
    for (unsigned i = n; i < 2*n; ++i)
        if (x[i] != -1 || y[i] != -1) return true;
    for (unsigned i = 0; i < n; ++i)
        for (unsigned j = n - 1 - i; j < n; ++j)
            if (!clause(f, -x[i], -y[j], 0)) return false;
    for (size_t i = 0; i < f->slot_count; ++i) {
        bl_expr t = ctx->terms[i];
        if (!f->slots[i].used || t->op != MUL || t->width != n + 1) continue;
        const int *a = wires(f, t->a), *b = wires(f, t->b);
        if (a[n] != x[n-1] || b[n] != y[n-1] ||
            memcmp(a, x, n * sizeof(int)) || memcmp(b, y, n * sizeof(int))) continue;
        const int *p = wires(f, t);
        f->bounded_product = true;
        return clause(f, -p[n], p[n-1], 0) && clause(f, p[n], -p[n-1], 0);
    }
    return true;
}

/* In modular arithmetic x-y is zero exactly when x and y agree. */
static bool difference(bl_expr t, bl_expr *x, bl_expr *y) {
    if (t->op != EQ) return false;
    bl_expr a = t->a, b = t->b;
    if (a->op == CONSTANT) { a = t->b; b = t->a; }
    if (!literal_word(b, 0)) return false;
    if (a->op == SUB) {
        *x = a->a;
        *y = a->b;
    } else if (a->op == ADD && a->b->op == BVNEG) {
        *x = a->a;
        *y = a->b->a;
    } else if (a->op == ADD && a->a->op == BVNEG) {
        *x = a->b;
        *y = a->a->a;
    } else return false;
    return true;
}

/* A left shift followed by a logical right shift clears the top bit.
   Testing x - ((x << 1) >> 1) against zero can share all lower wires
   even on a small circuit. This is a cost hint, never an asserted fact. */
static bool clears_top(bl_expr x, bl_expr y) {
    return y->op == LSHR && y->a->op == SHL && y->a->a == x &&
           literal_word(y->b, 1) && literal_word(y->a->b, 1);
}

static bool top_bit_test(bl_expr t) {
    bl_expr x, y;
    return difference(t, &x, &y) && (clears_top(x, y) || clears_top(y, x));
}

/* After a rightward fill, bit i reduces the original bits i..i+span,
   clipped at the top. Accept a shift only if the two ranges touch or
   overlap and every shifted wire agrees, including the padding. */
static bool fill_bits(bl_cnf *f, bl_expr t, int *out) {
    unsigned n = t->width;
    if (n < 2) return false;
    const int *a = wires(f, t->a), *b = wires(f, t->b);
    unsigned span = t->a->op == t->op ? f->slots[t->a->id].span : 0;
    unsigned d = 1;
    while (d < n && d <= span + 1 && a[d] != b[0]) ++d;
    if (d == n || d > span + 1) return false;
    int sign = t->op == BVAND ? 1 : -1;
    for (unsigned i = 0; i < n - d; ++i)
        if (b[i] != a[i + d]) return false;
    for (unsigned i = n - d; i < n; ++i)
        if (b[i] != sign && b[i] != a[n - 1]) return false;
    unsigned next = d >= n - span ? n - 1 : span + d;
    f->slots[t->id].span = next;
    if (span == n - 1) {
        memcpy(out, a, n * sizeof(*out));
        return true;
    }
    /* Each unsaturated step grew the span, so this walk is at most n. */
    bl_expr base = t->a;
    while (base->op == t->op && f->slots[base->id].span) base = base->a;
    const int *original = wires(f, base);
    for (unsigned i = n; i-- > 0;) {
        /* Keep complete suffixes. A new one needs just the original
           bit and the complete suffix one bit above it. */
        if (i >= n - 1 - span) out[i] = a[i];
        else {
            bool full = i >= n - 1 - next;
            out[i] = sign * conjunction(f, sign * (full ? original[i] : a[i]),
                                       sign * (full ? out[i + 1] : b[i]));
        }
    }
    return true;
}

/* Incrementing a word of low ones and high zeros leaves only the
   first zero set. All ones wraps to zero. */
static bool increment_fill(bl_cnf *f, bl_expr t, int *out) {
    bl_expr x = t->a, y = t->b;
    if (x->op == CONSTANT) { x = t->b; y = t->a; }
    bool inverted = x->op == BVNOT;
    bl_expr mask = inverted ? x->a : x;
    if (mask->op != (inverted ? BVAND : BVOR) ||
        f->slots[mask->id].span != t->width - 1 || !literal_word(y, 1)) return false;
    const int *bits = wires(f, x);
    out[0] = -bits[0];
    for (unsigned i = 1; i < t->width; ++i)
        out[i] = conjunction(f, bits[i - 1], -bits[i]);
    f->slots[t->id].facts |= SPARSE;
    return true;
}

/* A reflected Gray word is v XOR (v >> 1). Match either operand order
   and require the very same v and a logical one-bit shift. */
static bl_expr reflected_input(bl_expr t) {
    if (t->op != BVXOR) return NULL;
    bl_expr v = t->a, shift = t->b;
    if (shift->op != LSHR || shift->a != v) {
        v = t->b;
        shift = t->a;
    }
    return shift->op == LSHR && shift->a == v && literal_word(shift->b, 1) ? v : NULL;
}

static bool successor(bl_expr x, bl_expr y) {
    return (y->op == ADD && ((y->a == x && literal_word(y->b, 1)) ||
                             (y->b == x && literal_word(y->a, 1)))) ||
           (x->op == SUB && x->a == y && literal_word(x->b, 1));
}

/* x XOR (x+1) is a nonempty low run of ones. XOR with its logical
   right shift leaves just the highest one. Below the top this is
   exactly the 0->1 transition. At the top either direction counts,
   including all ones wrapping to zero. Use at most one gate per bit. */
static bool reflected_change(bl_cnf *f, bl_expr t, int *out) {
    bl_expr x = reflected_input(t->a), y = reflected_input(t->b);
    if (!x || !y) return false;
    if (!successor(x, y)) {
        if (!successor(y, x)) return false;
        bl_expr tmp = x; x = y; y = tmp;
    }
    const int *a = wires(f, x), *b = wires(f, y);
    unsigned top = t->width - 1;
    for (unsigned i = 0; i < top; ++i) out[i] = conjunction(f, -a[i], b[i]);
    out[top] = parity(f, a[top], b[top]);
    f->slots[t->id].facts |= SINGLE;
    return true;
}

/* During encoding SPARSE comes only from earlier constructions.
   Facts inferred from asserted equalities are added after encoding. */
static bool sparse_mask(bl_cnf *f, bl_expr t, int *out) {
    bl_expr x = t->a, mask = t->b;
    if (!(f->slots[x->id].facts & SPARSE)) { x = t->b; mask = t->a; }
    if (!(f->slots[x->id].facts & SPARSE)) return false;
    f->slots[t->id].facts |= SPARSE;
    if (mask->op != SUB || mask->a != x || !literal_word(mask->b, 1)) return false;
    /* Clearing the lowest set bit leaves zero even when x was zero. */
    for (unsigned i = 0; i < t->width; ++i) out[i] = -1;
    return true;
}

static int sparse_equality(bl_cnf *f, bl_expr x, bl_expr y) {
    if (x->op == CONSTANT) { bl_expr tmp = x; x = y; y = tmp; }
    if (y->op != CONSTANT || !(f->slots[x->id].facts & SPARSE)) return 0;
    int match = 0;
    for (unsigned i = 0; i < x->width; ++i) {
        if (!bit_at(digits(&y->number), i)) continue;
        if (match) return -1;
        match = wires(f, x)[i];
    }
    if (match) return match;
    if (f->slots[x->id].facts & NONZERO) return -1;
    /* A mask of a one-hot word is zero iff the selected lane was
       removed. With at most one missing bit this needs no new gates. */
    if (x->op == BVAND) {
        bl_expr word = x->a, mask = x->b;
        if (mask->op != CONSTANT) { word = x->b; mask = x->a; }
        if (mask->op == CONSTANT && (f->slots[word->id].facts & SINGLE) == SINGLE) {
            unsigned removed = x->width;
            for (unsigned i = 0; i < x->width; ++i) {
                if (bit_at(digits(&mask->number), i)) continue;
                if (removed != x->width) return 0;
                removed = i;
            }
            return removed == x->width ? -1 : wires(f, word)[removed];
        }
    }
    return 0;
}

static uint32_t known_upper(bl_cnf *f, bl_expr t) {
    return t->op == CONSTANT || t->op == ADD || t->op == ITE
        ? f->slots[t->id].upper : UINT32_MAX;
}

/* A small counter can occupy a very wide word. Addition modulo the
   width never exceeds the mathematical sum. Saturate instead of wrapping
   the bound itself, and take the larger bound across both ITE branches. */
static uint32_t upper_bound(bl_cnf *f, bl_expr t) {
    if (t->op == CONSTANT && digits(&t->number)[0] < UINT32_MAX &&
        literal_word(t, digits(&t->number)[0])) return (uint32_t)digits(&t->number)[0];
    if (t->op == ADD) {
        uint32_t a = known_upper(f, t->a), b = known_upper(f, t->b);
        if (a < UINT32_MAX - b) return a + b;
    }
    if (t->op == ITE) {
        uint32_t a = known_upper(f, t->b), b = known_upper(f, t->c);
        return a > b ? a : b;
    }
    return UINT32_MAX;
}

/* If an inner choice has the same fallback as its sole parent,
   combine the tests once instead of selecting every bit twice. */
static bl_expr selected(bl_cnf *f, bl_expr t, int *control) {
    bl_expr branch = t->b;
    /* In ite(x = k, x, y), the only use of x in the true arm can
       read k directly. The guard still has to establish equality. */
    if (t->a->op == EQ) {
        if (t->a->a == branch && t->a->b->op == CONSTANT) return t->a->b;
        if (t->a->b == branch && t->a->a->op == CONSTANT) return t->a->a;
    }
    /* The reverse walk marks the same controls the forward walk reads.
       Each suppressed word mux pays for one new Boolean AND. */
    for (unsigned depth = 0; depth < 64 && branch->op == ITE &&
           !(f->slots[branch->id].facts & SHARED) &&
           (branch->c == t->c || branch->b == t->c); ++depth) {
        bool invert = branch->b == t->c;
        if (control) {
            int lit = wires(f, branch->a)[0];
            *control = conjunction(f, *control, invert ? -lit : lit);
        } else f->slots[branch->a->id].needed = true;
        branch = invert ? branch->c : branch->b;
    }
    return branch;
}

/* A positive AND and a negative OR require both children. At a
   choice keep only literals present on both sides, or the remaining
   side when the other has already been ruled out. */
enum { POS = 16, NEG = 32, MAX_FACTS = 128 };
typedef struct { bl_expr term; unsigned sign; } fact;

static fact strip_not(bl_expr t, unsigned sign) {
    for (unsigned i = 0; i < MAX_FACTS && t->op == NOT; ++i) {
        t = t->a;
        sign = sign == POS ? NEG : POS;
    }
    return (fact){t, sign};
}

/* Limit visits as well as leaves. Shared subgraphs can have exponentially
   many paths to a single literal. An incomplete list is still sound. */
static unsigned consequences(fact item, fact *out) {
    fact stack[MAX_FACTS] = {item};
    unsigned size = 0, pending = 1;
    for (unsigned work = 0; pending && work < 2 * MAX_FACTS; ++work) {
        fact next = stack[--pending];
        bl_expr t = next.term;
        if (t->op == (next.sign == POS ? AND : OR)) {
            if (pending + 2 > MAX_FACTS) break;
            stack[pending++] = strip_not(t->b, next.sign);
            stack[pending++] = strip_not(t->a, next.sign);
        } else {
            out[size++] = next;
            if (size == MAX_FACTS) break;
        }
    }
    return size;
}

static void path_facts(bl_context *ctx, bl_cnf *f, bl_expr root) {
    fact start = strip_not(root, POS);
    f->slots[start.term->id].facts |= start.sign;
    unsigned budget = 64;
    for (unsigned pass = 0; pass < 2; ++pass) {
        for (size_t i = f->slot_count; i-- > 0;) {
            unsigned known = f->slots[i].facts & (POS | NEG);
            bl_expr t = ctx->terms[i];
            if (!known || (t->op != AND && t->op != OR)) continue;
            unsigned sign = known & POS ? POS : NEG;
            fact x = strip_not(t->a, sign), y = strip_not(t->b, sign);
            bl_slot *a = &f->slots[x.term->id], *b = &f->slots[y.term->id];
            if (t->op == (sign == POS ? AND : OR)) {
                a->facts |= x.sign;
                b->facts |= y.sign;
            } else if (a->facts & (x.sign == POS ? NEG : POS)) b->facts |= y.sign;
            else if (b->facts & (y.sign == POS ? NEG : POS)) a->facts |= x.sign;
            else if (budget) {
                fact left[MAX_FACTS], right[MAX_FACTS];
                --budget;
                unsigned m = consequences(x, left), n = consequences(y, right);
                for (unsigned j = 0; j < m; ++j)
                    for (unsigned k = 0; k < n; ++k)
                        if (left[j].term == right[k].term && left[j].sign == right[k].sign)
                            f->slots[left[j].term->id].facts |= left[j].sign;
            }
        }
    }
}

typedef struct {
    bl_expr word;
    bool nonnegative;
    uint32_t upper;
} range;

static void record_bound(bl_cnf *f, range *ranges, bl_expr t) {
    if (t->op != SLT || !(f->slots[t->id].facts & NEG)) return;
    bool nonnegative = literal_word(t->b, 0);
    bl_expr word = nonnegative ? t->a : t->b;
    uint32_t value = nonnegative ? UINT32_MAX : known_upper(f, t->a);
    if (!nonnegative && value == UINT32_MAX) return;
    for (unsigned i = 0; i < 16; ++i) {
        range *r = &ranges[i];
        if (!r->word) *r = (range){.word = word, .upper = UINT32_MAX};
        if (r->word != word) continue;
        if (nonnegative) r->nonnegative = true;
        if (value < r->upper) r->upper = value;
        return;
    }
}

/* If 0 <= k <= m, the loop test n-k == i cannot succeed for
   i < n-m. Here n and i are small unsigned constants with n >= i,
   so modular subtraction gives the same candidate k as integer
   subtraction. Only use bounds from earlier, mandatory comparisons. */
static bool early_hit(bl_cnf *f, const range *ranges, bl_expr t) {
    if (t->op != EQ || !t->a->width) return false;
    bl_expr x = t->a, y = t->b;
    if (x->op == CONSTANT) { x = t->b; y = t->a; }
    if (y->op != CONSTANT || (x->op != SUB && x->op != ADD)) return false;
    bl_expr k = x->b;
    if (x->op == ADD) {
        if (k->op != BVNEG) return false;
        k = k->a;
    }
    if (x->a->op != CONSTANT || !wires(f, k)) return false;
    uint32_t n = known_upper(f, x->a), hit = upper_bound(f, y);
    if (n == UINT32_MAX || n <= hit) return false;
    for (unsigned i = 0; i < 16 && ranges[i].word; ++i) {
        const range *r = &ranges[i];
        if (r->nonnegative && r->upper < n - hit && r->word->width == k->width &&
            !memcmp(wires(f, k), wires(f, r->word), k->width * sizeof(int))) return true;
    }
    return false;
}

/* A literal map records equalities under the current assumptions. Entry i
   is a signed literal equal to wire i, or i itself when nothing is known.
   Losing an equality only makes the conflict check less complete. */
typedef struct {
    bl_cnf *cnf;
    bl_gate *gates;
    int *base, *trial, *common;
    bl_expr shift, other;
} sweep;

static int mapped(const int *map, int lit) {
    return lit < 0 ? -map[-lit] : map[lit];
}

static bool force_literal(int *map, int lit) {
    if (mapped(map, lit) == -1) return false;
    map[abs(lit)] = lit < 0 ? -1 : 1;
    return true;
}

/* Only look for existing gates. The ordinary cache may evict entries on
   a miss, but no new circuit is emitted during the sweep. */
static int reduce_gate(sweep *s, const bl_gate *g, const int *map) {
    int x = mapped(map, g->x), y = mapped(map, g->y), z = mapped(map, g->z);
    switch (g->op) {
    case AND:
        if (x == -1 || y == -1 || x == -y) return -1;
        if (x == 1 || x == y) return y;
        if (y == 1) return x;
        break;
    case XOR:
        if (x == y) return -1;
        if (x == -y) return 1;
        if (abs(x) == 1) return x == 1 ? -y : y;
        if (abs(y) == 1) return y == 1 ? -x : x;
        const bl_gate *a = &s->gates[abs(x)], *b = &s->gates[abs(y)];
        if (a->result && a->op == b->op && b->result &&
            mapped(map, a->x) == mapped(map, b->x) &&
            mapped(map, a->y) == mapped(map, b->y) &&
            mapped(map, a->z) == mapped(map, b->z))
            return (x < 0) == (y < 0) ? -1 : 1;
        break;
    case ITE:
        if (x == 1 || y == z) return y;
        if (x == -1) return z;
        if (y == 1 && z == -1) return x;
        if (y == -1 && z == 1) return -x;
        break;
    default: return g->result;
    }
    if (g->x == x && g->y == y && g->z == z) return g->result;
    int earlier = lookup(s->cnf, g->op, x, y, z)->result;
    return earlier && earlier < g->result ? map[earlier] : g->result;
}

static bool propagate(sweep *s, int *map) {
    for (int i = 2; i <= s->cnf->variables; ++i) {
        /* A previous pass may have removed a selector. Follow its
           surviving arm again after specializing the input word. */
        if (map[i] != i) map[i] = mapped(map, map[i]);
        const bl_gate *g = &s->gates[i];
        if (!g->result) continue;
        int v = reduce_gate(s, g, map);
        if (v == i) continue;
        int u = map[i];
        if (u == -v) return false;
        if (u == i || abs(v) == 1) map[i] = v;
        else if (abs(u) == 1 && !force_literal(map, u * v)) return false;
    }
    return true;
}

/* Enumerate one small domain at a time. A fact survives only when every
   possible case gives the same literal. Also check a candidate word pair
   bit by bit inside each case, where its common value can vary by case. */
static bool split_conflict(bl_context *ctx, sweep *s, bl_expr word, int lo, int hi) {
    bl_cnf *f = s->cnf;
    const int *bits = wires(f, word), *x = wires(f, s->shift), *y = wires(f, s->other);
    size_t bytes = ((size_t)f->variables + 1) * sizeof(int);
    bool found = false, equal = true;
    for (int value = lo; value <= hi; ++value) {
        if (cancelled(ctx)) return false;
        memcpy(s->trial, s->base, bytes);
        bool possible = true;
        for (unsigned i = 0; i < word->width; ++i) {
            bool bit = i >= 32 ? value < 0 : ((uint32_t)value >> i) & 1;
            if (!force_literal(s->trial, bit ? bits[i] : -bits[i])) {
                possible = false;
                break;
            }
        }
        if (!possible || !propagate(s, s->trial)) continue;
        for (unsigned i = 0; equal && i < s->shift->width; ++i)
            equal = mapped(s->trial, x[i]) == mapped(s->trial, y[i]);
        if (!found) memcpy(s->common, s->trial, bytes);
        else for (int i = 2; i <= f->variables; ++i)
            if (s->common[i] != s->trial[i]) s->common[i] = s->base[i];
        found = true;
    }
    if (!found) return true;
    memcpy(s->base, s->common, bytes);
    if (equal) {
        for (unsigned i = 0; i < s->shift->width; ++i) {
            if (abs(y[i]) == 1) continue;
            s->base[abs(y[i])] = y[i] < 0 ? -x[i] : x[i];
        }
    }
    return false;
}

/* For d > 0, q = (-p) >> d is nonnegative and q-1 cannot overflow
   signed arithmetic. If q-1 < b then unsigned -p < (b+1) * 2^d.
   Include every low-bit pattern, even for unaligned pointers. */
static bl_expr negative_domain(bl_cnf *f, bl_expr t, int *lo) {
    if (t->op != SLT || !(f->slots[t->id].facts & POS) || t->a->width < 8 ||
        t->a->op != ADD || t->b->op != CONSTANT || known_upper(f, t->b) >= 64) return NULL;
    bl_expr a = t->a->a, q = t->a->b;
    if (a->op != BVNEG || !literal_word(a->a, 1) || q->op != LSHR ||
        q->a->op != BVNEG || q->b->op != CONSTANT) return NULL;
    unsigned d = known_upper(f, q->b);
    if (!d || d > 6) return NULL;
    unsigned size = (known_upper(f, t->b) + 1) << d;
    if (size > 128 || !wires(f, q->a->a)) return NULL;
    *lo = 1 - (int)size;
    return q->a->a;
}

/* Candidate selection is heuristic. An equality between two choices
   suggests comparing their true branches, but proves nothing by itself. */
static bool shift_conflict(bl_context *ctx, bl_cnf *f, range *ranges) {
    if (f->variables > 1048576) return false;
    sweep s = {.cnf = f};
    bl_expr address = NULL;
    int lo = 0;
    for (size_t i = 0; i < f->slot_count; ++i) {
        if (!f->slots[i].needed) continue;
        bl_expr t = ctx->terms[i];
        if (!address) address = negative_domain(f, t, &lo);
        if (t->op == SLT && (f->slots[i].facts & NEG) && t->a->width > 1 &&
            literal_word(t->b, 1)) {
            for (unsigned j = 0; j < 16 && ranges[j].word; ++j)
                if (ranges[j].word == t->a) ranges[j].nonnegative = true;
        }
        if (s.shift || t->op != EQ || !t->a->width) continue;
        bl_expr x = t->a, y = t->b;
        if (x->op == ITE && y->op == ITE) { x = x->b; y = y->b; }
        if ((x->op != LSHR && x->op != ASHR) || x->b->op != BVAND || y->op != ITE ||
            !wires(f, x) || !wires(f, y)) continue;
        s.shift = x;
        s.other = y;
    }
    if (!s.shift || s.shift->width > 4096) return false;
    const range *count = NULL;
    for (unsigned i = 0; i < 16 && ranges[i].word; ++i) {
        const range *r = ranges + i;
        if (r->nonnegative && r->upper < 64 &&
            (r->word == s.shift->b->a || r->word == s.shift->b->b)) count = r;
    }
    if (!count || (address && address->width > 4096)) return false;
    size_t n = (size_t)f->variables + 1;
    s.gates = calloc(n, sizeof(bl_gate));
    s.base = malloc(3 * n * sizeof(int));
    bool conflict = false;
    if (!s.gates || !s.base) goto done;
    s.trial = s.base + n;
    s.common = s.trial + n;
    /* An evicted gate is opaque. Its output remains a free symbol. */
    for (size_t i = 0; i <= f->mask; ++i) {
        const bl_gate *g = &f->cache[i];
        if (g->result) s.gates[g->result] = *g;
    }
    for (size_t i = 0; i < n; ++i) s.base[i] = (int)i;
    conflict = true;
    for (size_t i = 0; i < f->slot_count; ++i) {
        unsigned sign = f->slots[i].facts & (POS | NEG);
        if (!sign || !f->slots[i].needed) continue;
        int lit = *wires(f, ctx->terms[i]);
        if (!force_literal(s.base, sign & POS ? lit : -lit)) goto done;
    }
    for (unsigned i = 0; i < 16 && ranges[i].word; ++i) {
        const range *r = ranges + i;
        if (!r->nonnegative || r->upper == UINT32_MAX) continue;
        unsigned bits = 0;
        for (uint32_t v = r->upper; v; v >>= 1) ++bits;
        for (unsigned j = bits; j < r->word->width; ++j)
            if (!force_literal(s.base, -wires(f, r->word)[j])) goto done;
    }
    if (!propagate(&s, s.base)) goto done;
    for (unsigned pass = 0; pass < 2 && !ctx->stopped; ++pass) {
        if (address && split_conflict(ctx, &s, address, lo, 0)) goto done;
        if (split_conflict(ctx, &s, count->word, 0, (int)count->upper)) goto done;
    }
    conflict = false;
    /* Even without a contradiction the sweeps can fix gates that SAT
       would otherwise have to rediscover. These optional units depend
       on the query and must never enter a reusable clause prefix. */
    if (!ctx->incremental)
        for (int i = 2; i <= f->variables; ++i)
            if (abs(s.base[i]) == 1 && !clause(f, s.base[i] * i, 0, 0)) break;
done:
    free(s.base);
    free(s.gates);
    return conflict;
}

/* If the top bits repeat the sign of a k-bit input, its magnitude is
   at most 2^(k-1). Keep all k bits for the most negative input. */
static unsigned magnitude_width(bl_expr t, int test, const int *word) {
    unsigned k = t->width;
    if (t->b->op == BVNEG && t->b->a == t->c && word[k - 1] == test)
        while (k > 1 && word[k - 2] == test) --k;
    return k;
}

/* A binding points to wires already computed, never to another lookup.
   Keep the original consecutive input IDs for DIMACS and source replay.
   In this mode zero_prefixes is disabled, so VAR slots have no span. */
static const int *operand(bl_cnf *f, bl_expr t) {
    if (f->direct_equations && t && t->op == VAR && f->slots[t->id].binding)
        t = t->owner->terms[f->slots[t->id].binding - 1];
    return wires(f, t);
}

/* The root entails this equality. Encode it before redirecting later
   reads, including when an earlier equation already bound the same input.
   Circular definitions remain constraints on their original wires. */
static bool assert_equation(bl_cnf *f, bl_expr t, const int *a, const int *b) {
    for (unsigned i = 0; i < bit_count(t->a); ++i) {
        if (a[i] == b[i]) continue;
        if (!clause(f, -a[i], b[i], 0) || !clause(f, a[i], -b[i], 0)) return false;
    }
    bl_expr x = t->a, y = t->b;
    /* (= (= flag #b1) predicate) defines the single bit of flag. */
    if (x->op == EQ && x->a->width == 1 && literal_word(x->b, 1))
        x = x->a;
    if (x->op == VAR) {
        unsigned binding = y->op == VAR ? f->slots[y->id].binding : 0;
        f->slots[x->id].binding = binding ? binding : (unsigned)y->id + 1;
    }
    return true;
}

/* Recognize ite(p, one_bit, ... ite(q, one_bit, zero)) bottom up.
   An externally used suffix must retain its own SAT wires. Only use the
   lane field outside word reduction, where ITE slots need no upper bound. */
static void mark_priority_chains(bl_context *ctx, bl_cnf *f) {
    for (size_t i = 0; i < f->slot_count; ++i) {
        if (!f->slots[i].used) continue;
        bl_expr t = ctx->terms[i];
        if (t->op != ITE || t->width < 4 || t->b->op != CONSTANT) continue;
        bl_slot *tail = &f->slots[t->c->id];
        bool nested = t->c->op == ITE && tail->lane && !(tail->facts & SHARED);
        if (!nested && !literal_word(t->c, 0)) continue;
        unsigned lane = 0;
        for (unsigned j = 0; j < t->width; ++j) {
            if (!bit_at(digits(&t->b->number), j)) continue;
            if (lane) { lane = 0; break; }
            lane = j + 1;
        }
        if (!lane) continue;
        f->slots[i].lane = lane;
        if (nested) tail->priority_tail = true;
    }
}

/* At most three AND gates per arm, covered by its original word mux.
   A lane may be selected by multiple arms, so combine their winners. */
static bool priority_chain(bl_cnf *f, bl_expr t, int *out) {
    for (unsigned j = 0; j < t->width; ++j) out[j] = -1;
    int open = 1;
    for (; t->op == ITE; t = t->c) {
        unsigned j = f->slots[t->id].lane - 1;
        int test = wires(f, t->a)[0];
        int win = conjunction(f, open, test);
        out[j] = -conjunction(f, -out[j], -win);
        if (t->c->op == ITE) open = conjunction(f, open, -test);
        if (!out[j] || !open) return false;
    }
    return true;
}

static bool encode(bl_cnf *f, bl_expr t) {
    int *out = wires(f, t);
    const int *a = operand(f, t->a), *b = operand(f, t->b), *c = operand(f, t->c);
    unsigned n = bit_count(t);
    if (f->reduce_words && t->width && (t->op == ADD || t->op == ITE)) {
        uint32_t bound = f->slots[t->id].upper;
        if (bound < UINT32_MAX) {
            unsigned k = 0;
            for (; bound; bound >>= 1) ++k;
            while (n > k) out[--n] = -1;
        }
    }
    switch (t->op) {
    case VAR:
        for (unsigned i = 0; i < n; ++i) out[i] = ++f->variables;
        for (unsigned i = n - f->slots[t->id].span; i < n; ++i) {
            if (!clause(f, -out[i], 0, 0)) return false;
            out[i] = -1;
        }
        break;
    case CONSTANT:
        for (unsigned i = 0; i < n; ++i) out[i] = bit_at(digits(&t->number), i) ? 1 : -1;
        break;
    case NOT: out[0] = -a[0]; break;
    case BVNOT:
        for (unsigned i = 0; i < n; ++i) out[i] = -a[i];
        break;
    case BVAND:
    case BVOR:
        /* A required zero intersection is exactly one exclusion per bit.
           Emit the constraints before substituting zero at every use. */
        if ((f->slots[t->id].facts & DISJOINT) && !f->aliases && !f->reduce_words) {
            for (unsigned i = 0; i < n; ++i) {
                if (!clause(f, -a[i], -b[i], 0)) return false;
                out[i] = -1;
            }
            break;
        }
        if (f->cache && !f->aliases && !f->reduce_words && t->op == BVAND &&
            !t->owner->incremental && sparse_mask(f, t, out)) break;
        if (f->cache && !f->aliases && fill_bits(f, t, out)) break;
        if (t->op == BVAND) {
            for (unsigned i = 0; i < n; ++i)
                out[i] = conjunction(f, canonical(f, a[i]), canonical(f, b[i]));
            break;
        }
        if (f->aliases && masked_choice(f, t, out)) break;
        for (unsigned i = 0; i < n; ++i)
            out[i] = f->packed ? -conjunction(f, -canonical(f, a[i]), -canonical(f, b[i]))
                               : -conjunction(f, -a[i], -b[i]);
        break;
    case BVXOR:
        if (f->cache && !f->aliases && !f->reduce_words && !t->owner->incremental &&
            reflected_change(f, t, out)) break;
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
        /* A folded subtraction may have no wires. Let difference()
           handle that case below. */
        if (f->direct_equations && a && b && (f->slots[t->id].facts & ASSERTED)) {
            if (!assert_equation(f, t, a, b)) return false;
            out[0] = 1;
            break;
        }
        /* Under a paired update x=y iff the step is zero. */
        if ((f->counters || f->pair_counts) && f->slots[t->id].step) {
            out[0] = -*wires(f, t->owner->terms[f->slots[t->id].step - 1]);
            break;
        }
        if (f->cache) {
            bl_expr x = t->a, y = t->b;
            if (f->reduce_words && difference(t, &x, &y)) {
                a = wires(f, x);
                b = wires(f, y);
                int same = 1;
                for (unsigned i = 0; i < x->width; ++i)
                    same = conjunction(f, same, -parity(f, a[i], b[i]));
                out[0] = same;
                break;
            }
            int match = sparse_equality(f, x, y);
            if (match) { out[0] = match; break; }
            /* Equalities to small constants often have the same leading
               zeros. Start at the high end to share those tests. */
            if (f->reduce_words && (x->op == CONSTANT || y->op == CONSTANT)) {
                int same = 1;
                for (unsigned i = bit_count(x); i-- > 0;)
                    same = conjunction(f, same, -parity(f, a[i], b[i]));
                out[0] = same;
                break;
            }
            cases split = {.cnf = f, .budget = 192};
            if (identity(x, y, NULL) || same_division(f, x, y) || same_division(f, y, x) ||
                ((x->op == ITE || y->op == ITE) && all_cases(&split, x, y))) {
                out[0] = 1;
                break;
            }
            if (remainder_test(x, y) || remainder_test(y, x)) {
                out[0] = both_zero(f, remainder_test(x, y) ? x->a : y->a);
                break;
            }
        }
        out[0] = -parity(f, canonical(f, a[0]), canonical(f, b[0]));
        for (unsigned i = 1; i < bit_count(t->a); ++i)
            out[0] = conjunction(f, out[0], -parity(f, canonical(f, a[i]), canonical(f, b[i])));
        break;
    case ITE:
        if (f->slots[t->c->id].priority_tail) return priority_chain(f, t, out);
        if (f->cache && t->width) {
            unsigned k = magnitude_width(t, a[0], c);
            while (n > k) out[--n] = -1;
        }
        if (f->reduce_words && t->width) {
            int control = a[0];
            unsigned facts = f->slots[t->a->id].facts;
            if (facts & POS) control = 1;
            if (facts & NEG) control = -1;
            b = operand(f, selected(f, t, &control));
            if (!control) return false;
            for (unsigned i = 0; i < n; ++i) out[i] = choose(f, control, b[i], c[i]);
            break;
        }
        /* ite(c, x, y) = ite(!c, y, x). Emit the false branch first
           on small circuits. Keep the orientation used by slice sharing. */
        for (unsigned i = 0; i < n; ++i)
            out[i] = f->fits_cache ? choose(f, -a[0], c[i], b[i]) : choose(f, a[0], b[i], c[i]);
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
        if (f->cache && !f->aliases && t->op == ADD && increment_fill(f, t, out)) break;
        if (t->op == SUB && f->slots[t->id].step) {
            /* Encode x = y + guard modulo 2^n. All other users of the
               subtraction, including model replay, see its exact value. */
            int step = *wires(f, t->owner->terms[f->slots[t->id].step - 1]);
            int carry = step;
            for (unsigned i = 0; i < n; ++i) {
                int bit = parity(f, b[i], carry);
                if (!bit || !clause(f, -a[i], bit, 0) || !clause(f, a[i], -bit, 0)) return false;
                if (i + 1 < n) carry = conjunction(f, b[i], carry);
                out[i] = i ? -1 : step;
            }
            break;
        }
        /* Subtraction uses a + ~b + 1 with the same carry circuit. */
        int carry = t->op == SUB ? 1 : -1;
        for (unsigned i = 0; i < n; ++i) {
            int right = t->op == SUB ? -b[i] : b[i];
            int different = parity(f, a[i], right);
            out[i] = parity(f, different, carry);
            /* Equal inputs determine the carry. Different inputs pass it
               through. Discard the last carry for modular addition. */
            if (i + 1 < n) {
                /* Either input supplies the carry when the bits agree.
                   Make swapped addends share the same symbolic gate. */
                int same = f->symbolic && right < a[i] ? right : a[i];
                carry = f->direct_carry ? majority(f, a[i], right, carry) : choose(f, different, carry, same);
            }
        }
        break;
    }
    case ULT: case SLT:
        if (f->aliases) {
            unsigned w = t->a->width;
            out[0] = sliced_less(f, a, b, w);
            if (t->op == SLT) {
                /* Match the sign test in a sliced signed comparator. */
                int x = a[w - 1], y = b[w - 1];
                int negative = conjunction(f, x, -y);
                int same = -parity(f, x, y);
                out[0] = -conjunction(f, -negative, -conjunction(f, same, out[0]));
            }
            break;
        }
        /* Process low bits first. Each more significant difference
           overrides the previous comparison with the right-hand bit. */
        out[0] = -1;
        for (unsigned i = 0; i < t->a->width; ++i) {
            /* At a differing sign bit, the operand with a one is smaller. */
            bool sign = t->op == SLT && i == t->a->width - 1;
            /* Unsigned a < b is the final borrow of a - b. Flip
               both sign bits to put signed words in unsigned order. */
            if (f->direct_carry)
                out[0] = majority(f, sign ? a[i] : -a[i], sign ? -b[i] : b[i], out[0]);
            else
                out[0] = choose(f, parity(f, a[i], b[i]), sign ? a[i] : b[i], out[0]);
        }
        break;
    }
    for (unsigned i = 0; i < n; ++i) if (!out[i]) return false;
    return true;
}

/* A clique of w+1 nonempty, pairwise disjoint w-bit masks needs at
   least w+1 distinct positions. Try one greedy clique. A failed or
   skipped attempt leaves the ordinary SAT problem unchanged. */
static bool mask_conflict(bl_context *ctx, bl_cnf *f, bl_expr root) {
    enum { LIMIT = 512 };
    bl_slot *slots = f->slots;
    unsigned widths[LIMIT], degree[LIMIT] = {0}, n = 0;
    bool active[LIMIT] = {false};
    for (size_t i = 0; i <= root->id; ++i) {
        bl_expr t = ctx->terms[i];
        if (t->op != VAR) continue;
        slots[i].color = 0;
        if (!(slots[i].facts & NONZERO) || !t->width || t->width >= LIMIT) continue;
        if (n == LIMIT) return false;
        widths[n] = t->width;
        active[n] = true;
        /* After encoding, the scratch field on variables is free.
           Zero means that this endpoint has no nonzero premise. */
        slots[i].color = ++n;
    }
    if (n < 2) return false;
    bool *adj = calloc(n * n, sizeof(*adj));
    if (!adj) return false;
    for (size_t i = 0; i <= root->id; ++i) {
        if (!(slots[i].facts & DISJOINT)) continue;
        bl_expr edge = ctx->terms[i];
        unsigned a = slots[edge->a->id].color, b = slots[edge->b->id].color;
        if (!a || !b || a == b) continue;
        --a;
        --b;
        if (adj[a * n + b]) continue;
        adj[a * n + b] = adj[b * n + a] = true;
        ++degree[a];
        ++degree[b];
    }
    bool conflict = false;
    for (unsigned size = 1; size <= n; ++size) {
        unsigned best = n;
        for (unsigned i = 0; i < n; ++i)
            if (active[i] && (best == n || degree[i] > degree[best])) best = i;
        if (best == n) break;
        if (size > widths[best]) { conflict = true; break; }
        /* Only common neighbors remain. An edge always joins words
           of equal width, so every subsequent choice has this width. */
        for (unsigned i = 0; i < n; ++i) {
            if (!active[i] || adj[best * n + i]) continue;
            active[i] = false;
            for (unsigned j = 0; j < n; ++j)
                if (active[j] && adj[i * n + j]) --degree[j];
        }
    }
    free(adj);
    return conflict;
}

/* x & (x-1) clears the lowest set bit. Equality to zero allows x=0,
   so track nonzero separately. Only mine facts from asserted conjuncts. */
static bool one_hot_conflict(bl_context *ctx, bl_cnf *f, bl_expr root) {
    bl_expr different[64];
    size_t count = 0;
    bool exclusions = false;
    bl_slot *slots = f->slots;
    for (size_t i = root->id + 1; i-- > 0;) {
        if (!(slots[i].facts & ASSERTED)) continue;
        bl_expr t = ctx->terms[i];
        bool negated = t->op == NOT;
        if (negated) t = t->a;
        if (t->op != EQ || !t->a->width) continue;
        bl_expr x = t->a, y = t->b;
        if (literal_word(x, 0)) { bl_expr tmp = x; x = y; y = tmp; }
        if (!literal_word(y, 0)) {
            if (negated && count < 64) different[count++] = t;
        } else if (negated) {
            slots[x->id].facts |= NONZERO;
            if (x->op == EXTRACT && x->a->op == VAR) slots[x->a->id].facts |= NONZERO;
        } else if (x->op == BVAND) {
            if (slots[x->id].facts & DISJOINT) exclusions = true;
            bl_expr sub = x->a->op == SUB && x->a->a == x->b ? x->a : x->b;
            bl_expr word = sub == x->a ? x->b : x->a;
            if (sub->op == SUB && sub->a == word && literal_word(sub->b, 1))
                slots[word->id].facts |= SPARSE;
        }
    }
    if (exclusions && mask_conflict(ctx, f, root)) return true;
    if (!count) return false;
    for (size_t i = 0; i <= root->id; ++i) {
        if (!(slots[i].facts & ASSERTED)) continue;
        bl_expr t = ctx->terms[i];
        if (t->op != EQ) continue;
        if (slots[t->a->id].facts & SPARSE) slots[t->b->id].facts |= SPARSE;
        if (slots[t->b->id].facts & SPARSE) slots[t->a->id].facts |= SPARSE;
    }
    /* Distinct one-hot addends have no overlapping bits. Their sum
       has exactly two set bits, even at the modular width boundary. */
    for (size_t i = 0; i <= root->id; ++i) {
        if (!(slots[i].facts & SPARSE)) continue;
        bl_expr t = ctx->terms[i];
        if (t->op != ADD || (slots[t->a->id].facts & SINGLE) != SINGLE ||
            (slots[t->b->id].facts & SINGLE) != SINGLE) continue;
        for (size_t j = 0; j < count; ++j) {
            bl_expr d = different[j];
            if ((d->a == t->a && d->b == t->b) || (d->a == t->b && d->b == t->a))
                return true;
        }
    }
    return false;
}

/* A named sum may be defined one bit at a time. Collect only positive
   conjuncts, bounding both storage and matching work. Dropping a premise
   can only prevent recognition. Every test uses interned terms. */
enum { PACKED_EQUATIONS = 384 };
typedef struct {
    bl_expr eq[PACKED_EQUATIONS];
    unsigned count;
} equations;

typedef struct {
    bl_expr result, x, y, carry;
} addition;

static bl_expr opposite(bl_expr eq, bl_expr side) {
    return eq->a == side ? eq->b : eq->b == side ? eq->a : NULL;
}

static bool pair_is(bl_expr t, bl_expr x, bl_expr y) {
    return (t->a == x && t->b == y) || (t->a == y && t->b == x);
}

/* Split exactly two applications, preserving repeated operands. */
static bool triple(bl_expr t, bl_op op, bl_expr parts[3]) {
    if (t->op != op) return false;
    bl_expr inner = t->a->op == op ? t->a : t->b;
    if (inner->op != op) return false;
    parts[0] = inner->a;
    parts[1] = inner->b;
    parts[2] = inner == t->a ? t->b : t->a;
    return true;
}

static bool votes(bl_expr t, bl_expr x, bl_expr y, bl_expr carry) {
    bl_expr terms[3], bits[] = {x, y, carry};
    if (!triple(t, BVOR, terms)) return false;
    for (unsigned i = 0; i < 3; ++i) {
        unsigned j = i;
        while (j < 3 && !(terms[j]->op == BVAND &&
               pair_is(terms[j], bits[i], bits[(i + 1) % 3]))) ++j;
        if (j == 3) return false;
        terms[j] = terms[i];
    }
    return true;
}

/* Require c[0] = 0 and c[w-1:1] = out[w-2:0]. The shifted word can
   itself be named by one asserted equality. The unused final carry
   is discarded by modular addition. */
static bool linked_carries(const equations *e, bl_expr c, bl_expr out) {
    unsigned w = c->width;
    if (w < 2 || out->width != w) return false;
    bl_expr shifted = NULL;
    for (unsigned i = 0; i < e->count; ++i) {
        bl_expr a = e->eq[i]->a, b = e->eq[i]->b;
        if (b->op == EXTRACT && b->a == out) { bl_expr tmp = a; a = b; b = tmp; }
        if (a->op == EXTRACT && a->a == out && !a->number.small && a->width == w - 1 &&
            b->op == EXTRACT && b->number.small == 1 && b->a->width == w)
            shifted = b->a;
    }
    if (!shifted) return false;
    bool low = false, tied = shifted == c;
    for (unsigned i = 0; i < e->count; ++i) {
        bl_expr eq = e->eq[i], a = eq->a, b = eq->b;
        if (pair_is(eq, c, shifted)) tied = true;
        if (b->op == EXTRACT) { a = eq->b; b = eq->a; }
        if (a->op == EXTRACT && a->a == shifted && !a->number.small &&
            a->width == 1 && literal_word(b, 0)) low = true;
    }
    return low && tied;
}

/* The zero base and all w-1 links force the usual carry sequence
   by induction, even if these equations participate in a larger cycle. */
static bool ripple(const equations *e, bl_expr sum, addition *result) {
    bl_expr bits[3];
    if (!triple(sum, BVXOR, bits)) return false;
    for (unsigned i = 0; i < 3; ++i) {
        bl_expr c = bits[i], x = bits[(i + 1) % 3], y = bits[(i + 2) % 3];
        for (unsigned j = 0; j < e->count; ++j) {
            bl_expr eq = e->eq[j];
            for (unsigned side = 0; side < 2; ++side) {
                bl_expr out = side ? eq->b : eq->a;
                if (votes(opposite(eq, out), x, y, c) && linked_carries(e, c, out)) {
                    result->carry = out;
                    result->x = x;
                    result->y = y;
                    return true;
                }
            }
        }
    }
    return false;
}

static bool negation_sum(const addition *sums, unsigned n, bl_expr value, bl_expr y) {
    for (unsigned i = 0; i < n; ++i) {
        if (sums[i].result != value) continue;
        bl_expr a = sums[i].x, b = sums[i].y;
        if (b->op == BVNOT) { a = sums[i].y; b = sums[i].x; }
        if (a->op == BVNOT && a->a == y && literal_word(b, 1)) return true;
    }
    return false;
}

static unsigned collect_sums(const equations *e, addition *sums) {
    unsigned n = 0;
    for (unsigned i = 0; i < e->count; ++i) {
        if (n == DEFINITION_SLOTS) break;
        bl_expr eq = e->eq[i], result = eq->a->op == VAR ? eq->a : eq->b;
        if (result->op == VAR && ripple(e, opposite(eq, result), &sums[n]))
            sums[n++].result = result;
    }
    return n;
}

static bool sum_identity(const addition *sums, unsigned n, bl_expr eq, const definition *defs) {
    for (unsigned i = 0; i < n; ++i) {
        bl_expr expected = opposite(eq, sums[i].result);
        if (!expected) continue;
        bl_expr op = resolve(defs, expected);
        bl_expr x = sums[i].x, y = sums[i].y;
        if (op->op == ADD && pair_is(op, x, y)) return true;
        /* x - y = x + (~y + 1), with both additions at width w. */
        if (op->op == SUB &&
            ((op->a == x && negation_sum(sums, n, y, op->b)) ||
             (op->a == y && negation_sum(sums, n, x, op->b)))) return true;
    }
    return false;
}

/* A packed multiplier starts with p rows of p bits. Row j contains
   x AND a broadcast of y[j]. Read the two operands back from the masks,
   checking every copy against the asserted slice equalities. */
enum { MAX_LANE = 32 };
typedef struct {
    int x[MAX_LANE], y[MAX_LANE];
    unsigned lane;
} rows;

static bool partial_rows(bl_cnf *f, bl_expr left, bl_expr right, rows *r) {
    unsigned p = r->lane;
    int *a = wires(f, left), *b = wires(f, right);
    for (unsigned i = 0; i < p; ++i) {
        r->x[i] = canonical(f, a[i]);
        r->y[i] = canonical(f, b[p*i]);
    }
    for (unsigned j = 0; j < p; ++j)
        for (unsigned i = 0; i < p; ++i)
            if (canonical(f, a[p*j+i]) != r->x[i] ||
                canonical(f, b[p*j+i]) != r->y[j]) return false;
    return true;
}

/* Merge adjacent groups of g rows. The low product stays in place.
   The high one moves down by p*g - g positions, contributing 2^g
   times its value. The result is below 2^(p+2g), which fits a 2pg-bit
   group for p >= 2, g >= 1. No carry can enter the following group. */
static bool merge_rows(bl_cnf *f, bl_expr src, bl_expr a, bl_expr b, unsigned p, unsigned g) {
    unsigned half = p*g;
    int *in = wires(f, src), *x = wires(f, a), *y = wires(f, b);
    for (unsigned i = 0; i < p*p; ++i) {
        unsigned k = i % (2*half);
        int low = k < half ? canonical(f, in[i]) : -1;
        int high = k >= g && k < half + g ? canonical(f, in[i + half - g]) : -1;
        if (canonical(f, x[i]) != low || canonical(f, y[i]) != high) return false;
    }
    return true;
}

static bl_expr reduce_rows(bl_cnf *f, const addition *sums, unsigned n, bl_expr src, unsigned p) {
    for (unsigned g = 1; g < p; g *= 2) {
        unsigned j = 0;
        for (; j < n; ++j) {
            if (sums[j].result->width != p*p) continue;
            bl_expr a = sums[j].x, b = sums[j].y;
            if (merge_rows(f, src, a, b, p, g) || merge_rows(f, src, b, a, p, g)) break;
        }
        if (j == n) return NULL;
        src = sums[j].result;
    }
    return src;
}

static bool matches_bits(bl_cnf *f, const int *a, const int *b, unsigned w) {
    for (unsigned i = 0; i < w; ++i)
        if (canonical(f, a[i]) != canonical(f, b[i])) return false;
    return true;
}

static int equal_bits(bl_cnf *f, const int *a, const int *b, unsigned w) {
    int same = 1;
    for (unsigned i = 0; i < w && same; ++i)
        same = conjunction(f, same, -parity(f, canonical(f, a[i]), canonical(f, b[i])));
    return same;
}

/* If a = b*q + r over the integers and r < b, the quotient and
   remainder are unique. Guard every condition, including both kinds
   of overflow. A zero divisor makes the antecedent false. */
static int division_lemma(bl_cnf *f, int query, bl_expr pair, const int *product,
                          const int *b, const int *q, const addition *sum, bl_expr rem) {
    unsigned w = pair->a->width;
    int *r = wires(f, rem), *result = wires(f, pair);
    int guard = equal_bits(f, wires(f, pair->a), wires(f, sum->result), w);
    guard = conjunction(f, guard, equal_bits(f, wires(f, pair->b), b, w));
    guard = conjunction(f, guard, -wires(f, sum->carry)[w-1]);
    for (unsigned i = w; i < 2*w; ++i) guard = conjunction(f, guard, -product[i]);
    guard = conjunction(f, guard, sliced_less(f, r, b, w));
    int same = equal_bits(f, result, r, w);
    same = conjunction(f, same, equal_bits(f, result + w, q, w));
    return conjunction(f, query, -conjunction(f, guard, -same));
}

static int packed_lemma(bl_context *ctx, bl_cnf *f, int query, uint64_t bound,
                        const addition *sums, unsigned n) {
    /* One implication per query. Bound unsuccessful scans and spend
       only gates saved during lowering. Each equality costs at most
       2w-1. Division needs four, plus 4(p-1)+1 for sliced_less and
       w+6 for the carry, high bits and Boolean combinations. */
    unsigned attempts = 0;
    for (size_t i = 0; i < f->slot_count; ++i) {
        if (!f->slots[i].used) continue;
        bl_expr t = ctx->terms[i];
        if (t->op != MUL && t->op != DIVREM) continue;
        unsigned w = t->a->width;
        if (w < 2 || w > MAX_LANE) continue;
        unsigned p = 1u << shift_stages(w);
        unsigned cost = t->op == MUL ? 2*w : 9*w + 4*p - 1;
        if (bound - f->variables < cost) continue;
        rows r = {.lane = p};
        for (size_t j = 0; j < f->slot_count; ++j) {
            bl_expr seed = ctx->terms[j];
            if (!f->slots[j].used || seed->op != BVAND || seed->width != p*p) continue;
            if (++attempts > 256) return query;
            if (!partial_rows(f, seed->a, seed->b, &r) &&
                !partial_rows(f, seed->b, seed->a, &r)) continue;
            bl_expr reduced = reduce_rows(f, sums, n, seed, p);
            if (!reduced) continue;
            const int *product = wires(f, reduced);
            const int *x = r.x, *y = r.y, *a = wires(f, t->a), *b = wires(f, t->b);
            if (t->op == MUL) {
                if ((matches_bits(f, a, x, w) && matches_bits(f, b, y, w)) ||
                    (matches_bits(f, a, y, w) && matches_bits(f, b, x, w)))
                    return conjunction(f, query, equal_bits(f, wires(f, t), product, w));
                continue;
            }
            /* For division we need the whole product, so both
               operands must have zero padding beyond bit w-1. */
            unsigned k = w;
            while (k < p && x[k] == -1 && y[k] == -1) ++k;
            if (k != p) continue;
            /* Prefer a known divisor. Otherwise try the repeated word
               under the explicit divisor equality in the guard. */
            if (matches_bits(f, b, y, w)) { x = r.y; y = r.x; }
            for (unsigned s = 0; s < n; ++s) {
                if (sums[s].result->width != w) continue;
                bl_expr u = sums[s].x, v = sums[s].y;
                bl_expr rem = matches_bits(f, wires(f, u), product, w) ? v :
                              matches_bits(f, wires(f, v), product, w) ? u : NULL;
                if (rem) return division_lemma(f, query, t, product, x, y, &sums[s], rem);
            }
        }
    }
    return query;
}

/* Keep definitions of all gates unconditional. If root implies a
   comparison E, ask for root AND E. Only this last literal is asserted
   (or assumed in an incremental solve). Never replace the gate for E:
   it may be shared with a premise or used later without that premise. */
/* A greedy maximum of x & y over two unsigned intervals starts at
   both upper endpoints. At a differing bit, lower the endpoint with
   the one and fill all lower bits if the result remains in range.
   Complementing both intervals gives the dual minimum of x | y.
   See lesson 26 for the prefix invariant and the four premises. */
static bool bitwise_pair(bl_expr t, bool dual, bl_expr *x, bl_expr *y) {
    if (t->op == (dual ? BVOR : BVAND)) {
        *x = t->a;
        *y = t->b;
    } else if (dual && t->op == BVNOT && t->a->op == BVAND &&
               t->a->a->op == BVNOT && t->a->b->op == BVNOT) {
        *x = t->a->a->a;
        *y = t->a->b->a;
    } else return false;
    return true;
}

/* Find a comparison even through conversions to and from one-bit
   words. Only exact signed wire equality proves its polarity. */
static bl_expr range_test(bl_cnf *f, bl_expr guard) {
    bl_expr t = guard;
    for (unsigned depth = 0; depth < 6; ++depth) {
        if (t->op == ULT) {
            const int *a = wires(f, guard), *b = wires(f, t);
            return a && b && a[0] == -b[0] ? t : NULL;
        }
        if (t->op == EQ) t = t->a->op == CONSTANT ? t->b : t->a;
        else if (t->op == BVNOT || t->op == NOT || t->op == ITE) t = t->a;
        else break;
    }
    return NULL;
}

/* A trial clears bit i and fills lower bits. Some circuits subtract
   2^i instead of clearing it. Those forms agree only under a guard
   requiring the old bit to be one. */
static bool lowered_trial(bl_cnf *f, bl_expr prev, bl_expr trial, unsigned bit) {
    bl_expr sum, low;
    if (!bitwise_pair(trial, true, &sum, &low) || sum->op != ADD ||
        sum->a != prev) return false;
    const int *delta = wires(f, sum->b), *mask = wires(f, low);
    if (!delta || !mask) return false;
    for (unsigned i = 0; i < prev->width; ++i) {
        int high = i >= bit ? 1 : -1;
        if (delta[i] != high || mask[i] != -high) return false;
    }
    return true;
}

static bool endpoint_step(bl_cnf *f, bl_expr choice, bl_expr prev, bl_expr *limit,
                          unsigned bit, bool dual) {
    if (choice->op != ITE || choice->c != prev) return false;
    bl_expr trial = choice->b, cmp = range_test(f, choice->a);
    if (!cmp || (dual ? cmp->b : cmp->a) != trial) return false;
    bl_expr bound = dual ? cmp->a : cmp->b;
    if (*limit && *limit != bound) return false;
    *limit = bound;
    const int *a = wires(f, prev), *b = wires(f, trial);
    if (!a || !b) return false;
    if (!dual && lowered_trial(f, prev, trial, bit)) return true;
    int fill = dual ? -1 : 1;
    for (unsigned i = 0; i < prev->width; ++i) {
        if (b[i] != (i > bit ? a[i] : i == bit ? -fill : fill)) return false;
    }
    return true;
}

/* Check the exact AND gate without emitting a speculative definition.
   A cache miss can only prevent recognition. */
static int cached_and(bl_cnf *f, int x, int y) {
    if (x == -1 || y == -1 || x == -y) return -1;
    if (x == 1 || x == y) return y;
    if (y == 1) return x;
    return lookup(f, AND, x, y, 0)->result;
}

static bool mismatch(bl_cnf *f, bl_expr test, int x, int y) {
    const int *lit = wires(f, test);
    return lit && *lit == cached_and(f, x, y);
}

/* Walk the two state words backwards together. Even when the first
   guard fails its range test, the second update is mutually exclusive. */
static bool endpoints(bl_cnf *f, bl_expr u, bl_expr v, bool dual, bl_expr ends[4]) {
    bl_expr left = NULL, right = NULL;
    unsigned width = u->width;
    for (unsigned i = 0; i < width; ++i) {
        if (u->op != ITE || v->op != ITE || v->a != u->a) return false;
        bl_expr a = u->c, b = v->b, alt = v->c;
        if (alt->op != ITE || alt->c != b ||
            !endpoint_step(f, u->b, a, &left, i, dual) ||
            !endpoint_step(f, alt->b, b, &right, i, dual)) return false;
        int x = wires(f, a)[i], y = wires(f, b)[i];
        if (dual) { x = -x; y = -y; }
        if (!mismatch(f, u->a, x, -y) || !mismatch(f, alt->a, -x, y)) return false;
        u = a;
        v = b;
    }
    ends[0] = dual ? u : left;
    ends[1] = dual ? left : u;
    ends[2] = dual ? v : right;
    ends[3] = dual ? right : v;
    return true;
}

/* For XOR and OR, changing either endpoint can help at a shared
   one. XOR continues with the new endpoints. OR stops at the first
   feasible change because the remaining suffix is then all ones.
   Walk backwards, checking the exact enable chain for both choices. */
static bool shared_bits(bl_cnf *f, bl_expr u, bl_expr v, bool stop, bool rising, bl_expr ends[4]) {
    bl_expr left = NULL, right = NULL;
    int next = 0; /* Enable required by the next less significant step. */
    unsigned width = u->width;
    for (unsigned i = 0; i < width; ++i) {
        if (u->op != ITE || v->op != ITE) return false;
        bl_expr x = stop ? u->c : u, y = stop ? v->c : v;
        if (x->op != ITE || y->op != ITE || x->a != y->a) return false;
        bl_expr a = x->c, b = y->c, first = x->b, second = y->b;
        if (stop) {
            if (u->b != a || v->b != b) return false;
        } else {
            if (first->op != ITE || second->op != ITE ||
                second->a != first->a || second->b != b) return false;
            second = second->c;
        }
        if (!endpoint_step(f, first, a, &left, i, rising) ||
            !endpoint_step(f, second, b, &right, i, rising)) return false;
        const int *both = wires(f, x->a);
        int ax = wires(f, a)[i], by = wires(f, b)[i];
        if (!both || *both != cached_and(f, rising ? -ax : ax, rising ? -by : by)) return false;
        if (stop) {
            const int *p = wires(f, u->a), *q = wires(f, v->a);
            if (!p || !q) return false;
            int first_ok = cached_and(f, *both, *wires(f, first->a));
            if (!first_ok || -*q != cached_and(f, -*p, -first_ok)) return false;
            if (next) {
                int second_ok = cached_and(f, *both, *wires(f, second->a));
                if (!second_ok || next != cached_and(f, -*q, -second_ok)) return false;
            }
            next = -*p;
        }
        u = a;
        v = b;
    }
    ends[0] = rising ? u : left;
    ends[1] = rising ? left : u;
    ends[2] = rising ? v : right;
    ends[3] = rising ? right : v;
    return !stop || next == 1;
}

/* Recognize both XOR and (u | v) & ~(u & v). */
static bool xor_pair(bl_expr t, bl_expr *u, bl_expr *v) {
    if (t->op == BVXOR) {
        *u = t->a;
        *v = t->b;
        return true;
    }
    return t->op == BVAND && t->b->op == BVNOT && t->b->a->op == BVAND &&
           bitwise_pair(t->a, true, u, v) && pair_is(t->b->a, *u, *v);
}

static bool complement(bl_expr x, bl_expr y) {
    return (x->op == BVNOT && x->a == y) || (y->op == BVNOT && y->a == x);
}

/* Match maxAND(X, ~Y) and maxAND(~X, Y). The complement reverses
   both bounds of an interval. Neither directional maximum has to
   share its witness with the other one. */
static bool directional(bl_cnf *f, bl_expr word, bl_expr ends[4], unsigned flip, bool minimum) {
    bl_expr u, v, range[4];
    if (!bitwise_pair(word, false, &u, &v)) return false;
    if (minimum ? !shared_bits(f, u, v, true, true, range)
                : !endpoints(f, u, v, false, range)) return false;
    for (unsigned i = 0; i < 4; ++i) {
        if ((i & 2) == flip) {
            if (!complement(range[i], ends[i ^ 1])) return false;
        } else if (range[i] != ends[i]) return false;
    }
    return true;
}

static bool combined_max(bl_cnf *f, bl_expr lhs, bl_expr rhs, bl_expr ends[4]) {
    bl_expr x, y, u, v, outer[4];
    if (!xor_pair(lhs, &x, &y) || !bitwise_pair(rhs, true, &u, &v) ||
        !shared_bits(f, x, y, false, false, ends) || !shared_bits(f, u, v, true, false, outer)) return false;
    return literal_word(outer[0], 0) && literal_word(outer[2], 0) &&
           directional(f, outer[1], ends, 2, false) && directional(f, outer[3], ends, 0, false);
}

/* The ascending scans start at lower endpoints. A shared zero
   can be raised to minimize AND, the complement of maximum OR.
   Minimum XOR is the union of both directional AND minima. */
static bool combined_min(bl_cnf *f, bl_expr lhs, bl_expr rhs, bl_expr ends[4]) {
    bl_expr x, y, u, v;
    return xor_pair(lhs, &x, &y) && bitwise_pair(rhs, true, &u, &v) &&
           endpoints(f, x, y, true, ends) && directional(f, u, ends, 2, true) &&
           directional(f, v, ends, 0, true);
}

/* Complementing both input intervals reverses endpoint order and
   turns maximum AND into the complement of minimum OR. */
static bool dual_extrema(bl_cnf *f, bl_expr lhs, bl_expr rhs, bl_expr ends[4]) {
    bl_expr x, y, dual[4];
    if (lhs->op != BVAND || rhs->op != BVAND ||
        rhs->a->op != BVNOT || rhs->b->op != BVNOT) return false;
    x = rhs->a->a;
    y = rhs->b->a;
    if (!endpoints(f, lhs->a, lhs->b, false, ends) || !endpoints(f, x, y, true, dual)) {
        if (!shared_bits(f, lhs->a, lhs->b, true, true, ends) ||
            !shared_bits(f, x, y, true, false, dual)) return false;
    }
    for (unsigned i = 0; i < 4; ++i)
        if (!complement(dual[i], ends[i ^ 1])) return false;
    return true;
}

/* Reuse only existing unsigned comparisons. The implication is
   vacuous outside its domain, even under negation or disjunction. */
static int guarded_interval(bl_context *ctx, bl_cnf *f, int query, int result,
                            bl_expr *lhs, bl_expr *rhs, unsigned count) {
    int tests[4] = {0};
    for (size_t j = 0; j < f->slot_count; ++j) {
        bl_expr cmp = ctx->terms[j];
        if (cmp->op != ULT || !f->slots[j].used || !wires(f, cmp)) continue;
        for (unsigned k = 0; k < count; ++k)
            if (cmp->a == lhs[k] && cmp->b == rhs[k]) tests[k] = -wires(f, cmp)[0];
    }
    for (unsigned k = 0; k < count; ++k) if (!tests[k]) return query;
    int in = tests[0];
    for (unsigned k = 1; k < count; ++k) in = conjunction(f, in, tests[k]);
    return conjunction(f, query, -conjunction(f, in, -result));
}

static int interval_lemma(bl_context *ctx, bl_cnf *f, int query, uint64_t bound) {
    if (f->aliases || (uint64_t)f->variables + 5 > bound) return query;
    unsigned attempts = 0;
    for (size_t i = f->slot_count; i-- > 0;) {
        if (!f->slots[i].used) continue;
        bl_expr t = ctx->terms[i], u, v, x, y, ends[4];
        if (!wires(f, t)) continue;
        if (t->op == EQ && t->a->width) {
            bool combined = xor_pair(t->a, &x, &y) && x->op == ITE;
            if (!combined && (t->a->op != BVAND || t->a->a->op != ITE)) continue;
            if (++attempts > 8) return query;
            if (combined ? !combined_max(f, t->a, t->b, ends) && !combined_min(f, t->a, t->b, ends)
                         : !dual_extrema(f, t->a, t->b, ends)) continue;
            bl_expr lhs[] = {ends[1], ends[3]}, rhs[] = {ends[0], ends[2]};
            return guarded_interval(ctx, f, query, *wires(f, t), lhs, rhs, 2);
        }
        if (t->op != ULT) continue;
        enum { MAX_AND, MIN_OR, MAX_OR, MAX_XOR };
        for (unsigned kind = MAX_AND; kind <= MAX_XOR; ++kind) {
            bool dual = kind == MIN_OR;
            bl_expr scan = dual ? t->b : t->a, word = dual ? t->a : t->b;
            if (kind == MAX_XOR) {
                if (!xor_pair(scan, &u, &v) || !xor_pair(word, &x, &y)) continue;
            } else if (!bitwise_pair(scan, kind != MAX_AND, &u, &v) ||
                       !bitwise_pair(word, kind != MAX_AND, &x, &y)) continue;
            if (u->op != ITE) continue;
            if (++attempts > 8) return query;
            if (kind < MAX_OR ? !endpoints(f, u, v, dual, ends)
                         : !shared_bits(f, u, v, kind == MAX_OR, false, ends)) continue;
            bl_expr lhs[] = {x, ends[1], y, ends[3]};
            bl_expr rhs[] = {ends[0], x, ends[2], y};
            return guarded_interval(ctx, f, query, -*wires(f, t), lhs, rhs, 4);
        }
    }
    return query;
}

/* Track a sum of bit weights modulo 2^w, separating plain terms and
   terms multiplied by the same factor. Resolve only named equations
   that the root requires. No recursive expansion of a definition. */
typedef struct {
    bl_expr value;
    uint32_t weight[2][32];
} weighted_word;

static bl_expr named_value(const weighted_word *words, bl_expr t) {
    return words[t->id].value ? words[t->id].value : t;
}

/* A full adder may use two successive two-bit additions. Bound the
   three one-bit inputs so that the outgoing carry accounts for all bits. */
static unsigned column_bound(const weighted_word *words, bl_expr t, unsigned depth) {
    t = named_value(words, t);
    if (t->width == 1) return 1;
    if (t->width == 2 && t->op == CONCAT && literal_word(t->a, 0)) return 1;
    if (depth && t->op == ADD)
        return column_bound(words, t->a, depth - 1) + column_bound(words, t->b, depth - 1);
    return 4;
}

static bl_expr unpad(const weighted_word *words, bl_expr t) {
    t = named_value(words, t);
    return t->op == CONCAT && literal_word(t->a, 0) ? t->b : t;
}

static bool weighted_identity(bl_context *ctx, weighted_word *words, bl_expr product,
                              bl_expr result) {
    unsigned w = product->width;
    uint32_t mask = UINT32_MAX >> (32 - w);
    bl_expr factor = unpad(words, product->a);
    size_t last = product->id > result->id ? product->id : result->id;
    for (size_t i = 0; i <= last; ++i)
        memset(words[i].weight, 0, sizeof(words[i].weight));
    for (unsigned j = 0; j < w; ++j) {
        words[result->id].weight[0][j] += 1u << j;
        words[product->id].weight[0][j] -= 1u << j;
    }

    /* All contributors must arrive before expanding a word. A forward
       edge after substitution (including a cycle) abandons this proof. */
    for (size_t i = last + 1; i-- > 0;) {
        bl_expr t = ctx->terms[i];
        if (!t->width || t->width > 32) continue;
        for (unsigned lane = 0; lane < 2; ++lane) {
            uint32_t *bits = words[i].weight[lane];
            unsigned j = 0;
            while (j < t->width && !(bits[j] & mask)) ++j;
            if (j == t->width || literal_word(t, 0)) continue;
            if (t->op != CONCAT && t->op != EXTRACT && t->op != ADD &&
                t->op != SUB && t->op != MUL) return false;
            bl_expr a = named_value(words, t->a);
            bl_expr b = t->b ? named_value(words, t->b) : NULL;
            if (a->width > 32 || a->id >= i || (b && b->id >= i)) return false;
            if (t->op == CONCAT || t->op == EXTRACT) {
                for (j = 0; j < t->width; ++j) {
                    if (!b) words[a->id].weight[lane][t->number.small + j] += bits[j];
                    else if (j < b->width) words[b->id].weight[lane][j] += bits[j];
                    else words[a->id].weight[lane][j - b->width] += bits[j];
                }
                continue;
            }
            /* A whole word can be distributed over arithmetic when its
               coefficients are c, 2c, 4c, ... and wrapping is invisible. */
            uint32_t expected = bits[0];
            for (j = 0; j < t->width; ++j, expected *= 2u)
                if ((bits[j] ^ expected) & mask) return false;
            if ((expected & mask) && !(t->op == ADD && t->width == 2 &&
                column_bound(words, t, 2) <= 3)) return false;
            if (t->op == MUL) {
                if (lane || unpad(words, t->a) != factor) return false;
                for (j = 0; j < t->width; ++j) words[b->id].weight[1][j] += bits[j];
            } else {
                for (j = 0; j < t->width; ++j) {
                    words[a->id].weight[lane][j] += bits[j];
                    words[b->id].weight[lane][j] += t->op == ADD ? bits[j] : -bits[j];
                }
            }
        }
    }
    return true;
}

static int column_lemma(bl_context *ctx, bl_cnf *f, int query, uint64_t bound) {
    if (f->slot_count > 8192 || (uint64_t)f->variables >= bound) return query;
    unsigned products = 0;
    for (size_t i = 0; i < f->slot_count; ++i)
        if (f->slots[i].used && ctx->terms[i]->op == MUL) ++products;
    if (products < 2) return query;
    weighted_word *words = calloc(f->slot_count, sizeof(*words));
    if (!words) return query;
    for (size_t i = 0; i < f->slot_count; ++i) {
        bl_expr t = ctx->terms[i];
        if ((f->slots[i].facts & ASSERTED) && t->op == EQ &&
            t->a->op == VAR && t->a->width) words[t->a->id].value = t->b;
    }
    unsigned tries = 0;
    for (size_t i = f->slot_count; i-- > 0;) {
        bl_expr t = ctx->terms[i];
        if (!f->slots[i].used || t->op != EQ || !t->a->width || t->a->width > 32 ||
            (f->slots[i].facts & ASSERTED) || !wires(f, t)) continue;
        bl_expr x = named_value(words, t->a), y = named_value(words, t->b);
        if (y->op == MUL) { bl_expr tmp = x; x = y; y = tmp; }
        if (x->op != MUL || y->op != CONCAT) continue;
        if (++tries > 4) break;
        if (weighted_identity(ctx, words, x, y)) {
            query = conjunction(f, query, *wires(f, t));
            break;
        }
    }
    free(words);
    return query;
}

/* In one alternative, join the bits of each positive equation. A
   mandatory disjunction of mismatches is false only if every one of
   its word pairs now agrees in every position. Bound repeated DAG
   visits as well as bit work, including clearing the scratch table. */
static bool branch_equations(bl_cnf *f, bl_expr t, bool mismatch, unsigned depth, size_t *budget) {
    /* N-ary connectives are left folds. Walk their spine without
       spending a stack frame per operand. Still charge every visit. */
    if (!depth) return false;
    while (t->op == (mismatch ? OR : AND)) {
        if (!*budget) return false;
        --*budget;
        if (!branch_equations(f, t->b, mismatch, depth - 1, budget)) return false;
        t = t->a;
    }
    if (!*budget) return false;
    --*budget;
    if (mismatch) {
        if (t->op != NOT) return false;
        t = t->a;
    }
    if (t->op != EQ || !t->a->width || t->a->width > *budget) return false;
    *budget -= t->a->width;
    if (!mismatch) {
        join_bits(f, t);
        return true;
    }
    const int *x = wires(f, t->a), *y = wires(f, t->b);
    for (unsigned i = 0; i < t->a->width; ++i)
        if (representative(f->aliases, x[i]) != representative(f->aliases, y[i])) return false;
    return true;
}

static bool impossible_choices(bl_context *ctx, bl_cnf *f, bl_expr t, unsigned depth, size_t *budget) {
    if (!depth || !*budget || cancelled(ctx)) return false;
    --*budget;
    if (t->op == OR)
        return impossible_choices(ctx, f, t->a, depth - 1, budget) &&
               impossible_choices(ctx, f, t->b, depth - 1, budget);
    size_t n = (size_t)f->variables + 1;
    /* Charge bulk clearing in blocks of 16 integers. Scanning a
       term still costs one unit even if it is never examined. */
    size_t cost = (n + 15) / 16 + f->slot_count;
    if (*budget < cost) return false;
    *budget -= cost;
    memset(f->aliases, 0, n * sizeof(int));
    if (!branch_equations(f, t, false, 128, budget)) return false;
    for (size_t i = 0; i < f->slot_count; ++i) {
        if (!(f->slots[i].facts & ASSERTED)) continue;
        bl_expr test = ctx->terms[i];
        if ((test->op == NOT || test->op == OR) &&
            branch_equations(f, test, true, 128, budget)) return true;
    }
    return false;
}

static bool branch_conflict(bl_context *ctx, bl_cnf *f, bl_expr choice) {
    if (f->reduce_words || f->aliases || f->variables > 262144 || f->slot_count > 65536)
        return false;
    bl_cnf scratch = *f;
    scratch.aliases = malloc(((size_t)f->variables + 1) * sizeof(int));
    if (!scratch.aliases) return false;
    size_t budget = 4194304;
    bool conflict = impossible_choices(ctx, &scratch, choice, 128, &budget);
    free(scratch.aliases);
    return conflict;
}

/* Recognize an injective update. A copy preserves all bits. A shifted
   copy must expose the missing high bit XOR a retained bit, so that
   equal outputs imply equal inputs. The tap identifies the map. */
static bl_expr predecessor(bl_expr t, unsigned *tap) {
    if (t->op == VAR) {
        *tap = 0;
        return t;
    }
    if (t->op != CONCAT || t->a->op != EXTRACT || t->a->number.small ||
        t->b->op != BVXOR || t->b->width != 1) return NULL;
    bl_expr prev = t->a->a, x = t->b->a, y = t->b->b;
    if (prev->op != VAR || prev->width != t->width || x->op != EXTRACT ||
        y->op != EXTRACT || x->a != prev || y->a != prev) return NULL;
    if (x->number.small != t->width - 1 || y->number.small >= t->width - 1) return NULL;
    *tap = (unsigned)y->number.small + 1;
    return prev;
}

/* For two mandatory updates with the same reset value and the same
   injective map, next_equal iff reset OR previous_equal. Peel exactly
   one update per negated guard. With distinct initial states, final
   equality is the complement of the entire no-reset conjunction. */
static bool reset_conflict(bl_context *ctx, bl_cnf *f, bl_expr test) {
    if (f->slot_count > 16384) return false;
    bl_expr *updates = calloc(f->slot_count, sizeof(*updates));
    if (!updates) return false;
    for (size_t i = 0; i < f->slot_count; ++i) {
        if (!(f->slots[i].facts & ASSERTED)) continue;
        bl_expr u = ctx->terms[i];
        if (u->op == ITE && u->b->op == EQ && u->c->op == EQ &&
            u->b->a->op == VAR && u->b->a == u->c->a)
            updates[u->b->a->id] = u;
    }
    bool conflict = false;
    bl_expr x = test->a->a, y = test->a->b, guards = test->b;
    while (guards) {
        bl_expr g = guards->op == AND ? guards->b : guards;
        guards = guards->op == AND ? guards->a : NULL;
        bl_expr a = updates[x->id], b = updates[y->id];
        if (g->op != NOT || !a || !b || a->a != g->a || b->a != g->a ||
            a->b->b != b->b->b) goto done;
        unsigned left, right;
        x = predecessor(a->c->b, &left);
        y = predecessor(b->c->b, &right);
        if (!x || !y || left != right) goto done;
    }
    for (size_t i = 0; i < f->slot_count; ++i) {
        if (!(f->slots[i].facts & ASSERTED)) continue;
        bl_expr t = ctx->terms[i];
        if (t->op != NOT || t->a->op != EQ) continue;
        if ((t->a->a == x && t->a->b == y) || (t->a->a == y && t->a->b == x)) {
            conflict = true;
            break;
        }
    }
done:
    free(updates);
    return conflict;
}

static int strengthen(bl_context *ctx, bl_cnf *f, bl_expr root, uint64_t bound) {
    definition defs[DEFINITION_SLOTS] = {0};
    equations e = {0};
    addition sums[DEFINITION_SLOTS];
    bool found = false;
    bl_expr choice = NULL, reset = NULL;
    for (size_t i = root->id + 1; i-- > 0;) {
        if (!(f->slots[i].facts & ASSERTED)) continue;
        bl_expr t = ctx->terms[i];
        if (t->op == OR && t->b->op == AND) choice = t;
        if (t->op == EQ && t->a->op == EQ && t->a->a->width &&
            (t->b->op == AND || t->b->op == NOT)) reset = t;
        if (t->op == EQ) {
            if (t->a->width && e.count < (f->packed ? PACKED_EQUATIONS : DEFINITION_SLOTS)) e.eq[e.count++] = t;
            bl_expr x = t->a, y = t->b;
            if (y->op == VAR) { x = t->b; y = t->a; }
            if (x->op == VAR && (y->op == MUL || y->op == ADD || y->op == SUB)) {
                defs[x->id % DEFINITION_SLOTS] = (definition){x, y};
                found = true;
            }
        }
    }
    if (one_hot_conflict(ctx, f, root)) return -1;
    if (choice && branch_conflict(ctx, f, choice)) return -1;
    if (reset && reset_conflict(ctx, f, reset)) return -1;
    int query = wires(f, root)[0];
    unsigned n = collect_sums(&e, sums);
    if (f->packed && n) query = packed_lemma(ctx, f, query, bound, sums, n);
    if (!query || (!found && !n)) return query;
    /* Spend only wires already saved by simplification. */
    for (size_t i = 0; i <= root->id && (uint64_t)f->variables < bound; ++i) {
        if (!f->slots[i].used || (f->slots[i].facts & ASSERTED)) continue;
        bl_expr t = ctx->terms[i];
        if (t->op != EQ || !t->a->width || wires(f, t)[0] == 1) continue;
        if ((found && identity(t->a, t->b, defs)) || sum_identity(sums, n, t, defs)) {
            query = conjunction(f, query, wires(f, t)[0]);
            if (!query || query == -1) break;
        }
    }
    return query;
}

/* Check that the low p wires are x for nonnegative x and -x
   otherwise, with the sign taken at bit p-1. Even the most negative
   value has unsigned magnitude at most 2^(p-1). */
static bool magnitude(bl_cnf *f, bl_expr t, unsigned p) {
    for (unsigned i = 0; i < 32 && t->op != ITE; ++i) {
        if (t->op == CONCAT && t->b->width >= p) t = t->b;
        else if (t->op == EXTRACT && !t->number.small) t = t->a;
        else return false;
    }
    if (t->op != ITE || t->c->op != SUB || !literal_word(t->c->a, 0)) return false;
    const int *x = wires(f, t->b);
    return *wires(f, t->a) == -x[p-1] && !memcmp(x, wires(f, t->c->b), p * sizeof(int));
}

static bool symbolic_product(bl_cnf *f, bl_expr t, int *out) {
    const int *x = wires(f, t->a), *y = wires(f, t->b);
    unsigned n = t->width, j = 0;
    while (j < n && x[j] == y[j]) ++j;
    bool swap = j < n && x[j] > y[j];
    if (!product(f, t, out, swap ? y : x, swap ? x : y)) return false;
    unsigned p = n, q = n;
    while (p && x[p-1] == -1) --p;
    while (q && y[q-1] == -1) --q;
    /* 2^(p-1) times a q-bit unsigned value is below 2^(p+q-1). */
    if (p && q && p == n - q && (magnitude(f, t->a, p) || magnitude(f, t->b, q)))
        out[n-1] = -1;
    return true;
}

/* Every model of the root satisfies each asserted equation. For an
   implication, first require its guard to have simplified to true.
   Replace a variable's symbolic wires only after evaluating this pass.
   Even cyclic substitutions preserve every model of the original root. */
static bool bind_equations(bl_context *ctx, bl_cnf *f, bl_cnf *trial) {
    bool changed = false;
    for (size_t i = 0; i < f->slot_count; ++i) {
        if (!(f->slots[i].facts & ASSERTED)) continue;
        bl_expr eq = ctx->terms[i];
        if (eq->op == IMPLIES && *wires(trial, eq->a) == 1) eq = eq->b;
        if (eq->op != EQ || !eq->a->width) continue;
        bl_expr x = eq->a, y = eq->b;
        if (x->op != VAR) { x = eq->b; y = eq->a; }
        if (x->op != VAR) continue;
        int *to = wires(trial, x), *from = wires(trial, y);
        size_t bytes = x->width * sizeof(int);
        if (!memcmp(to, from, bytes)) continue;
        memcpy(to, from, bytes);
        changed = true;
    }
    return changed;
}

/* Check a small circuit in a private gate table under each setting
   of its narrow inputs. Wider inputs stay symbolic. Order the operands
   of a product by the first differing low wire so that commuted and
   extended products can share all common low columns. */
static bool control_conflict(bl_context *ctx, bl_cnf *f, bl_expr root, size_t bits) {
    unsigned controls = 0;
    bool guarded = false;
    for (size_t i = 0; i < f->slot_count; ++i) {
        bl_expr t = ctx->terms[i];
        if ((f->slots[i].facts & ASSERTED) && t->op == IMPLIES && t->b->op == EQ)
            guarded = true;
        if (f->slots[i].used && t->op == VAR && t->width <= 3)
            controls += bit_count(t);
    }
    if (controls > 4) return false;
    bl_cnf trial = {.slot_count = f->slot_count, .mask = f->mask, .fits_cache = true, .symbolic = true};
    trial.bits = malloc(bits * sizeof(int));
    trial.slots = calloc(trial.slot_count, sizeof(*trial.slots));
    trial.cache = calloc(trial.mask + 1, sizeof(*trial.cache));
    bool conflict = false;
    if (!trial.bits || !trial.slots || !trial.cache) goto done;
    for (unsigned value = 0; value < (1u << controls); ++value) {
        trial.count = 0;
        trial.variables = 1;
        memset(trial.cache, 0, (trial.mask + 1) * sizeof(*trial.cache));
        /* Reuse gate IDs across passes. Do not multiply the enumeration
           budget by the depth of a chain of guarded definitions. */
        unsigned retries = guarded && !controls ? 8 : 0;
        for (unsigned pass = 0;; ++pass) {
            unsigned k = 0;
            for (size_t i = 0; i < trial.slot_count; ++i) {
                if (!f->slots[i].used) continue;
                if (cancelled(ctx)) goto done;
                bl_expr t = ctx->terms[i];
                if (pass && t->op == VAR) continue;
                trial.slots[i] = (bl_slot){.used = true, .offset = f->slots[i].offset};
                int *out = wires(&trial, t);
                if (t->op == VAR && t->width <= 3) {
                    for (unsigned j = 0; j < bit_count(t); ++j)
                        out[j] = (value >> k++) & 1 ? 1 : -1;
                } else if (t->op == MUL && t->a->op != CONSTANT && t->b->op != CONSTANT) {
                    if (!symbolic_product(&trial, t, out)) goto done;
                } else if (!encode(&trial, t)) goto done;
            }
            if (*wires(&trial, root) == -1) break;
            if (pass == retries || !bind_equations(ctx, f, &trial)) goto done;
        }
    }
    conflict = true;
done:
    bl_release(&trial);
    return conflict;
}

typedef struct {
    bl_expr guard, prev;
} counter_link;

/* Two required implications g => x-y=1 and !g => x=y force the
   entire difference to be the zero extension of the Boolean guard.
   A chain can also start at g => x=1 and !g => x=0. */
static counter_link *mark_counters(bl_context *ctx, bl_cnf *f) {
    bl_expr *copies = calloc(f->slot_count, sizeof(*copies));
    if (!copies) return NULL;
    counter_link *links = f->pair_counts ? calloc(f->slot_count, sizeof(*links)) : NULL;
    for (size_t i = 0; i < f->slot_count; ++i) {
        if (!(f->slots[i].facts & ASSERTED)) continue;
        bl_expr t = ctx->terms[i];
        if (t->op == IMPLIES && t->a->op == NOT && t->b->op == EQ)
            copies[t->b->a->id] = t;
    }
    for (size_t i = 0; i < f->slot_count; ++i) {
        if (!(f->slots[i].facts & ASSERTED)) continue;
        bl_expr t = ctx->terms[i];
        if (t->op != IMPLIES || t->b->op != EQ || !literal_word(t->b->b, 1)) continue;
        bl_expr diff = t->b->a;
        bool step = diff->op == SUB;
        bl_expr x = step ? diff->a : diff;
        bl_expr copy = copies[x->id];
        if (!copy || copy->a->a != t->a) continue;
        if (step ? copy->b->b != diff->b : !literal_word(copy->b->b, 0)) continue;
        if (links) links[x->id] = (counter_link){t->a, step ? diff->b : NULL};
        if (step && t->a->id < diff->id) {
            f->slots[diff->id].step = (unsigned)t->a->id + 1;
            if (t->a->id < copy->b->id) f->slots[copy->b->id].step = (unsigned)t->a->id + 1;
        }
    }
    free(copies);
    return links;
}

/* A complete chain of n < 2^width steps counts true guards without
   wraparound. Below two, no prefix can have a high bit set and no
   pair of guards can both hold. Below one, every guard is false. */
static bool counter_pairs(bl_context *ctx, bl_cnf *f, const counter_link *links) {
    enum { MAX_CHAIN = 32 };
    size_t budget = 65536;
    for (size_t i = 0; i < f->slot_count; ++i) {
        if (!f->slots[i].used) continue;
        bl_expr t = ctx->terms[i];
        if (t->op != ULT || (!literal_word(t->b, 1) && !literal_word(t->b, 2))) continue;
        int guards[MAX_CHAIN];
        bl_expr terms[MAX_CHAIN], x = t->a;
        unsigned n = 0, width = x->width;
        while (x && n < MAX_CHAIN && links[x->id].guard) {
            terms[n] = x;
            guards[n++] = *wires(f, links[x->id].guard);
            x = links[x->id].prev;
        }
        if (x || (width < 32 && n >= (UINT32_C(1) << width))) continue;
        int test = *wires(f, t);
        bool one = literal_word(t->b, 1);
        uint64_t cost = one ? n : (uint64_t)n * (width - 1) + n * (n - 1) / 2;
        if (cost > budget) return true;
        budget -= cost;
        if (!one) {
            for (unsigned j = 0; j < n; ++j)
                for (unsigned k = 1; k < width; ++k)
                    if (!clause(f, -test, -wires(f, terms[j])[k], 0)) return false;
        }
        for (unsigned j = 0; j < n; ++j) {
            if (one) {
                if (!clause(f, -test, -guards[j], 0)) return false;
            } else {
                for (unsigned k = 0; k < j; ++k)
                    if (!clause(f, -test, -guards[j], -guards[k])) return false;
            }
        }
    }
    return true;
}

/* Only the DIMACS writer needs the original input IDs after substitution.
   The caller owns any allocated map, including on a failed lowering. */
static bool lower(bl_context *ctx, bl_expr root, bl_cnf *f, int **original) {
    if (bl_error(ctx)) return false;
    ctx->stopped = false;
    if (!root || root->owner != ctx || root->width) {
        bl_fail(ctx, "expected a Boolean root in this context");
        return false;
    }
    if (cancelled(ctx)) return false;
    size_t count = root->id + 1;
    counter_link *links = NULL;
    f->slots = calloc(count, sizeof(*f->slots));
    if (!f->slots) goto failed;
    f->slot_count = count;
    f->slots[root->id].used = true;
    f->slots[root->id].facts = ASSERTED;
    unsigned arithmetic = 0, widened_sums = 0, nested_products = 0, pair_tests = 0;
    size_t equations_count = 0, wide_dividers = 0;
    uint64_t counter_carries = 0;
    bool variable_shift = false;
    bool multiply = false, fixed_divisor = false;
    bool slices = false, masks = false, choices = false;
    bool compares = false, symbolic_order = false;
    bool products = false, parity_words = false, top_test = false;
    uint64_t reserve = 0, carries = 0;
    size_t bits = 0;
    uint64_t variables = 1;
    for (size_t i = count; i-- > 0;) {
        if (!f->slots[i].used) continue;
        bl_expr t = ctx->terms[i];
        if (t->op == ITE) choices = true;
        if (t->op == MUL || t->op == DIVREM) ++arithmetic;
        if (t->op == DIVREM && t->a->width >= 32) ++wide_dividers;
        if (t->op == MUL) multiply = true;
        if (t->op == DIVREM && t->b->op == CONSTANT) fixed_divisor = true;
        if (t->op == MUL && (t->a->op == MUL || t->b->op == MUL)) ++nested_products;
        if (t->op == ADD && t->a->op == CONCAT && t->b->op == CONCAT &&
            literal_word(t->a->a, 0) && literal_word(t->b->a, 0)) ++widened_sums;
        if (ctx->simplify && !top_test && t->op == EQ && top_bit_test(t)) top_test = true;
        if ((t->op == MUL || t->op == DIVREM) && t->a->width >= 2 && t->a->width <= MAX_LANE)
            products = true;
        if (t->op == BVXOR) parity_words = true;
        if (t->op == ADD || t->op == SUB) carries += t->width - 1;
        if (t->op == BVOR && t->a->op == BVAND && t->b->op == BVAND) masks = true;
        /* Padded comparison needs at most four gates per padded bit.
           An arithmetic shift also shifts the complemented input. */
        if (t->op == ULT || t->op == SLT) {
            compares = true;
            if (t->op == ULT && literal_word(t->b, 2)) ++pair_tests;
            if (t->a->op != CONSTANT && t->b->op != CONSTANT) symbolic_order = true;
            reserve += 8ull * t->a->width + 2;
        }
        if ((t->op == SHL || t->op == LSHR || t->op == ASHR) && t->b->op != CONSTANT) {
            variable_shift = true;
            reserve += 8ull * t->width;
            if (t->op == ASHR) reserve += (uint64_t)t->width * (shift_stages(t->width) + 2);
        }
        if (f->slots[i].facts & ASSERTED) {
            if (t->op == EQ) ++equations_count;
            if (t->op == IMPLIES && t->b->op == EQ && t->b->a->op == SUB &&
                literal_word(t->b->b, 1)) counter_carries += t->b->a->width - 1;
            if (t->op == AND) {
                f->slots[t->a->id].facts |= ASSERTED;
                f->slots[t->b->id].facts |= ASSERTED;
            } else if (t->op == EQ && (t->a->op == EXTRACT || t->b->op == EXTRACT)) {
                slices = true;
            } else if (ctx->simplify && !ctx->incremental && t->op == EQ) {
                /* Only fresh queries may put permanent input constraints
                   in the gate prefix. A later pop can remove the equality. */
                bl_expr mask = t->a, zero = t->b;
                if (mask->op == CONSTANT) { mask = t->b; zero = t->a; }
                if (mask->op == BVAND && mask->a->op == VAR && mask->b->op == VAR &&
                    literal_word(zero, 0))
                    f->slots[mask->id].facts |= DISJOINT;
            }
        }
        bl_expr children[] = {t->a, t->b, t->c};
        for (unsigned j = 0; j < 3; ++j) {
            if (!children[j]) continue;
            bl_slot *child = &f->slots[children[j]->id];
            if (child->used) child->facts |= SHARED;
            child->used = true;
        }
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
    if (ctx->simplify) {
        /* Small batches benefit from ordinary SAT preprocessing.
           Estimate the carry work before changing the encoding. */
        f->counters = counter_carries >= 8192;
        /* Intermediate batches with many tests against two benefit
           from extra clauses while retaining full SAT preprocessing. */
        f->pair_counts = !f->counters && counter_carries >= 4096 && pair_tests >= 128;
        /* Focus the alternative encoding on repeated arithmetic with
           data-dependent scaling. This changes propagation and SAT order. */
        f->scaled = arithmetic >= 2 && variable_shift && compares;
        f->scaled_ratio = f->scaled && multiply && fixed_divisor;
        enum { SMALL_CACHE = 65536, SLICE_LIMIT = 2097152 };
        size_t n = 16;
        /* Keep packed products separate from the shift/comparison path. */
        bool packed = !reserve && products && parity_words && slices && count <= 4096;
        if ((packed || (reserve && slices && masks)) && !ctx->limits.variables &&
            variables + reserve <= SLICE_LIMIT) {
            while (n < variables + reserve) n *= 2;
            f->aliases = calloc((size_t)(variables + reserve) + 1, sizeof(int));
            if (f->aliases) f->cache = calloc(n, sizeof(*f->cache));
            if (f->cache) variables += reserve;
        }
        if (!f->cache) {
            free(f->aliases);
            f->aliases = NULL;
            f->reduce_words = choices && carries && variables > SMALL_CACHE;
            if (choices && top_test) f->reduce_words = true;
            size_t limit = f->reduce_words ? SLICE_LIMIT : SMALL_CACHE;
            n = 16;
            while (n < variables && n < limit) n *= 2;
            f->cache = calloc(n, sizeof(*f->cache));
            if (!f->cache && n > SMALL_CACHE) {
                n = SMALL_CACHE;
                f->cache = calloc(n, sizeof(*f->cache));
            }
        }
        if (!f->cache) goto failed;
        f->packed = packed && f->aliases;
        /* Large networks of named arithmetic steps pay for a parity
           and reduction tree per equation. Keep permanent constraints
           out of incremental prefixes and separate from path facts. */
        f->direct_equations = f->reduce_words && !ctx->incremental && !top_test &&
                              count < UINT_MAX && equations_count >= 64 && wide_dividers >= 2;
        f->mask = n - 1;
        /* A full carry can cost six clauses instead of four when the
           sum already needs the input parity. Bound that overhead and
           preserve the selector circuit for fixed-bound comparisons. */
        /* Use stronger carry propagation on compact cost trees. On
           larger trees keep the cheaper selector circuit. */
        bool cost_tree = !arithmetic && choices && widened_sums >= 16 && variables <= 8192;
        f->direct_carry = (!compares || symbolic_order || cost_tree) && carries <= SMALL_CACHE;
        f->dense_products = nested_products >= 256 && !choices && !variable_shift;
        f->fits_cache = (choices || (carries && f->direct_carry)) && !f->aliases && variables <= SMALL_CACHE;
    }
    if (f->reduce_words) {
        if (top_test) path_facts(ctx, f, root);
        /* Keep the original reachability and resource checks for replay.
           Allocate wires only for the graph after the two local rewrites. */
        bits = 0;
        f->slots[root->id].needed = true;
        for (size_t i = count; i-- > 0;) {
            if (!f->slots[i].needed) continue;
            if (cancelled(ctx)) return false;
            bl_expr t = ctx->terms[i], x = t->a, y = t->b;
            if (t->op == ITE && t->width) y = selected(f, t, NULL);
            else difference(t, &x, &y);
            if (x) f->slots[x->id].needed = true;
            if (y) f->slots[y->id].needed = true;
            if (t->c) f->slots[t->c->id].needed = true;
            f->slots[i].offset = bits;
            bits += bit_count(t);
        }
    }
    f->bits = malloc(bits * sizeof(int));
    if (!f->bits) goto failed;
    /* Permanent units are safe only for a fresh, fully encoded query. */
    bool input_facts = f->cache && arithmetic && !ctx->incremental && !f->reduce_words && !f->aliases;
    if ((f->counters || f->pair_counts) && !ctx->incremental && !f->reduce_words && !f->aliases && count < UINT_MAX)
        links = mark_counters(ctx, f);
    if (input_facts) zero_prefixes(ctx, f);
    if (choices && f->cache && !f->aliases && !f->reduce_words &&
        !ctx->incremental && !ctx->limits.cancel)
        mark_priority_chains(ctx, f);
    range ranges[16] = {0};
    f->variables = 1; /* A shared true wire, with -1 representing false. */
    if (!clause(f, 1, 0, 0)) goto failed;
    for (size_t i = 0; i < count; ++i) {
        if (!f->slots[i].used) continue;
        if (cancelled(ctx)) { free(links); return false; }
        if (f->reduce_words) {
            bl_expr t = ctx->terms[i];
            if (t->width && (t->op == CONSTANT || t->op == ADD || t->op == ITE))
                f->slots[i].upper = upper_bound(f, t);
            if (!f->slots[i].needed) continue;
        }
        bl_expr t = ctx->terms[i];
        if (top_test && f->reduce_words && early_hit(f, ranges, t)) {
            *wires(f, t) = -1;
            continue;
        }
        if (f->slots[i].priority_tail) continue;
        if (!encode(f, t)) goto failed;
        if (top_test && f->reduce_words) {
            record_bound(f, ranges, t);
            /* Preserve the original comparison. Only later reads can
               reuse its now constrained input, within this query. */
            if (t->op == EQ && (f->slots[i].facts & POS) && t->a != t->b &&
                t->a->width && t->a->op == VAR && t->b->op == VAR) {
                /* A later equality can redirect the same input again.
                   Remember its first range, before any redirection. */
                if (original) {
                    if (!*original) {
                        *original = calloc(count, sizeof(int));
                        if (!*original) goto failed;
                    }
                    int *first = *original + t->b->id;
                    if (!*first) *first = wires(f, t->b)[0];
                }
                memcpy(wires(f, t->b), wires(f, t->a), bit_count(t->a) * sizeof(int));
            }
        }
        /* Encode the premise before using it. A query satisfying all
           asserted equalities therefore satisfies each substitution by
           induction on term order. No alias survives a second lowering. */
        if (f->aliases && (f->slots[i].facts & ASSERTED) && ctx->terms[i]->op == EQ)
            join_bits(f, ctx->terms[i]);
    }
    if ((uint64_t)f->variables > variables || (!f->cache && (uint64_t)f->variables != variables)) {
        free(links);
        bl_fail(ctx, "unexpected SAT variable count");
        return false;
    }
    if (links && !counter_pairs(ctx, f, links)) goto failed;
    free(links);
    links = NULL;
    if (input_facts && arithmetic >= 2 && !product_bound(ctx, f)) goto failed;
    int query = wires(f, root)[0];
    if (f->cache && root->op == AND) query = strengthen(ctx, f, root, variables);
    if (query && f->cache && choices && symbolic_order)
        query = interval_lemma(ctx, f, query, variables);
    if (query && f->cache && products && root->op == AND)
        query = column_lemma(ctx, f, query, variables);
    if (!query) goto failed;
    if (query != -1 && top_test && f->reduce_words && shift_conflict(ctx, f, ranges))
        query = -1;
    if (query && query != -1 && f->cache && choices && arithmetic >= 2 &&
        !f->aliases && !f->reduce_words && count <= 4096 && variables <= 65536 &&
        bits <= 65536 && control_conflict(ctx, f, root, bits)) query = -1;
    if (ctx->stopped) return false;
    /* A folded comparison can leave the last input absent from every
       clause. Introduce its ID so BSAT supplies a value for source replay. */
    if (f->cache && f->variables > 1 &&
        !clause(f, f->variables, -f->variables, 0)) goto failed;
    if (!clause(f, query, 0, 0)) goto failed;
    /* Release lowering scratch before importing the clauses into SAT. */
    free(f->aliases);
    f->aliases = NULL;
    free(f->cache);
    f->cache = NULL;
    return true;
failed:
    free(links);
    bl_fail(ctx, "CNF allocation or representation limit");
    return false;
}

bool bl_lower(bl_context *ctx, bl_expr root, bl_cnf *f) {
    return lower(ctx, root, f, NULL);
}

bool bl_dimacs(bl_context *ctx, bl_expr root, FILE *out) {
    int *original = NULL;
    bl_cnf f = {0};
    if (!out) bl_fail(ctx, "missing output stream");
    if (!lower(ctx, root, &f, &original)) {
        free(original);
        bl_release(&f);
        return false;
    }
    for (size_t i = 0; i <= root->id; ++i) {
        bl_expr t = ctx->terms[i];
        if (t->op != VAR || !f.slots[i].used) continue;
        /* Quote arbitrary symbol bytes so they cannot introduce clauses. */
        int first = original && original[i] ? original[i] : wires(&f, t)[0];
        fprintf(out, "c bits %d %u ", first, bit_count(t));
        for (const unsigned char *p = (const unsigned char *)t->name; *p; ++p) {
            if (*p >= 33 && *p <= 126 && *p != '%') fputc(*p, out);
            else fprintf(out, "%%%02X", (unsigned)*p);
        }
        fputc('\n', out);
    }
    free(original);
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
