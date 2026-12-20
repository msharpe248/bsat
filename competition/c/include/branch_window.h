#ifndef BSAT_BRANCH_WINDOW_H
#define BSAT_BRANCH_WINDOW_H

#include <stdint.h>
#include <stdbool.h>

/* Compare two adjacent samples with equal numbers of learned clauses.
   Use integer solver work, never elapsed time, so scheduling noise cannot
   change the search. Alternate which order receives the first sample. */
enum { BRANCH_SAMPLE = 512, BRANCH_HOLD = 6 * BRANCH_SAMPLE };
typedef enum { BRANCH_NORMAL, BRANCH_HEAP, BRANCH_QUEUE } BranchOrder;

typedef struct {
    uint64_t start, lbd;
    double first_cost;
    unsigned left, stage;
    BranchOrder order, first;
    bool periodic;
} BranchWindow;

static inline BranchWindow branch_begin(uint64_t work) {
    return (BranchWindow){.start = work, .left = BRANCH_SAMPLE,
                          .order = BRANCH_HEAP, .first = BRANCH_HEAP};
}

static inline BranchOrder branch_other(BranchOrder order) {
    return order == BRANCH_HEAP ? BRANCH_QUEUE : BRANCH_HEAP;
}

/* Return the selected order once per pair of samples. The current order, including
   probes, is always in w->order. A tie goes to the VSIDS heap. */
static inline BranchOrder branch_observe(BranchWindow *w, uint64_t work, uint32_t lbd) {
    if (w->stage < 2) w->lbd += lbd;
    if (--w->left) return BRANCH_NORMAL;
    BranchOrder winner = BRANCH_NORMAL;
    if (w->stage == 2) {
        w->first = branch_other(w->first);
        w->order = w->first;
        w->stage = 0;
    } else {
        double cost = (double)(work - w->start) * (double)w->lbd;
        if (!w->stage) {
            w->first_cost = cost;
            w->order = branch_other(w->first);
        } else {
            /* A score-blind control with identical probes and hold duration.
               Rotating the first order gives each order half the learns. */
            if (w->periodic || cost > w->first_cost) w->order = w->first;
            else if (cost == w->first_cost) w->order = BRANCH_HEAP;
            winner = w->order;
        }
        ++w->stage;
    }
    w->left = w->stage == 2 ? BRANCH_HOLD : BRANCH_SAMPLE;
    w->start = work;
    w->lbd = 0;
    return winner;
}
#endif
