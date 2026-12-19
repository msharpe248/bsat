#include "dimacs.h"
#include "profiles.h"
#include <assert.h>

int main(void) {
    SolverOpts o = default_opts();
    assert(profile_find("lean") == LEAN && profile_find("witness") == WITNESS);
    profile_apply(LEAN, &o, (Overrides){0});
    assert(o.lean);
    Solver *s = solver_new_with_opts(&o), *reference = solver_new();
    const char *input = "p cnf 5 6\n1 0\n-1 2 3 0\n-1 2 0\n-2 -3 0\n4 4 5 0\n1 -1 0\n";
    assert(dimacs_parse_string(s, input) == DIMACS_OK);
    assert(dimacs_parse_string(reference, input) == DIMACS_OK);
    assert(!s->defer_watches && s->watches->updates == reference->watches->updates);
    for (Lit lit = 2; lit < 12; ++lit) {
        WatchList *a = watch_list(s->watches, lit), *b = watch_list(reference->watches, lit);
        assert(a->size == a->capacity && a->size == b->size);
        for (unsigned i = 0; i < a->size; ++i) {
            assert(watch_clause(a->watches[i]) == watch_clause(b->watches[i]));
            assert(a->watches[i].blocker == b->watches[i].blocker);
        }
    }
    assert(solver_solve(s) == TRUE && solver_check_model(s));
    solver_free(reference);
    solver_free(s);
    s = solver_new_with_opts(&o);
    assert(dimacs_parse_string(s, "p cnf 2 2\n1 2 0\n-3 0\n") == DIMACS_ERROR_FORMAT);
    assert(!s->defer_watches && s->watches->updates == 2);
    solver_free(s);
    return 0;
}
