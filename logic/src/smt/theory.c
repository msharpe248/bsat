/* Ground theory reduction. All auxiliary symbols use the session's unique
   serial, so popped declarations cannot alias later ones with the same name. */
#include "theory.h"
#include <stdlib.h>

/* Persistent lists grow at the head. Every saved tail still belongs to
   its enclosing scope. Drop the lists before rewinding their terms. */
void theory_restore(session *s, theory saved) {
    theory *p = s->extra;
    if (!p) return;
    while (p->tags != saved.tags) { tag *v = p->tags; p->tags = v->next; free(v); }
    while (p->calls != saved.calls) { application *v = p->calls; p->calls = v->next; free(v); }
    while (p->comparisons != saved.comparisons) {
        comparison *v = p->comparisons;
        p->comparisons = v->next;
        free(v);
    }
    while (p->indices != saved.indices) { address *v = p->indices; p->indices = v->next; free(v); }
}

void theory_free(session *s) {
    theory_restore(s, (theory){0});
    free(s->extra);
    s->extra = NULL;
}

static bool ensure(session *s, token *at) {
    if (!s->extra) s->extra = calloc(1, sizeof(theory));
    return s->extra || fail(s, at, "resource", "theory allocation failed");
}

smt_sort type_of(session *s, bl_expr term) {
    if (s->extra)
        for (tag *v = s->extra->tags; v; v = v->next)
            if (v->value == term) return v->type;
    return (smt_sort){.width = term->width};
}

tag *array_tag(session *s, bl_expr term) {
    for (tag *v = s->extra->tags; v; v = v->next)
        if (v->value == term) return v;
    return NULL;
}

static bool same(smt_sort a, smt_sort b) {
    return a.width == b.width && a.index == b.index && a.domain == b.domain;
}

bool type_matches(session *s, bl_expr t, smt_sort sort) {
    return same(type_of(s, t), sort);
}

bool special_term(session *s, bl_expr t) {
    if (!s->extra) return false;
    smt_sort sort = type_of(s, t);
    return sort.domain || sort.index;
}

bool mark_type(session *s, token *at, bl_expr t, smt_sort sort) {
    if (!t) return false;
    if (!sort.domain && !sort.index) return true;
    if (sort.domain && s->serial > UINT32_MAX)
        return fail(s, at, "resource", "abstract domain capacity exceeded");
    if (!ensure(s, at)) return false;
    tag *v = calloc(1, sizeof(*v));
    if (!v) return fail(s, at, "resource", "cannot store sort");
    *v = (tag){.next = s->extra->tags, .value = t, .type = sort};
    s->extra->tags = v;
    return true;
}

static bool scalar(session *s, token *t, unsigned *width) {
    binding *b = lookup_binding(s, t);
    if (b && b->sort_name && !b->signature->index && !b->signature->domain) {
        *width = b->signature->width;
        return true;
    }
    return parse_sort(s, t, width);
}

bool parse_type(session *s, token *t, smt_sort *out) {
    *out = (smt_sort){0};
    if (s->arrays && t->kind == OPEN && t->arity == 3 && is(t+1, "Array")) {
        if (!scalar(s, t+2, &out->index) || !scalar(s, after(t+2), &out->width))
            return false;
        return (out->index && out->width) || fail(s, t, "sort", "expected word index and value");
    }
    binding *b = lookup_binding(s, t);
    if (b && b->sort_name) {
        *out = b->signature[0];
        return true;
    }
    return parse_sort(s, t, &out->width);
}

static bl_expr application_value(session *s, token *at, bl_expr fn, size_t n,
                                 const bl_expr *args, smt_sort result) {
    if (!ensure(s, at)) return NULL;
    for (application *p = s->extra->calls; p; p = p->next)
        if (p->function == fn && p->n == n && !memcmp(args, p->args, n * sizeof(*args)))
            return p->result;
    if (n > (SIZE_MAX - sizeof(application)) / sizeof(*args)) {
        fail(s, at, "resource", "application too large");
        return NULL;
    }
    application *p = malloc(sizeof(*p) + n * sizeof(*args));
    if (!p) { fail(s, at, "resource", "cannot store application"); return NULL; }
    bl_expr v = fresh(s, at, result.width);
    if (!mark_type(s, at, v, result)) { free(p); return NULL; }
    *p = (application){s->extra->calls, fn, v, n};
    memcpy(p->args, args, n * sizeof(*args));
    s->extra->calls = p;
    return v;
}

bool theory_call(session *s, token *t, binding *b) {
    if (s->defining) return fail(s, t, "unsupported", "theory operation in parameterized definition");
    bl_expr *args = calloc(b->arity, sizeof(*args));
    if (!args) return fail(s, t, "resource", "cannot allocate argument list");
    token *p = after(t+1);
    for (size_t i = 0; i < b->arity; ++i, p = after(p)) {
        args[i] = p->term;
        if (!type_matches(s, args[i], b->signature[i+1])) {
            free(args);
            return fail(s, p, "sort", "function argument has wrong sort");
        }
    }
    t->term = s->has_model ? model_call(s, t, b, args)
                           : application_value(s, t, b->term, b->arity, args, b->signature[0]);
    free(args);
    return t->term != NULL;
}

static bool observe(session *s, token *at, bl_expr index) {
    for (address *p = s->extra->indices; p; p = p->next)
        if (p->value == index) return true;
    address *p = malloc(sizeof(*p));
    if (!p) return fail(s, at, "resource", "cannot store array address");
    *p = (address){s->extra->indices, index};
    s->extra->indices = p;
    return true;
}

bool constant_array(session *s, token *t, smt_sort sort) {
    if (s->defining) return fail(s, t, "unsupported", "array in parameterized definition");
    if (t->arity != 2) return fail(s, t, "arity", "expected one array initializer");
    bl_expr fill = after(t+1)->term;
    if (!type_matches(s, fill, (smt_sort){.width = sort.width}))
        return fail(s, t, "sort", "array initializer has wrong sort");
    if (s->has_model && !bl_complete_model(s->ctx, &fill, 1))
        return fail(s, t, "resource", "cannot evaluate initializer");
    t->term = fresh(s, t, 1);
    if (!mark_type(s, t, t->term, sort)) return false;
    tag *v = s->extra->tags;
    v->uniform = true;
    v->fallback = fill;
    return true;
}

static bl_expr read_at(session *s, token *at, bl_expr array, bl_expr index, unsigned width) {
    tag *v = array_tag(s, array);
    if (v->uniform) return v->fallback;
    if (v->a && !v->choice && v->b == index) return v->c;
    return application_value(s, at, array, 1, &index, (smt_sort){.width = width});
}

static bl_expr array_equal(session *s, token *at, bl_expr x, bl_expr y, smt_sort sort) {
    if (s->has_model) return model_equal(s, at, x, y, sort.index);
    for (comparison *p = s->extra->comparisons; p; p = p->next)
        if ((x == p->x && y == p->y) || (x == p->y && y == p->x)) return p->equal;
    bl_expr eq = fresh(s, at, 0), witness = fresh(s, at, sort.index);
    if (!eq || !witness || !observe(s, at, witness)) return NULL;
    comparison *p = malloc(sizeof(*p));
    if (!p) { fail(s, at, "resource", "cannot store comparison"); return NULL; }
    *p = (comparison){s->extra->comparisons, x, y, eq, witness, sort.width, sort.index};
    s->extra->comparisons = p;
    return eq;
}

bool theory_apply(session *s, token *t, token *head) {
    if (s->defining) return fail(s, t, "unsupported", "theory operation in parameterized definition");
    token *first = after(t+1), *end = end_of(t);
    bool select = is(head, "select"), store = is(head, "store"), ite = is(head, "ite");
    if (select || store || ite) {
        if (t->arity != (select ? 3u : 4u)) return fail(s, head, "arity", "wrong operand count");
        bl_expr a = first->term, b = after(first)->term;
        bl_expr c = select ? NULL : after(after(first))->term;
        smt_sort type = type_of(s, ite ? b : a);
        if (ite) {
            if (a->width || !type_matches(s, c, type))
                return fail(s, head, "sort", "ill-sorted conditional");
            if (!type.index) {
                t->term = bl_ite(s->ctx, a, b, c);
                if (!t->term) return fail(s, head, "construction", bl_error(s->ctx));
                return mark_type(s, head, t->term, type);
            }
        } else {
            if (!type.index || !type_matches(s, b, (smt_sort){.width = type.index}) ||
                (store && !type_matches(s, c, (smt_sort){.width = type.width})))
                return fail(s, head, "sort", "wrong array, index or value sort");
            if (select && s->has_model) {
                t->term = model_read(s, head, a, b, type.width);
                return t->term != NULL;
            }
            if (!observe(s, head, b)) return false;
            if (select) {
                t->term = read_at(s, head, a, b, type.width);
                return t->term != NULL;
            }
        }
        if (s->has_model) {
            bl_expr operands[] = {ite ? a : b, c};
            if (!bl_complete_model(s->ctx, operands, ite ? 1 : 2))
                return fail(s, head, "resource", "cannot evaluate array operands");
        }
        t->term = fresh(s, head, 1);
        if (!mark_type(s, head, t->term, type)) return false;
        tag *v = s->extra->tags;
        v->a = a; v->b = b; v->c = c; v->choice = ite;
        v->fallback = ite ? bl_ite(s->ctx, a, array_tag(s, b)->fallback,
                                    array_tag(s, c)->fallback)
                          : array_tag(s, a)->fallback;
        if (!v->fallback) return fail(s, head, "construction", bl_error(s->ctx));
        if (s->has_model && !bl_complete_model(s->ctx, &v->fallback, 1))
            return fail(s, head, "resource", "cannot evaluate array default");
        return true;
    }
    bool distinct = is(head, "distinct");
    if (!is(head, "=") && !distinct) return fail(s, head, "sort", "expected scalar operands");
    if (t->arity < 3) return fail(s, head, "arity", "expected two or more operands");
    smt_sort type = type_of(s, first->term);
    for (token *p = first; p < end; p = after(p))
        if (!type_matches(s, p->term, type)) return fail(s, p, "sort", "operand sorts differ");
    bl_expr result = bl_bool(s->ctx, true);
    for (token *p = first; after(p) < end; p = after(p)) {
        for (token *q = after(p); q < end; q = after(q)) {
            bl_expr eq = type.index ? array_equal(s, head, p->term, q->term, type)
                                    : bl_eq(s->ctx, p->term, q->term);
            if (!eq) return type.index ? false : fail(s, head, "construction", bl_error(s->ctx));
            result = bl_and(s->ctx, result, distinct ? bl_not(s->ctx, eq) : eq);
            if (!result) return fail(s, head, "construction", bl_error(s->ctx));
            if (!distinct) break;
        }
    }
    t->term = result;
    return true;
}

/* If every address might be overwritten, two arrays can agree despite
   different defaults. Enumerate only when the domain is no larger than
   the number of stores. Otherwise at least one untouched cell exists,
   and we may choose each base default from that same cell. */
static bl_expr defaults(session *s, token *at, bl_expr root) {
    bl_context *c = s->ctx;
    for (comparison *p = s->extra->comparisons; p; p = p->next) {
        uint64_t stores = 0;
        for (tag *v = s->extra->tags; v; v = v->next)
            if (v->type.index == p->index && v->type.width == p->width &&
                v->a && !v->choice) ++stores;
        if (p->index < 64 && (UINT64_C(1) << p->index) <= stores) {
            for (uint64_t i = 0; i < (UINT64_C(1) << p->index); ++i) {
                bl_expr addr = bl_bv(c, p->index, i);
                if (!addr || !observe(s, at, addr)) return NULL;
            }
        } else {
            bl_expr a = array_tag(s, p->x)->fallback, b = array_tag(s, p->y)->fallback;
            if (a != b) root = bl_and(c, root, bl_implies(c, p->equal, bl_eq(c, a, b)));
            if (!root) return NULL;
        }
    }
    return root;
}

/* Equality requires all observations, including every pair's potential
   witness. A store or conditional needs equations only where it is read.
   Visit derived arrays newest first so each dependency is processed later. */
static bl_expr arrays(session *s, token *at, bl_expr root) {
    bl_context *c = s->ctx;
    root = defaults(s, at, root);
    if (!root) return NULL;
    for (address *idx = s->extra->indices; idx; idx = idx->next) {
        bl_expr i = idx->value;
        for (comparison *p = s->extra->comparisons; p; p = p->next) {
            if (i->width != p->index) continue;
            bl_expr x = read_at(s, at, p->x, i, p->width);
            bl_expr y = read_at(s, at, p->y, i, p->width);
            if (!x || !y) return NULL;
            bl_expr same_value = bl_eq(c, x, y);
            root = bl_and(c, root, i == p->witness ? bl_eq(c, p->equal, same_value)
                                                   : bl_implies(c, p->equal, same_value));
            if (!root) return NULL;
        }
    }
    for (tag *v = s->extra->tags; v; v = v->next) {
        if (!v->a) continue;
        for (application *p = s->extra->calls; p; p = p->next) {
            if (p->function != v->value) continue;
            unsigned w = v->type.width;
            bl_expr i = p->args[0];
            bl_expr cond = v->choice ? v->a : bl_eq(c, i, v->b);
            bl_expr yes = v->choice ? read_at(s, at, v->b, i, w) : v->c;
            bl_expr no = read_at(s, at, v->choice ? v->c : v->a, i, w);
            if (!cond || !yes || !no) return NULL;
            root = bl_and(c, root, bl_eq(c, p->result, bl_ite(c, cond, yes, no)));
            if (!root) return NULL;
        }
    }
    return root;
}

typedef struct { size_t parent; bool asserted; } cl;

static size_t representative(cl *classes, size_t i) {
    while (classes[i].parent != i) {
        classes[i].parent = classes[classes[i].parent].parent;
        i = classes[i].parent;
    }
    return i;
}

static bool merge(cl *classes, bl_expr x, bl_expr y) {
    size_t i = representative(classes, x->id), j = representative(classes, y->id);
    if (i == j) return false;
    classes[i].parent = j;
    return true;
}

/* Only unconditional equalities below the top-level AND are facts. An
   equality in a disjunction or under negation is a SAT decision instead.
   Recompute classes for every check, including temporary assumptions. */
static bool congruent(cl *classes, application *a, application *b) {
    for (size_t i = 0; i < a->n; ++i)
        if (representative(classes, a->args[i]->id) != representative(classes, b->args[i]->id))
            return false;
    return true;
}

bl_expr theory_root(session *s, token *at, bl_expr root) {
    if (!s->extra) return root;
    bl_context *c = s->ctx;
    root = arrays(s, at, root);
    if (!root) {
        if (bl_error(c)) fail(s, at, "construction", bl_error(c));
        return NULL;
    }
    application *calls = s->extra->calls;
    if (!calls) return root;
    size_t n = c->count;
    cl *classes = calloc(n, sizeof(*classes));
    if (!classes) { fail(s, at, "resource", "cannot allocate congruence classes"); return NULL; }
    for (size_t i = 0; i < n; ++i) classes[i].parent = i;
    classes[root->id].asserted = true;
    for (size_t i = n; i-- > 0;) {
        if (!classes[i].asserted) continue;
        bl_expr t = c->terms[i];
        if (t->op == AND) classes[t->a->id].asserted = classes[t->b->id].asserted = true;
        if (t->op == EQ) merge(classes, t->a, t->b);
    }
    /* Derived reads are already functions of their base reads and scalar
       operands. Only base arrays and declared functions need consistency. */
    size_t size = 0;
    for (application *p = calls; p; p = p->next) ++size;
    application **work = calloc(size, sizeof(*work));
    if (!work) {
        free(classes);
        fail(s, at, "resource", "cannot group function calls");
        return NULL;
    }
    size_t count = 0;
    for (application *p = calls; p; p = p->next) {
        if (p->function->width && array_tag(s, p->function)->a) continue;
        work[count++] = p;
    }
    bool changed;
    do {
        changed = false;
        for (size_t i = 0; i < count; ++i)
            for (size_t j = 0; j < i; ++j)
                if (work[i]->function == work[j]->function && congruent(classes, work[i], work[j]))
                    changed |= merge(classes, work[i]->result, work[j]->result);
    } while (changed);
    /* Keep one representative per congruent tuple. Link the other
       results to it once, then compare only representatives. */
    size_t groups = 0;
    for (size_t i = 0; i < count && root; ++i) {
        application *a = work[i];
        size_t j = 0;
        while (j < groups && (a->function != work[j]->function ||
                              !congruent(classes, a, work[j]))) ++j;
        if (j == groups) work[groups++] = a;
        else root = bl_and(c, root, bl_eq(c, a->result, work[j]->result));
    }
    for (size_t i = 0; i < groups && root; ++i) {
        application *a = work[i];
        for (size_t j = 0; j < i && root; ++j) {
            application *b = work[j];
            if (a->function != b->function) continue;
            /* Equal-width constants are interned by value. */
            bool disjoint = false;
            for (size_t k = 0; k < a->n; ++k)
                if (a->args[k]->op == CONSTANT && b->args[k]->op == CONSTANT &&
                    a->args[k] != b->args[k]) { disjoint = true; break; }
            if (disjoint) continue;
            bl_expr equal = bl_bool(c, true);
            for (size_t k = 0; k < a->n; ++k)
                equal = bl_and(c, equal, bl_eq(c, a->args[k], b->args[k]));
            root = bl_and(c, root, bl_implies(c, equal, bl_eq(c, a->result, b->result)));
        }
    }
    free(work);
    free(classes);
    if (!root) fail(s, at, "construction", bl_error(c));
    return root;
}
