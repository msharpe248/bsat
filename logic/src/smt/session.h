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
    bool quoted, declared, boolean_label;
    /* Only entries in the sort table use type. Store aliases inline
       instead of allocating a one-element function signature. */
    union {
        struct { size_t first, arity; };
        smt_sort type;
    };
    smt_sort *signature;
} binding;

typedef struct {
    binding *names;
    size_t *buckets;
    size_t count, capacity;
} name_table;

typedef struct {
    size_t names, sorts, levels, terms, input_count;
    bl_expr assertions;
    theory saved;
    saved_term *last_assertion;
} scope;

/* Compatibility mode keeps setup open between set-logic and the first
   assertion-stack command. Strict ordering closes it at set-logic. */
typedef enum { SETUP_START, LOGIC_SELECTED, SETUP_CLOSED } setup_phase;

typedef struct {
    reader input;
    bl_context *ctx;
    name_table globals, locals; /* Global and lexical term names. */
    name_table sorts; /* A local term cannot hide a sort. */
    size_t serial, label_limit; /* Locals in scope on entry to a closed annotation. */
    scope *stack;
    size_t depth, stack_space; /* Physical records, including compressed pushes. */
    uint64_t level_blocks, levels; /* Logical depth in base 10^18. */
    bl_expr assertions;
    setup_phase setup;
    bool strict_order, boolean_only, models, assignments, has_model, done;
    bool cnf_stats, proof_used, profile, expand_let_names, print_success;
    const char *unknown_reason;
    bl_search_stats stats; /* Snapshot before any explanation trials. */
    const char *cnf, *drat;
    bool functions, arrays, defining;
    theory *extra;
    bool temporary;
    scope before_temporary; /* Before assumptions and model-local evaluations. */
    term_list labels; /* Pending model definitions. */
    bool produce_assertions;
    term_list formulas; /* Assert commands in active scopes, in source order. */
    bool cores, unsat_assumptions, unsat, explained;
    struct core_input *inputs;
    size_t input_count, input_capacity;
    term_list failed_assumptions; /* Syntax from the most recent UNSAT check. */
} session;

static inline bool is(token *t, const char *s) {
    return t->kind == ATOM && !strcmp(t->text, s);
}

static inline bool symbol_is(token *t, const char *s) {
    return (t->kind == ATOM || t->kind == QUOTED) && !strcmp(t->text, s);
}

/* Walk a validated list of terms, skipping each complete annotation
   after visiting it. Nested names are handled by the term compiler. */
static inline token *next_label(token *p, token *end) {
    while (p < end && !(p->kind == OPEN && is(p+1, "!"))) ++p;
    return p;
}

static inline bool fail(session *s, token *t, const char *kind, const char *message) {
    return diagnostic(&s->input, t, kind, message);
}

bool keyword(session *s, token *t);
bool numeral(session *s, token *at, const char *text, uint64_t *value);
bool parse_sort(session *s, token *t, unsigned *width);
bl_expr fresh(session *s, token *name, unsigned w);
const smt_sort *lookup_sort(session *s, token *name);
bool bind_sort(session *s, token *name, smt_sort type);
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
scope save_scope(session *s);
void restore_scope(session *s, scope saved);
void reject_terms(session *s, scope start);
bool rebuild_labels(session *s, token *list, scope start);
bool finish_model_labels(session *s, bool keep);
bool track_assertion(session *s, token *t);
bool track_assumptions(session *s, token *list);
bool explain_unsat(session *s, token *head);
bool model_request(session *s, token *head, token *list);
bool builtin_name(const char *name);
typedef enum { CLOSED_LABELS, EXPANDED_LABELS, REUSE_LABELS } term_mode;
bool compile_term(session *s, token *root, term_mode mode);
bool smt_command(session *s, token *cmd);
bool compile_assertion(session *s, token *root);
bl_expr resolve_name(session *s, token *t);
binding *find_function(session *s, token *t);
bool bind_name(session *s, token *name, bl_expr term, bool declared);
bool bind_local(session *s, token *name, bl_expr term, size_t mark);
void restore_names(name_table *table, size_t mark);
void release_names(name_table *table);

#endif
