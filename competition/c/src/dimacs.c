/*********************************************************************
 * BSAT Competition Solver - DIMACS CNF Parser Implementation
 *********************************************************************/

#include "../include/dimacs.h"
#include "../include/arena.h"
#include "../include/pb_enc.h"
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include <errno.h>
#include <sys/stat.h>
#include <unistd.h>

/* Keep stream access outside the per-byte tokenizer loop. */
#define INPUT_BUFFER_SIZE 65536
struct InputReader {
    FILE *file;
    size_t at, size;
    unsigned char bytes[INPUT_BUFFER_SIZE];
};

static int input_byte(struct InputReader *reader) {
    if (reader->at == reader->size) {
        reader->size = fread(reader->bytes, 1, sizeof reader->bytes, reader->file);
        reader->at = 0;
        if (!reader->size) return EOF;
    }
    return reader->bytes[reader->at++];
}

/* DIMACS clauses are terminated by zero, never by a physical line. */
static int token(struct InputReader *reader, char *buf, size_t cap, bool comments) {
    int c;
    do {
        c = input_byte(reader);
        if (comments && c == 'c') {
            while (c != '\n' && c != EOF) c = input_byte(reader);
        }
    } while (c != EOF && isspace((unsigned char)c));
    if (c == EOF) return ferror(reader->file) ? -1 : 0;
    size_t n = 0;
    do {
        if (!c || n + 1 >= cap) return -1;
        buf[n++] = (char)c;
        c = input_byte(reader);
    } while (c != EOF && !isspace((unsigned char)c));
    buf[n] = 0;
    return 1;
}

/* A sign, nine decimal digits and a delimiter fit in eleven bytes.
   Commit only a complete token. Refill boundaries, unusual whitespace,
   comments, XOR markers and long or malformed tokens keep the regular
   tokenizer and its exact length and overflow checks. */
static inline bool short_integer(struct InputReader *reader, long long *out) {
    if (reader->size - reader->at < 11) return false;
    const unsigned char *p = reader->bytes + reader->at;
    bool negative = *p == '-';
    p += negative;
    unsigned value = *p - '0';
    if (value > 9) return false;
    ++p;
    for (unsigned i = 1; i < 9 && (unsigned)(*p - '0') <= 9; ++i)
        value = value * 10 + (*p++ - '0');
    if (*p != ' ' && *p != '\n') return false;
    *out = negative ? -(long long)value : (long long)value;
    reader->at = (size_t)(p - reader->bytes) + 1;
    return true;
}

static bool integer(const char *buf, long long *v) {
    char *end;
    errno = 0;
    *v = strtoll(buf, &end, 10);
    return !errno && end != buf && !*end;
}

/* No propagation runs during the initial load. Replay the exact endpoints
   chosen by solver_add_clause, including root simplification and XOR gates.
   An unsuccessful reservation just falls back to normal list growth. */
static void finish_watches(Solver *s) {
    s->defer_watches = false;
    WatchManager *wm = s->watches;
    for (uint32_t i = 0; i < 2*(wm->num_vars+1); ++i) {
        WatchList *list = wm->lists+i;
        uint64_t count = list->size;
        list->size = 0;
        if (count <= list->capacity || count > SIZE_MAX/sizeof(Watch)) continue;
        Watch *items = realloc(list->watches, count*sizeof(Watch));
        if (items) {
            list->watches = items;
            list->capacity = (uint32_t)count;
        }
    }
    if (s->error || wm->failed) return;
    for (uint32_t i = 0; i < s->num_clauses; ++i) {
        CRef cr = s->clauses[i];
        uint32_t n = CLAUSE_SIZE(s->arena, cr);
        if (n < 2) continue;
        Lit *cl = CLAUSE_LITS(s->arena, cr);
        if (n == 2) cr = INVALID_CLAUSE;
        watch_add(wm, cl[0], cr, cl[1]);
        watch_add(wm, cl[1], cr, cl[0]);
        if (wm->failed) { s->error = true; return; }
    }
}

static DimacsError dimacs_parse_stream_impl(Solver *s, FILE *file, bool allow_xor,
                                            uint32_t *out_header_vars) {
    if (!s || !file) return DIMACS_ERROR_FILE;
    struct InputReader reader;
    reader.file = file;reader.at = reader.size = 0;
    char buf[64];
    Lit *clause = NULL;
    uint32_t size = 0, capacity = 0, count = 0;
    long long nvars = 0, nclauses = 0;
    bool is_xor = false;
    DimacsError result = DIMACS_ERROR_FORMAT;
    if (token(&reader, buf, sizeof buf, true) != 1 || strcmp(buf, "p")) goto done;
    /* Read cnf without comment skipping: it is the format token. */
    if (token(&reader, buf, sizeof buf, false) != 1 || strcmp(buf, "cnf")) goto done;
    if (token(&reader, buf, sizeof buf, true) != 1 || !integer(buf, &nvars) ||
        nvars < 0 || nvars > MAX_VARS) goto done;
    if (token(&reader, buf, sizeof buf, true) != 1 || !integer(buf, &nclauses) ||
        nclauses < 0 || nclauses > MAX_CLAUSES) goto done;
    if (out_header_vars) *out_header_vars = (uint32_t)nvars;
    while (s->num_vars < (uint32_t)nvars) {
        if (!solver_new_var(s)) { result = DIMACS_ERROR_MEMORY; goto done; }
    }
    s->defer_watches = s->opts.lean && !s->lrat && !s->has_solved &&
        !s->num_clauses && !s->input_size && !s->num_learnts && !s->watches->updates;
    for (;;) {
        long long value;
        if (!s->opts.fast_input || !short_integer(&reader, &value)) {
            int status = token(&reader, buf, sizeof buf, true);
            if (!status) break;
            if (status < 0) goto done;
            if (allow_xor && !is_xor && size == 0 && strcmp(buf, "x") == 0) {
                is_xor = true;
                continue;
            }
            if (!integer(buf, &value)) goto done;
        }
        if (!value) {
            if (++count > (uint32_t)nclauses) goto done;
            if (is_xor) {
                if (!pb_add_xor_clause(s, clause, size, true)) {
                    result = DIMACS_ERROR_MEMORY; goto done;
                }
                is_xor = false;
            } else {
                solver_add_clause(s, clause, size);
                if (s->error) { result = DIMACS_ERROR_MEMORY; goto done; }
            }
            size = 0;
        } else {
            if (value < -nvars || value > nvars) goto done;
            if (size == capacity) {
                if (capacity >= (1u << 27)) { result = DIMACS_ERROR_SIZE; goto done; }
                uint32_t next = capacity ? capacity * 2 : 16;
                Lit *grown = realloc(clause, (size_t)next * sizeof *clause);
                if (!grown) { result = DIMACS_ERROR_MEMORY; goto done; }
                clause = grown; capacity = next;
            }
            clause[size++] = fromDimacs((int)value);
        }
    }
    if (ferror(file)) result = DIMACS_ERROR_FILE;
    else if (!size && !is_xor && count == (uint32_t)nclauses) result = DIMACS_OK;
done:
    if (s->defer_watches) {
        finish_watches(s);
        if (s->error) result = DIMACS_ERROR_MEMORY;
    }
    if (ferror(file)) result = DIMACS_ERROR_FILE;
    free(clause);
    return result;
}

static DimacsError dimacs_parse_stream_account_impl(Solver *s, FILE *file) {
    return dimacs_parse_stream_impl(s, file, false, NULL);
}

DimacsError dimacs_parse_stream_xor(Solver *s, FILE *file, uint32_t *out_header_vars) {
    double started = solver_account_begin(s);
    DimacsError result = dimacs_parse_stream_impl(s, file, true, out_header_vars);
    solver_account_end(s, ACCOUNT_PARSE, started);
    return result;
}

DimacsError dimacs_parse_file_xor(Solver *s, const char *filename, uint32_t *out_header_vars) {
    FILE *file = fopen(filename, "r");
    if (!file) return DIMACS_ERROR_FILE;
    DimacsError result = dimacs_parse_stream_xor(s, file, out_header_vars);
    fclose(file);
    return result;
}

DimacsError dimacs_parse_string_xor(Solver *s, const char *str, uint32_t *out_header_vars) {
    if (!s || !str) return DIMACS_ERROR_FILE;
    FILE *stream = fmemopen((void *)str, strlen(str), "r");
    if (!stream) return DIMACS_ERROR_MEMORY;
    DimacsError result = dimacs_parse_stream_xor(s, stream, out_header_vars);
    fclose(stream);
    return result;
}

DimacsError dimacs_parse_file(Solver* s, const char* filename) {
    FILE* file = fopen(filename, "r");
    if (!file) {
        return DIMACS_ERROR_FILE;
    }

    DimacsError result = dimacs_parse_stream(s, file);
    fclose(file);
    return result;
}

DimacsError dimacs_parse_string(Solver* s, const char* str) {
    if (!s || !str) {
        return DIMACS_ERROR_FILE;
    }

    // Create a memory stream
    FILE* stream = fmemopen((void*)str, strlen(str), "r");
    if (!stream) {
        return DIMACS_ERROR_MEMORY;
    }

    DimacsError result = dimacs_parse_stream(s, stream);
    fclose(stream);
    return result;
}

/*********************************************************************
 * Error Messages
 *********************************************************************/

const char* dimacs_error_string(DimacsError err) {
    switch (err) {
        case DIMACS_OK:
            return "Success";
        case DIMACS_ERROR_FILE:
            return "Cannot open or read file";
        case DIMACS_ERROR_FORMAT:
            return "Invalid DIMACS format";
        case DIMACS_ERROR_MEMORY:
            return "Out of memory";
        case DIMACS_ERROR_SIZE:
            return "Problem too large";
        default:
            return "Unknown error";
    }
}

/*********************************************************************
 * Output Functions
 *********************************************************************/

void dimacs_write_solution(const Solver* s, FILE* out) {
    if (s->result == TRUE) {
        fprintf(out, "s SATISFIABLE\n");
        fprintf(out, "v ");

        for (Var v = 1; v <= s->num_vars; v++) {
            lbool val = solver_model_value(s, v);
            if (val == TRUE) {
                fprintf(out, "%u ", v);
            } else if (val == FALSE) {
                fprintf(out, "-%u ", v);
            }
            // Skip UNDEF variables

            // Line wrapping
            if (v % 20 == 0) {
                fprintf(out, "\nv ");
            }
        }
        fprintf(out, "0\n");
    } else if (s->result == FALSE) {
        fprintf(out, "s UNSATISFIABLE\n");
    } else {
        fprintf(out, "s UNKNOWN\n");
    }
}

bool dimacs_write_proof(const Solver* s, FILE* out) {
    if (!s || !out || !s->proof_file || !s->opts.proof_path || s->result != FALSE) return false;
    if (fflush(s->proof_file)) return false;
    FILE *input=fopen(s->opts.proof_path,"rb");
    if (!input) return false;
    struct stat source, target;
    if (!fstat(fileno(input), &source) && !fstat(fileno(out), &target) &&
        source.st_dev == target.st_dev && source.st_ino == target.st_ino) {
        fclose(input); return false;
    }
    char buffer[8192];size_t n;
    bool ok=true;
    while ((n=fread(buffer,1,sizeof buffer,input)))
        if (fwrite(buffer,1,n,out)!=n) { ok=false;break; }
    if (ferror(input)) ok=false;
    fclose(input);
    return ok && !fflush(out);
}

void dimacs_write_cnf(const Solver* s, FILE* out) {
    fprintf(out, "p cnf %u %u\n", s->num_vars, s->input_clauses);
    for (size_t i = 0; i < s->input_size; ++i) {
        Lit lit = s->input[i];
        if (lit) fprintf(out, "%d ", toDimacs(lit));
        else fprintf(out, "0\n");
    }
}

DimacsError dimacs_parse_stream(Solver *s, FILE *file) {
    double started=solver_account_begin(s);
    DimacsError result = dimacs_parse_stream_account_impl(s, file);
    solver_account_end(s, ACCOUNT_PARSE, started);
    return result;
}
