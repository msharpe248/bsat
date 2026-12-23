#include "session.h"
#include <stdlib.h>
#include <inttypes.h>

/* Each declaration or formal parameter gets a fresh node. Popping a
   scope can make the same source spelling available at a different sort. */
static bl_expr fresh(session *s, token *name, unsigned w) {
    if (s->serial == SIZE_MAX) {
        fail(s, name, "resource", "too many declarations");
        return NULL;
    }
    char id[3 * sizeof(size_t) + 2];
    snprintf(id, sizeof id, "@%zu", ++s->serial);
    bl_expr term = w ? bl_bv_var(s->ctx, id, w) : bl_bool_var(s->ctx, id);
    if (!term) fail(s, name, "construction", bl_error(s->ctx));
    return term;
}

static bool define(session *s, token *name, token *params, token *body, unsigned width) {
    size_t mark = s->count, first = s->ctx->count;
    for (token *p = params + 1; p < end_of(params); p = after(p)) {
        if (p->kind != OPEN || p->arity != 2 || !(p+1)->text)
            return fail(s, p, "syntax", "expected (name sort) parameter");
        unsigned w;
        if (!parse_sort(s, p+2, &w)) return false;
        bl_expr param = fresh(s, p+1, w);
        if (!param || !bind_name(s, p+1, param, mark, false)) return false;
    }
    /* Compile before binding the function name. Recursion is unsupported. */
    if (!compile_term(s, body)) return false;
    restore_names(s, mark);
    if (width != body->term->width) return fail(s, body, "sort", "definition has wrong result sort");
    if (!bind_name(s, name, body->term, 0, false)) return false;
    binding *function = &s->names[s->count - 1];
    function->first = first;
    function->arity = params->arity;
    return true;
}

static bool declare(session *s, token *head, token *name) {
    if (!name->text) return fail(s, name, "syntax", "expected declaration name");
    token *params = after(name), *sort = params;
    if (!is(head, "declare-const") && !is(head, "define-const")) {
        if (params->kind != OPEN) return fail(s, params, "syntax", "expected parameter list");
        if (params->arity && is(head, "declare-fun"))
            return fail(s, params, "unsupported", "uninterpreted functions with parameters");
        sort = after(params);
    }
    unsigned w;
    if (!parse_sort(s, sort, &w)) return false;
    if (is(head, "define-const")) {
        token *body = after(sort);
        if (!compile_term(s, body)) return false;
        if (body->term->width != w) return fail(s, body, "sort", "definition has wrong result sort");
        return bind_name(s, name, body->term, 0, false);
    }
    if (is(head, "define-fun")) return define(s, name, params, after(sort), w);
    bl_expr term = fresh(s, name, w);
    return term && bind_name(s, name, term, 0, true);
}

static bool scopes(session *s, token *arg, bool push) {
    uint64_t n;
    if (!numeral(s, arg, arg->text, &n)) return false;
    if (!n) return true;
    if (push) {
        /* A single record represents all identical levels from push n. */
        if (n > SIZE_MAX) return fail(s, arg, "resource", "scope count too large");
        if (s->depth == s->stack_space) {
            if (s->stack_space > SIZE_MAX / sizeof(scope) / 2)
                return fail(s, arg, "resource", "scope stack full");
            size_t size = s->stack_space ? s->stack_space * 2 : 16;
            scope *p = realloc(s->stack, size * sizeof(scope));
            if (!p) return fail(s, arg, "resource", "cannot grow scope stack");
            s->stack = p;
            s->stack_space = size;
        }
        s->stack[s->depth++] = (scope){s->count, (size_t)n, s->assertions};
    } else {
        while (n) {
            if (!s->depth) return fail(s, arg, "scope", "pop exceeds pushed levels");
            scope *top = &s->stack[s->depth - 1];
            restore_names(s, top->names);
            s->assertions = top->assertions;
            if (n < top->levels) {
                top->levels -= (size_t)n;
                break;
            }
            n -= top->levels;
            --s->depth;
        }
    }
    return true;
}

static void print_sort(unsigned w) {
    if (w) printf("(_ BitVec %u)", w);
    else fputs("Bool", stdout);
}

static void print_value(session *s, bl_expr t) {
    const uint64_t *value = digits(&s->ctx->model[t->id].value);
    if (!t->width) fputs(*value ? "true" : "false", stdout);
    else {
        fputs("#b", stdout);
        for (unsigned j = t->width; j-- > 0;) putchar(bit_at(value, j) ? '1' : '0');
    }
}

static bool model(session *s, token *head, token *list) {
    if (!s->models) return fail(s, head, "state", "enable :produce-models before solving");
    if (!s->has_model) return fail(s, head, "state", "a current SAT result is required");
    if (list) {
        if (list->kind != OPEN || !list->arity)
            return fail(s, list, "syntax", "expected a nonempty list of terms");
        /* Check the whole request before printing even its first pair. */
        for (token *p = list + 1; p < end_of(list); p = after(p))
            if (!compile_term(s, p)) return false;
    }
    size_t capacity = list ? list->arity : s->count;
    bl_expr *targets = calloc(capacity, sizeof(*targets));
    if (capacity && !targets) return fail(s, head, "resource", "cannot allocate model request");
    size_t count = 0;
    if (list) {
        for (token *p = list + 1; p < end_of(list); p = after(p))
            targets[count++] = p->term;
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
            print_value(s, p->term);
            putchar(')');
        }
    } else {
        for (size_t i = 0; i < s->count; ++i) {
            const binding *b = &s->names[i];
            if (!b->declared) continue;
            const char *bar = b->quoted ? "|" : "";
            printf("\n  (define-fun %s%s%s () ", bar, b->name, bar);
            print_sort(b->term->width);
            putchar(' ');
            print_value(s, b->term);
            putchar(')');
        }
    }
    puts(")");
    return true;
}

/* These headers describe the input. In particular :status must never
   supply an answer, change the formula or invalidate a model. */
static bool metadata(session *s, token *key) {
    token *value = after(key);
    if (is(key, ":status"))
        return is(value, "sat") || is(value, "unsat") || is(value, "unknown") ||
               fail(s, value, "syntax", "expected sat, unsat or unknown");
    if (is(key, ":smt-lib-version"))
        return is(value, "2.6") || is(value, "2.7") ||
               fail(s, value, "unsupported", "expected version 2.6 or 2.7");
    if (is(key, ":source") && value->kind == QUOTED) return true;
    if (is(key, ":source") || is(key, ":license") || is(key, ":category") ||
        is(key, ":notes") || is(key, ":name"))
        return value->kind == STRING || fail(s, value, "syntax", "expected metadata string");
    return fail(s, key, "unsupported", "unknown information attribute");
}

static bool command(session *s, token *cmd) {
    static const struct { const char *name; size_t args; } supported[] = {
        {"set-logic", 1}, {"set-option", 2}, {"declare-const", 2}, {"declare-fun", 3},
        {"define-fun", 4}, {"assert", 1}, {"push", 1}, {"pop", 1}, {"check-sat", 0},
        {"get-value", 1}, {"get-model", 0}, {"set-info", 2}, {"exit", 0},
        {"check-sat-assuming", 1}, {"reset", 0}, {"reset-assertions", 0}, {"echo", 1},
        {"define-const", 3}, {"get-option", 1}
    };
    token *head = cmd + 1;
    if (head->kind != ATOM) return fail(s, head, "syntax", "expected command name");
    size_t i = 0;
    for (; i < sizeof supported / sizeof *supported; ++i)
        if (is(head, supported[i].name)) break;
    if (i == sizeof supported / sizeof *supported) return fail(s, head, "unsupported", "unknown command");
    if (cmd->arity != supported[i].args + 1) return fail(s, head, "arity", "wrong command argument count");
    token *arg = cmd + 2;
    if (is(head, "exit")) { s->done = true; return true; }
    if (is(head, "echo")) {
        if (arg->kind != STRING) return fail(s, arg, "syntax", "expected a string");
        print_tokens(arg);
        putchar('\n');
        return true;
    }
    if (is(head, "reset") || is(head, "reset-assertions")) {
        bl_limits limits = s->ctx->limits;
        bool simplify = s->ctx->simplify;
        bool incremental = s->ctx->incremental;
        restore_names(s, 0);
        s->depth = s->serial = 0;
        s->has_model = false;
        if (is(head, "reset")) s->logic_set = s->boolean_only = s->started = s->models = false;
        bl_destroy(s->ctx);
        s->ctx = bl_create();
        bl_set_simplify(s->ctx, simplify);
        bl_set_incremental(s->ctx, incremental);
        bl_set_limits(s->ctx, limits);
        s->assertions = bl_bool(s->ctx, true);
        return s->assertions || fail(s, head, "resource", "cannot reset context");
    }
    if (is(head, "set-info")) return metadata(s, arg);
    if (is(head, "set-logic")) {
        if (s->logic_set || s->started) return fail(s, head, "state", "logic already selected");
        if (!is(arg, "QF_BV") && !is(arg, "QF_UF"))
            return fail(s, arg, "unsupported", "expected QF_BV or the Boolean subset of QF_UF");
        s->logic_set = true;
        s->boolean_only = is(arg, "QF_UF");
        return true;
    }
    if (is(head, "get-option")) {
        if (!is(arg, ":produce-models")) return fail(s, arg, "unsupported", "unknown option");
        puts(s->models ? "true" : "false");
        return true;
    }
    if (is(head, "set-option")) {
        if (!is(arg, ":produce-models")) return fail(s, arg, "unsupported", "unknown option");
        token *v = after(arg);
        if (s->started) return fail(s, head, "state", "set options before declarations and assertions");
        if (!is(v, "true") && !is(v, "false")) return fail(s, v, "syntax", "expected true or false");
        s->models = is(v, "true");
        return true;
    }
    s->started = true;
    if (is(head, "get-value")) return model(s, head, arg);
    if (is(head, "get-model")) return model(s, head, NULL);
    s->has_model = false;
    if (is(head, "check-sat") || is(head, "check-sat-assuming")) {
        bl_expr root = s->assertions;
        if (is(head, "check-sat-assuming")) {
            if (arg->kind != OPEN) return fail(s, arg, "syntax", "expected assumption list");
            for (token *a = arg+1; a < end_of(arg); a = after(a)) {
                if (!compile_term(s, a)) return false;
                if (a->term->width) return fail(s, a, "sort", "assumption requires Bool");
                root = bl_and(s->ctx, root, a->term);
                if (!root) return fail(s, a, "construction", bl_error(s->ctx));
            }
        }
        if (s->cnf_stats) {
            bl_cnf f = {0};
            bool ok = bl_lower(s->ctx, root, &f);
            if (ok) printf("variables %d clauses %zu\n", f.variables, f.count);
            bl_release(&f);
            if (!ok && s->ctx->stopped) return fail(s, head, "resource", "translation limit");
            return ok || fail(s, head, "solver", bl_error(s->ctx));
        }
        if (s->proof_used) return fail(s, head, "state", "proof export requires one query");
        s->proof_used = s->cnf != NULL;
        bl_result status = s->cnf ? bl_check_proof(s->ctx, root, s->cnf, s->drat)
                                  : bl_check(s->ctx, root);
        if (status == BL_ERROR) return fail(s, head, "solver", bl_error(s->ctx));
        if (s->profile) {
            bl_search_stats stats = bl_last_search(s->ctx);
            fprintf(stderr, "search %.6f conflicts %" PRIu64 " decisions %" PRIu64
                    " propagations %" PRIu64 "\n", stats.cpu_seconds, stats.conflicts,
                    stats.decisions, stats.propagations);
        }
        s->has_model = status == BL_SAT;
        puts(status == BL_SAT ? "sat" : status == BL_UNSAT ? "unsat" : "unknown");
        return true;
    }
    if (is(head, "push") || is(head, "pop")) return scopes(s, arg, is(head, "push"));
    if (is(head, "assert")) {
        token *label = NULL;
        if (arg->kind == OPEN && is(arg+1, "!")) {
            if (arg->arity != 4 || !is(after(arg+2), ":named"))
                return fail(s, arg, "unsupported", "expected (! term :named symbol)");
            label = after(arg+2) + 1;
            arg += 2;
        }
        if (!compile_term(s, arg)) return false;
        if (label && !bind_name(s, label, arg->term, 0, false)) return false;
        if (arg->term->width) return fail(s, arg, "sort", "assert requires Bool");
        s->assertions = bl_and(s->ctx, s->assertions, arg->term);
        return s->assertions || fail(s, arg, "construction", bl_error(s->ctx));
    }
    return declare(s, head, arg);
}

static int run(FILE *file, const char *path, session s, bool simplify, bool reuse, bl_limits limits) {
    s.input = (reader){.file = file, .path = path, .line = 1, .column = 1};
    s.ctx = bl_create();
    bl_set_simplify(s.ctx, simplify);
    bl_set_incremental(s.ctx, reuse);
    bl_set_limits(s.ctx, limits);
    s.assertions = bl_bool(s.ctx, true);
    bool ok = s.assertions != NULL;
    if (!ok) fail(&s, NULL, "resource", "cannot create context");
    while (ok && !s.done) {
        int status = read_command(&s.input);
        if (!status) break;
        ok = status > 0 && command(&s, s.input.items);
        if (ok && (fflush(stdout) || ferror(stdout)))
            ok = fail(&s, NULL, "I/O", "cannot write reply");
    }
    restore_names(&s, 0);
    free(s.names);
    free(s.buckets);
    free(s.stack);
    release_reader(&s.input);
    bl_destroy(s.ctx);
    return ok ? 0 : 1;
}

static bool number(const char *str, uint64_t max, uint64_t *out) {
    uint64_t n = 0;
    if (!*str) return false;
    for (; *str; ++str) {
        unsigned d = (unsigned)(*str - '0');
        if (d > 9 || n > (max - d) / 10) return false;
        n = n * 10 + d;
    }
    *out = n;
    return true;
}

int main(int argc, char **argv) {
    session s = {0};
    bl_limits limits = {0};
    bool simplify = false, reuse = false, help = false;
    int i = 1;
    while (i < argc && !strncmp(argv[i], "--", 2)) {
        const char *flag = argv[i++];
        uint64_t n;
        if (!strcmp(flag, "--simplify")) simplify = true;
        else if (!strcmp(flag, "--incremental")) reuse = true;
        else if (!strcmp(flag, "--profile")) s.profile = true;
        else if (!strcmp(flag, "--cnf-stats")) s.cnf_stats = true;
        else if (!strcmp(flag, "--proof") && i + 1 < argc && !s.cnf) {
            s.cnf = argv[i++];
            s.drat = argv[i++];
        } else if (!strcmp(flag, "--sat-ms") && i < argc && number(argv[i++], UINT32_MAX, &n))
            limits.sat_ms = (uint32_t)n;
        else if (!strcmp(flag, "--max-wires") && i < argc && number(argv[i++], SIZE_MAX, &n))
            limits.wires = (size_t)n;
        else {
            help = !strcmp(flag, "--help");
            goto usage;
        }
    }
    if (argc > i + 1 || (s.cnf && s.cnf_stats)) goto usage;
    if (argc == i || !strcmp(argv[i], "-")) return run(stdin, "<stdin>", s, simplify, reuse, limits);
    FILE *file = fopen(argv[i], "rb");
    if (!file) { perror(argv[i]); return 1; }
    int result = run(file, argv[i], s, simplify, reuse, limits);
    fclose(file);
    return result;
usage:
    fprintf(stderr, "usage: %s [--simplify] [--incremental] [--profile] [--sat-ms N] [--max-wires N] "
                    "[--cnf-stats | --proof query.cnf proof.drat] [file.smt2 | -]\n", argv[0]);
    return help ? 0 : 2;
}
