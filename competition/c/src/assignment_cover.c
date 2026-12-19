/* Try a three-column exact cover using only the binary exclusion graph
 * and disjoint positive rows. This is a model heuristic. Even exhaustive
 * failure here says nothing about satisfiability of the original input. */
#include "../include/assignment.h"

enum { WIDTH = 128 };

typedef struct {
    unsigned col[3], blocked;
} Entry;

typedef struct {
    unsigned size, left, prev, next;
    bool covered;
    Var items[WIDTH];
} Column;

typedef struct {
    unsigned col, next;
    Var chosen;
} Frame;

typedef struct {
    Entry *entry;
    Column *cols;
    unsigned head[WIDTH+1];
} Cover;

static bool attach(Cover *c, unsigned id, Var x) {
    Entry *e = &c->entry[x];
    Column *col = &c->cols[id];
    if (e->col[2] || col->size == WIDTH) return false;
    e->col[e->col[1] ? 2 : 1] = id;
    col->items[col->size++] = x;
    return true;
}

static bool shared(const Entry *p, const Entry *q) {
    for (unsigned k = 1; k <= 2; ++k)
        if (p->col[k] && (p->col[k] == q->col[1] || p->col[k] == q->col[2]))
            return true;
    return false;
}

/* Expect each option to consume two resources besides its row. For an
 * edge whose endpoints share a resource, try the endpoints plus their
 * common neighbors as that resource's mutually exclusive options. */
static bool infer(Assignment *a, Cover *c) {
    unsigned last = a->count, limit = 3*a->count;
    memset(a->seen, 0, (a->s->num_vars+1) * sizeof *a->seen);
    for (Var x = 1; x <= a->s->num_vars; ++x) {
        const Candidate *p = &a->options[x];
        if (!p->row) continue;
        Entry *e = &c->entry[x];
        e->col[0] = p->row;
        Column *row = &c->cols[p->row];
        row->items[row->size++] = x;
        unsigned degree = p->end - p->first;
        if (degree > 2*(WIDTH-1)) return false;
        a->work += degree+1;
        if (assignment_exhausted(a)) return false;
        for (unsigned i = p->first; i < p->end; ++i) {
            Var y = a->peers[i];
            if (shared(e, &c->entry[y])) continue;
            if (++last > limit || !attach(c, last, x) || !attach(c, last, y))
                return false;
            const Candidate *q = &a->options[y];
            if (q->end - q->first > 2*(WIDTH-1)) return false;
            a->work += degree + q->end - q->first;
            for (unsigned j = p->first; j < p->end; ++j)
                a->seen[a->peers[j]] = last;
            for (unsigned j = q->first; j < q->end; ++j) {
                Var z = a->peers[j];
                if (a->seen[z] == last && !attach(c, last, z)) return false;
            }
        }
        while (!e->col[2])
            if (++last > limit || !attach(c, last, x)) return false;
        /* Every edge is accounted for. Equal degrees rule out extra
         * edges and overlaps between the two inferred cliques. */
        if (degree+2 != c->cols[e->col[1]].size + c->cols[e->col[2]].size)
            return false;
    }
    return last == limit;
}

static void insert(Cover *c, unsigned id) {
    Column *col = &c->cols[id];
    col->prev = 0;
    col->next = c->head[col->left];
    if (col->next) c->cols[col->next].prev = id;
    c->head[col->left] = id;
}

static void remove_column(Cover *c, unsigned id) {
    Column *col = &c->cols[id];
    if (col->prev) c->cols[col->prev].next = col->next;
    else c->head[col->left] = col->next;
    if (col->next) c->cols[col->next].prev = col->prev;
}

/* Count blockers so overlapping exclusions are undone exactly once.
 * Only uncovered columns participate in the minimum-size buckets. */
static void select_entry(Assignment *a, Cover *c, Var x, bool take) {
    for (unsigned k = 0; k < 3; ++k) {
        unsigned id = c->entry[x].col[k];
        Column *col = &c->cols[id];
        if (take) {
            remove_column(c, id);
            col->covered = true;
        }
        a->work += col->size;
        for (unsigned i = 0; i < col->size; ++i) {
            Entry *e = &c->entry[col->items[i]];
            if (take ? e->blocked++ : --e->blocked) continue;
            for (unsigned j = 0; j < 3; ++j) {
                unsigned other = e->col[j];
                Column *dest = &c->cols[other];
                if (!dest->covered) remove_column(c, other);
                if (take) --dest->left;
                else ++dest->left;
                if (!dest->covered) insert(c, other);
            }
        }
        if (!take) {
            col->covered = false;
            insert(c, id);
        }
    }
}

/* Break ties by preferring options that remove fewer alternatives.
 * The chosen column stays covered in all descendants, so its untried
 * suffix can be reordered in place. */
static Var choose(Cover *c, Frame *f) {
    Column *col = &c->cols[f->col];
    while (col->left && f->next < col->size &&
           c->entry[col->items[f->next]].blocked) ++f->next;
    if (!col->left || f->next == col->size) return 0;
    if (col->left > 1) {
        unsigned best = f->next, score = 3*WIDTH+1;
        for (unsigned i = f->next; i < col->size; ++i) {
            const Entry *e = &c->entry[col->items[i]];
            if (e->blocked) continue;
            unsigned sum = 0;
            for (unsigned k = 0; k < 3; ++k) sum += c->cols[e->col[k]].left;
            if (sum < score) { best = i; score = sum; }
        }
        Var v = col->items[best];
        col->items[best] = col->items[f->next];
        col->items[f->next] = v;
    }
    return col->items[f->next++];
}

static bool shuffle_columns(Assignment *a, Cover *c, uint32_t *rng) {
    memset(c->head, 0, sizeof c->head);
    for (unsigned id = 1; id <= 3*a->count; ++id) {
        Column *col = &c->cols[id];
        col->left = col->size;
        insert(c, id);
        a->work += col->size;
        if (assignment_exhausted(a)) return false;
        for (unsigned i = col->size; i > 1; --i) {
            unsigned j = bsat_random(rng) % i;
            Var tmp = col->items[j];
            col->items[j] = col->items[i-1];
            col->items[i-1] = tmp;
        }
    }
    return true;
}

static bool search(Assignment *a, Cover *c, Frame *stack) {
    uint32_t rng = a->rng;
    unsigned depth = 0, remaining = 0;
    while (depth < a->count) {
        if (assignment_exhausted(a)) return false;
        if (!remaining) {
            while (depth) {
                select_entry(a, c, stack[--depth].chosen, false);
                if (assignment_exhausted(a)) return false;
            }
            if (!shuffle_columns(a, c, &rng)) return false;
            stack[0].col = 0;
            remaining = a->count*4 + 2048;
        }
        Frame *f = &stack[depth];
        if (!f->col) {
            unsigned left = 0;
            while (!c->head[left]) ++left;
            f->col = c->head[left];
            f->next = 0;
        }
        f->chosen = choose(c, f);
        if (!f->chosen) {
            if (!depth) return false;
            select_entry(a, c, stack[--depth].chosen, false);
            continue;
        }
        --remaining;
        ++a->s->stats.assignment_cover_nodes;
        select_entry(a, c, f->chosen, true);
        stack[++depth].col = 0;
    }
    for (unsigned i = 0; i < depth; ++i) {
        Var x = stack[i].chosen;
        a->rows[a->options[x].row].selected = x;
    }
    return true;
}

bool assignment_cover(Assignment *a) {
    Cover c = {.entry = calloc(a->s->num_vars+1, sizeof *c.entry),
               .cols = calloc(3*a->count+1, sizeof *c.cols)};
    Frame *stack = calloc(a->count+1, sizeof *stack);
    bool ok = c.entry && c.cols && stack && infer(a, &c) && search(a, &c, stack);
    free(stack);
    free(c.cols);
    free(c.entry);
    return ok;
}
