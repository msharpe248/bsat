# Learning satisfiability modulo theories

Start here if you have seen a Boolean expression but have never used a
solver. Keep a terminal at the repository root. The first two lessons use
one question throughout, so that you can follow each change of notation.

For a summary of the implementation and remaining gaps, read the
[current SMT coverage assessment](coverage.md).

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
| [23. When does a circuit really add?](23-ripple.md) | Prove a ripple-carry identity, find missing premises and diagnose a timing regression. |
| [24. Packed products and division](24-packed.md) | Recover multiplication from rows of bits and test when a product proves a quotient and remainder. |
| [25. Following one bit through a shift loop](25-top-bit.md) | Trace a top-bit test and measure a change to the threshold for simplifying word circuits. |
| [26. Rounding up and finding bitwise extrema](26-extrema.md) | Share completed bit ranges and prove when a pair of interval endpoints gives an optimal result. |
| [27. Where does BSAT lead?](27-comparison.md) | Compare four solvers and measure how case selection changes the ranking. |
| [28. Can two maxima have different witnesses?](28-interval-scans.md) | Derive an XOR bound, test the stopping condition and isolate a shift loop. |
| [29. When is a shortcut safe?](29-guarded-shifts.md) | Separate mandatory conditions from proposed models and measure both on real programs. |
| [30. Why does a multiplier need a correction?](30-booth.md) | Reconstruct unsigned multiplication from signed digits and check every eight-bit input pair. |
| [31. Can we prove a shift one count at a time?](31-shift-sweeps.md) | Trace a stack load, split a bounded domain and preserve unaligned addresses. |
| [32. Where did the carry go?](32-weighted-columns.md) | Prove a multiplier identity by following bit weights and find a missing carry. |
| [33. How many bits does a remainder need?](33-scaled-arithmetic.md) | Shrink a divider, account for zero and separate translation costs from SAT search. |
| [34. Which value is worth trying first?](34-guarded-models.md) | Build a model from guarded equations, check it and measure it against three other solvers. |
| [35. Did the solver finish its answer?](35-timed-models.md) | Time complete valuations, replay them independently and freeze the next comparison. |
| [36. How many different problems did we solve?](36-release-check.md) | Separate repeated trials from distinct inputs and check the performance criteria on each host. |
| [37. Can two places share a bit?](37-disjoint-masks.md) | Encode disjointness directly and check a greedy coloring before trusting a model. |
| [38. How many masks can fit?](38-mask-bound.md) | Check a pigeonhole argument at the source and measure its effect on SAT search. |
| [39. Can both windows fit?](39-word-choices.md) | Reason about overlapping slices, modular products and registers with a common reset. |
| [40. How much of a product can be nonzero?](40-product-bounds.md) | Prove overflow bounds and compare two ways to minimize AND and XOR over intervals. |
| [41. What changes when a switch is fixed?](41-control-bits.md) | Compare circuits across control settings and translate paired implications into a counter. |
| [42. How wide should the divider be?](42-widened-loops.md) | Preserve signed division at the boundaries and reuse facts proved across shift counts. |
| [43. When can we follow a wire?](43-guarded-products.md) | Follow guarded definitions across a circuit and test faulty routes with concrete models. |
| [44. How can the same clauses take less time?](44-search-policies.md) | Derive a learned clause, compare branching strategies and separate search work from timing noise. |
| [45. When does a small count rule out a pair?](45-counter-pairs.md) | Derive clauses from guarded counts, check for wraparound and handle long lists of overlapping slices. |
| [46. How can we check a result when the reference solver times out?](46-shift-obligations.md) | Split a program at loop boundaries and prove the count and address cases cover every execution. |
| [47. Can we check one register at a time?](47-watched-register.md) | Cover every possible address, verify each SAT proof and use deliberately faulty reads to test the property. |
| [48. Do the gains carry over to new projects?](48-third-evaluation.md) | Score a fresh comparison, locate the timeouts and keep later experiments separate from release evidence. |
| [49. When can a solver reuse the value of a name?](49-named-equations.md) | Encode required equalities directly, reason about cyclic definitions and measure how SAT preprocessing affects performance. |
| [50. Which bits should the solver try first?](50-input-order.md) | Trace a signed variable permutation, distinguish search from clause submission and compare the effects of two changes. |
| [51. How much space does a clause need?](51-watch-storage.md) | Move a watched literal, size its list and distinguish owned capacity from peak memory. |
| [52. What survives a checkpoint?](52-watch-growth.md) | Trace two assumption queries, count the cost of growing lists and rebuild the solver from permanent clauses. |
| [53. When can we free the clause rows?](53-clause-lifetime.md) | Count the space for a clause, trace ownership and test how overlapping allocations affect peak memory. |
| [54. How many variables should we allocate?](54-variable-capacity.md) | Size arrays from signed literals, preserve decision order and measure the cost of repeated growth. |
| [55. When can we check a clause just once?](55-clause-import.md) | Trace the submitted and normalized clauses, then measure conversion, storage and watch replay. |
| [56. How do we fill a watch list?](56-watch-replay.md) | Follow blockers and binary reasons, preserve insertion order and measure the cost of filling fresh memory. |
| [57. Can we find a contradiction before building watch lists?](57-unit-scans.md) | Trace unit propagation in two directions and measure the cost when the scan misses. |
| [58. What happens when every solver finishes?](58-fourth-evaluation.md) | Separate public and generated evidence, derive counterexamples and compare timings when solve counts tie. |
| [59. Which request wins?](59-priority-chains.md) | Encode priority choices with a shared condition, retain shared outputs and reconstruct intermediate model values. |
| [60. Which bit changes when a counter wraps?](60-gray-transitions.md) | Derive a Gray transition circuit, distinguish one bit from at most one bit and measure individual SAT passes. |
| [61. What if a solver rejects the script?](61-fifth-evaluation.md) | Compare public regressions, verify independent labels and isolate a frontend failure without revising the score. |
| [62. What survives the end of a let?](62-let-labels.md) | Check closed terms, handle legacy labels by substitution and attribute clauses to wide division. |
| [63. How many bits does the next subtraction need?](63-wide-division.md) | Build a growing divider, account for high divisor bits and check an unexpected shortcut to UNSAT. |
| [64. Can a shift rule out every input?](64-forced-shifts.md) | Trace required equalities, separate unknown counts from zero and test a decision made before translation. |
| [65. When does a name become visible?](65-inline-labels.md) | Follow a label through a simultaneous let and distinguish lexical shadowing from assertion-level rollback. |
| [66. What outlives a temporary assumption?](66-command-labels.md) | Name a term in a definition or assumption, inspect it in two models and track which expressions can be freed. |
| [67. Can a value request define a name?](67-model-labels.md) | Follow a function call through two models, distinguish a lookup from a definition and test array equality over a finite domain. |
| [68. Which labels are true?](68-assignments.md) | Inspect named Boolean terms, follow them through model changes and measure the memory cost of saved annotations. |
| [69. Which constraints conflict?](69-assertions.md) | Inspect the assertion stack, separate named assertions from temporary assumptions and replay a conflict. |
| [70. What does the solver know about this session?](70-solver-info.md) | Read solver information, track compressed levels and diagnose UNKNOWN in an interactive session. |
| [71. Can Byte be a byte?](71-namespaces.md) | Use the same name for a type and a value, follow local shadowing and check model definitions with a second solver. |
| [72. Where did the reply go?](72-channels.md) | Read an error reply, distinguish diagnostics from answers and follow the output of a session through channel switches. |
| [73. When can I ask for a model?](73-command-order.md) | Trace the four execution modes, place options before their deadline and distinguish the two reset commands. |
| [74. Which inputs survive translation?](74-projection.md) | Read a DIMACS input map, check that each source assignment has the right SAT answer and diagnose a substitution error. |
| [75. Does the next query still work?](75-wide-assumptions.md) | Test wide arithmetic with small input domains, follow temporary assumptions through nested scopes and verify SAT solver reuse. |
| [76. Which clauses survive a query?](76-retained.md) | Trace the real SAT calls, replay permanent clauses with temporary assumptions and see when an old gate can constrain a new input. |
| [77. What can we reuse after cancellation?](77-cancellation.md) | Interrupt clause submission, check model invalidation and distinguish safe reuse from a required rebuild. |
| [78. Where can two arrays differ?](78-ground-projection.md) | Enumerate small functions and arrays, check disequality witnesses and validate a returned interpretation cell by cell. |
| [79. How many values does an abstract sort need?](79-partitions.md) | Enumerate equality classes, check congruence and replay abstract models across scopes and assumptions. |
| [80. When do two lookups have to agree?](80-word-lookup.md) | Combine abstract items with concrete words and trace how arithmetic wraparound forces equal function results. |
| [81. Can a write through y change what x reads?](81-item-memory.md) | Follow two writes through possibly equal addresses and check both the memory and decoded items across scopes. |
| [82. Can one write repair a memory?](82-sparse-memory.md) | Enumerate completions of partially observed arrays, locate a remaining difference and check model inspection across queries. |
| [83. How can the same name explain two different conflicts?](83-reused-names.md) | Resolve names at each check, replay a core with its assumptions and preserve referenced definitions. |
| [84. What survives an interrupted check?](84-recovery.md) | Compare limited and unlimited queries, retry after a pop and distinguish cancellation of a query from cancellation of a deletion trial. |
| [85. Did the clauses preserve the Boolean formula?](85-boolean-check.md) | Recover gate functions, compare decision diagrams and find a concrete input when the export changes the answer. |
| [86. Did the right bits reach the output?](86-word-check.md) | Map words to input wires, check a slice across two limbs and account for direct input restrictions. |
| [87. When does widening a word change the answer?](87-order-check.md) | Compare signed and unsigned readings, extend a word across a limb boundary and replay counterexamples against the clauses. |
| [88. Did the carry reach the next bit?](88-carry-check.md) | Trace a 65-bit increment, derive direct borrow and check modular addition, subtraction and negation against the exported clauses. |
| [89. Can addition overflow without a carry out?](89-overflow-check.md) | Use one extra bit to check five overflow predicates and compare two encodings of the same increment. |
| [90. What if the shift distance exceeds the word width?](90-shift-check.md) | Compare zero and sign fill, catch a masked count and see why testing the distance first can shrink a decision diagram. |
| [91. Where do the bits go when they wrap around?](91-rotate-check.md) | Derive a rotation from a window into two copies, reduce a long decimal index and catch a misaligned copy. |
| [92. Why can the same product overflow only once?](92-product-check.md) | Check partial products and distinguish unsigned overflow from signed overflow. |
| [93. Does the division identity survive zero?](93-unsigned-check.md) | Trace a quotient and remainder, including a zero divisor. |
| [94. Why do remainder and modulus disagree?](94-signed-check.md) | Restore signs and test the signed minimum divided by minus one. |
| [95. Did a temporary assumption leak into the next query?](95-session-check.md) | Replay definitions, nested scopes and assumptions against successive exports. |
| [96. Can two different tables explain the same input?](96-table-check.md) | Compare projected table semantics with the solver's function and array reductions. |
| [97. Which clauses did the proof refute?](97-proof-chain.md) | Link source equivalence to byte-identical clauses and a checked DRAT proof. |
| [98. Where does the time go when everyone solves every case?](98-word-evaluation.md) | Compare 120 frozen arithmetic problems on two hosts and isolate the largest timing gap. |
| [99. Can two events be less than one tick apart?](99-difference.md) | Decide integer and rational difference constraints using a native graph algorithm. |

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
