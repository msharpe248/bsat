#ifndef BL_SMT_SESSION_H
#define BL_SMT_SESSION_H

#include "reader.h"
#include "../internal.h"
#include <string.h>

typedef struct {
    char *name;
    bl_expr term;
    size_t previous;
    bool quoted, declared;
    size_t first, arity;
} binding;

typedef struct {
    size_t names, levels;
    bl_expr assertions;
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
} session;

static inline bool is(token *t, const char *s) {
    return t->kind == ATOM && !strcmp(t->text, s);
}

static inline bool fail(session *s, token *t, const char *kind, const char *message) {
    return diagnostic(&s->input, t, kind, message);
}

bool numeral(session *s, token *at, const char *text, uint64_t *value);
bool parse_sort(session *s, token *t, unsigned *width);
bool builtin_name(const char *name);
bool compile_term(session *s, token *root);
bl_expr resolve_name(session *s, token *t);
binding *find_function(session *s, token *t);
bool bind_name(session *s, token *name, bl_expr term, size_t mark, bool declared);
void restore_names(session *s, size_t mark);

#endif
