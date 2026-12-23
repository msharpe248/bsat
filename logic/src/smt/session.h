#ifndef BL_SMT_SESSION_H
#define BL_SMT_SESSION_H

#include "reader.h"
#include "../internal.h"
#include <string.h>

/* Scalar Bool has width zero. A nonzero index width marks an array.
   Abstract sorts have unique identities independent of their encoding. */
typedef struct { unsigned width, index; size_t domain; } smt_sort;
typedef struct {
    struct tag *tags;
    struct application *calls;
    struct comparison *comparisons;
    struct address *indices;
} theory;

typedef struct {
    char *name;
    bl_expr term;
    size_t previous;
    bool quoted, declared;
    size_t first, arity;
    smt_sort *signature;
    bool sort_name;
} binding;

typedef struct {
    size_t names, levels, terms;
    bl_expr assertions;
    theory saved;
} scope;

typedef struct {
    reader input;
    bl_context *ctx;
    binding *names;
    size_t *buckets;
    size_t count, capacity, serial;
    scope *stack;
    size_t depth, stack_space;
    bl_expr assertions;
    bool logic_set, boolean_only, started, models, has_model, done;
    bool cnf_stats, proof_used, profile;
    const char *cnf, *drat;
    bool functions, arrays, defining;
    theory *extra;
    bool temporary;
    theory before_assumptions;
    size_t assumption_mark;
} session;

static inline bool is(token *t, const char *s) {
    return t->kind == ATOM && !strcmp(t->text, s);
}

static inline bool fail(session *s, token *t, const char *kind, const char *message) {
    return diagnostic(&s->input, t, kind, message);
}

bool numeral(session *s, token *at, const char *text, uint64_t *value);
bool parse_sort(session *s, token *t, unsigned *width);
bl_expr fresh(session *s, token *name, unsigned w);
binding *lookup_binding(session *s, token *name);
bool parse_type(session *s, token *t, smt_sort *out);
bool type_matches(session *s, bl_expr t, smt_sort sort);
bool special_term(session *s, bl_expr t);
bool mark_type(session *s, token *at, bl_expr t, smt_sort sort);
bool constant_array(session *s, token *t, smt_sort sort);
bool theory_apply(session *s, token *t, token *head);
bool theory_call(session *s, token *t, binding *b);
bl_expr theory_root(session *s, token *at, bl_expr root);
void theory_restore(session *s, theory saved);
void theory_free(session *s);
bool model_request(session *s, token *head, token *list);
bool builtin_name(const char *name);
bool compile_term(session *s, token *root);
bool compile_assertion(session *s, token *root);
bl_expr resolve_name(session *s, token *t);
binding *find_function(session *s, token *t);
bool bind_name(session *s, token *name, bl_expr term, size_t mark, bool declared);
void restore_names(session *s, size_t mark);

#endif
