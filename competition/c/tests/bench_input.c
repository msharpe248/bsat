/* Compare DIMACS loading in both orders and check the complete original
 * literal stream, including clause terminators. No search or stdout in
 * the timed region. */
#include "../include/dimacs.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static double cpu(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &t)) exit(2);
    return t.tv_sec + t.tv_nsec * 1e-9;
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    for (int first = 0; first < 2; ++first) {
        Solver *s[2];
        double seconds[2];
        for (int j = 0; j < 2; ++j) {
            int fast = j ^ first;
            Solver *q = s[fast] = solver_new();
            if (!q) return 2;
            q->opts.fast_input = fast != 0;
            double start = cpu();
            DimacsError result = dimacs_parse_file_xor(q, argv[1], NULL);
            seconds[fast] = cpu() - start;
            if (result != DIMACS_OK || q->error) return 2;
        }
        if (s[0]->num_vars != s[1]->num_vars || s[0]->input_clauses != s[1]->input_clauses ||
            s[0]->input_size != s[1]->input_size || !s[0]->input_size ||
            memcmp(s[0]->input, s[1]->input, s[0]->input_size * sizeof(Lit))) return 1;
        printf("%zu %.9f %.9f\n", (size_t)s[0]->input_size, seconds[0], seconds[1]);
        solver_free(s[1]);
        solver_free(s[0]);
    }
    return 0;
}
