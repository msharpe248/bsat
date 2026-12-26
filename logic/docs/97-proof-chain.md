# 97. Which clauses did the proof refute?

Suppose a source checker accepts translation A and a proof checker
accepts a proof for formula B. Can we announce that the source is
unsatisfiable? Only after establishing the link between A and B.
A single extra empty clause in B could make any proof trivial.

The [driver](../tests/check_chain.py) uses the existing binary DRAT
export and an external [DRAT-trim](10-assurance.md) executable.
From the repository root run

```sh
make -C logic -j4 smt translation
python3 -B logic/tests/check_chain.py "$(command -v drat-trim)" logic/examples/unsigned-check.smt2
python3 -B logic/tests/check_chain.py "$(command -v drat-trim)"
```

The first invocation checks the [division identity](93-unsigned-check.md).
The second checks 44 arithmetic identities and a [counter example](../examples/proof.smt2)
in each of two modes. Expect 45 successful checks per mode.

1. Export a single mapped query using the test driver. Reconstruct
   the source and clause functions with the [session checker](95-session-check.md).
   Require equality and no accepted input.
2. Run the [proof-enabled solver](../src/solve.c) on the same source
   with matching simplification settings. Require UNSAT.
3. Remove only the leading input mapping comments from the test
   export. Require byte equality with the proof run's CNF, including
   the header, every clause and the final unit.
4. Require a successful DRAT-trim exit and an explicit `s VERIFIED`
   line for that exact file and the accompanying binary proof.

The suite rejects even an extra newline in the CNF. That conservative
test avoids needing a second equivalence argument about file changes.
It also replaces a nontrivial proof with a bare empty clause and
requires rejection. The comparison is linear in the file size.
The symbolic check and proof replay have separate costs and limits.

This is evidence for freshly exported single queries. The parser,
decision diagram implementation and external proof checker remain
trusted. It does not produce a general SMT-level proof or cover
arbitrary learned state from an incremental session.

## Try it

Would comparing only the clause counts suffice?

**Answer.** No. Replacing the unit x with its negation preserves the
count and can change the answer in the presence of another unit x.

[Previous](96-table-check.md) · [Contents](README.md) · [Next](98-word-evaluation.md)
