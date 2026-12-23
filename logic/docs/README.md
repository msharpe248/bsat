# Learning satisfiability modulo theories

Start here if you have seen a Boolean expression but have never used a
solver. Keep a terminal at the repository root. The first two lessons use
one question throughout, so that you can follow each change of notation.

| Lesson | What you should be able to do afterwards |
|---|---|
| [1. From a question to a formula](01-foundations.md) | Distinguish SAT, validity and a counterexample. Read a small SMT-LIB session and choose the right sort. |
| [2. From words to clauses](02-bit-blasting.md) | Work a three-bit adder by hand, explain the generated CNF and recover the eight-bit answer. |
| [3. Beyond bit-vectors](03-theories.md) | Recognize major theories, choose an approach and explain why some queries can return UNKNOWN. |
| [4. How to trust an answer](04-validation.md) | Run the tests, inspect the model and describe what remains unchecked. |
| [5. Running SMT-LIB sessions](05-sessions.md) | Predict the effects of scopes and simultaneous bindings, query a model and trace an assertion into the C library. |
| [6. Keeping the carry](06-wide-words.md) | Widen before adding, extract a carry bit and understand how values span machine words. |
| [7. Signed words, overflow and shifts](07-signed-arithmetic.md) | Read two's-complement words, detect overflow and build a circuit for an unknown shift distance. |
| [8. Products, quotients and remainders](08-division.md) | Work through long division, distinguish signed remainder from modulus and predict exceptional results. |
| [9. Measuring a solver](09-benchmarks.md) | Distinguish translation from search, reproduce a Linux comparison and interpret a timeout. |
| [10. Assumptions and evidence](10-assurance.md) | Separate temporary constraints from permanent gates, retry stopped queries and check a proof. |
| [11. Simplifying circuits](11-simplification.md) | Explain safe gate sharing and identify a regression hidden by a smaller formula. |
| [12. Higher-level reductions](12-reductions.md) | Encode ground functions, array updates and difference constraints with words. |
| [13. Native functions and memory](13-ground.md) | Derive a congruence conflict, explain extensionality and run direct SMT-LIB examples. |
| [14. External testing](14-external.md) | Interpret 512 external problems, check models and proofs, and measure reuse over long sessions. |
| [15. Reading theory models](15-models.md) | Interpret a printed function and memory, validate them in a second solver and explain when temporary terms can be freed. |
| [16. Testing rewrites](16-rewrites.md) | Explain constant-array equality on finite domains, measure fewer clauses and test arithmetic identities at their boundaries. |
| [17. Testing on unseen inputs](17-holdout.md) | Select a holdout, calculate PAR-2, check independent evidence and decide whether to change a default. |
| [18. Learning from regressions](18-regressions.md) | Isolate a rewrite, use asserted equations safely and distinguish a failed witness from a proof of impossibility. |
| [19. Sharing shift circuits](19-slices.md) | Build a masked shifter, explain signed wire equivalence and test a missing premise. |
| [20. Following clause memory](20-memory.md) | Distinguish resident memory from address space and measure when a buffer can be released. |
| [21. Carry, borrow and the order of a choice](21-carries.md) | Derive a majority gate, turn subtraction into comparison and test the effect of clause order across related problems. |
| [22. Making a wide circuit fit](22-memory.md) | Eliminate unused words, bound counter bits and measure where SAT search spends memory. |

Each lesson ends with a question and a worked answer. Lesson 3 is a map of
the wider field. Only the operators in the [support table](../README.md#current-contract)
are implemented. For the sequence of future chapters see the [plan](../PLAN.md).

## Find a concept

* **Syntax and meaning** — [sorts, terms, formulas, models and logic names](01-foundations.md)
* **Implementation** — [shared expression graphs, bits, gates, Tseitin encoding and DIMACS](02-bit-blasting.md)
* **Decision procedures** — [eager reduction, DPLL(T), equality, arrays, arithmetic and quantifiers](03-theories.md)
* **Evidence** — [witnesses, cores, certificates, independent tests and performance](04-validation.md)
* **Frontend** — [supported commands, lexical scope, model lifetime and errors](05-sessions.md)
* **Bit-vectors** — [multiword representation](06-wide-words.md) and [operator coverage](operators.md)

For background on how SAT itself works, begin with the
[Python project](../../README.md). For the algorithms inside the SAT backend,
read the [competition solver guides](../../competition/c/docs/README.md).
Use the [SMT-LIB language reference](https://smt-lib.org/language.shtml)
for syntax and the [catalogue of logics](https://smt-lib.org/logics.shtml)
for the permitted vocabulary in each fragment.

## Adding a lesson

Introduce a concrete question before naming the algorithm. Define every new
sort and operator, work a tiny instance, and show at least one tempting wrong
encoding with a counterexample. Link the runnable example, implementation,
specification and tests. Explain the correctness argument, cost and trust
boundary. Label future material and keep the support table synchronized.
Include a short exercise with an answer a reader can check independently.
