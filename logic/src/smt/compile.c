#include "session.h"
#include <stdlib.h>
#include <limits.h>

bool numeral(session *s, token *at, const char *text, uint64_t *value) {
    if (at->kind != ATOM || !*text || (text[0] == '0' && text[1]))
        return fail(s, at, "syntax", "expected a decimal numeral without leading zeros");
    uint64_t n = 0;
    for (const char *p = text; *p; ++p) {
        if (*p < '0' || *p > '9') return fail(s, at, "syntax", "invalid decimal numeral");
        if (!value) continue; /* Syntax only, no machine-width limit. */
        unsigned d = (unsigned)(*p - '0');
        if (n > (UINT64_MAX - d) / 10) return fail(s, at, "unsupported", "numeral exceeds 64 bits");
        n = n * 10 + d;
    }
    if (value) *value = n;
    return true;
}

static bool width_of(session *s, token *t, unsigned *width) {
    uint64_t n;
    if (s->boolean_only) return fail(s, t, "logic", "bit-vectors outside selected logic");
    if (!numeral(s, t, t->text, &n)) return false;
    if (!n) return fail(s, t, "sort", "zero-width bit-vector");
    if (n > UINT_MAX) return fail(s, t, "unsupported", "width exceeds unsigned range");
    *width = (unsigned)n;
    return true;
}

bool parse_sort(session *s, token *t, unsigned *width) {
    if (symbol_is(t, "Bool")) { *width = 0; return true; }
    if (t->kind == OPEN && t->arity == 3 && is(t+1, "_") && symbol_is(t+2, "BitVec"))
        return width_of(s, t+3, width);
    return fail(s, t, "unsupported", "expected Bool or (_ BitVec width)");
}

static bool constructed(session *s, token *t, bl_expr result) {
    if (!result) return fail(s, t, "construction", bl_error(s->ctx));
    t->term = result;
    return true;
}

/* Parse decimal with multiply-by-ten and add. Two 32-bit halves keep
   each multiplication exact without requiring a 128-bit C extension. */
static bool decimal_words(uint64_t *words, unsigned width, const char *text) {
    size_t used = 1;
    for (const char *p = text; *p; ++p) {
        uint64_t carry = (unsigned)(*p - '0');
        for (size_t i = 0; i < used; ++i) {
            uint64_t lo = (words[i] & UINT32_MAX) * 10 + carry;
            uint64_t hi = (words[i] >> 32) * 10 + (lo >> 32);
            words[i] = (hi << 32) | (lo & UINT32_MAX);
            carry = hi >> 32;
        }
        if (carry) {
            if (used == limbs(width)) return false;
            words[used++] = carry;
        }
    }
    return words[limbs(width) - 1] <= high_mask(width);
}

static bool indexed(session *s, token *t) {
    token *name = t + 2;
    if (t->arity != 3 || name->kind != ATOM || strncmp(name->text, "bv", 2))
        return fail(s, t, "unsupported", "expected (_ bvN width)");
    unsigned w;
    if (!width_of(s, t+3, &w)) return false;
    const char *text = name->text + 2;
    if (!*text || (text[0] == '0' && text[1]) || text[strspn(text, "0123456789")])
        return fail(s, name, "syntax", "invalid bit-vector numeral");
    uint64_t *words = calloc(limbs(w), sizeof(*words));
    if (!words) return fail(s, name, "resource", "cannot allocate bit-vector numeral");
    bool fits = decimal_words(words, w, text);
    bl_expr result = fits ? bl_bv_words(s->ctx, w, words, limbs(w)) : NULL;
    free(words);
    if (!fits) return fail(s, name, "sort", "constant does not fit its width");
    return constructed(s, t, result);
}

static bool literal(session *s, token *t) {
    if (s->boolean_only) return fail(s, t, "logic", "bit-vectors outside selected logic");
    const char *p = t->text + 1;
    if ((*p != 'b' && *p != 'x') || !p[1]) return fail(s, t, "syntax", "invalid bit-vector literal");
    unsigned step = *p++ == 'b' ? 1 : 4;
    size_t length = strlen(p);
    if (length > UINT_MAX / step) return fail(s, t, "unsupported", "literal width exceeds unsigned range");
    unsigned w = (unsigned)length * step;
    uint64_t *words = calloc(limbs(w), sizeof(*words));
    if (!words) return fail(s, t, "resource", "cannot allocate literal");
    for (size_t i = length; i-- > 0;) {
        char ch = p[i];
        unsigned d;
        if (ch >= '0' && ch <= '9') d = (unsigned)(ch - '0');
        else if (ch >= 'a' && ch <= 'f') d = (unsigned)(ch - 'a') + 10;
        else if (ch >= 'A' && ch <= 'F') d = (unsigned)(ch - 'A') + 10;
        else d = 16;
        if (d >= (1u << step)) {
            free(words);
            return fail(s, t, "syntax", "invalid bit-vector digit");
        }
        size_t bit = (length - i - 1) * step;
        words[bit / 64] |= (uint64_t)d << (bit % 64);
    }
    bl_expr result = bl_bv_words(s->ctx, w, words, limbs(w));
    free(words);
    return constructed(s, t, result);
}

static bool leaf(session *s, token *t) {
    if (t->kind == STRING) return fail(s, t, "unsupported", "string term");
    if (t->kind == ATOM && *t->text == '#') return literal(s, t);
    if (!strcmp(t->text, "true") || !strcmp(t->text, "false"))
        return constructed(s, t, bl_bool(s->ctx, *t->text == 't'));
    t->term = resolve_name(s, t);
    return t->term != NULL;
}

typedef enum {
    OP_NOT, OP_BOOL, OP_IMPLIES, OP_EQ, OP_DISTINCT, OP_ITE,
    OP_WORD, OP_BVNOT, OP_NEG, OP_NEGO, OP_COMPLEMENT, OP_COMP, OP_CONCAT,
    OP_BVITE, OP_REDUCE
} operation;

typedef struct {
    const char *name;
    operation op;
    size_t exact; /* Zero for applications taking at least two operands. */
    bl_expr (*combine)(bl_context *, bl_expr, bl_expr);
} builtin;

/* One vocabulary for both name resolution and compilation. Binary
   constructors can also implement left-associative n-ary applications. */
static const builtin *lookup(const char *name) {
    static const builtin ops[] = {
        {"not", OP_NOT, 1, NULL}, {"and", OP_BOOL, 0, bl_and},
        {"or", OP_BOOL, 0, bl_or}, {"xor", OP_BOOL, 0, bl_xor},
        {"=>", OP_IMPLIES, 0, NULL}, {"=", OP_EQ, 0, NULL},
        {"distinct", OP_DISTINCT, 0, NULL}, {"ite", OP_ITE, 3, NULL},
        {"bvadd", OP_WORD, 0, bl_bvadd}, {"bvsub", OP_WORD, 2, bl_bvsub},
        {"bvmul", OP_WORD, 0, bl_bvmul}, {"bvnego", OP_NEGO, 1, NULL},
        {"bvudiv", OP_WORD, 2, bl_bvudiv}, {"bvurem", OP_WORD, 2, bl_bvurem},
        {"bvsdiv", OP_WORD, 2, bl_bvsdiv}, {"bvsrem", OP_WORD, 2, bl_bvsrem},
        {"bvsmod", OP_WORD, 2, bl_bvsmod},
        {"bvuaddo", OP_WORD, 2, bl_bvuaddo}, {"bvsaddo", OP_WORD, 2, bl_bvsaddo},
        {"bvusubo", OP_WORD, 2, bl_bvusubo}, {"bvssubo", OP_WORD, 2, bl_bvssubo},
        {"bvumulo", OP_WORD, 2, bl_bvumulo}, {"bvsmulo", OP_WORD, 2, bl_bvsmulo},
        {"bvsdivo", OP_WORD, 2, bl_bvsdivo},
        {"bvneg", OP_NEG, 1, NULL}, {"bvnot", OP_BVNOT, 1, NULL},
        {"bvult", OP_WORD, 2, bl_bvult}, {"bvule", OP_WORD, 2, bl_bvule},
        {"bvugt", OP_WORD, 2, bl_bvugt}, {"bvuge", OP_WORD, 2, bl_bvuge},
        {"bvslt", OP_WORD, 2, bl_bvslt}, {"bvsle", OP_WORD, 2, bl_bvsle},
        {"bvsgt", OP_WORD, 2, bl_bvsgt}, {"bvsge", OP_WORD, 2, bl_bvsge},
        {"bvshl", OP_WORD, 2, bl_bvshl}, {"bvlshr", OP_WORD, 2, bl_bvlshr},
        {"bvashr", OP_WORD, 2, bl_bvashr},
        {"bvand", OP_WORD, 0, bl_bvand}, {"bvor", OP_WORD, 0, bl_bvor},
        {"bvxor", OP_WORD, 0, bl_bvxor}, {"bvnand", OP_COMPLEMENT, 2, bl_bvand},
        {"bvnor", OP_COMPLEMENT, 2, bl_bvor}, {"bvxnor", OP_COMPLEMENT, 2, bl_bvxor},
        {"bvcomp", OP_COMP, 2, NULL}, {"concat", OP_CONCAT, 0, NULL},
        {"bvite", OP_BVITE, 3, NULL}, {"bvredand", OP_REDUCE, 1, NULL},
        {"bvredor", OP_REDUCE, 1, NULL}, {"bvredxor", OP_REDUCE, 1, NULL}
    };
    for (size_t i = 0; i < sizeof ops / sizeof *ops; ++i)
        if (!strcmp(name, ops[i].name)) return &ops[i];
    return NULL;
}

bool builtin_name(const char *name) {
    return !strcmp(name, "true") || !strcmp(name, "false") || lookup(name);
}

static bool call(session *s, token *t, token *head) {
    binding *b = find_function(s, head);
    if (!b) return false;
    if (t->arity - 1 != b->arity) return fail(s, head, "arity", "wrong number of arguments");
    if (b->signature) return theory_call(s, t, b);
    bl_expr *args = calloc(b->arity, sizeof(*args));
    if (!args) return fail(s, head, "resource", "cannot allocate argument list");
    token *arg = after(t + 1);
    for (size_t i = 0; i < b->arity; ++i, arg = after(arg)) {
        args[i] = arg->term;
        if (special_term(s, args[i]) || s->ctx->terms[b->first + i]->width != args[i]->width) {
            free(args);
            return fail(s, arg, "sort", "function argument has wrong sort");
        }
    }
    bl_expr result = bl_instantiate(s->ctx, b->term, b->first, b->arity, args);
    free(args);
    return constructed(s, t, result);
}

static bool apply_indexed(session *s, token *t, token *head) {
    if (head->arity < 3 || !is(head+1, "_"))
        return fail(s, head, "unsupported", "unknown indexed operator");
    if (t->arity != 2) return fail(s, head, "arity", "indexed operator needs one word");
    token *op = head + 2;
    if (op->kind != ATOM) return fail(s, op, "syntax", "expected indexed operator");
    token *index = op + 1;
    bl_expr a = after(t + 1)->term;
    if (!a->width || special_term(s, a)) return fail(s, head, "sort", "indexed operator requires a word");
    if (is(op, "extract")) {
        if (head->arity != 4) return fail(s, op, "arity", "extract needs high and low indices");
        uint64_t high, low;
        token *lo = after(index);
        if (!numeral(s, index, index->text, &high) || !numeral(s, lo, lo->text, &low)) return false;
        if (low > high || high >= a->width) return fail(s, head, "sort", "invalid extraction bounds");
        return constructed(s, t, bl_extract(s->ctx, a, (unsigned)high, (unsigned)low));
    }
    if (head->arity != 3) return fail(s, op, "arity", "expected a single index");
    if (is(op, "rotate_left") || is(op, "rotate_right")) {
        /* Reduce decimal digits as they arrive, even for indices beyond uint64_t. */
        if (index->kind != ATOM || (index->text[0] == '0' && index->text[1]))
            return fail(s, index, "syntax", "expected a rotation distance");
        uint64_t distance = 0;
        for (const char *p = index->text; *p; ++p) {
            if (*p < '0' || *p > '9') return fail(s, index, "syntax", "invalid rotation distance");
            distance = (distance * 10 + (unsigned)(*p - '0')) % a->width;
        }
        return constructed(s, t, is(op, "rotate_left")
            ? bl_rotate_left(s->ctx, a, (unsigned)distance)
            : bl_rotate_right(s->ctx, a, (unsigned)distance));
    }
    uint64_t amount;
    if (!numeral(s, index, index->text, &amount)) return false;
    if (is(op, "repeat")) {
        if (!amount) return fail(s, index, "sort", "repeat needs a positive count");
        if (amount > UINT_MAX / a->width) return fail(s, index, "unsupported", "repeat width overflow");
        return constructed(s, t, bl_repeat(s->ctx, a, (unsigned)amount));
    }
    if (is(op, "zero_extend") || is(op, "sign_extend")) {
        if (amount > UINT_MAX - a->width) return fail(s, index, "unsupported", "extension width overflow");
        return constructed(s, t, is(op, "zero_extend")
            ? bl_zero_extend(s->ctx, a, (unsigned)amount)
            : bl_sign_extend(s->ctx, a, (unsigned)amount));
    }
    return fail(s, op, "unsupported", "unknown indexed operator");
}

static bool apply(session *s, token *t, token *head) {
    token *first = after(t + 1), *stop = end_of(t);
    if (head->kind == OPEN) return apply_indexed(s, t, head);
    if (head->kind == STRING) return fail(s, head, "syntax", "expected operator");
    if (s->arrays && (!strcmp(head->text, "store") || !strcmp(head->text, "select")))
        return theory_apply(s, t, head);
    const builtin *entry = lookup(head->text);
    if (!entry) return call(s, t, head);
    size_t n = t->arity - 1;
    if (entry->exact ? n != entry->exact : n < 2)
        return fail(s, head, "arity", "wrong operand count");
    operation op = entry->op;
    if (s->extra) {
        for (token *a = first; a < stop; a = after(a))
            if (special_term(s, a->term)) return theory_apply(s, t, head);
    }
    unsigned w = first->term->width;
    if (op == OP_ITE || op == OP_BVITE) {
        token *yes = after(first), *no = after(yes);
        bl_expr condition = first->term;
        if (op == OP_BVITE) {
            if (w != 1 || !yes->term->width) return fail(s, first, "sort", "expected one-bit condition and word branches");
            condition = bl_eq(s->ctx, condition, bl_bv(s->ctx, 1, 1));
        } else if (w) return fail(s, first, "sort", "ite condition must be Bool");
        if (yes->term->width != no->term->width) return fail(s, no, "sort", "ite branches differ");
        return constructed(s, t, bl_ite(s->ctx, condition, yes->term, no->term));
    }
    bl_context *c = s->ctx;
    if (op == OP_CONCAT) {
        bl_expr result = first->term;
        for (token *p = after(first); p < stop; p = after(p)) {
            if (!w || !p->term->width) return fail(s, head, "sort", "concat requires words");
            if (w > UINT_MAX - p->term->width) return fail(s, head, "unsupported", "concat width overflow");
            w += p->term->width;
            result = bl_concat(c, result, p->term);
            if (!result) return constructed(s, t, NULL);
        }
        return constructed(s, t, result);
    }
    if (op == OP_REDUCE) {
        if (!w) return fail(s, first, "sort", "reduction requires a word");
        if (!strcmp(head->text, "bvredxor")) {
            /* Fold by halves. The extra high bit is carried through for odd widths. */
            bl_expr result = first->term;
            while (w > 1 && result) {
                unsigned k = w / 2;
                bl_expr low = bl_extract(c, result, k-1, 0);
                bl_expr high = bl_extract(c, result, w-1, k);
                if (w % 2) low = bl_zero_extend(c, low, 1);
                result = bl_bvxor(c, low, high);
                w -= k;
            }
            return constructed(s, t, result);
        }
        bl_expr zero = bl_bv(c, w, 0);
        bl_expr bit = !strcmp(head->text, "bvredand") ? bl_eq(c, first->term, bl_bvnot(c, zero))
                                                     : bl_not(c, bl_eq(c, first->term, zero));
        return constructed(s, t, bl_ite(c, bit, bl_bv(c, 1, 1), bl_bv(c, 1, 0)));
    }
    bool words = op == OP_WORD || op == OP_NEG || op == OP_NEGO || op == OP_BVNOT ||
                 op == OP_COMPLEMENT || op == OP_COMP;
    if (words && !w)
        return fail(s, first, "sort", "expected bit-vector operands");
    if (w && op != OP_EQ && op != OP_DISTINCT && !words)
        return fail(s, first, "sort", "expected Boolean operands");
    for (token *a = after(first); a < stop; a = after(a))
        if (a->term->width != w) return fail(s, a, "sort", "operand sorts differ");

    bl_expr result = first->term;
    if (op == OP_NOT) result = bl_not(c, result);
    else if (op == OP_BVNOT) result = bl_bvnot(c, result);
    else if (op == OP_NEG) result = bl_bvneg(c, result);
    else if (op == OP_NEGO) result = bl_bvnego(c, result);
    else if (op == OP_COMP) {
        bl_expr equal = bl_eq(c, result, after(first)->term);
        result = bl_ite(c, equal, bl_bv(c, 1, 1), bl_bv(c, 1, 0));
    } else if (op == OP_IMPLIES) {
        /* Implication associates to the right. */
        token *p = before(stop);
        result = p->term;
        while (p != first && result) {
            p = before(p);
            result = bl_implies(c, p->term, result);
        }
    } else if (op == OP_EQ || op == OP_DISTINCT) {
        /* Equality chains adjacent terms. Distinct compares every pair. */
        unsigned bits = w ? w : 1;
        if (op == OP_DISTINCT && bits < 64 && n > (UINT64_C(1) << bits))
            return constructed(s, t, bl_bool(c, false));
        result = NULL;
        for (token *a = first; after(a) < stop; a = after(a)) {
            for (token *b = after(a); b < stop; b = after(b)) {
                bl_expr pair = bl_eq(c, a->term, b->term);
                if (op == OP_DISTINCT) pair = bl_not(c, pair);
                result = result ? bl_and(c, result, pair) : pair;
                if (!result) return constructed(s, t, NULL);
                if (op == OP_EQ) break;
            }
        }
    } else {
        for (token *p = after(first); p < stop && result; p = after(p))
            result = entry->combine(c, result, p->term);
        if (op == OP_COMPLEMENT) result = bl_bvnot(c, result);
    }
    return constructed(s, t, result);
}

/* (as id sort) selects a result sort. It never coerces between sorts. */
static bool qualified(session *s, token *t, token *q) {
    if (q->arity != 3) return fail(s, q, "arity", "expected (as identifier sort)");
    token *id = q + 2;
    smt_sort type;
    if (!parse_type(s, after(id), &type)) return false;
    if (id->kind == ATOM && *id->text == '#')
        return fail(s, id, "syntax", "expected identifier");
    if (t == q) {
        if (id->kind == OPEN) {
            if (!is(id+1, "_")) return fail(s, id, "syntax", "expected indexed identifier");
            if (!indexed(s, id)) return false;
        } else if (!leaf(s, id)) return false;
        t->term = id->term;
    } else if (type.index && is(id, "const")) {
        return constant_array(s, t, type);
    } else if (!apply(s, t, id)) return false;
    return type_matches(s, t->term, type) || fail(s, q, "sort", "qualified result sort differs");
}

/* An explicit stack supports deep input. For a let, evaluate every RHS
   in the old environment before installing any bindings for the body. */
typedef struct {
    token *expr, *next;
    size_t mark;
    bool local, named;
} frame;

static bool walk(session *s, token *root, frame *stack, term_mode mode) {
    size_t depth = 1;
    stack[0] = (frame){.expr = root};
    while (depth) {
        frame *f = &stack[depth - 1];
        token *t = f->expr;
        if (t->kind != OPEN) {
            if (!leaf(s, t)) return false;
            --depth;
            continue;
        }
        if (!f->next) {
            if (!t->arity) return fail(s, t, "syntax", "empty term");
            if (is(t+1, "as")) {
                if (!qualified(s, t, t)) return false;
                --depth;
                continue;
            }
            if (is(t+1, "_")) {
                if (!indexed(s, t)) return false;
                --depth;
                continue;
            }
            f->named = is(t+1, "!");
            if (f->named) {
                if (mode == REUSE_LABELS) {
                    /* The outer annotation was compiled before the temporary
                       part of this command. Use its term even under shadowing. */
                    if (!t->term) return fail(s, t, "state", "missing compiled label");
                    --depth;
                    continue;
                }
                if (t->arity != 4 || !is(after(t+2), ":named"))
                    return fail(s, t, "unsupported", "expected (! term :named symbol)");
                /* Only installed bindings count. A simultaneous let's
                   right-hand sides still use the outer environment. */
                f->mark = s->label_limit;
                if (mode == CLOSED_LABELS) s->label_limit = s->locals.count;
            }
            f->local = is(t+1, "let");
            if (f->local && (t->arity != 3 || (t+2)->kind != OPEN || !(t+2)->arity))
                return fail(s, t, "syntax", "expected (let ((name term) ...) body)");
            f->next = f->local ? t + 3 : after(t + 1);
        }
        token *arg = f->next;
        if (f->named && arg != t+2) {
            s->label_limit = f->mark;
            t->term = (t+2)->term;
            /* Publish in left-to-right postorder. An active let can
               shadow this name but cannot remove it when it exits. */
            if (!bind_name(s, arg + 1, t->term, false)) return false;
            s->globals.names[s->globals.count - 1].boolean_label = !t->term->width;
            --depth;
            continue;
        }
        if (f->local) {
            token *bindings = t + 2, *body = after(bindings);
            if (arg == end_of(bindings)) {
                f->mark = s->locals.count;
                for (token *b = bindings + 1; b < arg; b = after(b))
                    if (!bind_local(s, b+1, (b+2)->term, f->mark)) return false;
                arg = body;
            } else if (arg == end_of(t)) {
                restore_names(&s->locals, f->mark);
                t->term = body->term;
                --depth;
                continue;
            } else if (arg->kind != OPEN || arg->arity != 2 || !(arg+1)->text)
                return fail(s, arg, "syntax", "expected (name term) in let");
            f->next = after(arg);
            if (arg != body) arg += 2;
        } else {
            if (arg == end_of(t)) {
                token *head = t + 1;
                if (head->kind == OPEN && is(head+1, "as")) {
                    if (!qualified(s, t, head)) return false;
                } else if (!apply(s, t, head)) return false;
                --depth;
                continue;
            }
            f->next = after(arg);
        }
        stack[depth++] = (frame){.expr = arg};
    }
    return true;
}

bool compile_term(session *s, token *root, term_mode mode) {
    if (root->kind != OPEN) return leaf(s, root);
    /* Each enclosing list consumes two parentheses. Allow one leaf. */
    frame *stack = calloc(root->span / 2 + 1, sizeof(frame));
    if (!stack) return fail(s, root, "resource", "cannot allocate traversal stack");
    bool ok = walk(s, root, stack, mode);
    free(stack);
    return ok;
}

/* Labels are visible while compiling the assertion. Commit them only
   with a well-sorted Boolean root. A rejected command can leave both
   a partially populated signature and unfinished lexical frames. */
bool compile_assertion(session *s, token *root) {
    scope start = save_scope(s);
    term_mode mode = s->expand_let_names ? EXPANDED_LABELS : CLOSED_LABELS;
    if (!compile_term(s, root, mode)) goto failed;
    if (root->term->width) {
        fail(s, root, "sort", "assert requires Bool");
        goto failed;
    }
    bl_expr next = bl_and(s->ctx, s->assertions, root->term);
    if (!next) {
        fail(s, root, "construction", bl_error(s->ctx));
        goto failed;
    }
    /* The shared Boolean root loses source spelling and duplicates.
       Save the input only when requested and commit both together. */
    if (s->produce_assertions && !save_term(&s->formulas, root)) {
        fail(s, root, "resource", "cannot save asserted formula");
        goto failed;
    }
    if (s->cores && !track_assertion(s, root)) goto failed;
    s->assertions = next;
    return true;
failed:
    reject_terms(s, start);
    return false;
}
