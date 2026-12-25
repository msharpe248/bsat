BACKEND = ../competition/c
PYTHON ?= python3
MODE ?= release
BUILD = build/$(MODE)
ARCHIVE = $(BUILD)/libbsat_logic.a
OBJECTS = $(addprefix $(BUILD)/,terms.o lower.o solve.o)
SMT_OBJECTS = $(addprefix $(BUILD)/smt/,main.o reader.o names.o compile.o theory.o model.o)
CPPFLAGS += -Iinclude -I$(BACKEND)/include
CPPFLAGS += -DBSAT_VERSION_STRING='"$(shell cat $(BACKEND)/VERSION)"'
CFLAGS += -std=c11 -Wall -Wextra -Wpedantic
ifeq ($(MODE),sanitize)
    SAT_MODE = logic-san
    SAT_FLAGS = -O1 -g -DDEBUG -fsanitize=address,undefined -fno-omit-frame-pointer
    CFLAGS += $(SAT_FLAGS)
else
    SAT_MODE = logic
    SAT_FLAGS = -O3 -DNDEBUG
    CFLAGS += -O2
endif
LDLIBS += -L$(BACKEND)/bin -lbsat_$(SAT_MODE) -Wl,-rpath,"$(CURDIR)/$(BACKEND)/bin" -lm -pthread

.PHONY: all backend demo test sanitize smt translation
all: $(BUILD)/overflow smt
smt: $(BUILD)/bsat-smt

backend:
	$(MAKE) -C $(BACKEND) MODE=$(SAT_MODE) OPTFLAGS="$(SAT_FLAGS)" shared

$(BUILD)/%.o: src/%.c src/internal.h include/bsat_logic.h Makefile
	mkdir -p $(@D)
	$(CC) $(CPPFLAGS) $(CFLAGS) -c $< -o $@

$(BUILD)/solve.o: $(BACKEND)/include/bsat.h
$(BUILD)/smt/main.o $(BUILD)/rollback-main.o: $(BACKEND)/VERSION
$(SMT_OBJECTS): src/smt/reader.h src/smt/session.h
$(BUILD)/smt/main.o $(BUILD)/smt/theory.o $(BUILD)/smt/model.o: src/smt/theory.h

$(BUILD)/bsat-smt: $(SMT_OBJECTS) $(ARCHIVE) | backend
	$(CC) $(CFLAGS) $^ $(LDLIBS) -o $@

$(ARCHIVE): $(OBJECTS)
	$(AR) rcs $@ $^

$(BUILD)/overflow: examples/overflow.c $(ARCHIVE) | backend
	$(CC) $(CPPFLAGS) $(CFLAGS) $^ $(LDLIBS) -o $@

$(BUILD)/test_logic: tests/test_logic.c $(ARCHIVE) | backend
	$(CC) $(CPPFLAGS) $(CFLAGS) -UNDEBUG $^ $(LDLIBS) -o $@

$(BUILD)/test_backend: tests/test_backend.c $(ARCHIVE)
	$(CC) $(CPPFLAGS) $(CFLAGS) -UNDEBUG $^ -o $@

# Use the real parser and compiler but export each query before SAT search.
$(BUILD)/test_translation: tests/test_translation.c src/smt/main.c src/smt/theory.h \
                           $(filter-out $(BUILD)/smt/main.o,$(SMT_OBJECTS)) $(ARCHIVE) $(BACKEND)/VERSION | backend
	$(CC) $(CPPFLAGS) $(CFLAGS) $< $(filter %.o %.a,$^) $(LDLIBS) -o $@

translation: $(BUILD)/test_translation
	$(PYTHON) tests/test_translation.py $<

demo: $(BUILD)/overflow
	$(BUILD)/overflow

test: translation $(BUILD)/test_logic $(BUILD)/test_backend $(BUILD)/overflow $(BUILD)/bsat-smt
	$(BUILD)/test_logic
	$(BUILD)/test_backend
	$(BUILD)/overflow
	$(PYTHON) tests/test_smt.py $(BUILD)/bsat-smt
	$(PYTHON) tests/test_theories.py $(BUILD)/bsat-smt
	$(PYTHON) tests/test_models.py $(BUILD)/bsat-smt
	$(PYTHON) tests/test_rewrites.py $(BUILD)/bsat-smt
	$(PYTHON) benchmarks/test_report.py
	$(PYTHON) benchmarks/test_mixed.py $(BUILD)/bsat-smt
	$(PYTHON) reference/test_reductions.py $(BUILD)/bsat-smt

sanitize:
	UBSAN_OPTIONS=halt_on_error=1 $(MAKE) MODE=sanitize test
