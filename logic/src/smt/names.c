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

static void link_name(name_table *table, size_t i) {
    size_t k = bucket(table->names[i].name, table->capacity);
    table->names[i].previous = table->buckets[k];
    table->buckets[k] = i + 1;
}

static bool grow(name_table *table) {
    if (table->capacity > SIZE_MAX / sizeof(binding) / 2) return false;
    size_t n = table->capacity ? table->capacity * 2 : 32;
    size_t *buckets = calloc(n, sizeof(size_t));
    if (!buckets) return false;
    binding *names = realloc(table->names, n * sizeof(binding));
    if (!names) { free(buckets); return false; }
    free(table->buckets);
    table->names = names;
    table->capacity = n;
    table->buckets = buckets;
    for (size_t i = 0; i < table->count; ++i) link_name(table, i);
    return true;
}

static size_t find_name(name_table *table, const char *name) {
    if (!table->count) return 0;
    size_t i = table->buckets[bucket(name, table->capacity)];
    while (i && strcmp(table->names[i - 1].name, name)) i = table->names[i - 1].previous;
    return i;
}

const smt_sort *lookup_sort(session *s, token *name) {
    if (name->kind != ATOM && name->kind != QUOTED) return NULL;
    size_t i = find_name(&s->sorts, name->text);
    return i ? &s->sorts.names[i - 1].type : NULL;
}

static const char symbol_chars[] = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
                                   "0123456789~!@$%^&*_-+=<>.?/";

bool keyword(session *s, token *t) {
    if (t->kind != ATOM || t->text[0] != ':' || !t->text[1] ||
        t->text[1 + strspn(t->text + 1, symbol_chars)])
        return fail(s, t, "syntax", "expected a keyword");
    return true;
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
        t->text[strspn(t->text, symbol_chars)])
        return fail(s, t, "syntax", "expected a symbol");
    for (size_t i = 0; i < sizeof reserved / sizeof *reserved; ++i)
        if (is(t, reserved[i])) return fail(s, t, "syntax", "reserved word in symbol position");
    return true;
}

static bool insert_name(session *s, name_table *table, token *t, bl_expr term,
                        size_t mark, bool declared) {
    if (!symbol(s, t)) return false;
    if (table != &s->sorts) {
        bool array_op = s->arrays && (symbol_is(t, "store") || symbol_is(t, "select"));
        if (array_op || builtin_name(t->text))
            return fail(s, t, "unsupported", "rebinding a built-in");
    }
    if (s->has_model && s->functions && table == &s->globals && *t->text == '@' &&
        !strncmp(t->text + strspn(t->text, "@"), "bsat!", 5))
        return fail(s, t, "symbol", "reserved abstract value name");
    if (find_name(table, t->text) > mark) return fail(s, t, "symbol", "duplicate name");
    if (table->count == table->capacity && !grow(table)) return fail(s, t, "resource", "name table full");
    char *copy = malloc(strlen(t->text) + 1);
    if (!copy) return fail(s, t, "resource", "cannot store name");
    strcpy(copy, t->text);
    table->names[table->count] = (binding){
        .name = copy, .term = term, .quoted = t->kind == QUOTED, .declared = declared
    };
    link_name(table, table->count++);
    return true;
}

bool bind_sort(session *s, token *t, smt_sort type) {
    if (symbol_is(t, "Bool") || (s->arrays && symbol_is(t, "Array")) ||
        (!s->boolean_only && symbol_is(t, "BitVec")))
        return fail(s, t, "unsupported", "rebinding built-in sort");
    if (!insert_name(s, &s->sorts, t, NULL, 0, false)) return false;
    s->sorts.names[s->sorts.count - 1].type = type;
    return true;
}

bool bind_name(session *s, token *t, bl_expr term, bool declared) {
    return insert_name(s, &s->globals, t, term, 0, declared);
}

bool bind_local(session *s, token *t, bl_expr term, size_t mark) {
    return insert_name(s, &s->locals, t, term, mark, false);
}

bl_expr resolve_name(session *s, token *t) {
    if (!symbol(s, t)) return NULL;
    size_t i = find_name(&s->locals, t->text);
    if (i) {
        /* A local present on entry to a label makes the labelled term
           open. New locals introduced inside the label are allowed. */
        if (i <= s->label_limit) {
            fail(s, t, "unsupported", s->defining
                 ? "named term refers to an enclosing let binding or function parameter"
                 : "named term refers to an enclosing let binding");
            return NULL;
        }
        return s->locals.names[i - 1].term;
    }
    i = find_name(&s->globals, t->text);
    if (i) {
        binding *b = &s->globals.names[i - 1];
        if (!b->arity) return b->term;
        fail(s, t, "arity", "function requires arguments");
        return NULL;
    }
    if (lookup_sort(s, t)) fail(s, t, "sort", "sort used as a term");
    else fail(s, t, "symbol", "undeclared name");
    return NULL;
}

binding *find_function(session *s, token *t) {
    if (!symbol(s, t)) return NULL;
    /* A local variable shadows a global function in operator position. */
    name_table *table = &s->locals;
    size_t i = find_name(table, t->text);
    if (!i) {
        table = &s->globals;
        i = find_name(table, t->text);
    }
    if (!i) { fail(s, t, "unsupported", "unknown operator"); return NULL; }
    binding *b = &table->names[i - 1];
    if (!b->arity) { fail(s, t, "arity", "constant used as a function"); return NULL; }
    return b;
}

void restore_names(name_table *table, size_t mark) {
    while (table->count > mark) {
        binding *b = &table->names[--table->count];
        table->buckets[bucket(b->name, table->capacity)] = b->previous;
        free(b->signature);
        free(b->name);
    }
}

void release_names(name_table *table) {
    restore_names(table, 0);
    free(table->names);
    free(table->buckets);
}
