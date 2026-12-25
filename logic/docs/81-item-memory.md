# 81. Can a write through y change what x reads?

Suppose a program uses a function to turn an item into a memory
address. It writes 1 through x, writes 0 through y, then reads
through x. If x and y are different items, must it read 1?

No. Two different items can map to the same address. In that case
the second write replaces the first. This is **aliasing**. It matters
even if we know nothing else about how addresses are assigned.

## Follow two writes

Run the [example](../examples/item-memory.smt2) from the repository root.

```sh
make -C logic -j5 smt
logic/build/release/bsat-smt --strict-order --simplify --incremental logic/examples/item-memory.smt2
```

QF_AUFBV combines [arrays](78-ground-projection.md) with [functions
and bit-vectors](80-word-lookup.md). In our example both the address
and the stored word have one bit. We can describe the whole memory
as a pair [lo, hi], in order of increasing address. The function
`addr` maps an Item to an address. The function `decode` maps a
stored bit to an abstract Value.

Write i = addr(x), j = addr(y) and D(t) = decode(t). Call the
initial memory M. The first write produces A and the second produces
B. Each `store` returns a new array. M and A remain available.

```smt2
(store mem (addr x) #b1)
(store (store mem (addr x) #b1) (addr y) #b0)
```

Start at [0, 0] with i = 0. Try both possible values of j.

| j | A | B | A[j] | B[i] |
|---:|---|---|---:|---:|
| 0 | [1, 0] | [0, 0] | 1 | 0 |
| 1 | [1, 0] | [1, 0] | 0 | 1 |

Check 2 asks whether D(A[j]) can differ from D(1). The first row
rules it out. In the second row it is possible if D(0) and D(1)
differ. The decoder can also return the same Value for both inputs.
A difference between the bits alone cannot establish a difference
between their decoded values.

## Count the possible interpretations

Use [equality classes](79-partitions.md) for the two Items and,
independently, for the two Values. Each pair can agree or differ.
There are four initial memories and four ordered address pairs.
That gives 2 × 2 × 4 × 4 = 64 candidates. If x = y, only the
two equal address pairs are legal. If x differs from y, all four
pairs are legal. This leaves (2 + 4) × 2 × 4 = 48 patterns.

| Check | Active conditions | Patterns | Answer |
|---:|---|---:|---|
| 1 | Base | 48 | SAT |
| 2 | D(A[j]) differs from D(1) | 4 | SAT |
| 3 | B[i] = 1 | 16 | SAT |
| 4 | Push i = j, then ask for different items | 16 | SAT |
| 5 | Keep i = j and repeat check 2 | 0 | UNSAT |
| 6 | Keep i = j and repeat check 3 | 0 | UNSAT |
| 7 | Keep i = j alone | 32 | SAT |
| 8 | Pop i = j, then ask for D(B[i]) different from D(0) | 8 | SAT |
| 9 | Base | 48 | SAT |

For check 2 the addresses must differ, which forces the items to
differ. There are two ways to order the addresses. The original
bit at j must be zero and the original bit at i can be anything.
The two decoder entries must differ. That gives 2 × 2 = 4 patterns.

## A snapshot and two scopes

In another [test session](../tests/memory_projection.py), the decoder
returns Items. Take i = addr(decode(0)) and j = addr(decode(1)).
Choose the initial memory and a second array called `out` independently.

1. Push the assertion that out equals M with a 1 written at i.
   If i and j differ and M[j] = 0, the decoded value at out[j]
   can differ from decode(1).
2. Push i = j as well. Now out[j] must be 1. The same question
   gives UNSAT.
3. Pop once. The snapshot relationship still holds, and the two
   addresses may differ again.
4. Pop again. The two arrays are independent again.

A push saves the current assertions and declarations. It does not
mutate an existing array. For example, even in the innermost scope,
M[i] can still be zero while out[i] is one.

The indirect session uses a decoded read to calculate the next
address. When i = j, write 0 at i. Otherwise write 1 at j. Call
the resulting array R. First read R[i], then use the item it
decodes to find the next address. The final read is
R[addr(decode(R[i]))]. For example, take M = [1, 0], i = 0,
j = 1. We get R = [1, 1]. The first read gives 1, so the second
read uses j and also gives 1.

A fourth session writes the complement of the first cell to a
computed address and exercises both extension and shortening of a
[retained SAT query](76-retained.md).

## How to check a memory model

The Python reference represents each array as a pair. An update
replaces exactly one entry. We ask for both cells of the starting
arrays and every derived array, including cells the current question
does not mention. We also check decoded values and selected whole-array
equalities. BSAT's printed model must remain stable while we inspect it.

The test sends the same assertions and checks to BSAT, Z3 and cvc5.
For some array equalities Z3 can return an expression containing a
lambda in a `get-value` reply. For those model inspections we ask Z3
whether both pairs of corresponding cells agree. This is equivalent
to array equality because the only addresses are 0 and 1. BSAT and
cvc5 answer the array equality directly. A [separate replay](../tests/test_models.py)
asks Z3 to check BSAT's printed definitions against the reported
values, including the arrays themselves.

For the [clause checks](../tests/test_translation.py), pin the scalar
inputs and observed function entries. Keep additional read results,
defaults, decoder applications and array witnesses free. The clauses
must admit an extension exactly when the source pattern is legal.
Array equations sometimes determine an earlier gate late in the
clause list. The checker alternates forward and backward passes of
unit propagation, stopping when no assignments change or after eight
passes. Any unresolved case still goes to independent Boolean search.

## Results and controls

| Session | Candidates | Congruent | Checks per session | Checks with fixed inputs |
|---|---:|---:|---:|---:|
| Two writes through item addresses | 64 | 48 | 9 | 576 |
| Conditional write and indirect read | 32 | 24 | 7 | 224 |
| Snapshot with nested scopes | 128 | 96 | 8 | 1,024 |
| Write the complement of the first cell | 40 | 40 | 8 | 320 |
| **Total** | **264** | **208** | **32** | **2,144** |

Each mode gave 2,176 answers including the 32 unrestricted questions.
Z3 and cvc5 agreed on all answers. The independent checker accepted
824 models from each solver per run. Z3 also replayed all 824 BSAT
models in each of the four combinations of simplification and
incremental solving. In both release and sanitizer builds, repeating
the sessions without model requests preserved all 2,176 answers
in each mode.

The standard clause checks use two labelings per pattern, giving
4,288 assignments per mode. As a control we ran independent search
on every assignment for the original and simplified exports. The
answers agreed. A single forward pass left 2,992 assignments for
search in each configuration. Alternating passes reduced that count
to 360 and 344, respectively.

The stress test uses 32 labelings, giving 68,608 assignments per
mode. Each incremental mode checks the same assignments again on
the submitted clauses. Standard and stress checks passed locally
and on both Linux hosts, ai01 and ai02.

We deliberately changed three scripts. With inputs free, each
affected check still returned SAT. With the following inputs fixed,
BSAT, Z3 and cvc5 all identified a difference.

| Change | Fixed inputs | Original → changed |
|---|---|---|
| Omit the second write in check 3 of the example | M = [0, 0], different items, i = j = 0, distinct decoder results | UNSAT → SAT |
| Reverse the condition on the outer array in the indirect read | M = [1, 0], i = 0, j = 1, distinct decoder results | SAT → UNSAT |
| Omit the inner pop in the snapshot session and check the final base | M = out = [0, 0], i = 0, j = 1, distinct decoder results | SAT → UNSAT |

In the last case, only one pop remains. It removes the address
equality but leaves the assertion that out[0] = 1. That contradicts
the chosen output memory. The model checker also rejects deliberately
corrupted replies for a preserved cell, the last write, a decoded
value and a whole-array equality.

```sh
make -C logic -j5 smt translation
# With Z3 on the search path
python3 -B logic/tests/test_translation.py logic/build/release/test_translation --stress --z3
# With the cvc5 Python package and Z3 on the search path
python3 -B logic/tests/references.py
```

These sessions cover every initial cell of the listed two-cell
arrays. They do not cover arbitrary address widths or prove the
translation correct for all inputs. For the difference between
observed cells and an unknown remainder, see [lesson 78](78-ground-projection.md).
The production solver is unchanged from the [last timing study](74-projection.md#competition-regressions).

## Try it

In the first example, fix M = [0, 1], i = 0 and j = 1. Can check 2
be SAT if decode(0) and decode(1) differ?

No. The write at 0 gives A = [1, 1]. A[j] is 1, so the check asks
whether decode(1) can differ from itself.

[Previous](80-word-lookup.md) · [Contents](README.md) · [Next](82-sparse-memory.md)
