#include "difference.h"
#include "reader.h"
#include <inttypes.h>
#include <stdlib.h>
#include <string.h>

typedef struct { unsigned vertices; size_t count; } mark;
typedef struct {
    int logic; /* 1 = IDL, 2 = RDL */
    bool models, valid, exit;
    unsigned vertices, depth;
    char names[DL_VERTICES][128];
    dl_edge edges[DL_EDGES];
    size_t count;
    mark scopes[256];
    dl_model model;
} session;

typedef struct { int64_t num, den; } rational;

static bool atom(token *t, const char *s) {
    return t->kind == ATOM && !strcmp(t->text, s);
}

static bool decimal(token *t, bool real, rational *out) {
    if (t->kind != ATOM) return false;
    const char *p = t->text;
    if (!*p || (*p == '0' && p[1] && p[1] != '.')) return false;
    int64_t value = 0, den = 1;
    bool fraction = false;
    for (; *p; ++p) {
        if (*p == '.' && real && !fraction && p != t->text && p[1]) {
            fraction = true;
            continue;
        }
        if (*p < '0' || *p > '9' ||
            __builtin_mul_overflow(value, 10, &value) ||
            __builtin_add_overflow(value, *p-'0', &value) ||
            (fraction && __builtin_mul_overflow(den, 10, &den))) return false;
    }
    *out = (rational){value, den};
    return true;
}

static bool constant(token *t, bool real, rational *out) {
    bool neg = t->kind == OPEN && t->arity == 2 && atom(t+1, "-");
    if (neg) t += 2;
    if (real && t->kind == OPEN && t->arity == 3 && atom(t+1, "/")) {
        rational n, d;
        if (!decimal(t+2, false, &n) || !decimal(after(t+2), false, &d) || !d.num)
            return false;
        *out = (rational){n.num, d.num};
    } else if (!decimal(t, real, out)) return false;
    if (neg) out->num = -out->num;
    return true;
}

static unsigned lookup(session *s, token *t) {
    for (unsigned i = 1; i < s->vertices; ++i)
        if (atom(t, s->names[i])) return i;
    return 0;
}

static bool declare(session *s, token *key, token *sort) {
    if (!atom(sort, s->logic == 1 ? "Int" : "Real") || key->kind != ATOM ||
        s->vertices == DL_VERTICES || lookup(s, key)) return false;
    const char *name = key->text;
    if (!*name || strlen(name) >= sizeof s->names[0] ||
        (*name >= '0' && *name <= '9') || !strcmp(name, "_") ||
        !strcmp(name, "true") || !strcmp(name, "false")) return false;
    if (strspn(name, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_") != strlen(name))
        return false;
    strcpy(s->names[s->vertices++], name);
    return true;
}

static bool difference(session *s, token *t, unsigned *x, unsigned *y) {
    if (t->kind == OPEN && t->arity == 3 && atom(t+1, "-")) {
        *x = lookup(s, t+2);
        *y = lookup(s, after(t+2));
        return *x && *y;
    }
    *x = lookup(s, t);
    *y = 0;
    return *x != 0;
}

static bool assertion(session *s, token *t, unsigned depth) {
    if (depth > 128 || t->kind != OPEN || t->arity < 3) return false;
    token *op = t+1, *a = t+2;
    if (atom(op, "and")) {
        for (; a < end_of(t); a = after(a))
            if (!assertion(s, a, depth+1)) return false;
        return true;
    }
    bool eq = atom(op, "="), strict = atom(op, "<") || atom(op, ">");
    if (t->arity != 3 || !(strict || eq || atom(op, "<=") || atom(op, ">=")))
        return false;
    token *b = after(a);
    unsigned x, y;
    rational c = {0, 1};
    bool reverse = atom(op, ">") || atom(op, ">=");
    if (lookup(s, a) && lookup(s, b)) {
        x = lookup(s, a);
        y = lookup(s, b);
    } else if (constant(a, s->logic == 2, &c)) {
        if (!difference(s, b, &x, &y)) return false;
        reverse = !reverse;
    } else if (!difference(s, a, &x, &y) || !constant(b, s->logic == 2, &c)) {
        return false;
    }
    if (s->count + 1 + eq > DL_EDGES) return false;
    if (!reverse || eq) s->edges[s->count++] = (dl_edge){y, x, c.num, c.den, strict};
    if (reverse || eq) s->edges[s->count++] = (dl_edge){x, y, -c.num, c.den, strict};
    return true;
}

static bool values(session *s, token *list) {
    if (!s->valid || !s->models || list->kind != OPEN || !list->arity) return false;
    for (token *p = list+1; p < end_of(list); p = after(p))
        if (!lookup(s, p)) return false;
    putchar('(');
    for (token *p = list+1; p < end_of(list); p = after(p)) {
        int64_t v = s->model.values[lookup(s, p)];
        uint64_t magnitude = v < 0 ? 0 - (uint64_t)v : (uint64_t)v;
        printf("%s(%s ", p == list+1 ? "" : " ", p->text);
        if (v < 0) fputs("(- ", stdout);
        if (s->logic == 2) printf("(/ %" PRIu64 ".0 %" PRId64 ".0)", magnitude, s->model.scale);
        else printf("%" PRIu64, magnitude);
        if (v < 0) putchar(')');
        putchar(')');
    }
    puts(")");
    return true;
}

static bool command(session *s, token *t) {
    if (!t->arity) return false;
    token *op = t+1, *arg = t+2;
    size_t n = t->arity-1;
    if (atom(op, "exit") && !n) return s->exit = true;
    if (!s->logic && atom(op, "set-option") && n == 2 && atom(arg, ":produce-models")
        && atom(after(arg), "true")) return s->models = true;
    if (!s->logic && n == 1 && atom(op, "set-logic")) {
        s->logic = atom(arg, "QF_IDL") ? 1 : atom(arg, "QF_RDL") ? 2 : 0;
        return s->logic != 0;
    }
    if (!s->logic) return false;
    if (atom(op, "get-value") && n == 1) return values(s, arg);
    s->valid = false;
    if (atom(op, "declare-const") && n == 2) return declare(s, arg, after(arg));
    if (atom(op, "declare-fun") && n == 3 && after(arg)->kind == OPEN && !after(arg)->arity)
        return declare(s, arg, after(after(arg)));
    if (atom(op, "assert") && n == 1) return assertion(s, arg, 0);
    if (n == 1 && (atom(op, "push") || atom(op, "pop"))) {
        rational amount;
        if (!decimal(arg, false, &amount) || amount.num > 256) return false;
        unsigned k = (unsigned)amount.num;
        if (atom(op, "push")) {
            if (s->depth + k > 256) return false;
            while (k--) s->scopes[s->depth++] = (mark){s->vertices, s->count};
        } else if (k) {
            if (k > s->depth) return false;
            s->depth -= k;
            s->vertices = s->scopes[s->depth].vertices;
            s->count = s->scopes[s->depth].count;
        }
        return true;
    }
    if (atom(op, "check-sat") && !n) {
        dl_result result = dl_solve(s->logic == 2, s->vertices, s->edges, s->count, &s->model);
        s->valid = result == DL_SAT;
        puts(s->valid ? "sat" : result == DL_UNSAT ? "unsat" : "unknown");
        return true;
    }
    return false;
}

int main(int argc, char **argv) {
    if (argc > 2) { fputs("usage: bsat-difference [file.smt2 | -]\n", stderr); return 2; }
    const char *path = argc == 2 ? argv[1] : "-";
    FILE *in = !strcmp(path, "-") ? stdin : fopen(path, "r");
    if (!in) { perror(path); return 2; }
    reader r;
    session *s = calloc(1, sizeof *s);
    if (!s || !init_reader(&r, in, path, NULL)) { free(s); return 2; }
    s->vertices = 1;
    int rc = 0, status;
    while (!s->exit && (status = read_command(&r)) != 0) {
        if (status < 0 || !command(s, r.items)) {
            if (status > 0)
                diagnostic(&r, r.items, "difference", "invalid or unsupported command, term or limit");
            rc = 2;
            break;
        }
        if (fflush(stdout)) { rc = 2; break; }
    }
    if (!release_reader(&r)) rc = 2;
    if (in != stdin && fclose(in)) rc = 2;
    free(s);
    return rc;
}
