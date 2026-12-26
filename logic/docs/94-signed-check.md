# 94. Why do remainder and modulus disagree?

At four bits, −5 divided by 3 has quotient −1 when rounded toward
zero. The remainder is −5 − (−1 × 3) = −2. The modulus is 1.
Both differ from −5 by a multiple of three.

| [Operation](operators.md) | Rule | Result for −5 and 3 |
|---|---|---|
| `bvsdiv` | Signed quotient truncated toward zero | −1 |
| `bvsrem` | Nonzero remainder follows the dividend | −2 |
| `bvsmod` | Nonzero modulus follows the divisor | 1 |
| `bvsdivo` | Signed minimum divided by −1 | false |

The [example](../examples/signed-check.smt2) fixes all three results.
Try replacing `bvsrem` with `bvsmod`. That would require the same
value to be both −2 and 1.

```sh
make -C logic -j4 smt translation
logic/build/release/bsat-smt logic/examples/signed-check.smt2
logic/build/release/test_translation logic/examples/signed-check.smt2 | sed '$d' > logic/build/signed.cnf
python3 -B logic/tests/check_boolean.py logic/examples/signed-check.smt2 logic/build/signed.cnf
```

Expect `sat` and `VERIFIED`. The [checker](../tests/check_boolean.py)
divides unsigned magnitudes and restores the quotient and remainder
signs. When the signs differ and the remainder is nonzero, adding
the divisor gives the modulus. This adjustment preserves congruence
and produces the required sign. Division by zero yields quotient
one for negative dividends and all ones otherwise. Both residues
return the original dividend.

## Evidence across the last nine operations

The [suite](../tests/test_product_division.py) checks 40 translations
and 44 identities per mode. Z3 and cvc5 each agreed on 33,780
assignments through four bits. The tests replay 18 counterexamples
per mode. Of 5,458 literal sign changes on small exports, 4,045
altered accepted inputs and all were detected.

Another 27 simplified translations use two selector bits to vary
the operands at 65, 129 and 257 bits. Both references confirm the
integer result tables. These cases exercise wide circuits with four
input combinations each. Unrestricted symbolic division can exceed
the diagram limits even at much smaller widths. Recognition of all
43 operators leaves full [language conformance](coverage.md) open.

## Try it

What happens to four-bit −8 divided by −1?

**Answer.** The exact quotient 8 exceeds 7. The stored quotient
is `1000`, or −8, with zero remainder and modulus. `bvsdivo` is true.

[Previous](93-unsigned-check.md) · [Contents](README.md) · [Next](95-session-check.md)
