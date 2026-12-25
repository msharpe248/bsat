# Build the CLI helpers, including fresh(), without using the CLI entry point.
include Makefile

$(BUILD)/rollback-main.o: src/smt/main.c src/smt/reader.h src/smt/session.h src/smt/theory.h Makefile
	mkdir -p $(@D)
	$(CC) $(CPPFLAGS) $(CFLAGS) -Dmain=bsat_cli_main -c $< -o $@

$(BUILD)/test_inline_rollback: tests/test_inline_rollback.c $(BUILD)/rollback-main.o \
                              $(filter-out $(BUILD)/smt/main.o,$(SMT_OBJECTS)) $(ARCHIVE) | backend
	$(CC) $(CPPFLAGS) $(CFLAGS) -UNDEBUG $^ $(LDLIBS) -o $@

.PHONY: rollback
rollback: $(BUILD)/test_inline_rollback
	$(BUILD)/test_inline_rollback
