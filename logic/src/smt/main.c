#include "theory.h"
#include <stdlib.h>
#include <inttypes.h>

/* Each declaration or formal parameter gets a fresh node. Popping a
   scope can make the same source spelling available at a different sort. */
bl_expr fresh(session *s, token *name, unsigned w) {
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
        smt_sort type;
        if (!parse_type(s, p+2, &type)) return false;
        if (type.index || type.domain) return fail(s, p, "unsupported", "expected scalar parameter");
        bl_expr param = fresh(s, p+1, type.width);
        if (!param || !bind_name(s, p+1, param, mark, false)) return false;
    }
    /* Compile before binding the function name. Recursion is unsupported. */
    s->defining = true;
    if (!compile_term(s, body)) return false;
    s->defining = false;
    restore_names(s, mark);
    if (special_term(s, body->term) || width != body->term->width) return fail(s, body, "sort", "definition has wrong result sort");
    if (!bind_name(s, name, body->term, 0, false)) return false;
    binding *function = &s->names[s->count - 1];
    function->first = first;
    function->arity = params->arity;
    return true;
}

static bool declare_sort(session *s, token *name, bool alias) {
    if (!name->text) return fail(s, name, "syntax", "expected sort name");
    if (!strcmp(name->text, "Bool") || !strcmp(name->text, "Array") || !strcmp(name->text, "BitVec"))
        return fail(s, name, "unsupported", "rebinding built-in sort");
    smt_sort type;
    if (alias) {
        if (name[1].kind != OPEN || name[1].arity)
            return fail(s, name+1, "unsupported", "expected empty sort parameter list");
        if (!parse_type(s, after(name+1), &type)) return false;
    } else {
        if (!s->functions || !is(name+1, "0"))
            return fail(s, name, "unsupported", "expected nullary abstract sort in UF logic");
        if (s->serial == SIZE_MAX) return fail(s, name, "resource", "too many declarations");
        type = (smt_sort){.width = 32, .domain = ++s->serial};
    }
    if (!bind_name(s, name, NULL, 0, false)) return false;
    binding *b = &s->names[s->count-1];
    b->sort_name = true;
    b->signature = malloc(sizeof(type));
    if (!b->signature) return fail(s, name, "resource", "cannot allocate sort");
    b->signature[0] = type;
    return true;
}

static bool declare(session *s, token *head, token *name) {
    if (!name->text) return fail(s, name, "syntax", "expected declaration name");
    token *params = after(name), *sort = params;
    if (!is(head, "declare-const") && !is(head, "define-const")) {
        if (params->kind != OPEN) return fail(s, params, "syntax", "expected parameter list");
        if (params->arity && is(head, "declare-fun") && !s->functions)
            return fail(s, params, "unsupported", "uninterpreted functions with parameters");
        sort = after(params);
    }
    smt_sort type;
    if (!parse_type(s, sort, &type)) return false;
    if (is(head, "define-const") || (is(head, "define-fun") && !params->arity)) {
        token *body = after(sort);
        if (!compile_term(s, body)) return false;
        if (!type_matches(s, body->term, type)) return fail(s, body, "sort", "definition has wrong result sort");
        return bind_name(s, name, body->term, 0, false);
    }
    if (is(head, "define-fun")) {
        if (type.index || type.domain) return fail(s, sort, "unsupported", "expected scalar result");
        return define(s, name, params, after(sort), type.width);
    }
    if (is(head, "declare-fun") && params->arity) {
        if (type.index) return fail(s, sort, "unsupported", "array-valued function");
        smt_sort *sig = calloc(params->arity + 1, sizeof(*sig));
        if (!sig) return fail(s, params, "resource", "cannot allocate function signature");
        sig[0] = type;
        size_t i = 1;
        for (token *p = params+1; p < end_of(params); p = after(p), ++i) {
            if (!parse_type(s, p, &sig[i])) { free(sig); return false; }
            if (sig[i].index) { free(sig); return fail(s, p, "unsupported", "array-valued argument"); }
        }
        bl_expr id = fresh(s, name, 0);
        if (!id || !bind_name(s, name, id, 0, false)) { free(sig); return false; }
        binding *b = &s->names[s->count-1];
        b->arity = params->arity;
        b->signature = sig;
        return true;
    }
    bl_expr term = fresh(s, name, type.index ? 1 : type.width);
    if (!mark_type(s, name, term, type)) return false;
    if (type.index) {
        bl_expr fallback = fresh(s, name, type.width);
        if (!fallback) return false;
        array_tag(s, term)->fallback = fallback;
    }
    return bind_name(s, name, term, 0, true);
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
        s->stack[s->depth++] = (scope){
            .names = s->count, .levels = (size_t)n, .terms = s->ctx->count,
            .assertions = s->assertions, .saved = s->extra ? *s->extra : (theory){0}
        };
    } else {
        while (n) {
            if (!s->depth) return fail(s, arg, "scope", "pop exceeds pushed levels");
            scope *top = &s->stack[s->depth - 1];
            restore_names(s, top->names);
            theory_restore(s, top->saved);
            s->assertions = top->assertions;
            bl_rewind(s->ctx, top->terms);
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

/* These headers describe the input. In particular :status must never
   supply an answer, change the formula or invalidate a model. */
static bool metadata(session *s, token *key) {
    token *value = after(key);
    if (is(key, ":status"))
        return is(value, "sat") || is(value, "unsat") || is(value, "unknown") ||
               fail(s, value, "syntax", "expected sat, unsat or unknown");
    if (is(key, ":smt-lib-version"))
        return is(value, "2.0") || is(value, "2.5") || is(value, "2.6") || is(value, "2.7") ||
               fail(s, value, "unsupported", "unknown SMT-LIB version");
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
        {"define-const", 3}, {"get-option", 1}, {"define-sort", 3}, {"declare-sort", 2}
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
        theory_free(s);
        s->temporary = false;
        s->depth = s->serial = 0;
        s->has_model = false;
        if (is(head, "reset")) s->logic_set = s->boolean_only = s->started = s->models = false;
        if (is(head, "reset")) s->functions = s->arrays = false;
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
        s->functions = is(arg, "QF_UF") || is(arg, "QF_UFBV") || is(arg, "QF_AUFBV");
        s->arrays = is(arg, "QF_ABV") || is(arg, "QF_AUFBV");
        if (!is(arg, "QF_BV") && !s->functions && !s->arrays)
            return fail(s, arg, "unsupported", "unknown logic");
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
    if (is(head, "get-value")) return model_request(s, head, arg);
    if (is(head, "get-model")) return model_request(s, head, NULL);
    /* Preserve calls and witness addresses from assumptions for model
       inspection. They do not belong to the next query or scope. */
    if (s->temporary) {
        theory_restore(s, s->before_assumptions);
        bl_rewind(s->ctx, s->assumption_mark);
        s->temporary = false;
    }
    s->has_model = false;
    if (is(head, "check-sat") || is(head, "check-sat-assuming")) {
        bl_expr root = s->assertions;
        if (is(head, "check-sat-assuming")) {
            s->before_assumptions = s->extra ? *s->extra : (theory){0};
            s->assumption_mark = s->ctx->count;
            s->temporary = true;
            if (arg->kind != OPEN) return fail(s, arg, "syntax", "expected assumption list");
            for (token *a = arg+1; a < end_of(arg); a = after(a)) {
                if (!compile_term(s, a)) return false;
                if (a->term->width) return fail(s, a, "sort", "assumption requires Bool");
                root = bl_and(s->ctx, root, a->term);
                if (!root) return fail(s, a, "construction", bl_error(s->ctx));
            }
        }
        root = theory_root(s, head, root);
        if (!root) return false;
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
        if (!compile_assertion(s, arg)) return false;
        if (arg->term->width) return fail(s, arg, "sort", "assert requires Bool");
        s->assertions = bl_and(s->ctx, s->assertions, arg->term);
        return s->assertions || fail(s, arg, "construction", bl_error(s->ctx));
    }
    if (is(head, "declare-sort") || is(head, "define-sort"))
        return declare_sort(s, arg, is(head, "define-sort"));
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
    theory_free(&s);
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
