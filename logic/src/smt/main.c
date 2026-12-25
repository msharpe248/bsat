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
    size_t mark = s->locals.count, first = s->ctx->count;
    for (token *p = params + 1; p < end_of(params); p = after(p)) {
        if (p->kind != OPEN || p->arity != 2 || !(p+1)->text)
            return fail(s, p, "syntax", "expected (name sort) parameter");
        smt_sort type;
        if (!parse_type(s, p+2, &type)) return false;
        if (type.index || type.domain) return fail(s, p, "unsupported", "expected scalar parameter");
        bl_expr param = fresh(s, p+1, type.width);
        if (!param || !bind_local(s, p+1, param, mark)) return false;
    }
    /* Compile before binding the function name. Recursion is unsupported. */
    s->defining = true;
    if (!compile_term(s, body, CLOSED_LABELS)) return false;
    s->defining = false;
    restore_names(&s->locals, mark);
    if (special_term(s, body->term) || width != body->term->width) return fail(s, body, "sort", "definition has wrong result sort");
    if (!bind_name(s, name, body->term, false)) return false;
    binding *function = &s->globals.names[s->globals.count - 1];
    function->first = first;
    function->arity = params->arity;
    return true;
}

static bool declare_sort(session *s, token *name, bool alias) {
    if (!name->text) return fail(s, name, "syntax", "expected sort name");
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
    return bind_sort(s, name, type);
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
        if (!compile_term(s, body, CLOSED_LABELS)) return false;
        if (!type_matches(s, body->term, type)) return fail(s, body, "sort", "definition has wrong result sort");
        return bind_name(s, name, body->term, false);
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
        if (!id || !bind_name(s, name, id, false)) { free(sig); return false; }
        binding *b = &s->globals.names[s->globals.count-1];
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
    return bind_name(s, name, term, true);
}

scope save_scope(session *s) {
    return (scope){.names = s->globals.count, .sorts = s->sorts.count, .terms = s->ctx->count,
                   .last_assertion = s->formulas.last, .input_count = s->input_count,
                   .assertions = s->assertions, .saved = s->extra ? *s->extra : (theory){0}};
}

/* Drop all references before reclaiming the suffix of the term graph. */
void restore_scope(session *s, scope saved) {
    if (saved.last_assertion != s->formulas.last)
        truncate_terms(&s->formulas, saved.last_assertion);
    s->input_count = saved.input_count;
    restore_names(&s->globals, saved.names);
    restore_names(&s->sorts, saved.sorts);
    theory_restore(s, saved.saved);
    s->assertions = saved.assertions;
    bl_rewind(s->ctx, saved.terms);
}

/* A single push fits uint64_t. Many compressed pushes can exceed it.
   Each allocated scope costs more than 19 bytes and adds at most 19
   blocks, so the high count also fits on 32- and 64-bit hosts. */
#define LEVEL_BLOCK UINT64_C(1000000000000000000)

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
        s->stack[s->depth] = save_scope(s);
        s->stack[s->depth++].levels = (size_t)n;
        s->levels += n % LEVEL_BLOCK;
        s->level_blocks += n / LEVEL_BLOCK + s->levels / LEVEL_BLOCK;
        s->levels %= LEVEL_BLOCK;
    } else {
        uint64_t hi = n / LEVEL_BLOCK, lo = n % LEVEL_BLOCK;
        if (hi > s->level_blocks || (hi == s->level_blocks && lo > s->levels))
            return fail(s, arg, "scope", "pop exceeds pushed levels");
        s->level_blocks -= hi + (s->levels < lo);
        if (s->levels < lo) s->levels += LEVEL_BLOCK;
        s->levels -= lo;
        while (n) {
            scope *top = &s->stack[s->depth - 1];
            restore_scope(s, *top);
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

void reject_terms(session *s, scope start) {
    restore_names(&s->locals, 0);
    s->label_limit = 0;
    s->defining = false;
    restore_scope(s, start);
}

static bl_expr assumption_list(session *s, token *list, term_mode mode) {
    bl_expr root = s->assertions;
    for (token *a = list + 1; a < end_of(list); a = after(a)) {
        if (!compile_term(s, a, mode)) return NULL;
        if (a->term->width) {
            fail(s, a, "sort", "assumption requires Bool");
            return NULL;
        }
        root = bl_and(s->ctx, root, a->term);
        if (!root) {
            fail(s, a, "construction", bl_error(s->ctx));
            return NULL;
        }
    }
    return root;
}

/* After validation, build the closed labels before the temporary terms.
   A later rewind can then reclaim even a prefix of unrelated calls or
   array witnesses without losing the names introduced by this list. */
bool rebuild_labels(session *s, token *list, scope start) {
    for (token *t = list + 1; t < end_of(list); ++t) t->term = NULL;
    restore_scope(s, start);
    token *end = end_of(list);
    for (token *t = next_label(list+1, end); t < end; t = next_label(after(t), end))
        if (!compile_term(s, t, CLOSED_LABELS)) return false;
    return true;
}

/* Validate in source order first so a later label cannot make an
   earlier forward reference legal. Unlabelled lists need one pass. */
static bl_expr assumptions(session *s, token *list, scope start) {
    bl_expr root = assumption_list(s, list, CLOSED_LABELS);
    if (!root || s->globals.count == start.names) {
        s->before_temporary = start;
        return root;
    }
    if (!rebuild_labels(s, list, start)) return NULL;
    s->before_temporary = save_scope(s);
    return assumption_list(s, list, REUSE_LABELS);
}

static bool solve_query(session *s, token *head, bl_expr root, token *list) {
    FILE *out = s->input.regular.stream;
    root = theory_root(s, head, root);
    if (!root) return false;
    if (s->cnf_stats) {
        bl_cnf f = {0};
        bool ok = bl_lower(s->ctx, root, &f);
        if (ok) fprintf(out, "variables %d clauses %zu\n", f.variables, f.count);
        bl_release(&f);
        if (!ok && s->ctx->stopped) return fail(s, head, "resource", "translation limit");
        return ok || fail(s, head, "solver", bl_error(s->ctx));
    }
    if (s->proof_used) return fail(s, head, "state", "proof export requires one query");
    s->proof_used = s->cnf != NULL;
    bl_result status = s->cnf ? bl_check_proof(s->ctx, root, s->cnf, s->drat)
                              : bl_check(s->ctx, root);
    if (status == BL_ERROR) return fail(s, head, "solver", bl_error(s->ctx));
    s->stats = bl_last_search(s->ctx);
    if (s->profile) {
        bl_search_stats stats = s->stats;
        FILE *log = s->input.diagnostics.stream;
        fprintf(log, "search %.6f conflicts %" PRIu64 " decisions %" PRIu64
                " propagations %" PRIu64 "\n", stats.cpu_seconds, stats.conflicts,
                stats.decisions, stats.propagations);
        if (fflush(log) || ferror(log))
            return fail(s, head, "I/O", "cannot write profile");
    }
    if (status == BL_UNSAT && list && (s->cores || s->unsat_assumptions) &&
        !track_assumptions(s, list)) return false;
    if (status == BL_UNKNOWN)
        s->unknown_reason = s->ctx->stopped ? "translation-limit" :
                            s->ctx->limits.sat_ms ? "timeout" : "search-stopped";
    s->unsat = status == BL_UNSAT;
    s->has_model = status == BL_SAT;
    reply_line(out, status == BL_SAT ? "sat" : status == BL_UNSAT ? "unsat" : "unknown");
    return true;
}

/* Only the public check establishes the current result. The input's
   :status header is a prediction, and core reduction can change the
   backend's last result and search statistics. */
static bool information(session *s, token *key) {
    FILE *out = s->input.regular.stream;
    if (!keyword(s, key)) return false;
    if (is(key, ":name")) reply_line(out, "(:name \"BSAT\")");
    else if (is(key, ":authors")) reply_line(out, "(:authors \"Michael Sharpe\")");
    else if (is(key, ":version")) reply_line(out, "(:version \"" BSAT_VERSION_STRING "\")");
    else if (is(key, ":error-behavior")) reply_line(out, "(:error-behavior immediate-exit)");
    else if (is(key, ":assertion-stack-levels")) {
        fprintf(out, "(:assertion-stack-levels ");
        if (s->level_blocks) fprintf(out, "%" PRIu64 "%018" PRIu64, s->level_blocks, s->levels);
        else fprintf(out, "%" PRIu64, s->levels);
        reply_line(out, ")");
    } else if (is(key, ":status")) {
        /* BSAT extension. No current result also reports unknown. */
        fprintf(out, "(:status %s)\n", s->has_model ? "sat" : s->unsat ? "unsat" : "unknown");
    } else if (is(key, ":reason-unknown")) {
        if (!s->unknown_reason) return fail(s, key, "state", "a current UNKNOWN result is required");
        fprintf(out, "(:reason-unknown %s)\n", s->unknown_reason);
    } else if (is(key, ":all-statistics")) {
        if (!s->has_model && !s->unsat && !s->unknown_reason)
            return fail(s, key, "state", "a current check result is required");
        fprintf(out, "(:conflicts %" PRIu64 " :decisions %" PRIu64 " :propagations %" PRIu64 ")\n",
               s->stats.conflicts, s->stats.decisions, s->stats.propagations);
    } else reply_line(out, "unsupported");
    return true;
}

/* Call only for commands without a specific reply. Changes to the
   output option take effect on the command that made the change. */
static bool acknowledge(session *s, bool ok) {
    FILE *out = s->input.regular.stream;
    if (ok && s->print_success) reply_line(out, "success");
    return ok;
}

static bool option_command(session *s, token *head, token *key) {
    FILE *out = s->input.regular.stream;
    if (!keyword(s, key)) return false;
    bool get = is(head, "get-option");
    if (is(key, ":regular-output-channel") || is(key, ":diagnostic-output-channel")) {
        output_channel *channel = is(key, ":regular-output-channel")
            ? &s->input.regular : &s->input.diagnostics;
        return select_channel(&s->input, channel, get ? NULL : after(key), s->print_success);
    }
    /* Keep the grammar and timing of standard options even for settings
       we cannot change. A NULL setting has a read-only default. */
    const struct {
        const char *name;
        bool *setting;
        enum { START_ONLY, ANY_MODE } when;
        enum { BOOLEAN_OPTION, NUMERAL_OPTION } type;
    } options[] = {
        {":print-success", &s->print_success, ANY_MODE, BOOLEAN_OPTION},
        {":produce-models", &s->models, START_ONLY, BOOLEAN_OPTION},
        {":produce-assignments", &s->assignments, START_ONLY, BOOLEAN_OPTION},
        {":produce-unsat-cores", &s->cores, START_ONLY, BOOLEAN_OPTION},
        {":produce-unsat-assumptions", &s->unsat_assumptions, START_ONLY, BOOLEAN_OPTION},
        {":produce-assertions", &s->produce_assertions, START_ONLY, BOOLEAN_OPTION},
        {":interactive-mode", &s->produce_assertions, START_ONLY, BOOLEAN_OPTION},
        {":global-declarations", NULL, START_ONLY, BOOLEAN_OPTION},
        {":produce-proofs", NULL, START_ONLY, BOOLEAN_OPTION},
        {":random-seed", NULL, START_ONLY, NUMERAL_OPTION},
        {":reproducible-resource-limit", NULL, ANY_MODE, NUMERAL_OPTION},
        {":verbosity", NULL, ANY_MODE, NUMERAL_OPTION}
    };
    for (size_t i = 0; i < sizeof options / sizeof *options; ++i) {
        if (!is(key, options[i].name)) continue;
        bool *setting = options[i].setting;
        if (get) {
            if (options[i].type == NUMERAL_OPTION) reply_line(out, "0");
            else reply_line(out, setting && *setting ? "true" : "false");
            return true;
        }
        token *value = after(key);
        if (options[i].type == NUMERAL_OPTION) {
            if (!numeral(s, value, value->text, NULL)) return false;
        } else if (!is(value, "true") && !is(value, "false"))
            return fail(s, value, "syntax", "expected true or false");
        if (options[i].when == START_ONLY) {
            if (s->strict_order && s->setup != SETUP_START)
                return fail(s, key, "state", "set this option before set-logic");
            if (setting && s->setup == SETUP_CLOSED)
                return fail(s, head, "state", "set options before declarations and assertions");
        }
        if (!setting) break;
        *setting = is(value, "true");
        return acknowledge(s, true);
    }
    reply_line(out, "unsupported");
    return true;
}

bool smt_command(session *s, token *cmd) {
    FILE *out = s->input.regular.stream;
    static const struct { const char *name; size_t args; } supported[] = {
        {"set-logic", 1}, {"set-option", 2}, {"declare-const", 2}, {"declare-fun", 3},
        {"define-fun", 4}, {"assert", 1}, {"push", 1}, {"pop", 1}, {"check-sat", 0},
        {"get-value", 1}, {"get-model", 0}, {"get-assignment", 0},
        {"get-assertions", 0}, {"get-unsat-core", 0}, {"get-unsat-assumptions", 0},
        {"set-info", 2}, {"get-info", 1}, {"exit", 0},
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
    if (is(head, "exit")) { s->done = true; return acknowledge(s, true); }
    if (is(head, "echo")) {
        if (arg->kind != STRING) return fail(s, arg, "syntax", "expected a string");
        print_tokens(out, arg);
        fputc('\n', out);
        return true;
    }
    if (is(head, "reset") || is(head, "reset-assertions")) {
        bl_limits limits = s->ctx->limits;
        bool simplify = s->ctx->simplify;
        bool incremental = s->ctx->incremental;
        finish_model_labels(s, false);
        truncate_terms(&s->formulas, NULL);
        truncate_terms(&s->failed_assumptions, NULL);
        s->input_count = 0;
        s->unsat = s->explained = false;
        restore_names(&s->globals, 0);
        restore_names(&s->sorts, 0);
        theory_free(s);
        s->temporary = false;
        s->depth = s->serial = 0;
        s->levels = s->level_blocks = 0;
        s->unknown_reason = NULL;
        s->has_model = false;
        if (is(head, "reset")) {
            if (!reset_channels(&s->input)) return false;
            s->setup = SETUP_START;
            s->boolean_only = false;
            s->models = s->assignments = s->produce_assertions = false;
            s->cores = s->unsat_assumptions = s->print_success = false;
            s->functions = s->arrays = false;
        }
        bl_destroy(s->ctx);
        s->ctx = bl_create();
        bl_set_simplify(s->ctx, simplify);
        bl_set_incremental(s->ctx, incremental);
        bl_set_limits(s->ctx, limits);
        s->assertions = bl_bool(s->ctx, true);
        if (!s->assertions) return fail(s, head, "resource", "cannot reset context");
        return acknowledge(s, true);
    }
    if (is(head, "set-info")) return acknowledge(s, metadata(s, arg));
    if (is(head, "get-info")) return information(s, arg);
    if (is(head, "set-logic")) {
        if (s->setup != SETUP_START) return fail(s, head, "state", "logic already selected");
        bool combined = is(arg, "QF_AUFBV") || is(arg, "ALL");
        s->functions = combined || is(arg, "QF_UF") || is(arg, "QF_UFBV");
        s->arrays = combined || is(arg, "QF_ABV");
        if (!is(arg, "QF_BV") && !s->functions && !s->arrays)
            return fail(s, arg, "unsupported", "unknown logic");
        s->setup = LOGIC_SELECTED;
        s->boolean_only = is(arg, "QF_UF");
        return acknowledge(s, true);
    }
    if (is(head, "get-option") || is(head, "set-option"))
        return option_command(s, head, arg);
    /* Above this point only commands permitted at startup have run,
       including reset-assertions, which preserves the setup phase.
       Check before dropping the last query or touching the stack. */
    if (s->strict_order && s->setup == SETUP_START)
        return fail(s, head, "state", "set-logic is required before this command");
    s->setup = SETUP_CLOSED;
    if (is(head, "get-assertions")) {
        if (!s->produce_assertions)
            return fail(s, head, "state", "enable :produce-assertions before asserting");
        print_terms(out, &s->formulas);
        return true;
    }
    if (is(head, "get-unsat-core") || is(head, "get-unsat-assumptions"))
        return explain_unsat(s, head);
    if (is(head, "get-value")) return model_request(s, head, arg);
    if (is(head, "get-model") || is(head, "get-assignment")) return model_request(s, head, NULL);
    /* Drop concrete model bindings and assumption-only observations
       before rebuilding the definitions for future symbolic queries. */
    if (s->temporary) {
        restore_scope(s, s->before_temporary);
        s->temporary = false;
    }
    truncate_terms(&s->failed_assumptions, NULL);
    s->unsat = s->explained = s->has_model = false;
    s->unknown_reason = NULL;
    if (!finish_model_labels(s, true)) return false;
    if (is(head, "check-sat")) return solve_query(s, head, s->assertions, NULL);
    if (is(head, "check-sat-assuming")) {
        if (arg->kind != OPEN) return fail(s, arg, "syntax", "expected assumption list");
        scope start = save_scope(s);
        bl_expr root = assumptions(s, arg, start);
        if (root && solve_query(s, head, root, arg)) {
            s->temporary = true;
            return true;
        }
        reject_terms(s, start);
        return false;
    }
    if (is(head, "push") || is(head, "pop")) return acknowledge(s, scopes(s, arg, is(head, "push")));
    if (is(head, "assert")) return acknowledge(s, compile_assertion(s, arg));
    if (is(head, "declare-sort") || is(head, "define-sort"))
        return acknowledge(s, declare_sort(s, arg, is(head, "define-sort")));
    if (is(head, "define-const") || is(head, "define-fun")) {
        scope start = save_scope(s);
        if (declare(s, head, arg)) return acknowledge(s, true);
        reject_terms(s, start);
        return false;
    }
    return acknowledge(s, declare(s, head, arg));
}

static int run(FILE *file, const char *path, session s, bool simplify, bool reuse,
               bl_limits limits, const char *directory) {
    if (!init_reader(&s.input, file, path, directory)) return 1;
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
        ok = status > 0 && smt_command(&s, s.input.items);
        FILE *out = s.input.regular.stream;
        if (ok && (fflush(out) || ferror(out)))
            ok = fail(&s, NULL, "I/O", "cannot write reply");
    }
    finish_model_labels(&s, false);
    truncate_terms(&s.formulas, NULL);
    truncate_terms(&s.failed_assumptions, NULL);
    free(s.inputs);
    release_names(&s.locals);
    release_names(&s.globals);
    release_names(&s.sorts);
    theory_free(&s);
    free(s.stack);
    if (!release_reader(&s.input)) ok = false;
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
    const char *directory = NULL;
    int i = 1;
    while (i < argc && !strncmp(argv[i], "--", 2)) {
        const char *flag = argv[i++];
        uint64_t n;
        if (!strcmp(flag, "--simplify")) simplify = true;
        else if (!strcmp(flag, "--incremental")) reuse = true;
        else if (!strcmp(flag, "--strict-order")) s.strict_order = true;
        else if (!strcmp(flag, "--expand-let-names")) s.expand_let_names = true;
        else if (!strcmp(flag, "--output-dir") && i < argc && !directory) directory = argv[i++];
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
    if (argc > i + 1 || (s.cnf && (s.cnf_stats || directory))) goto usage;
    if (argc == i || !strcmp(argv[i], "-")) return run(stdin, "<stdin>", s, simplify, reuse, limits, directory);
    FILE *file = fopen(argv[i], "rb");
    if (!file) { perror(argv[i]); return 1; }
    int result = run(file, argv[i], s, simplify, reuse, limits, directory);
    fclose(file);
    return result;
usage:
    fprintf(stderr, "usage: %s [--simplify] [--incremental] [--strict-order] [--expand-let-names] "
                    "[--profile] [--sat-ms N] [--max-wires N] "
                    "[[--output-dir DIR] [--cnf-stats] | --proof query.cnf proof.drat] [file.smt2 | -]\n", argv[0]);
    return help ? 0 : 2;
}
