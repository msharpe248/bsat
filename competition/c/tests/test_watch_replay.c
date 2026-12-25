#include "solver.h"
#include <assert.h>
#include <stdio.h>

/* Compare deferred replay with ordinary clause insertion. Include repeated
   endpoints, clauses that shrink, a tautology, and a root unit that changes
   the endpoints of the next clause. */
static Solver *formula(bool defer) {
    static const int rows[][3] = {
        {2, -1, 2}, {-1, 3, 4}, {-1, 4}, {-1, 4, 3}, {-2, 5},
        {-3, -4, 6}, {-1, 1}, {1}, {-1, 6, 7}, {7, 8}
    };
    Solver *s = solver_new();
    assert(s);
    for (unsigned v = 1; v <= 8; ++v) assert(solver_new_var(s) == v);
    s->defer_watches = defer;
    for (unsigned i = 0; i < sizeof rows / sizeof *rows; ++i) {
        Lit clause[3];
        unsigned n = 0;
        while (n < 3 && rows[i][n]) {
            clause[n] = fromDimacs(rows[i][n]);
            ++n;
        }
        assert(solver_add_clause(s, clause, n));
    }
    s->defer_watches = false;
    return s;
}

static void compare_lists(Solver *s, Solver *reference) {
    WatchManager *wm = s->watches;
    assert(!s->error && !wm->failed);
    assert(wm->updates == 16 && wm->updates == reference->watches->updates);
    for (Lit l = 2; l < 18; ++l) {
        WatchList *a = watch_list(wm, l);
        WatchList *b = watch_list(reference->watches, l);
        assert(a->size == b->size && a->size <= a->capacity);
        if (wm->pool) assert(a->size == a->capacity && !!wm->pooled[l] == !!a->size);
        for (unsigned j = 0; j < a->size; ++j) {
            assert(a->watches[j].cref == b->watches[j].cref);
            assert(a->watches[j].blocker == b->watches[j].blocker);
        }
    }
    assert(solver_propagate(s) == INVALID_CLAUSE);
    assert(s->values[2] == TRUE && s->binary_reasons[2] == fromDimacs(-1));
    assert(s->values[5] == TRUE && s->binary_reasons[5] == fromDimacs(-2));
}

static void test_order(void) {
    Solver *reference = formula(false);
    Solver *s = formula(true);
    assert(watch_allocate_pool(s->watches) && s->watches->pool_size == 16);
    solver_replay_watches(s);
    compare_lists(s, reference);
    /* Propagation moved watches. A checkpoint must restore the original order. */
    assert(solver_reset_learning(s));
    compare_lists(s, reference);
    solver_free(s);

    /* Model lean DIMACS missing either or both initial reservations. */
    for (unsigned mask = 1; mask <= 3; ++mask) {
        s = formula(true);
        for (Lit l = 2; l < 18; ++l) {
            WatchList *wl = watch_list(s->watches, l);
            if (!wl->size) continue;
            if (!((mask & 1 && l == fromDimacs(-1)) || (mask & 2 && l == fromDimacs(2)))) {
                wl->watches = malloc(wl->size * sizeof(Watch));
                assert(wl->watches);
                wl->capacity = wl->size;
            }
            wl->size = 0;
        }
        solver_replay_watches(s);
        compare_lists(s, reference);
        solver_free(s);
    }
    solver_free(reference);
}

static int stop_second_poll(void *state) {
    return ++*(unsigned *)state == 2;
}

static void test_partial_replay(void) {
    Solver *s = solver_new();
    assert(s && solver_new_var(s) == 1 && solver_new_var(s) == 2);
    s->defer_watches = true;
    Lit row[] = {fromDimacs(-1), fromDimacs(2)};
    for (unsigned i = 0; i < 2050; ++i) assert(solver_add_clause(s, row, 2));
    s->defer_watches = false;
    assert(watch_allocate_pool(s->watches));
    unsigned calls = 0;
    solver_set_terminate(s, &calls, stop_second_poll);
    s->replaying_input = true;
    solver_replay_watches(s);
    assert(calls == 2 && s->cancelled && s->interrupted && !s->error);
    assert(s->watches->updates == 2048 && s->watches->pool_size == 4100);
    for (unsigned i = 0; i < 2; ++i)
        assert(watch_list(s->watches, row[i])->size == 1024);
    solver_free(s);
}

int main(void) {
    test_order();
    test_partial_replay();
    puts("PASS: paired watch replay, order, binary reasons, fallback and cancellation");
}
