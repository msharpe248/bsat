/* Interpret the reduced model as total functions and arrays. No model
   request may run a second search or introduce another SAT constraint. */
#include "theory.h"
#include <inttypes.h>
#include <stdlib.h>

static const uint64_t *value(session *s, bl_expr t) {
    return digits(&s->ctx->model[t->id].value);
}

/* NULL denotes the zero default for an unobserved tuple. */
static bool zero(session *s, bl_expr t) {
    if (!t) return true;
    const uint64_t *v = value(s, t);
    for (size_t i = 0; i < limbs(t->width); ++i)
        if (v[i]) return false;
    return true;
}

static bool same_value(session *s, bl_expr a, bl_expr b) {
    if (!a || !b) return zero(s, a) && zero(s, b);
    return a->width == b->width &&
           !memcmp(value(s, a), value(s, b), limbs(a->width) * sizeof(uint64_t));
}

static bool matches(session *s, application *p, bl_expr fn, const bl_expr *args) {
    if (p->function != fn) return false;
    for (size_t i = 0; i < p->n; ++i)
        if (!same_value(s, p->args[i], args[i])) return false;
    return true;
}

static bl_expr lookup(session *s, bl_expr fn, const bl_expr *args) {
    if (s->extra)
        for (application *p = s->extra->calls; p; p = p->next)
            if (matches(s, p, fn, args)) return p->result;
    return NULL;
}

bl_expr model_call(session *s, token *at, binding *b, const bl_expr *args) {
    if (!bl_complete_model(s->ctx, args, b->arity)) {
        fail(s, at, "resource", "cannot evaluate function arguments");
        return NULL;
    }
    bl_expr hit = lookup(s, b->term, args);
    if (hit) return hit;
    /* An unused variable gets zero on completion. Give abstract defaults
       a private term so they never share an ordinary word constant. */
    smt_sort sort = b->signature[0];
    bl_expr v = fresh(s, at, sort.width);
    return mark_type(s, at, v, sort) ? v : NULL;
}

/* Follow the selected branch or newest matching store. Every parent
   predates its derived array, so one walk down the list suffices. */
static bl_expr read_cell(session *s, bl_expr array, bl_expr index) {
    for (tag *v = s->extra->tags; v; v = v->next) {
        if (v->value != array) continue;
        if (v->uniform) return v->fallback;
        if (!v->a) {
            bl_expr hit = lookup(s, array, &index);
            return hit ? hit : v->fallback;
        }
        if (v->choice) array = *value(s, v->a) ? v->b : v->c;
        else if (same_value(s, v->b, index)) return v->c;
        else array = v->a;
    }
    return NULL;
}

bl_expr model_read(session *s, token *at, bl_expr array, bl_expr index, unsigned width) {
    if (!bl_complete_model(s->ctx, &index, 1)) {
        fail(s, at, "resource", "cannot evaluate read index");
        return NULL;
    }
    bl_expr cell = read_cell(s, array, index);
    if (!cell) cell = bl_bv(s->ctx, width, 0);
    if (!cell) fail(s, at, "construction", bl_error(s->ctx));
    return cell;
}

static bool unique_index(session *s, address *p, unsigned width) {
    if (p->value->width != width) return false;
    for (address *q = s->extra->indices; q != p; q = q->next)
        if (same_value(s, p->value, q->value)) return false;
    return true;
}

/* Different defaults matter only if an unobserved address remains.
   A new equality in get-value must not invent a new witness. */
bl_expr model_equal(session *s, token *at, bl_expr x, bl_expr y, unsigned index) {
    bool equal = true;
    uint64_t covered = 0;
    for (address *p = s->extra->indices; p; p = p->next) {
        bl_expr i = p->value;
        if (!unique_index(s, p, index)) continue;
        ++covered;
        if (!same_value(s, read_cell(s, x, i), read_cell(s, y, i))) {
            equal = false;
            break;
        }
    }
    if (equal && (index >= 64 || covered < (UINT64_C(1) << index)))
        equal = same_value(s, array_tag(s, x)->fallback, array_tag(s, y)->fallback);
    bl_expr result = bl_bool(s->ctx, equal);
    if (!result) fail(s, at, "construction", bl_error(s->ctx));
    return result;
}

/* Some arguments and results do not occur in the reduced root, e.g.
   a single call with an unconstrained input. Complete them consistently
   before comparing concrete tuples or compiling new get-value terms. */
static bool prepare(session *s) {
    if (!s->extra) return true;
    theory *t = s->extra;
    size_t count = 0;
    for (application *p = t->calls; p; p = p->next) count += 1 + p->n;
    for (address *p = t->indices; p; p = p->next) ++count;
    for (tag *v = t->tags; v; v = v->next)
        count += (v->a != NULL) + (v->fallback != NULL);
    if (!count) return true;
    bl_expr *terms = calloc(count, sizeof(*terms));
    if (!terms) return false;
    size_t n = 0;
    for (application *p = t->calls; p; p = p->next) {
        terms[n++] = p->result;
        for (size_t i = 0; i < p->n; ++i) terms[n++] = p->args[i];
    }
    for (address *p = t->indices; p; p = p->next) terms[n++] = p->value;
    for (tag *v = t->tags; v; v = v->next) {
        if (v->a) terms[n++] = v->choice ? v->a : v->c;
        if (v->fallback) terms[n++] = v->fallback;
    }
    bool ok = bl_complete_model(s->ctx, terms, n);
    free(terms);
    return ok;
}

static void print_name(const binding *b) {
    const char *bar = b->quoted ? "|" : "";
    printf("%s%s%s", bar, b->name, bar);
}

static void print_width(unsigned w) {
    if (w) printf("(_ BitVec %u)", w);
    else fputs("Bool", stdout);
}

static void print_sort(session *s, smt_sort sort) {
    if (sort.domain) {
        for (size_t i = 0; i < s->count; ++i) {
            binding *b = &s->names[i];
            if (b->sort_name && b->signature->domain == sort.domain) {
                print_name(b);
                return;
            }
        }
    } else if (sort.index) {
        fputs("(Array ", stdout);
        print_width(sort.index);
        putchar(' ');
        print_width(sort.width);
        putchar(')');
    } else print_width(sort.width);
}

static void print_scalar(session *s, smt_sort sort, bl_expr term) {
    const uint64_t *v = term ? value(s, term) : NULL;
    if (sort.domain) {
        /* Choose a prefix disjoint from all declared names. */
        size_t length = 1;
        for (size_t i = 0; i < s->count; ++i) {
            size_t n = strspn(s->names[i].name, "@");
            if (n >= length) length = n + 1;
        }
        fputs("(as ", stdout);
        for (size_t i = 0; i < length; ++i) putchar('@');
        printf("bsat!%zu!%" PRIu64 " ", sort.domain, v ? *v : UINT64_C(0));
        print_sort(s, sort);
        putchar(')');
    } else if (!sort.width) fputs(v && *v ? "true" : "false", stdout);
    else {
        fputs("#b", stdout);
        for (unsigned j = sort.width; j-- > 0;) putchar(v && bit_at(v, j) ? '1' : '0');
    }
}

static void print_term(session *s, bl_expr term) {
    smt_sort sort = type_of(s, term);
    if (!sort.index) {
        print_scalar(s, sort, term);
        return;
    }
    smt_sort element = {.width = sort.width};
    bl_expr fallback = array_tag(s, term)->fallback;
    for (address *p = s->extra->indices; p; p = p->next)
        if (unique_index(s, p, sort.index) && !same_value(s, fallback, read_cell(s, term, p->value)))
            fputs("(store ", stdout);
    fputs("((as const ", stdout);
    print_sort(s, sort);
    fputs(") ", stdout);
    print_scalar(s, element, fallback);
    putchar(')');
    for (address *p = s->extra->indices; p; p = p->next) {
        if (!unique_index(s, p, sort.index)) continue;
        bl_expr cell = read_cell(s, term, p->value);
        if (same_value(s, fallback, cell)) continue;
        putchar(' ');
        print_scalar(s, (smt_sort){.width = sort.index}, p->value);
        putchar(' ');
        print_scalar(s, element, cell);
        putchar(')');
    }
}

static void print_function(session *s, const binding *b) {
    for (size_t i = 0; i < b->arity; ++i) {
        if (i) putchar(' ');
        printf("(@arg!%zu ", i);
        print_sort(s, b->signature[i + 1]);
        putchar(')');
    }
    fputs(") ", stdout);
    print_sort(s, b->signature[0]);
    putchar(' ');
    size_t depth = 0;
    for (application *p = s->extra ? s->extra->calls : NULL; p; p = p->next) {
        if (p->function != b->term || zero(s, p->result) ||
            lookup(s, b->term, p->args) != p->result) continue;
        fputs("(ite ", stdout);
        if (p->n > 1) fputs("(and ", stdout);
        for (size_t i = 0; i < p->n; ++i) {
            if (i) putchar(' ');
            printf("(= @arg!%zu ", i);
            print_scalar(s, b->signature[i + 1], p->args[i]);
            putchar(')');
        }
        if (p->n > 1) putchar(')');
        putchar(' ');
        print_scalar(s, b->signature[0], p->result);
        putchar(' ');
        ++depth;
    }
    print_scalar(s, b->signature[0], NULL);
    for (size_t i = 0; i < depth; ++i) putchar(')');
}

bool model_request(session *s, token *head, token *list) {
    if (!s->models) return fail(s, head, "state", "enable :produce-models before solving");
    if (!s->has_model) return fail(s, head, "state", "a current SAT result is required");
    if (list && (list->kind != OPEN || !list->arity))
        return fail(s, list, "syntax", "expected a nonempty list of terms");
    size_t mark = s->ctx->count;
    theory saved = s->extra ? *s->extra : (theory){0};
    if (!prepare(s)) return fail(s, head, "resource", "cannot complete theory model");
    size_t capacity = list ? list->arity : s->count;
    bl_expr *targets = calloc(capacity, sizeof(*targets));
    if (capacity && !targets) return fail(s, head, "resource", "cannot allocate model request");
    size_t count = 0;
    if (list) {
        for (token *p = list + 1; p < end_of(list); p = after(p)) {
            if (!compile_term(s, p)) { free(targets); return false; }
            targets[count++] = p->term;
        }
    } else {
        for (size_t i = 0; i < s->count; ++i)
            if (s->names[i].declared) targets[count++] = s->names[i].term;
    }
    bool ok = bl_complete_model(s->ctx, targets, count);
    free(targets);
    if (!ok) return fail(s, head, "resource", "cannot extend model");
    putchar('(');
    if (list) {
        for (token *p = list + 1; p < end_of(list); p = after(p)) {
            if (p != list + 1) putchar(' ');
            putchar('(');
            print_tokens(p);
            putchar(' ');
            print_term(s, p->term);
            putchar(')');
        }
    } else {
        for (size_t i = 0; i < s->count; ++i) {
            const binding *b = &s->names[i];
            bool function = b->arity && b->signature;
            if (!b->declared && !function) continue;
            fputs("\n  (define-fun ", stdout);
            print_name(b);
            fputs(" (", stdout);
            if (function) print_function(s, b);
            else {
                fputs(") ", stdout);
                print_sort(s, type_of(s, b->term));
                putchar(' ');
                print_term(s, b->term);
            }
            putchar(')');
        }
    }
    puts(")");
    theory_restore(s, saved);
    bl_rewind(s->ctx, mark);
    return true;
}
