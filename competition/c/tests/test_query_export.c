#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif
#include "bsat.h"
#include <assert.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <sys/resource.h>
#include <unistd.h>

/* An early root contradiction stops arena insertion. Later clauses
   still count towards the exported input and the public variable range. */
static void export_after_conflict(const char *cnf, const char *proof) {
    const int rows[][3] = {{-1, -1}, {1}, {0}, {3, -2, 3}, {-257, 257}};
    const char expected[] = "p cnf 257 5\n-1 -1 0\n1 0\n0\n3 -2 3 0\n-257 257 0\n";
    bsat *s = bsat_create(BSAT_ABI_VERSION, BSAT_CERTIFICATES);
    int (*buffer)[3] = malloc(sizeof rows);
    assert(s && buffer);
    memcpy(buffer, rows, sizeof rows);
    assert(bsat_take_clauses3(s, &buffer, 5) && !buffer);
    for (int pass = 0; pass < 2; ++pass) {
        if (pass) assert(bsat_checkpoint(s));
        assert(bsat_solve(s, NULL, 0) == BSAT_UNSAT);
        assert(bsat_export_query(s, cnf, proof));
        char actual[sizeof expected];
        FILE *input = fopen(cnf, "rb");
        assert(input && fread(actual, 1, sizeof actual, input) == sizeof expected - 1);
        assert(!memcmp(actual, expected, sizeof expected - 1) && !fclose(input));
        assert(!unlink(cnf) && !unlink(proof));
    }
    bsat_destroy(s);
}

int main(void) {
    char directory[]="/tmp/bsat-export-XXXXXX";assert(mkdtemp(directory));
    char cnf[256],proof[256],next_cnf[256],next_proof[256];
    snprintf(cnf,sizeof cnf,"%s/input",directory);snprintf(proof,sizeof proof,"%s/proof",directory);
    snprintf(next_cnf,sizeof next_cnf,"%s/next-input",directory);snprintf(next_proof,sizeof next_proof,"%s/next-proof",directory);
    bsat *s;
    export_after_conflict(cnf, proof);
    for (int transfer = 0; transfer <= 1; ++transfer) {
        s=bsat_create(1,BSAT_CERTIFICATES|BSAT_REUSE_LEARNTS);assert(s);
        /* Keep the submitted literals, including tautologies and duplicates,
           even when the clause arena stores a different normalized form. */
        const int rows[][3] = {{2, 1, 1}, {-1, 1}, {-2}};
        int assumption = -1;
        if (transfer) {
            int (*buffer)[3] = malloc(sizeof rows);
            assert(buffer);
            memcpy(buffer, rows, sizeof rows);
            assert(bsat_take_clauses3(s, &buffer, 3) && !buffer);
        } else assert(bsat_load_clauses3(s, rows, 3));
        const char expected[] = "p cnf 2 4\n2 1 1 0\n-1 1 0\n-2 0\n-1 0\n";
        for (int pass = 0; pass < 2; ++pass) {
            if (pass) {
                assert(bsat_checkpoint(s));
                assert(!bsat_export_query(s, cnf, proof));
            }
            assert(bsat_solve(s, &assumption, 1) == BSAT_UNSAT);
            assert(bsat_export_query(s, cnf, proof));
            char actual[sizeof expected];
            FILE *input = fopen(cnf, "rb");
            assert(input && fread(actual, 1, sizeof actual, input) == sizeof expected - 1);
            assert(!memcmp(actual, expected, sizeof expected - 1) && !fclose(input));
            assert(!unlink(cnf) && !unlink(proof));
        }
        bsat_destroy(s);
    }
    s=bsat_create(1,BSAT_CERTIFICATES|BSAT_REUSE_LEARNTS);assert(s);
    for(int v=1;v<=1000;++v)assert(bsat_add_clause(s,&v,1));assert(bsat_solve(s,NULL,0)==10);
    struct rlimit saved,limited;assert(!getrlimit(RLIMIT_FSIZE,&saved));limited=saved;limited.rlim_cur=128;
    struct sigaction old,ignore={0};ignore.sa_handler=SIG_IGN;sigemptyset(&ignore.sa_mask);assert(!sigaction(SIGXFSZ,&ignore,&old));
    assert(!setrlimit(RLIMIT_FSIZE,&limited));assert(!bsat_export_query(s,cnf,proof));
    assert(!setrlimit(RLIMIT_FSIZE,&saved));assert(!sigaction(SIGXFSZ,&old,NULL));
    assert(!bsat_error(s));assert(bsat_value(s,1000)==1000);assert(bsat_export_query(s,next_cnf,next_proof));
    assert(bsat_solve(s,NULL,0)==10);bsat_destroy(s);
    unlink(cnf);unlink(proof);unlink(next_cnf);unlink(next_proof);assert(!rmdir(directory));
    puts("PASS: export flush failure preserves solver and permits a new export");
}
