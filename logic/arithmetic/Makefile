# Standalone while the difference engine has a smaller command contract.
CC ?= cc
MODE ?= release
OUT = ../build/$(MODE)/bsat-difference
CFLAGS += -std=c11 -Wall -Wextra -Wpedantic -I../include -I../src/smt
ifeq ($(MODE),sanitize)
CFLAGS += -O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer
else
CFLAGS += -O2
endif

.PHONY: all test
all: $(OUT)
$(OUT): main.c difference.h difference.c ../src/smt/reader.c ../src/smt/reader.h Makefile
	mkdir -p $(@D)
	$(CC) $(CFLAGS) main.c difference.c ../src/smt/reader.c -o $@

test: $(OUT)
	python3 -B test_difference.py $(OUT)
