# 80. When do two lookups have to agree?

Imagine a four-slot buffer. Each slot holds an item, and each item
has a two-bit code. Starting at slot 3, advance one slot and compare
the resulting code with the code at slot 0. Can they differ?

This combines two kinds of reasoning. The slot number is a **bit-vector**.
We know exactly how addition changes it. The items belong to an
**abstract sort**. We can test whether two items are equal, but the
sort says nothing about how many exist or which ones share a code.

## Follow the lookup

Run the [example](../examples/word-lookup.smt2) from the repository root.

```sh
make -C logic -j5 smt
logic/build/release/bsat-smt --strict-order --simplify --incremental logic/examples/word-lookup.smt2
```

The logic is QF_UFBV, a quantifier-free combination of uninterpreted
functions and bit-vectors. These declarations give the types of the
two functions and leave their tables open.

```smt2
(declare-sort Item 0)
(declare-const x (_ BitVec 2))
(declare-fun lookup ((_ BitVec 2)) Item)
(declare-fun code (Item) (_ BitVec 2))
```

Call the two items a = lookup(x + 1) and b = lookup(0). Write
u = code(a) and v = code(b). The first temporary question asks
whether u and v can differ.

```smt2
(check-sat-assuming ((distinct (code (lookup (bvadd x #b01))) (code (lookup #b00)))))
```

The answer is SAT. For example, choose x = 0, put different items in
slots 1 and 0, and give them codes 2 and 3. Now push x = 3. With
two bits, 3 + 1 wraps to 0. Both lookups use slot 0, so a = b.
Applying the same function to equal inputs gives equal outputs,
so u = v. This second step uses [congruence](13-ground.md) again.

| Check | Condition | Allowed patterns | Answer |
|---:|---|---:|---|
| 1 | No restrictions | 64 | SAT |
| 2 | Different codes | 36 | SAT |
| 3 | Push x = 3, ask for different items | 0 | UNSAT |
| 4 | Keep x = 3, ask for different codes | 0 | UNSAT |
| 5 | Keep x = 3 alone | 4 | SAT |
| 6 | Pop x = 3, ask for different codes | 36 | SAT |
| 7 | Different items with the same code | 12 | SAT |
| 8 | No restrictions | 64 | SAT |

Check 7 asks about the reverse implication. Nothing requires the
function `code` to assign a unique code to each item. Two different
items can both have code 2.

## Count the possibilities independently

For x, u and v, enumerate the concrete values 0 through 3. For a
and b there are just two [equality patterns](79-partitions.md).
That gives 4 × 4 × 4 × 2 = 128 candidates. Two rules decide which
ones describe possible function tables.

* If x = 3, then a = b.
* If a = b, then u = v.

When x = 3, only the four choices of the shared code remain. For
each of the other three starting slots, the items can agree with
four choices of code, or differ with sixteen ordered code pairs.
This gives 4 + 3 × (4 + 16) = 64 possible patterns. Requiring
different codes leaves 3 × 4 × 3 = 36.

The [reference checker](../tests/word_projection.py) computes the
successor as `(x + 1) % 4`. It uses that value as the key for a
table lookup. Giving the successor a separate free input would allow
the checker to choose the wrong address. We request the computed
address in the model too, so a wrong value is detectable even when
both addresses happen to contain the same item.

## What changes inside a nested scope?

Another session compares these calls to a function that takes an
Item and a one-bit word.

```smt2
(read (ite c x y) (ite c #b1 b))
(read x #b1)
```

Here x and y are items, c is Boolean and b is a one-bit word.
When c is true the arguments coincide. When c is false the first
call uses (y, b). Push x = y. The results can still differ if b = 0.
Push b = 1 as well and the results must agree. Pop just the second
assertion and b can again distinguish the calls. After both pops,
different items can distinguish them even with b = 1.

A separate session uses the signed comparison `(bvslt (code x) #b00)`
to select an item. The bit patterns 10 and 11 represent −2 and −1
in two-bit signed arithmetic. The unsigned comparison with zero
would always be false.

## Reaching the highest bit

How can we test an address 257 bits wide without enumerating every
address? Start with the same two-bit x. For width w, extend x with
zeros, shift it left by w − 2 bits, then add 2 raised to the power
w − 2 using w-bit addition. Independently compute the expected
address with a small addition followed by a shift.

```python
address = ((x + 1) % 4) << (w - 2)
```

For x = 1 the address differs from zero only in its highest bit.
At width 65 the low 64 bits of both addresses are identical. A
comparison that examined only those bits would wrongly force the
two lookups to agree. For x = 3 the carry leaves the word and both
addresses really are zero. We check both cases at widths 32, 64,
65, 129 and 257.

## Results and controls

| Session | Candidate patterns | Congruent | Queries | Fixed checks |
|---|---:|---:|---:|---:|
| Wraparound and codes | 128 | 64 | 8 | 1,024 |
| Conditional arguments and two nested scopes | 32 | 22 | 9 | 288 |
| Compute an index from an item, then look up an item | 60 | 40 | 7 | 420 |
| Signed choice and a lookup after encoding | 20 | 20 | 6 | 120 |
| Five wide address sessions combined | 160 | 100 | 30 | 960 |
| **Total** | **400** | **246** | **60** | **2,812** |

Each mode runs 2,812 fixed checks and 60 with the inputs free.
The [test driver](../tests/test_translation.py) checks each exported
query using two labelings of the abstract values. Word and Boolean
values stay fixed. That gives 5,624 assignments per mode. Incremental
modes repeat the comparison on the [actual SAT submissions](76-retained.md).

The stress run tries 32 labelings for each pattern, giving 89,984
assignments per mode. Both the standard and stress checks passed
locally and on ai01 and ai02. The four modes combine simplification
on or off with incremental solving on or off. Each mode returned 2,872
answers and 774 models. Locally, both Z3 and cvc5 agreed on the
answers. The Python checker accepted the models from all three
solvers. Z3 also replayed every BSAT model against the reported
term values, including calls absent from the assertions.
The production solver source still matches the
[last timing comparison](74-projection.md#competition-regressions).

We also changed three scripts, one at a time. Each affected check
still gave SAT with free inputs. BSAT and Z3 both gave SAT on the
original and UNSAT on the changed script with these inputs fixed.

| Change | Fixed example |
|---|---|
| Change the pushed assertion to x = 2 and inspect check 5 | x = 3, both items equal and both codes 1 |
| Omit the inner pop in the conditional session | At the last check, c is false, b = 0, x and y differ and the calls return 0 and 1 respectively |
| Replace signed comparison with unsigned | x and y differ, code(x) = 10 in binary and lookup(code(x)) = x |

The checker also rejects a model that reports 1 as the successor of
3 while returning consistent items and codes.

```sh
make -C logic -j5 translation
# With Z3 on the search path
python3 -B logic/tests/test_translation.py logic/build/release/test_translation --stress --z3
# With the cvc5 Python package and Z3 on the search path
make -C logic -j5 smt
python3 -B logic/tests/references.py
```

These checks exhaust the selected small inputs and equality patterns.
The wide sessions visit four constructed addresses per width.
General correctness of the translation and competitive performance
on independent workloads remain [open questions](coverage.md).

## Try it

Keep x = 2 in the example. How many patterns allow u = v?

The addresses are 3 and 0. Both slots may hold the same item, with
four possible codes. They may also hold different items that share
one of the four codes. There are eight patterns.

[Previous](79-partitions.md) · [Contents](README.md) · [Next](81-item-memory.md)
