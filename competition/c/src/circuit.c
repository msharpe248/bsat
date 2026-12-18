/* Exact bit-parallel refutation for topologically numbered circuits.
 * Group short clauses by greatest variable. At each output, the group must
 * define at most one value for every assignment of its earlier inputs.
 * A missing value rules out the corresponding input pattern. Enumerating all
 * free inputs therefore covers every possible model of the original CNF. */
#include "../include/solver.h"
#include <stdlib.h>
#include <string.h>

enum { MAX_INPUTS = 32, MAX_GATES = 4096, WORDS = 32, MAX_EXTRA = 256 };
typedef uint64_t Bits[WORDS];
typedef struct {
    Var src[3];
    unsigned char allow[2];
    unsigned char index;
} Gate;

typedef struct {
    Gate gate[MAX_GATES+1];
    unsigned inputs;
    unsigned extra;
    size_t offset[MAX_EXTRA];
} Circuit;

static bool compile_gates(Solver *s, Circuit *c) {
    static const unsigned mask[3] = {0xaa, 0xcc, 0xf0};
    for (Var v=1; v<=s->num_vars; ++v)
        c->gate[v].allow[0] = c->gate[v].allow[1] = 255;
    unsigned extra_work = 0;
    for (size_t i=0; i<s->input_size; ) {
        size_t first = i;
        Var v = 0;
        while (s->input[i]) {
            Var u = var(s->input[i++]);
            if (u > s->num_vars) return false;
            if (v < u) v = u;
        }
        size_t end = i++;
        if (!v) return false;
        if (end-first > 4) {
            extra_work += (unsigned)(end-first);
            if (extra_work > MAX_EXTRA) return false;
            c->offset[c->extra++] = first;
            continue;
        }
        Gate *g = &c->gate[v];
        /* Track assignments falsifying every non-output literal. */
        unsigned bad = 255, out = 3;
        for (size_t j=first; j<end; ++j) {
            Lit lit = s->input[j];
            Var u = var(lit);
            if (u==v) {
                out &= 1u << sign(lit);
                continue;
            }
            unsigned k = 0;
            while (k<3 && g->src[k] && g->src[k]!=u) ++k;
            if (k==3) return false;
            g->src[k] = u;
            bad &= sign(lit) ? mask[k] : ~mask[k];
        }
        for (unsigned b=0; b<2; ++b)
            if (out & (1u<<b)) g->allow[b] &= ~bad;
    }
    for (Var v=1; v<=s->num_vars; ++v) {
        Gate *g = &c->gate[v];
        if (!(g->allow[0] & g->allow[1])) continue;
        if (g->allow[0]!=255 || g->allow[1]!=255 || c->inputs==MAX_INPUTS)
            return false;
        g->index = c->inputs++;
    }
    return true;
}

/* The three source bits select an entry in an eight-bit truth table.
 * Apply the same selection independently to all 64 lanes. */
static inline uint64_t select_bits(uint64_t s, uint64_t lo, uint64_t hi) {
    return (~s & lo) | (s & hi);
}

static inline uint64_t pair(unsigned t, uint64_t a) {
    return select_bits(a, 0ull - (t & 1), 0ull - ((t >> 1) & 1));
}

static inline uint64_t lut(unsigned t, uint64_t a, uint64_t b, uint64_t c) {
    return select_bits(c, select_bits(b, pair(t, a), pair(t >> 2, a)),
                          select_bits(b, pair(t >> 4, a), pair(t >> 6, a)));
}

static void evaluate(uint64_t *restrict dst, const Bits *values, const Gate *g) {
    const uint64_t *a = values[g->src[0]], *b = values[g->src[1]], *c = values[g->src[2]];
#define SET(expr) do { for (unsigned j=0; j<WORDS; ++j) dst[j] = (expr); } while (0)
    switch (g->allow[1]) {
        case 0x11: SET(~(a[j]|b[j])); break;
        case 0x22: SET(a[j]&~b[j]); break;
        case 0x44: SET(~a[j]&b[j]); break;
        case 0x88: SET(a[j]&b[j]); break;
        case 0x66: SET(a[j]^b[j]); break;
        case 0x99: SET(~(a[j]^b[j])); break;
        default: SET(lut(g->allow[1],a[j],b[j],c[j])); break;
    }
#undef SET
}

static uint64_t input_word(unsigned bit, uint64_t word) {
    static const uint64_t low[6] = {
        UINT64_C(0xaaaaaaaaaaaaaaaa), UINT64_C(0xcccccccccccccccc),
        UINT64_C(0xf0f0f0f0f0f0f0f0), UINT64_C(0xff00ff00ff00ff00),
        UINT64_C(0xffff0000ffff0000), UINT64_C(0xffffffff00000000)
    };
    return bit<6 ? low[bit] : 0ull-((word>>(bit-6))&1);
}

static bool refute(Solver *s, const Circuit *c, Bits *values) {
    uint64_t limit = UINT64_C(1)<<c->inputs;
    for (uint64_t base=0; base<limit; base+=64*WORDS) {
        if (!(base & (64*WORDS*16-1)) && solver_budget_exhausted_now(s)) return false;
        Bits live;
        memset(live, 255, sizeof live);
        for (Var v=1; v<=s->num_vars; ++v) {
            const Gate *g = &c->gate[v];
            if (g->allow[0] & g->allow[1]) {
                for (unsigned j=0; j<WORDS; ++j)
                    values[v][j] = input_word(g->index, base/64+j);
                continue;
            }
            evaluate(values[v], (const Bits *)values, g);
            unsigned valid = g->allow[0] | g->allow[1];
            if (valid!=255) {
                for (unsigned j=0; j<WORDS; ++j)
                    live[j] &= lut(valid, values[g->src[0]][j], values[g->src[1]][j],
                                   values[g->src[2]][j]);
            }
        }
        for (unsigned i=0; i<c->extra; ++i) {
            Bits sat = {0};
            for (size_t k=c->offset[i]; s->input[k]; ++k) {
                Lit l = s->input[k];
                for (unsigned j=0; j<WORDS; ++j)
                    sat[j] |= values[var(l)][j] ^ (0ull-sign(l));
            }
            for (unsigned j=0; j<WORDS; ++j) live[j] &= sat[j];
        }
        for (unsigned j=0; j<WORDS; ++j) if (live[j]) return false;
    }
    return true;
}

bool solver_circuit_conflict(Solver *s) {
    if (!s->num_vars || s->num_vars > MAX_GATES || s->input_size>100000 ||
        !s->input_size || s->proof_file || s->proof_journal || s->lrat) return false;
    Circuit *c = calloc(1, sizeof *c);
    if (!c) { s->error=true; return false; }
    bool conflict = false;
    if (compile_gates(s, c)) {
        Bits *values = calloc(s->num_vars+1, sizeof *values);
        if (!values) s->error=true;
        else {
            conflict=refute(s,c,values);
            free(values);
        }
    }
    free(c);
    return conflict;
}
