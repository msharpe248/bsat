#ifndef BL_SMT_THEORY_H
#define BL_SMT_THEORY_H

#include "session.h"

/* Private to the ground reduction and its model interpreter. */
typedef struct application {
    struct application *next;
    bl_expr function, result;
    size_t n;
    bl_expr args[];
} application;

typedef struct tag {
    struct tag *next;
    bl_expr value;
    smt_sort type;
    /* A derived array is either store(a,b,c) or ite(a,b,c). */
    bl_expr a, b, c;
    bool choice, uniform;
    bl_expr fallback; /* Value away from the finitely many observed indices. */
} tag;

typedef struct comparison {
    struct comparison *next;
    bl_expr x, y, equal, witness;
    unsigned width, index;
} comparison;

typedef struct address {
    struct address *next;
    bl_expr value;
} address;

tag *array_tag(session *s, bl_expr term);
smt_sort type_of(session *s, bl_expr term);
bl_expr model_call(session *s, token *at, binding *b, const bl_expr *args);
bl_expr model_read(session *s, token *at, bl_expr array, bl_expr index, unsigned width);
bl_expr model_equal(session *s, token *at, bl_expr x, bl_expr y, unsigned index);

#endif
