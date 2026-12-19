#include "dimacs.h"
#include "profiles.h"
#include <assert.h>

static Solver *build(const char *extra) {
    SolverOpts o = default_opts();
    profile_apply(TIMETABLE, &o, (Overrides){0});
    Solver *s = solver_new_with_opts(&o);
    char input[512];
    snprintf(input, sizeof input,
        "p cnf 9 10\n1 0\n2 3 0\n4 5 0\n-2 -4 0\n-3 -5 0\n"
        "-2 -6 -1 8 0\n-3 -7 -1 9 0\n-4 -6 -1 8 0\n-5 -7 -1 9 0\n%s", extra);
    assert(s && dimacs_parse_string(s, input) == DIMACS_OK);
    return s;
}

int main(void) {
    assert(profile_find("timetable") == TIMETABLE);
    Solver *s = build("-2 6 0\n");
    assert(solver_solve(s) == TRUE && s->stats.timetable_found && solver_check_model(s));
    solver_free(s);
    /* This extra ternary forbids selecting both rooms. The trial placement
       must be rejected even when it is free of binary conflicts. */
    s = build("-1 -6 -7 0\n");
    assert(solver_solve(s) == TRUE && !s->stats.timetable_found && solver_check_model(s));
    solver_free(s);
    return 0;
}
