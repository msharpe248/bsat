/* Model-only search for two linked all-different constraints. A selection
 * from each pair of input rows determines one output. Probe these functions
 * on a private solver, then cover the rarest output values first. Neither
 * the inferred tables nor an unsuccessful search can justify a refutation. */
#include "../include/solver.h"
#include "../include/local_search.h"

enum { VARS = 4096, INPUTS = 16, WIDTH = 32, ROWS = 3*WIDTH,
       NODE_LIMIT = 2000000, PROBE_LIMIT = 128000000 };

typedef struct {
    unsigned size;
    Lit choice[WIDTH];
} Row;

typedef struct {
    unsigned x, y;
    Var gate;
    unsigned char result[WIDTH][WIDTH];
} Relation;

typedef struct {
    unsigned char edge, a, b;
} Support;

typedef struct {
    unsigned start, count;
} Value;

typedef struct {
    Solver *s, *trial;
    Row row[ROWS+1];
    unsigned first[VARS+1], second[VARS+1];
    Lit selector[VARS+1], option[INPUTS][WIDTH];
    unsigned n, width, outputs, edges;
    Relation relation[WIDTH];
    Value value[WIDTH];
    Support list[WIDTH * WIDTH * WIDTH];
    unsigned order[WIDTH], label[INPUTS];
    unsigned iterations;
    bool stop;
} Tables;

/* An input selector appears in one wide row. Output selectors appear in
 * two, one for the relation and another for its shared output value. */
static bool rows(Tables *t) {
    Solver *s = t->s;
    unsigned count = 0;
    for (unsigned i = 0; i < s->input_size; ) {
        unsigned begin = i;
        while (s->input[i]) ++i;
        unsigned size = i++ - begin;
        if (size < 8) continue;
        if (size > WIDTH || ++count > ROWS) return false;
        Row *r = &t->row[count];
        r->size = size;
        for (unsigned j = 0; j < size; ++j) {
            Lit x = r->choice[j] = s->input[begin+j];
            Var v = var(x);
            if (!t->first[v]) {
                t->first[v] = count;
                t->selector[v] = x;
            } else if (t->selector[v] != x || t->second[v] || t->first[v] == count)
                return false;
            else t->second[v] = count;
        }
    }
    for (unsigned i = 1; i <= count; ++i) {
        Row *r = &t->row[i];
        bool shared = t->second[var(r->choice[0])] != 0;
        for (unsigned j = 1; j < r->size; ++j)
            if (!!t->second[var(r->choice[j])] != shared) return false;
        if (shared) {
            if (t->outputs && t->outputs != r->size) return false;
            t->outputs = r->size;
        } else {
            if (t->n == INPUTS || (t->width && t->width != r->size)) return false;
            t->width = r->size;
            memcpy(t->option[t->n++], r->choice, sizeof r->choice);
        }
    }
    return t->n >= 2 && t->outputs && count == t->n + 2*t->outputs;
}

static bool exhausted(Tables *t) {
    Solver *p = t->trial;
    return p->work >= PROBE_LIMIT || p->error || p->interrupted ||
           solver_budget_exhausted(t->s);
}

/* Align the input values using the single forbidden choice in each other
 * row. Record which auxiliary variables each input fixes (binary channels). */
static bool channels(Tables *t, unsigned *owner) {
    Solver *p = t->trial;
    for (unsigned i = 0; i < t->n; ++i) {
        unsigned hits[VARS+1] = {0};
        for (unsigned a = 0; a < t->width; ++a) {
            Lit x = t->option[i][a];
            if (!solver_probe_literals(p, &x, 1) || exhausted(t)) return false;
            if (!i) {
                for (unsigned j = 1; j < t->n; ++j) {
                    Lit *r = t->option[j];
                    unsigned pos = t->width;
                    for (unsigned b = 0; b < t->width; ++b) {
                        if (lxor(p->values[var(r[b])], sign(r[b])) != FALSE) continue;
                        if (pos != t->width || b < a) return false;
                        pos = b;
                    }
                    if (pos == t->width) return false;
                    Lit tmp = r[pos]; r[pos] = r[a]; r[a] = tmp;
                }
            }
            for (unsigned k = 0; k < p->trail_size; ++k) ++hits[var(p->trail[k].lit)];
            solver_backtrack(p, 0);
        }
        for (Var v = 1; v <= p->num_vars; ++v) {
            if (t->selector[v] || hits[v] != t->width) continue;
            if (owner[v]) return false;
            owner[v] = i+1;
        }
    }
    return true;
}

/* A frequent third variable in short clauses linking two channels is a
 * candidate case split. Try both signs when learning each table entry. */
static bool discover(Tables *t) {
    unsigned owner[VARS+1] = {0};
    if (!channels(t, owner)) return false;
    for (unsigned i = 0; i < t->n; ++i)
        for (unsigned a = 0; a < t->width; ++a)
            owner[var(t->option[i][a])] = i+1;
    bool direct[INPUTS*INPUTS] = {false};
    Solver *s = t->s;
    unsigned votes[VARS+1] = {0}, pair[VARS+1] = {0};
    Var best[INPUTS*INPUTS] = {0};
    for (unsigned i = 0; i < s->input_size; ) {
        unsigned begin = i, x = 0, y = 0;
        while (s->input[i]) {
            unsigned id = owner[var(s->input[i++])];
            if (!id || id == x || id == y) continue;
            if (!x) x = id;
            else if (!y) y = id;
            else y = INPUTS+1;
        }
        unsigned size = i++ - begin;
        if (!y || y > INPUTS || size >= 8) continue;
        unsigned key = (MIN(x,y)-1)*INPUTS + MAX(x,y)-1;
        for (unsigned j = begin; j < i-1; ++j) {
            Var v = var(s->input[j]);
            /* A ternary implication can name the result directly. */
            if (size == 3 && t->second[v]) direct[key] = true;
            if (owner[v] || t->selector[v]) continue;
            if (!pair[v]) pair[v] = key;
            if (pair[v] == key && ++votes[v] > votes[best[key]]) best[key] = v;
        }
    }
    for (unsigned k = 0; k < INPUTS*INPUTS; ++k) {
        if (!best[k] && !direct[k]) continue;
        if (t->edges == t->outputs) return false;
        Relation *r = &t->relation[t->edges++];
        r->x = k / INPUTS;
        r->y = k % INPUTS;
        r->gate = direct[k] ? 0 : best[k];
    }
    return t->edges == t->outputs;
}

static Var output(Tables *t, Relation *r, unsigned a, unsigned b) {
    Solver *p = t->trial;
    Var found = 0;
    Lit probe[3] = {t->option[r->x][a], t->option[r->y][b]};
    for (unsigned i = 0; i < (r->gate ? 2u : 1u); ++i) {
        if (r->gate) probe[2] = mkLit(r->gate, i);
        if (solver_probe_literals(p, probe, r->gate ? 3 : 2)) {
            for (unsigned i = 0; i < p->trail_size; ++i) {
                Lit x = p->trail[i].lit;
                Var v = var(x);
                if (!t->second[v] || t->selector[v] != x) continue;
                if (found && found != v) return 0;
                found = v;
            }
        }
        solver_backtrack(p, 0);
        if (exhausted(t)) return 0;
    }
    return found;
}

static bool learn(Tables *t) {
    unsigned palette[ROWS+1] = {0}, colors = 0;
    for (unsigned e = 0; e < t->edges; ++e) {
        Relation *r = &t->relation[e];
        Var cell[WIDTH][WIDTH];
        unsigned hits[ROWS+1] = {0}, total = 0;
        for (unsigned a = 0; a < t->width; ++a)
            for (unsigned b = 0; b < t->width; ++b) {
                if (a == b) continue;
                Var v = cell[a][b] = output(t, r, a, b);
                if (!v) return false;
                ++hits[t->first[v]];
                ++hits[t->second[v]];
                ++total;
            }
        unsigned row = 0;
        for (unsigned i = 1; i <= ROWS; ++i)
            if (hits[i] == total) {
                if (row) return false;
                row = i;
            }
        if (!row) return false;
        for (unsigned a = 0; a < t->width; ++a)
            for (unsigned b = 0; b < t->width; ++b) {
                if (a == b) continue;
                Var v = cell[a][b];
                unsigned id = t->first[v] == row ? t->second[v] : t->first[v];
                if (!palette[id]) {
                    if (colors == t->outputs) return false;
                    palette[id] = ++colors;
                }
                unsigned color = palette[id]-1;
                r->result[a][b] = color;
                ++t->value[color].count;
            }
        ++t->s->stats.label_relations;
    }
    if (colors != t->outputs) return false;
    /* Group the supports of all tables into one array. There are at
     * most WIDTH relations and WIDTH * (WIDTH - 1) entries per relation. */
    unsigned next[WIDTH], offset = 0;
    for (unsigned i = 0; i < colors; ++i) {
        next[i] = t->value[i].start = offset;
        offset += t->value[i].count;
        unsigned j = i;
        while (j && t->value[t->order[j-1]].count > t->value[i].count) {
            t->order[j] = t->order[j-1];
            --j;
        }
        t->order[j] = i;
    }
    for (unsigned e = 0; e < t->edges; ++e)
        for (unsigned a = 0; a < t->width; ++a)
            for (unsigned b = 0; b < t->width; ++b)
                if (a != b) {
                    unsigned color = t->relation[e].result[a][b];
                    t->list[next[color]++] = (Support){e, a, b};
                }
    return true;
}

/* Each step consumes at least one new output, bounding depth by WIDTH.
 * Check every newly completed relation, including incidental ones. */
static bool search(Tables *t, unsigned pos, uint32_t inputs, uint32_t outputs) {
    if (++t->s->stats.label_nodes > NODE_LIMIT) {
        t->stop = true;
        return false;
    }
    while (pos < t->outputs && (outputs & (1u << t->order[pos]))) ++pos;
    if (pos == t->outputs) return true;
    const Value *v = &t->value[t->order[pos]];
    for (unsigned i = 0; i < v->count; ++i) {
        if (!(++t->iterations & 16383) &&
            (t->iterations >= 128000000 || solver_budget_exhausted_now(t->s))) {
            t->stop = true;
            return false;
        }
        Support f = t->list[v->start+i];
        const Relation *r = &t->relation[f.edge];
        unsigned x = r->x, y = r->y, a = t->label[x], b = t->label[y];
        if (a != WIDTH ? a != f.a : (inputs & (1u << f.a))) continue;
        if (b != WIDTH ? b != f.b : (inputs & (1u << f.b))) continue;
        t->label[x] = f.a;
        t->label[y] = f.b;
        uint32_t used = outputs;
        bool ok = true;
        for (unsigned j = 0; j < t->edges; ++j) {
            const Relation *q = &t->relation[j];
            if ((a != WIDTH || (q->x != x && q->y != x)) &&
                (b != WIDTH || (q->x != y && q->y != y))) continue;
            unsigned u = t->label[q->x], w = t->label[q->y];
            if (u == WIDTH || w == WIDTH) continue;
            uint32_t bit = 1u << q->result[u][w];
            if (used & bit) { ok = false; break; }
            used |= bit;
        }
        if (ok && search(t, pos+1, inputs | (1u << f.a) | (1u << f.b), used))
            return true;
        if (t->stop) return false;
        t->label[x] = a;
        t->label[y] = b;
    }
    return false;
}

static bool run(Tables *t) {
    Solver *s = t->s, *p = t->trial;
    p->opts.quiet = true;
    p->stats.start_time = s->stats.start_time;
    p->opts.max_time = s->opts.max_time;
    p->opts.max_conflicts = 1024;
    p->opts.preprocess_budget = 0;
    solver_set_terminate(p, s->terminate_state, s->terminate);
    for (Var v = 1; v <= s->num_vars; ++v)
        if (!solver_new_var(p)) return false;
    for (unsigned i = 0; i < s->input_size; ) {
        unsigned start = i;
        while (s->input[i]) ++i;
        if (solver_budget_exhausted(s) ||
            !solver_add_clause(p, s->input+start, i-start)) return false;
        ++i;
    }
    p->work_limit = PROBE_LIMIT;
    if (p->trail_size || !discover(t) || !learn(t)) return false;
    for (unsigned i = 0; i < t->n; ++i) t->label[i] = WIDTH;
    if (!search(t, 0, 0, 0)) return false;
    Lit fixed[INPUTS];
    unsigned count = 0;
    for (unsigned i = 0; i < t->n; ++i)
        if (t->label[i] != WIDTH) fixed[count++] = t->option[i][t->label[i]];
    p->work_limit = 0;
    /* Starting a query resets the private solver's clock. */
    if (s->opts.max_time > 0) {
        p->opts.max_time = s->opts.max_time - (solver_cpu_time() - s->stats.start_time);
        if (p->opts.max_time <= 0) { s->interrupted = true; return false; }
    }
    if (solver_solve_with_assumptions(p, fixed, count) != TRUE) return false;
    bool model[VARS+1];
    for (Var v = 1; v <= s->num_vars; ++v) model[v] = p->values[v] == TRUE;
    return solver_try_model(s, model);
}

bool solver_label_tables(Solver *s) {
    if (s->trail_size || !s->input_size || !s->num_vars || s->num_vars > VARS ||
        s->input_size > 300000 || solver_budget_exhausted_now(s)) return false;
    Tables *t = calloc(1, sizeof *t);
    if (!t) return false;
    t->s = s;
    bool found = rows(t) && (t->trial = solver_new()) && run(t);
    if (t->trial) {
        s->interrupted |= t->trial->interrupted;
        s->cancelled |= t->trial->cancelled;
        solver_free(t->trial);
    }
    free(t);
    return found;
}
