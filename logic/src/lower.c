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
    return t && (!f->reduce_words || f->slots[t->id].needed)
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
    /* Preserve source order for two symbolic operands. Reordering rows
       changes propagation even for mathematically identical products. */
    if (t->a->op == CONSTANT) {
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

static bool identity(bl_expr a, bl_expr b, const definition *defs) {
    a = resolve(defs, a);
    b = resolve(defs, b);
    if (same_operands(a, b, defs)) return true;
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

enum { ASSERTED = 1, SPARSE = 2, NONZERO = 4, SHARED = 8, SINGLE = SPARSE | NONZERO };

static bool literal_word(bl_expr t, uint64_t value) {
    if (t->op != CONSTANT || !t->width || digits(&t->number)[0] != value) return false;
    for (size_t i = 1; i < limbs(t->width); ++i)
        if (digits(&t->number)[i]) return false;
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

/* A small counter can occupy a very wide word. Addition modulo the
   width never exceeds the mathematical sum. Saturate instead of wrapping
   the bound itself, and take the larger bound across both ITE branches. */
static uint32_t upper_bound(bl_cnf *f, bl_expr t) {
    if (t->op == CONSTANT && digits(&t->number)[0] < UINT32_MAX &&
        literal_word(t, digits(&t->number)[0])) return (uint32_t)digits(&t->number)[0];
    if (t->op == ADD) {
        uint32_t a = f->slots[t->a->id].upper, b = f->slots[t->b->id].upper;
        if (a < UINT32_MAX - b) return a + b;
    }
    if (t->op == ITE) {
        uint32_t a = f->slots[t->b->id].upper, b = f->slots[t->c->id].upper;
        return a > b ? a : b;
    }
    return UINT32_MAX;
}

/* If an inner choice has the same fallback as its sole parent,
   combine the tests once instead of selecting every bit twice. */
static bl_expr selected(bl_cnf *f, bl_expr t, int *control) {
    bl_expr branch = t->b;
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

static bool encode(bl_cnf *f, bl_expr t) {
    int *out = wires(f, t);
    const int *a = wires(f, t->a), *b = wires(f, t->b), *c = wires(f, t->c);
    unsigned n = bit_count(t);
    if (f->reduce_words && t->width) {
        uint32_t bound = f->slots[t->id].upper;
        if (bound < UINT32_MAX && (t->op == ADD || t->op == ITE)) {
            unsigned k = 0;
            for (; bound; bound >>= 1) ++k;
            while (n > k) out[--n] = -1;
        }
    }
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
        for (unsigned i = 0; i < n; ++i)
            out[i] = conjunction(f, canonical(f, a[i]), canonical(f, b[i]));
        break;
    case BVOR:
        if (f->aliases && masked_choice(f, t, out)) break;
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
        if (f->reduce_words && t->width) {
            int control = a[0];
            b = wires(f, selected(f, t, &control));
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
        /* Subtraction uses a + ~b + 1 with the same carry circuit. */
        int carry = t->op == SUB ? 1 : -1;
        for (unsigned i = 0; i < n; ++i) {
            int right = t->op == SUB ? -b[i] : b[i];
            int different = parity(f, a[i], right);
            out[i] = parity(f, different, carry);
            /* Equal inputs determine the carry. Different inputs pass it
               through. Discard the last carry for modular addition. */
            if (i + 1 < n)
                carry = f->direct_carry ? majority(f, a[i], right, carry) : choose(f, different, carry, a[i]);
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

/* x & (x-1) clears the lowest set bit. Equality to zero allows x=0,
   so track nonzero separately. Only mine facts from asserted conjuncts. */
static bool one_hot_conflict(bl_context *ctx, bl_cnf *f, bl_expr root) {
    bl_expr different[64];
    size_t count = 0;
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
        } else if (negated) slots[x->id].facts |= NONZERO;
        else if (x->op == BVAND) {
            bl_expr sub = x->a->op == SUB && x->a->a == x->b ? x->a : x->b;
            bl_expr word = sub == x->a ? x->b : x->a;
            if (sub->op == SUB && sub->a == word && literal_word(sub->b, 1))
                slots[word->id].facts |= SPARSE;
        }
    }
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

/* Keep definitions of all gates unconditional. If root implies a
   comparison E, ask for root AND E. Only this last literal is asserted
   (or assumed in an incremental solve). Never replace the gate for E:
   it may be shared with a premise or used later without that premise. */
static int strengthen(bl_context *ctx, bl_cnf *f, bl_expr root, uint64_t bound) {
    definition defs[DEFINITION_SLOTS] = {0};
    bool found = false;
    for (size_t i = root->id + 1; i-- > 0;) {
        if (!(f->slots[i].facts & ASSERTED)) continue;
        bl_expr t = ctx->terms[i];
        if (t->op == EQ) {
            bl_expr x = t->a, y = t->b;
            if (y->op == VAR) { x = t->b; y = t->a; }
            if (x->op == VAR && (y->op == MUL || y->op == ADD)) {
                defs[x->id % DEFINITION_SLOTS] = (definition){x, y};
                found = true;
            }
        }
    }
    if (one_hot_conflict(ctx, f, root)) return -1;
    int query = wires(f, root)[0];
    if (!found) return query;
    /* Spend only wires already saved by simplification. */
    for (size_t i = 0; i <= root->id && (uint64_t)f->variables < bound; ++i) {
        if (!f->slots[i].used || (f->slots[i].facts & ASSERTED)) continue;
        bl_expr t = ctx->terms[i];
        if (t->op != EQ || !t->a->width || wires(f, t)[0] == 1) continue;
        if (identity(t->a, t->b, defs)) {
            query = conjunction(f, query, wires(f, t)[0]);
            if (!query || query == -1) break;
        }
    }
    return query;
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
    f->slots[root->id].facts = ASSERTED;
    bool slices = false, masks = false, choices = false;
    bool compares = false, symbolic_order = false;
    uint64_t reserve = 0, carries = 0;
    size_t bits = 0;
    uint64_t variables = 1;
    for (size_t i = count; i-- > 0;) {
        if (!f->slots[i].used) continue;
        bl_expr t = ctx->terms[i];
        if (t->op == ITE) choices = true;
        if (t->op == ADD || t->op == SUB) carries += t->width - 1;
        if (t->op == BVOR && t->a->op == BVAND && t->b->op == BVAND) masks = true;
        /* Padded comparison needs at most four gates per padded bit.
           An arithmetic shift also shifts the complemented input. */
        if (t->op == ULT || t->op == SLT) {
            compares = true;
            if (t->a->op != CONSTANT && t->b->op != CONSTANT) symbolic_order = true;
            reserve += 8ull * t->a->width + 2;
        }
        if ((t->op == SHL || t->op == LSHR || t->op == ASHR) && t->b->op != CONSTANT) {
            reserve += 8ull * t->width;
            if (t->op == ASHR) reserve += (uint64_t)t->width * (shift_stages(t->width) + 2);
        }
        if (f->slots[i].facts & ASSERTED) {
            if (t->op == AND) {
                f->slots[t->a->id].facts |= ASSERTED;
                f->slots[t->b->id].facts |= ASSERTED;
            } else if (t->op == EQ && (t->a->op == EXTRACT || t->b->op == EXTRACT)) {
                slices = true;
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
        enum { SMALL_CACHE = 65536, SLICE_LIMIT = 2097152 };
        size_t n = 16;
        if (reserve && slices && masks && !ctx->limits.variables &&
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
        f->mask = n - 1;
        /* A full carry can cost six clauses instead of four when the
           sum already needs the input parity. Bound that overhead and
           preserve the selector circuit for fixed-bound comparisons. */
        f->direct_carry = (!compares || symbolic_order) && carries <= SMALL_CACHE;
        f->fits_cache = (choices || (carries && f->direct_carry)) && !f->aliases && variables <= SMALL_CACHE;
    }
    if (f->reduce_words) {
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
    f->variables = 1; /* A shared true wire, with -1 representing false. */
    if (!clause(f, 1, 0, 0)) goto failed;
    for (size_t i = 0; i < count; ++i) {
        if (!f->slots[i].used) continue;
        if (cancelled(ctx)) return false;
        if (f->reduce_words) {
            if (ctx->terms[i]->width) f->slots[i].upper = upper_bound(f, ctx->terms[i]);
            if (!f->slots[i].needed) continue;
        }
        if (!encode(f, ctx->terms[i])) goto failed;
        /* Encode the premise before using it. A query satisfying all
           asserted equalities therefore satisfies each substitution by
           induction on term order. No alias survives a second lowering. */
        if (f->aliases && (f->slots[i].facts & ASSERTED) && ctx->terms[i]->op == EQ)
            join_bits(f, ctx->terms[i]);
    }
    if ((uint64_t)f->variables > variables || (!f->cache && (uint64_t)f->variables != variables)) {
        bl_fail(ctx, "unexpected SAT variable count");
        return false;
    }
    int query = wires(f, root)[0];
    if (f->cache && root->op == AND) query = strengthen(ctx, f, root, variables);
    if (!query) goto failed;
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
