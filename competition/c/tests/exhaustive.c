/* Independent UNSAT check by exhaustive splits and unit propagation.
 * No solver headers, gate tables or learned clauses. Input from exhaustive.py
 * is the CNF with a permutation of the variable IDs and an input count.
 * A bad ordering can only cause an inconclusive check. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { N = 4096, M = 32768, WIDTH = 64, WORDS = 64 };
typedef uint64_t Mask[WORDS];
static Mask value[N+1];
static struct Clause {
    int rest[WIDTH];
    int next, length, positive;
} clauses[M+1];
static int head[N+1];

static int load(int n, int m) {
    for (int i=1; i<=m; ++i) {
        struct Clause *c = clauses+i;
        int output = 0, x;
        for (;;) {
            if (scanf("%d", &x)!=1 || x < -n || x > n) return 0;
            if (!x) break;
            if (abs(x)>abs(output)) {
                int tmp = output;
                output = x;
                x = tmp;
            }
            if (!x) continue;
            if (c->length==WIDTH) return 0;
            c->rest[c->length++] = x;
        }
        int v = abs(output);
        if (!v) return 0;
        for (int j=0; j<c->length; ++j)
            if (abs(c->rest[j])>=v) return 0;
        c->positive = output>0;
        c->next = head[v];
        head[v] = i;
    }
    char trailing;
    return scanf(" %c", &trailing)==EOF && !ferror(stdin);
}

/* Each bit is an independent branch. Reject unless every branch closes.
 * If neither sign is forced on a live branch, the order is insufficient. */
static int check(int n, int inputs) {
    for (uint64_t base=0; base<(UINT64_C(1)<<inputs); base+=64*WORDS) {
        Mask live;
        memset(live, 255, sizeof live);
        for (int v=1; v<=n; ++v) {
            Mask force[2] = {{0}};
            for (int i=head[v]; i; i=clauses[i].next) {
                const struct Clause *c=clauses+i;
                Mask unit;
                memset(unit, 255, sizeof unit);
                for (int k=0; k<c->length; ++k) {
                    int x=c->rest[k];
                    const uint64_t *src=value[abs(x)];
                    for (int w=0; w<WORDS; ++w)
                        unit[w] &= x>0 ? ~src[w] : src[w];
                }
                for (int w=0; w<WORDS; ++w) force[c->positive][w] |= unit[w];
            }
            if (v<=inputs) {
                for (int w=0; w<WORDS; ++w) {
                    uint64_t bits=0, first=base+64*w;
                    if (v>6) bits = 0ull-((first>>(v-1))&1);
                    else {
                        for (int b=0; b<64; ++b)
                            if ((b>>(v-1))&1) bits |= UINT64_C(1)<<b;
                    }
                    value[v][w]=bits;
                    live[w] &= ~((bits & force[0][w]) | (~bits & force[1][w]));
                }
            } else {
                for (int w=0; w<WORDS; ++w) {
                    if (live[w] & ~(force[0][w] | force[1][w])) return 0;
                    live[w] &= ~(force[0][w] & force[1][w]);
                    value[v][w]=force[1][w];
                }
            }
        }
        for (int w=0; w<WORDS; ++w) if (live[w]) return 0;
    }
    return 1;
}

int main(void) {
    int n,m,inputs;
    if (scanf("%d%d%d",&n,&m,&inputs)!=3 || n<1 || n>N || m<1 || m>M ||
        inputs<0 || inputs>32 || inputs>n || !load(n,m)) return 2;
    if (!check(n,inputs)) return 1;
    puts("s VERIFIED UNSAT");
    return 0;
}
