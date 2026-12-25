#ifndef BL_SMT_READER_H
#define BL_SMT_READER_H

#include "bsat_logic.h"

/* A command occupies a flat token array. Matching parentheses have the
   same span, so moving over a complete subtree in either direction is O(1).
   Atom text is valid until the next call to read_command. */
typedef enum { OPEN, CLOSE, ATOM, QUOTED, STRING } token_kind;
typedef struct token {
    token_kind kind;
    size_t line, column, span, arity;
    size_t offset;
    const char *text;
    bl_expr term;
} token;

static inline token *after(token *t) { return t + t->span; }
static inline token *end_of(token *t) { return after(t) - 1; }
static inline token *before(token *t) { return t - t[-1].span; }

typedef struct {
    FILE *stream;
    char *name; /* Owned, with SMT-LIB doubled quotes. NULL for a default stream. */
} output_channel;

typedef struct {
    FILE *file;
    int directory;
    output_channel regular, diagnostics;
    const char *path;
    size_t line, column;
    int look;
    bool buffered, cr;
    token *items;
    size_t count, capacity;
    char *bytes;
    size_t used, space;
} reader;

/* Store only validated syntax. Each byte-sized kind is followed by
   the NUL-terminated spelling for atoms, quoted symbols and strings.
   Spans, arities and term pointers belong to the temporary walk. */
typedef struct saved_term {
    struct saved_term *next;
    size_t count, line, column;
    unsigned char data[];
} saved_term;

typedef struct { saved_term *first, *last; } term_list;

bool save_term(term_list *list, token *root);
void truncate_terms(term_list *list, saved_term *last);
void unpack_term(const saved_term *saved, token *items);
void print_saved(FILE *out, const saved_term *term);
void print_terms(FILE *out, const term_list *list);

/* 1 for a complete command, 0 at clean EOF and -1 after a diagnostic. */
int read_command(reader *r);
bool init_reader(reader *r, FILE *file, const char *path, const char *directory);
bool release_reader(reader *r);
bool reset_channels(reader *r);
bool select_channel(reader *r, output_channel *channel, token *value, bool success);

static inline void reply_line(FILE *out, const char *text) {
    fputs(text, out);
    fputc('\n', out);
}

bool diagnostic(reader *r, const token *at, const char *kind, const char *message);
void print_tokens(FILE *out, token *t);

#endif
