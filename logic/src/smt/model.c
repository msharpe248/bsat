/* SAT model inspection and UNSAT explanations. Model requests use
   the current interpretation. Only core reduction runs extra checks. */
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

static void print_name(FILE *out, const binding *b) {
    const char *bar = b->quoted ? "|" : "";
    fprintf(out, "%s%s%s", bar, b->name, bar);
}

static void print_width(FILE *out, unsigned w) {
    if (w) fprintf(out, "(_ BitVec %u)", w);
    else fputs("Bool", out);
}

static void print_sort(session *s, smt_sort sort) {
    FILE *out = s->input.regular.stream;
    if (sort.domain) {
        /* The declaring sort precedes every alias of its domain. */
        for (size_t i = 0; i < s->sorts.count; ++i) {
            binding *b = &s->sorts.names[i];
            if (b->type.domain == sort.domain) {
                print_name(out, b);
                return;
            }
        }
    } else if (sort.index) {
        fputs("(Array ", out);
        print_width(out, sort.index);
        fputc(' ', out);
        print_width(out, sort.width);
        fputc(')', out);
    } else print_width(out, sort.width);
}

static void print_scalar(session *s, smt_sort sort, bl_expr term) {
    FILE *out = s->input.regular.stream;
    const uint64_t *v = term ? value(s, term) : NULL;
    if (sort.domain) {
        /* Keep abstract values stable across all reads of this model.
           Model queries reserve the generated @...bsat! namespace. */
        size_t length = 1;
        size_t names = s->temporary ? s->before_temporary.names : s->globals.count;
        for (size_t i = 0; i < names; ++i) {
            size_t n = strspn(s->globals.names[i].name, "@");
            if (n >= length) length = n + 1;
        }
        fputs("(as ", out);
        for (size_t i = 0; i < length; ++i) fputc('@', out);
        fprintf(out, "bsat!%zu!%" PRIu64 " ", sort.domain, v ? *v : UINT64_C(0));
        print_sort(s, sort);
        fputc(')', out);
    } else if (!sort.width) fputs(v && *v ? "true" : "false", out);
    else {
        fputs("#b", out);
        for (unsigned j = sort.width; j-- > 0;) fputc(v && bit_at(v, j) ? '1' : '0', out);
    }
}

static void print_term(session *s, bl_expr term) {
    FILE *out = s->input.regular.stream;
    smt_sort sort = type_of(s, term);
    if (!sort.index) {
        print_scalar(s, sort, term);
        return;
    }
    smt_sort element = {.width = sort.width};
    bl_expr fallback = array_tag(s, term)->fallback;
    for (address *p = s->extra->indices; p; p = p->next)
        if (unique_index(s, p, sort.index) && !same_value(s, fallback, read_cell(s, term, p->value)))
            fputs("(store ", out);
    fputs("((as const ", out);
    print_sort(s, sort);
    fputs(") ", out);
    print_scalar(s, element, fallback);
    fputc(')', out);
    for (address *p = s->extra->indices; p; p = p->next) {
        if (!unique_index(s, p, sort.index)) continue;
        bl_expr cell = read_cell(s, term, p->value);
        if (same_value(s, fallback, cell)) continue;
        fputc(' ', out);
        print_scalar(s, (smt_sort){.width = sort.index}, p->value);
        fputc(' ', out);
        print_scalar(s, element, cell);
        fputc(')', out);
    }
}

static void print_function(session *s, const binding *b) {
    FILE *out = s->input.regular.stream;
    for (size_t i = 0; i < b->arity; ++i) {
        if (i) fputc(' ', out);
        fprintf(out, "(@arg!%zu ", i);
        print_sort(s, b->signature[i + 1]);
        fputc(')', out);
    }
    fputs(") ", out);
    print_sort(s, b->signature[0]);
    fputc(' ', out);
    size_t depth = 0;
    for (application *p = s->extra ? s->extra->calls : NULL; p; p = p->next) {
        if (p->function != b->term || zero(s, p->result) ||
            lookup(s, b->term, p->args) != p->result) continue;
        fputs("(ite ", out);
        if (p->n > 1) fputs("(and ", out);
        for (size_t i = 0; i < p->n; ++i) {
            if (i) fputc(' ', out);
            fprintf(out, "(= @arg!%zu ", i);
            print_scalar(s, b->signature[i + 1], p->args[i]);
            fputc(')', out);
        }
        if (p->n > 1) fputc(')', out);
        fputc(' ', out);
        print_scalar(s, b->signature[0], p->result);
        fputc(' ', out);
        ++depth;
    }
    print_scalar(s, b->signature[0], NULL);
    for (size_t i = 0; i < depth; ++i) fputc(')', out);
}

static bool remember_labels(session *s, token *list) {
    saved_term *mark = s->labels.last;
    token *end = end_of(list);
    for (token *t = next_label(list+1, end); t < end; t = next_label(after(t), end)) {
        if (!save_term(&s->labels, t)) {
            truncate_terms(&s->labels, mark);
            return fail(s, t, "resource", "cannot save model label");
        }
    }
    return true;
}

/* Recompile in insertion order after leaving model mode. Reset and
   session teardown can discard all pending definitions directly. */
bool finish_model_labels(session *s, bool keep) {
    if (!s->labels.first) return true;
    scope start = save_scope(s);
    bool ok = true;
    token *items = NULL;
    if (keep) {
        /* One scratch array serves every queued annotation. Each count
           came from an existing token array of at least that length. */
        size_t max = 0;
        for (saved_term *p = s->labels.first; p; p = p->next)
            if (max < p->count) max = p->count;
        items = malloc(max * sizeof(*items));
        if (!items) ok = fail(s, NULL, "resource", "cannot unpack model labels");
    }
    while (s->labels.first) {
        saved_term *label = s->labels.first;
        s->labels.first = label->next;
        if (keep && ok) {
            unpack_term(label, items);
            ok = compile_term(s, items, CLOSED_LABELS);
        }
        free(label);
    }
    free(items);
    s->labels.last = NULL;
    if (!ok) reject_terms(s, start);
    return ok;
}

static bool evaluate_list(session *s, token *list, term_mode mode, bl_expr *targets) {
    for (token *p = list + 1; p < end_of(list); p = after(p)) {
        if (!compile_term(s, p, mode)) return false;
        *targets++ = p->term;
    }
    return true;
}

bool model_request(session *s, token *head, token *list) {
    FILE *out = s->input.regular.stream;
    bool assignments = is(head, "get-assignment");
    if (assignments && !s->assignments)
        return fail(s, head, "state", "enable :produce-assignments before solving");
    if (!assignments && !s->models)
        return fail(s, head, "state", "enable :produce-models before solving");
    if (!s->has_model) return fail(s, head, "state", "a current SAT result is required");
    if (list && (list->kind != OPEN || !list->arity))
        return fail(s, list, "syntax", "expected a nonempty list of terms");
    scope start = save_scope(s), retained = start;
    if (!prepare(s)) return fail(s, head, "resource", "cannot complete theory model");
    size_t capacity = list ? list->arity : s->globals.count;
    bl_expr *targets = calloc(capacity, sizeof(*targets));
    if (capacity && !targets) return fail(s, head, "resource", "cannot allocate model request");
    size_t count = 0;
    if (list) {
        count = list->arity;
        if (!evaluate_list(s, list, CLOSED_LABELS, targets)) goto failed;
        if (s->globals.count != start.names) {
            if (!rebuild_labels(s, list, start)) goto failed;
            retained = save_scope(s);
            if (!evaluate_list(s, list, REUSE_LABELS, targets)) goto failed;
        }
    } else {
        for (size_t i = 0; i < s->globals.count; ++i) {
            const binding *b = &s->globals.names[i];
            if (assignments ? b->boolean_label : b->declared) targets[count++] = b->term;
        }
    }
    if (!bl_complete_model(s->ctx, targets, count)) {
        fail(s, head, "resource", "cannot extend model");
        goto failed;
    }
    if (retained.names != start.names) {
        if (!remember_labels(s, list)) goto failed;
        /* An earlier assumption check already owns the older boundary. */
        if (!s->temporary) s->before_temporary = start;
        s->temporary = true;
    }
    free(targets);
    fputc('(', out);
    if (list) {
        for (token *p = list + 1; p < end_of(list); p = after(p)) {
            if (p != list + 1) fputc(' ', out);
            fputc('(', out);
            print_tokens(out, p);
            fputc(' ', out);
            print_term(s, p->term);
            fputc(')', out);
        }
    } else if (assignments) {
        bool first = true;
        for (size_t i = 0; i < s->globals.count; ++i) {
            const binding *b = &s->globals.names[i];
            if (!b->boolean_label) continue;
            if (!first) fputc(' ', out);
            first = false;
            fputc('(', out);
            print_name(out, b);
            fputc(' ', out);
            print_scalar(s, (smt_sort){0}, b->term);
            fputc(')', out);
        }
    } else {
        for (size_t i = 0; i < s->globals.count; ++i) {
            const binding *b = &s->globals.names[i];
            bool function = b->arity && b->signature;
            if (!b->declared && !function) continue;
            fputs("\n  (define-fun ", out);
            print_name(out, b);
            fputs(" (", out);
            if (function) print_function(s, b);
            else {
                fputs(") ", out);
                print_sort(s, type_of(s, b->term));
                fputc(' ', out);
                print_term(s, b->term);
            }
            fputc(')', out);
        }
    }
    reply_line(out, ")");
    restore_scope(s, retained);
    return true;

failed:
    free(targets);
    reject_terms(s, start);
    return false;
}

/* Preserve original input occurrences separately from the shared DAG.
   Only an outer :named annotation identifies an assertion in a core.
   Binding indices survive name table growth. The assumption suffix is
   removed along with the temporary scope of the check that produced it. */
typedef struct core_input {
    bl_expr term;
    size_t label;
    saved_term *assumption;
    bool required, omitted;
} core_input;

static bool add_input(session *s, token *at, core_input input) {
    if (s->input_count == s->input_capacity) {
        if (s->input_capacity > SIZE_MAX / sizeof(core_input) / 2)
            return fail(s, at, "resource", "too many explanation terms");
        size_t size = s->input_capacity ? 2 * s->input_capacity : 16;
        core_input *p = realloc(s->inputs, size * sizeof(*p));
        if (!p) return fail(s, at, "resource", "cannot store explanation terms");
        s->inputs = p;
        s->input_capacity = size;
    }
    s->inputs[s->input_count++] = input;
    return true;
}

bool track_assertion(session *s, token *t) {
    /* The outer annotation binds last in the postorder traversal. */
    bool named = t->kind == OPEN && is(t+1, "!");
    return add_input(s, t, (core_input){.term = t->term, .required = !named,
                                        .label = named ? s->globals.count : 0});
}

bool track_assumptions(session *s, token *list) {
    for (token *a = list + 1; a < end_of(list); a = after(a)) {
        core_input input = {.term = a->term, .required = true};
        if (s->unsat_assumptions) {
            if (!save_term(&s->failed_assumptions, a)) {
                fail(s, a, "resource", "cannot save assumption");
                goto failed;
            }
            input.assumption = s->failed_assumptions.last;
            /* Later assumptions can refer to a name created by this one.
               Keep these definitions so the returned list can be replayed. */
            input.required = next_label(a, after(a)) != after(a);
        }
        if (!add_input(s, a, input)) goto failed;
    }
    return true;
failed:
    truncate_terms(&s->failed_assumptions, NULL);
    return false;
}

/* Try removing a block of optional inputs. Recompute congruence from
   the smaller root because an equality just removed may have justified
   merging two function calls. Only UNSAT licenses a deletion. */
static bool shrink(session *s, token *head, size_t lo, size_t hi, unsigned *budget) {
    if (!*budget) return true;
    while (lo < hi && s->inputs[lo].required) ++lo;
    while (lo < hi && s->inputs[hi-1].required) --hi;
    if (lo == hi) return true;
    --*budget;
    scope start = save_scope(s);
    bl_expr root = s->cores ? bl_bool(s->ctx, true) : s->assertions;
    for (size_t i = 0; root && i < s->input_count; ++i) {
        core_input *p = &s->inputs[i];
        if (p->omitted || (!p->required && lo <= i && i < hi)) continue;
        root = bl_and(s->ctx, root, p->term);
    }
    if (root) root = theory_root(s, head, root);
    else fail(s, head, "construction", bl_error(s->ctx));
    if (!root) {
        restore_scope(s, start);
        return false;
    }
    bl_result result = bl_check(s->ctx, root);
    restore_scope(s, start);
    if (result == BL_ERROR) return fail(s, head, "solver", bl_error(s->ctx));
    if (result == BL_UNSAT) {
        for (size_t i = lo; i < hi; ++i)
            if (!s->inputs[i].required) s->inputs[i].omitted = true;
        return true;
    }
    if (result == BL_UNKNOWN || hi - lo == 1) return true;
    size_t mid = lo + (hi - lo) / 2;
    return shrink(s, head, lo, mid, budget) && shrink(s, head, mid, hi, budget);
}

bool explain_unsat(session *s, token *head) {
    FILE *out = s->input.regular.stream;
    bool core = is(head, "get-unsat-core");
    if (core && !s->cores)
        return fail(s, head, "state", "enable :produce-unsat-cores before solving");
    if (!core && !s->unsat_assumptions)
        return fail(s, head, "state", "enable :produce-unsat-assumptions before solving");
    if (!s->unsat) return fail(s, head, "state", "a current UNSAT result is required");
    /* Both commands must refer to the same conflicting subset, even
       when independent conflicts would allow different explanations. */
    if (!s->explained) {
        for (size_t i = 0; i < s->input_count; ++i) s->inputs[i].omitted = false;
        unsigned budget = 32;
        if (!shrink(s, head, 0, s->input_count, &budget)) return false;
        s->explained = true;
    }
    fputc('(', out);
    bool first = true;
    for (size_t i = 0; i < s->input_count; ++i) {
        const core_input *p = &s->inputs[i];
        if (p->omitted || (core ? !p->label : !p->assumption)) continue;
        if (!first) fputc(' ', out);
        first = false;
        if (core) print_name(out, &s->globals.names[p->label - 1]);
        else print_saved(out, p->assumption);
    }
    reply_line(out, ")");
    return true;
}
