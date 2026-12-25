/* The CLI stops after a diagnostic. Exercise the compiler and session
   directly to inspect retained names, graph nodes and theory objects.
   See lesson 65 for the standalone build command. */
#include "../src/smt/theory.h"
#include <assert.h>
#include <stdlib.h>

static void check(session *s, bool accepted, size_t count) {
    assert(read_command(&s->input) == 1);
    token *command = s->input.items;
    assert(is(command + 1, "assert"));
    bl_expr before = s->assertions;
    size_t nodes = s->ctx->count, inputs = s->input_count;
    saved_term *tail = s->formulas.last;
    assert(compile_assertion(s, command + 2) == accepted);
    if (!accepted) {
        assert(s->assertions == before && s->ctx->count == nodes);
        assert(s->input_count == inputs && s->formulas.last == tail);
    }
    assert(s->globals.count == count);
    assert(!s->locals.count && !s->label_limit);
    assert(!bl_error(s->ctx));
}

static void command(session *s, bool accepted) {
    assert(read_command(&s->input) == 1);
    assert(smt_command(s, s->input.items) == accepted);
    assert(!s->locals.count && !s->label_limit && !s->defining);
    assert(!bl_error(s->ctx));
}

static void reject(session *s) {
    size_t names = s->globals.count, terms = s->ctx->count;
    size_t sorts = s->sorts.count;
    bl_expr assertions = s->assertions;
    theory saved = *s->extra;
    bool temporary = s->temporary, model = s->has_model;
    saved_term *first = s->labels.first, *last = s->labels.last;
    command(s, false);
    assert(s->temporary == temporary && s->has_model == model);
    assert(s->labels.first == first && s->labels.last == last);
    assert(s->globals.count == names && s->sorts.count == sorts);
    assert(s->ctx->count == terms && s->assertions == assertions);
    assert(s->extra->tags == saved.tags && s->extra->calls == saved.calls);
    assert(s->extra->comparisons == saved.comparisons && s->extra->indices == saved.indices);
}

static int stop_now(void *state) {
    *(bool *)state = true;
    return 1;
}

/* Stop a public query and then a deletion trial. Only the public
   interruption should replace the current result with UNKNOWN. */
static void explanation_recovery(bool incremental, bool simplify) {
    FILE *input = tmpfile(), *output = tmpfile();
    assert(input && output);
    fputs("(declare-const x Bool)(declare-const y Bool)"
          "(assert (! x :named need-x))(assert (! y :named need-y))"
          "(check-sat-assuming ((not x)))(get-unsat-core)(get-unsat-assumptions)"
          "(check-sat-assuming ((not y) true))"
          "(check-sat-assuming ((not y) true))"
          "(get-unsat-assumptions)(get-unsat-core)(get-info :status)"
          "(check-sat-assuming ((not y) true))(get-unsat-core)(get-unsat-assumptions)"
          "(check-sat)", input);
    rewind(input);
    session s = {.cores = true, .unsat_assumptions = true};
    assert(init_reader(&s.input, input, "recovery", NULL));
    s.input.regular.stream = output;
    s.ctx = bl_create();
    assert(s.ctx);
    bl_set_incremental(s.ctx, incremental);
    bl_set_simplify(s.ctx, simplify);
    s.assertions = bl_bool(s.ctx, true);
    for (int i = 0; i < 7; ++i) command(&s, true);
    assert(s.unsat && s.explained && s.failed_assumptions.first);

    bool fired = false;
    bl_limits stop = {.cancel = stop_now, .state = &fired};
    bl_set_limits(s.ctx, stop);
    command(&s, true);
    assert(fired && s.unknown_reason && !s.has_model && !s.unsat && !s.explained);
    assert(s.input_count == 2 && !s.failed_assumptions.first && !s.failed_assumptions.last);

    bl_set_limits(s.ctx, (bl_limits){0});
    command(&s, true); /* Retry the identical query. */
    assert(s.unsat && !s.unknown_reason && !s.explained && s.input_count == 4);
    fired = false;
    bl_set_limits(s.ctx, stop);
    command(&s, true); /* A stopped trial must retain both assumptions. */
    assert(fired && s.unsat && s.explained && !s.unknown_reason);
    bl_set_limits(s.ctx, (bl_limits){0});
    command(&s, true); /* The core shares the unchanged selection. */
    assert(s.ctx->stopped && s.unsat && s.explained);
    command(&s, true); /* Public status stays UNSAT. */
    for (int i = 0; i < 4; ++i) command(&s, true);
    assert(s.has_model && !s.unsat && !s.explained && !s.unknown_reason);
    assert(!s.failed_assumptions.first && s.input_count == 2);
    assert(!read_command(&s.input));
    rewind(output);
    const char expected[] = "unsat\n(need-x)\n((not x))\nunknown\n"
                            "unsat\n((not y) true)\n(need-x need-y)\n(:status unsat)\n"
                            "unsat\n(need-y)\n((not y))\nsat\n";
    char actual[sizeof expected];
    assert(fread(actual, 1, sizeof actual, output) == sizeof expected - 1);
    assert(!memcmp(actual, expected, sizeof expected - 1));
    free(s.inputs);
    release_names(&s.globals);
    release_names(&s.locals);
    release_names(&s.sorts);
    theory_free(&s);
    assert(release_reader(&s.input));
    bl_destroy(s.ctx);
    fclose(input);
    fclose(output);
}

int main(void) {
    FILE *input = tmpfile();
    assert(input);
    fputs("(assert (! true :named existing))\n"
          "(assert (and (! false :named staged) (! true :named existing)))\n"
          "(assert (! #x1 :named staged))\n"
          "(assert (let ((v false)) (! (and (! true :named staged) v) :named outer)))\n"
          "(assert (and existing (! true :named staged) (! staged :named outer) outer))\n"
          "(set-logic QF_AUFBV)\n"
          "(define-sort tmp () Bool)\n"
          "(declare-fun f ((_ BitVec 4)) (_ BitVec 4))\n"
          "(declare-const a (Array (_ BitVec 4) (_ BitVec 4)))\n"
          "(define-fun bad ((p Bool)) Bool (and (! true :named tmp) (! p :named leak)))\n"
          "(define-const tmp (_ BitVec 4) (! (f #x2) :named tmp))\n"
          "(check-sat-assuming ((! (= a (store a #x1 #x2)) :named tmp) #x1))\n"
          "(check-sat-assuming ((! (= (f #x2) #x1) :named tmp) (! true :named staged)))\n"
          "(check-sat-assuming ((= (f #xf) #x2) (! (= (f #x1) #x1) :named tmp)))\n"
          "(check-sat)\n"
          "(assert (as tmp tmp))\n"
          "(reset)(set-logic QF_AUFBV)(set-option :produce-models true)\n"
          "(declare-fun f ((_ BitVec 4)) (_ BitVec 4))\n"
          "(declare-const a (Array (_ BitVec 4) (_ BitVec 4)))\n"
          "(check-sat-assuming ((= (f #xf) #x2)))\n"
          "(get-value ((select (store a #x2 #x3) #x2) (! (f #x1) :named saved)))\n"
          "(get-value ((! (store a #x2 #x3) :named staged) missing))\n"
          "(get-value ((! true :named staged) (! false :named saved)))\n"
          "(get-value ((! (= saved #x0) :named staged) staged))\n"
          "(assert (distinct (f #x1) #x0))\n"
          "(check-sat)\n"
          "(get-value (staged))\n"
          "(assert staged)\n"
          "(check-sat)\n"
          "(reset)(set-option :produce-unsat-cores true)\n"
          "(declare-const x Bool)(assert x)\n"
          "(assert (! (not x) :named blocker))(assert (! true :named spare))\n"
          "(check-sat)(get-unsat-core)(get-unsat-core)(check-sat)(get-unsat-core)\n",
          input);
    rewind(input);
    session s = {0};
    assert(init_reader(&s.input, input, "rollback", NULL));
    s.ctx = bl_create();
    assert(s.ctx);
    s.assertions = bl_bool(s.ctx, true);
    s.produce_assertions = s.cores = true;
    check(&s, true, 1);
    assert(s.formulas.first && s.formulas.first == s.formulas.last && s.input_count == 1);
    check(&s, false, 1); /* Duplicate after an earlier label succeeded. */
    check(&s, false, 1); /* Rejected by the Boolean assertion check. */
    check(&s, false, 1); /* Unfinished nested let and annotation. */
    check(&s, true, 3);  /* Original definition survives, both names reusable. */
    assert(s.formulas.first->next == s.formulas.last && !s.formulas.last->next);
    assert(s.input_count == 2);
    assert(bl_check(s.ctx, s.assertions) == BL_SAT);
    command(&s, true); /* Logic, sort alias and two declarations. */
    command(&s, true);
    assert(s.sorts.count == 1 && s.globals.count == 3);
    command(&s, true);
    command(&s, true);
    reject(&s); /* Parameter capture after a valid annotation. */
    reject(&s); /* Collision with the enclosing definition. */
    reject(&s); /* Non-Boolean assumption after an array comparison. */
    reject(&s); /* Duplicate after a new function call. */
    command(&s, true);
    assert(s.temporary && s.globals.count == 6);
    application *kept = s.before_temporary.saved.calls;
    assert(kept && !kept->next && kept->args[0] == bl_bv(s.ctx, 4, 1));
    assert(s.extra->calls != kept && s.extra->calls->next == kept);
    assert(s.extra->calls->args[0] == bl_bv(s.ctx, 4, 15));
    size_t mark = s.before_temporary.terms;
    assert(s.ctx->count > mark);
    command(&s, true); /* Discard the prefix call, retaining the label. */
    assert(!s.temporary && s.extra->calls == kept && s.ctx->count == mark);
    command(&s, true);
    assert(bl_check(s.ctx, s.assertions) == BL_SAT);
    for (int i = 0; i < 6; ++i) command(&s, true);
    assert(!s.sorts.count);
    assert(s.temporary && s.has_model && s.extra->calls && !s.extra->calls->next);
    assert(!s.before_temporary.saved.calls);
    tag *base = s.extra->tags;
    command(&s, true); /* Discard the unnamed store and its index immediately. */
    assert(s.labels.first && s.labels.first == s.labels.last && s.globals.count == 3);
    assert(s.extra->tags == base && !s.extra->indices);
    assert(!s.extra->calls->next); /* Evaluating f(1) did not record a new call. */
    reject(&s);
    reject(&s);
    command(&s, true); /* Reuse the rejected name in a dependent label. */
    assert(s.labels.last != s.labels.first && s.globals.count == 4);
    command(&s, true); /* Rebuild f(1), dropping assumption-only f(15). */
    assert(!s.temporary && !s.has_model && !s.labels.first && !s.labels.last);
    kept = s.extra->calls;
    assert(kept && !kept->next && kept->args[0] == bl_bv(s.ctx, 4, 1));
    assert(s.globals.names[2].term == kept->result);
    command(&s, true);
    assert(s.has_model);
    command(&s, true);
    command(&s, true);
    command(&s, true);
    assert(!s.has_model);
    assert(!s.formulas.first && !s.input_count);
    /* The original check succeeds. Restrict only the reduction trial
       so the mandatory background x exceeds the single wire budget. */
    for (int i = 0; i < 7; ++i) command(&s, true);
    assert(s.unsat && !s.explained && s.input_count == 3);
    bl_set_limits(s.ctx, (bl_limits){.wires = 1});
    command(&s, true);
    assert(s.ctx->stopped && s.unsat && s.explained);
    bl_set_limits(s.ctx, (bl_limits){0});
    command(&s, true); /* Cached, still includes spare. */
    assert(s.ctx->stopped && s.unsat && s.explained);
    command(&s, true);
    assert(!s.ctx->stopped && s.unsat && !s.explained);
    command(&s, true); /* A new check can now discard spare. */
    assert(!s.ctx->stopped && s.unsat && s.explained);
    free(s.inputs);
    theory_free(&s);
    release_names(&s.locals);
    release_names(&s.globals);
    release_names(&s.sorts);
    assert(release_reader(&s.input));
    bl_destroy(s.ctx);
    fclose(input);
    puts("PASS: nine rejected commands preserved bindings and model labels survived temporary calls");
    for (int mode = 0; mode < 4; ++mode)
        explanation_recovery(mode & 1, mode & 2);
    puts("PASS: cancellation during a check and during explanation reduction in four modes");
    return 0;
}
