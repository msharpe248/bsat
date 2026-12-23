#include "session.h"
#include <stdlib.h>

/* Buckets and their links store indices plus one. Newer bindings always
   come first, including after a resize. Pop restores shadowed declarations. */
static size_t bucket(const char *name, size_t capacity) {
    size_t hash = 2166136261u;
    for (const unsigned char *p = (const unsigned char *)name; *p; ++p)
        hash = (hash ^ *p) * 16777619u;
    return hash % capacity;
}

static void link_name(session *s, size_t i) {
    size_t k = bucket(s->names[i].name, s->capacity);
    s->names[i].previous = s->buckets[k];
    s->buckets[k] = i + 1;
}

static bool grow(session *s) {
    if (s->capacity > SIZE_MAX / sizeof(binding) / 2) return false;
    size_t n = s->capacity ? s->capacity * 2 : 32;
    size_t *buckets = calloc(n, sizeof(size_t));
    if (!buckets) return false;
    binding *names = realloc(s->names, n * sizeof(binding));
    if (!names) { free(buckets); return false; }
    free(s->buckets);
    s->names = names;
    s->capacity = n;
    s->buckets = buckets;
    for (size_t i = 0; i < s->count; ++i) link_name(s, i);
    return true;
}

static size_t find_name(session *s, const char *name) {
    if (!s->count) return 0;
    size_t i = s->buckets[bucket(name, s->capacity)];
    while (i && strcmp(s->names[i - 1].name, name)) i = s->names[i - 1].previous;
    return i;
}

binding *lookup_binding(session *s, token *name) {
    if (name->kind != ATOM && name->kind != QUOTED) return NULL;
    size_t i = find_name(s, name->text);
    return i ? &s->names[i-1] : NULL;
}

static bool symbol(session *s, token *t) {
    static const char *const reserved[] = {
        "BINARY", "DECIMAL", "HEXADECIMAL", "NUMERAL", "STRING", "_", "!",
        "as", "lambda", "let", "exists", "forall", "match", "par",
        "assert", "check-sat", "check-sat-assuming", "declare-const", "declare-fun",
        "declare-sort", "declare-sort-parameter", "declare-datatype", "declare-datatypes",
        "define-const", "define-fun",
        "define-fun-rec", "define-funs-rec", "define-sort", "echo", "exit",
        "get-assertions", "get-assignment", "get-info", "get-model", "get-option",
        "get-proof", "get-unsat-assumptions", "get-unsat-core", "get-value",
        "pop", "push", "reset", "reset-assertions", "set-info", "set-logic", "set-option"
    };
    if (t->kind == QUOTED) return true;
    if (t->kind != ATOM || (*t->text >= '0' && *t->text <= '9') ||
        t->text[strspn(t->text, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
                              "0123456789~!@$%^&*_-+=<>.?/")])
        return fail(s, t, "syntax", "expected a symbol");
    for (size_t i = 0; i < sizeof reserved / sizeof *reserved; ++i)
        if (is(t, reserved[i])) return fail(s, t, "syntax", "reserved word in symbol position");
    return true;
}

bool bind_name(session *s, token *t, bl_expr term, size_t mark, bool declared) {
    if (!symbol(s, t)) return false;
    if (builtin_name(t->text) || (s->arrays && (!strcmp(t->text, "store") || !strcmp(t->text, "select"))))
        return fail(s, t, "unsupported", "rebinding a built-in");
    if (find_name(s, t->text) > mark) return fail(s, t, "symbol", "duplicate name");
    if (s->count == s->capacity && !grow(s)) return fail(s, t, "resource", "name table full");
    char *copy = malloc(strlen(t->text) + 1);
    if (!copy) return fail(s, t, "resource", "cannot store name");
    strcpy(copy, t->text);
    s->names[s->count] = (binding){.name = copy, .term = term,
                                   .quoted = t->kind == QUOTED, .declared = declared};
    link_name(s, s->count++);
    return true;
}

bl_expr resolve_name(session *s, token *t) {
    if (!symbol(s, t)) return NULL;
    size_t i = find_name(s, t->text);
    if (i) {
        binding *b = &s->names[i - 1];
        if (b->sort_name) { fail(s, t, "sort", "sort used as a term"); return NULL; }
        if (!b->arity) return b->term;
        fail(s, t, "arity", "function requires arguments");
        return NULL;
    }
    fail(s, t, "symbol", "undeclared name");
    return NULL;
}

binding *find_function(session *s, token *t) {
    if (!symbol(s, t)) return NULL;
    size_t i = find_name(s, t->text);
    if (!i) { fail(s, t, "unsupported", "unknown operator"); return NULL; }
    binding *b = &s->names[i - 1];
    if (!b->arity) { fail(s, t, "arity", "constant used as a function"); return NULL; }
    return b;
}

void restore_names(session *s, size_t mark) {
    while (s->count > mark) {
        binding *b = &s->names[--s->count];
        s->buckets[bucket(b->name, s->capacity)] = b->previous;
        free(b->signature);
        free(b->name);
    }
}
