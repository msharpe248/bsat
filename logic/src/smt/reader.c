#include "reader.h"
#include <stdlib.h>
#include <string.h>

bool diagnostic(reader *r, const token *at, const char *kind, const char *message) {
    fprintf(stderr, "%s:%zu:%zu: %s: %s\n", r->path,
            at ? at->line : r->line, at ? at->column : r->column, kind, message);
    return false;
}

void release_reader(reader *r) {
    free(r->items);
    free(r->bytes);
}

/* Read ahead only on demand. An interactive client can wait for a reply
   immediately after sending the closing parenthesis, without sending EOF. */
static int peek(reader *r) {
    if (!r->buffered) {
        r->look = fgetc(r->file);
        r->buffered = true;
    }
    return r->look;
}

static int take(reader *r) {
    int ch = peek(r);
    r->buffered = false;
    if (ch == '\r' || ch == '\n') {
        if (ch != '\n' || !r->cr) ++r->line;
        r->column = 1;
    } else ++r->column;
    r->cr = ch == '\r';
    return ch;
}

static bool space(int ch) {
    return ch == ' ' || ch == '\t' || ch == '\r' || ch == '\n';
}

static void skip(reader *r) {
    for (;;) {
        while (space(peek(r))) take(r);
        if (peek(r) != ';') return;
        while (peek(r) != EOF && peek(r) != '\r' && peek(r) != '\n') take(r);
    }
}

static bool append(reader *r, int ch) {
    if (r->used == r->space) {
        if (r->space > SIZE_MAX / 2) return false;
        size_t n = r->space ? 2 * r->space : 256;
        char *p = realloc(r->bytes, n);
        if (!p) return false;
        r->bytes = p;
        r->space = n;
    }
    r->bytes[r->used++] = (char)ch;
    return true;
}

static bool atom(reader *r, token *t) {
    int delimiter = peek(r);
    t->kind = delimiter == '|' ? QUOTED : delimiter == '"' ? STRING : ATOM;
    t->offset = r->used;
    if (t->kind != ATOM) take(r);
    for (;;) {
        int ch = peek(r);
        if (t->kind != ATOM) {
            if (ch == EOF) return diagnostic(r, t, "syntax", t->kind == STRING ?
                                             "unterminated string" : "unterminated quoted symbol");
            if (ch == delimiter) {
                take(r);
                /* SMT-LIB doubles a quote inside a string. Keep both bytes. */
                if (t->kind != STRING || peek(r) != '"') break;
                if (!append(r, ch)) return diagnostic(r, t, "resource", "token too large");
            }
            if (t->kind == QUOTED && ch == '\\')
                return diagnostic(r, NULL, "syntax", "backslash in quoted symbol");
        } else {
            if (ch == EOF || space(ch) || ch == '(' || ch == ')' || ch == ';') break;
            if (ch == '|' || ch == '"') return diagnostic(r, NULL, "syntax", "missing symbol separator");
        }
        if ((ch < 32 && !space(ch)) || ch == 127)
            return diagnostic(r, NULL, "syntax", "invalid control character");
        if (!append(r, take(r))) return diagnostic(r, t, "resource", "token too large");
    }
    return append(r, 0) || diagnostic(r, t, "resource", "token too large");
}

int read_command(reader *r) {
    r->count = r->used = 0;
    size_t parent = SIZE_MAX;
    do {
        skip(r);
        int ch = peek(r);
        if (ch == EOF) {
            if (ferror(r->file)) diagnostic(r, NULL, "I/O", "cannot read input");
            else if (!r->count) return 0;
            else diagnostic(r, &r->items[parent], "syntax", "unclosed parenthesis");
            return -1;
        }
        if (!r->count && ch != '(') {
            diagnostic(r, NULL, "syntax", "expected '(' at start of command");
            return -1;
        }
        if (r->count == r->capacity) {
            if (r->capacity > SIZE_MAX / sizeof(token) / 2) goto exhausted;
            size_t n = r->capacity ? 2 * r->capacity : 64;
            token *p = realloc(r->items, n * sizeof(token));
            if (!p) goto exhausted;
            r->items = p;
            r->capacity = n;
        }
        size_t index = r->count++;
        token *t = &r->items[index];
        *t = (token){.line = r->line, .column = r->column, .span = 1};
        if (ch == ')') {
            take(r);
            t->kind = CLOSE;
            token *open = &r->items[parent];
            t->span = open->span = r->count - parent;
            parent = open->offset;
        } else {
            if (parent != SIZE_MAX) ++r->items[parent].arity;
            if (ch == '(') {
                take(r);
                t->kind = OPEN;
                t->offset = parent; /* Temporary stack link, safe across realloc. */
                parent = index;
            } else if (!atom(r, t)) return -1;
        }
    } while (parent != SIZE_MAX);
    for (size_t i = 0; i < r->count; ++i) {
        token *t = &r->items[i];
        if (t->kind != OPEN && t->kind != CLOSE) t->text = r->bytes + t->offset;
    }
    return 1;
exhausted:
    diagnostic(r, NULL, "resource", "command too large");
    return -1;
}

void print_tokens(token *t) {
    token *stop = after(t);
    for (token *p = t; p < stop; ++p) {
        if (p > t && p[-1].kind != OPEN && p->kind != CLOSE) putchar(' ');
        switch (p->kind) {
        case OPEN: putchar('('); break;
        case CLOSE: putchar(')'); break;
        case QUOTED: printf("|%s|", p->text); break;
        case STRING: printf("\"%s\"", p->text); break;
        case ATOM: fputs(p->text, stdout); break;
        }
    }
}
