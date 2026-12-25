#define _DARWIN_C_SOURCE
#define _POSIX_C_SOURCE 200809L
#include "reader.h"
#include <errno.h>
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

bool init_reader(reader *r, FILE *file, const char *path, const char *directory) {
    *r = (reader){.file = file, .path = path, .line = 1, .column = 1,
                  .regular.stream = stdout, .diagnostics.stream = stderr, .directory = -1};
    if (directory) {
        r->directory = open(directory, O_RDONLY | O_DIRECTORY);
        if (r->directory < 0) {
            perror(directory);
            return false;
        }
    }
    return true;
}

/* Paths can contain quotes and line breaks. Keep each diagnostic on one
   line and double quotes only inside the SMT-LIB string. */
static void fragment(FILE *out, const char *text, bool quoted) {
    for (const unsigned char *p = (const unsigned char *)text; *p; ++p) {
        if (*p < 32 || *p == 127) fprintf(out, "\\x%02x", (unsigned)*p);
        else {
            if (quoted && *p == '"') fputc('"', out);
            fputc(*p, out);
        }
    }
}

bool diagnostic(reader *r, const token *at, const char *kind, const char *message) {
    for (int i = 0; i < 2; ++i) {
        FILE *out = i ? r->diagnostics.stream : r->regular.stream;
        if (!i) fputs("(error \"", out);
        fragment(out, r->path, !i);
        fprintf(out, ":%zu:%zu: %s: ", at ? at->line : r->line,
                at ? at->column : r->column, kind);
        fragment(out, message, !i);
        reply_line(out, i ? "" : "\")");
        fflush(out);
    }
    return false;
}

static bool replace_channel(output_channel *channel, FILE *stream, char *name) {
    bool ok = !channel->name || !fclose(channel->stream);
    free(channel->name);
    *channel = (output_channel){stream, name};
    return ok;
}

bool reset_channels(reader *r) {
    bool ok = replace_channel(&r->regular, stdout, NULL);
    if (!replace_channel(&r->diagnostics, stderr, NULL)) ok = false;
    return ok || diagnostic(r, NULL, "I/O", "cannot close output channel");
}

bool release_reader(reader *r) {
    free(r->items);
    free(r->bytes);
    if (r->directory >= 0) close(r->directory);
    return reset_channels(r);
}

/* The caller grants access to a dedicated directory. Resolve just one
   component relative to its open descriptor, even after a directory rename.
   Never write through a link, to a special file, or back into the script. */
static FILE *open_channel(reader *r, const char *encoded) {
    if (!*encoded || strchr(encoded, '/') || !strcmp(encoded, ".") || !strcmp(encoded, ".."))
        return NULL;
    char *name = strdup(encoded);
    if (!name) return NULL;
    char *dst = name;
    for (const char *p = encoded; *p; ++p) {
        *dst++ = *p;
        if (*p == '"') ++p; /* The scanner retained both quotes. */
    }
    *dst = 0;
    /* Avoid opening existing special files at all. Check the actual
       descriptor again below in case the entry changed. */
    struct stat input, target;
    if (fstatat(r->directory, name, &target, AT_SYMLINK_NOFOLLOW)
        ? errno != ENOENT : !S_ISREG(target.st_mode)) {
        free(name);
        return NULL;
    }
    int fd = openat(r->directory, name, O_WRONLY | O_APPEND | O_CREAT |
                    O_NOFOLLOW | O_NONBLOCK | O_NOCTTY, 0600);
    free(name);
    if (fd < 0) return NULL;
    if (!fstat(fd, &target) && S_ISREG(target.st_mode) && target.st_nlink == 1 &&
        !fstat(fileno(r->file), &input) &&
        (input.st_dev != target.st_dev || input.st_ino != target.st_ino)) {
        FILE *stream = fdopen(fd, "a");
        if (stream) return stream;
    }
    close(fd);
    return NULL;
}

bool select_channel(reader *r, output_channel *channel, token *value, bool success) {
    bool regular = channel == &r->regular;
    const char *standard = regular ? "stdout" : "stderr";
    if (!value) {
        fprintf(r->regular.stream, "\"%s\"\n", channel->name ? channel->name : standard);
        return true;
    }
    if (value->kind != STRING)
        return diagnostic(r, value, "syntax", "expected a string");
    FILE *stream = regular ? stdout : stderr;
    char *name = NULL;
    if (strcmp(value->text, standard)) {
        if (r->directory < 0) {
            reply_line(r->regular.stream, "unsupported");
            return true;
        }
        name = strdup(value->text);
        if (!name) return diagnostic(r, value, "resource", "cannot store output channel");
        stream = open_channel(r, name);
        if (!stream) {
            free(name);
            return diagnostic(r, value, "I/O", "cannot open output channel");
        }
    }
    if (!replace_channel(channel, stream, name))
        return diagnostic(r, value, "I/O", "cannot close output channel");
    if (success) reply_line(r->regular.stream, "success");
    return true;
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

bool save_term(term_list *list, token *t) {
    if (t->span > SIZE_MAX - sizeof(saved_term)) return false;
    size_t size = sizeof(saved_term) + t->span;
    for (size_t i = 0; i < t->span; ++i) {
        if (!t[i].text) continue;
        size_t bytes = strlen(t[i].text) + 1;
        if (bytes > SIZE_MAX - size) return false;
        size += bytes;
    }
    saved_term *saved = malloc(size);
    if (!saved) return false;
    *saved = (saved_term){.count = t->span, .line = t->line, .column = t->column};
    unsigned char *out = saved->data;
    for (size_t i = 0; i < t->span; ++i) {
        *out++ = (unsigned char)t[i].kind;
        if (!t[i].text) continue;
        size_t bytes = strlen(t[i].text) + 1;
        memcpy(out, t[i].text, bytes);
        out += bytes;
    }
    if (list->last) list->last->next = saved;
    else list->first = saved;
    list->last = saved;
    return true;
}

/* Scope marks are tails in append order. The saved prefix stays live. */
void truncate_terms(term_list *list, saved_term *last) {
    saved_term *p = last ? last->next : list->first;
    if (last) last->next = NULL;
    else list->first = NULL;
    list->last = last;
    while (p) {
        saved_term *next = p->next;
        free(p);
        p = next;
    }
}

/* As in read_command, open parentheses link to their parents until
   closed. Only the original term location is needed for replay
   diagnostics. No input or borrowed term handles survive the command. */
void unpack_term(const saved_term *saved, token *items) {
    const unsigned char *in = saved->data;
    size_t parent = SIZE_MAX;
    for (size_t i = 0; i < saved->count; ++i) {
        token *t = &items[i];
        *t = (token){.kind = (token_kind)*in++, .span = 1,
                     .line = saved->line, .column = saved->column};
        if (t->kind == CLOSE) {
            token *open = &items[parent];
            t->span = open->span = i - parent + 1;
            parent = open->offset;
            continue;
        }
        if (parent != SIZE_MAX) ++items[parent].arity;
        if (t->kind == OPEN) {
            t->offset = parent;
            parent = i;
        } else {
            t->text = (const char *)in;
            in += strlen(t->text) + 1;
        }
    }
}

static void print_token(FILE *out, token_kind previous, token_kind kind, const char *text) {
    if (previous != OPEN && kind != CLOSE) fputc(' ', out);
    switch (kind) {
    case OPEN: fputc('(', out); break;
    case CLOSE: fputc(')', out); break;
    case QUOTED: fprintf(out, "|%s|", text); break;
    case STRING: fprintf(out, "\"%s\"", text); break;
    case ATOM: fputs(text, out); break;
    }
}

void print_tokens(FILE *out, token *t) {
    token *stop = after(t);
    for (token *p = t; p < stop; ++p)
        print_token(out, p == t ? OPEN : p[-1].kind, p->kind, p->text);
}

/* Stream the original token spellings without reconstructing the tree. */
void print_saved(FILE *out, const saved_term *term) {
    token_kind previous = OPEN;
    const unsigned char *in = term->data;
    for (size_t i = 0; i < term->count; ++i) {
        token_kind kind = (token_kind)*in++;
        const char *text = NULL;
        if (kind != OPEN && kind != CLOSE) {
            text = (const char *)in;
            in += strlen(text) + 1;
        }
        print_token(out, previous, kind, text);
        previous = kind;
    }
}

void print_terms(FILE *out, const term_list *list) {
    fputc('(', out);
    for (const saved_term *p = list->first; p; p = p->next) {
        if (p != list->first) fputc(' ', out);
        print_saved(out, p);
    }
    reply_line(out, ")");
}
