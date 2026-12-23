# SMT-LIB command audit

This is the command inventory for the [SMT-LIB 2.7 reference of
9 September 2026, figure 3.7 and chapter 4](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf).
Scope is the native CLI, including the [ground theory fragments](13-ground.md). Read
the [operator matrix](operators.md) separately. Coverage of a command
name alone says little about its term language or valid session states.

## Recognized forms

| Command | Current behavior and limit |
|---|---|
| `set-logic` | Optional initial selection. QF_BV, QF_UF, QF_UFBV, QF_ABV or QF_AUFBV within the supported fragments. Repeating the command without reset is an error. |
| `set-option` | Accepts `:produce-models` before entering a session. |
| `get-option` | Reports only `:produce-models`, initially false. |
| `set-info` | Selected file headers. See [metadata syntax](05-sessions.md#supported-input). Status labels have no effect on solving. |
| `declare-const` | Any supported sort. No overloading. |
| `declare-fun` | An empty parameter list introduces a constant. UF logics allow scalar function arguments and results, including abstract sorts. |
| `declare-sort` | Nullary abstract sort in a UF logic. |
| `define-sort` | Nullary aliases for supported sorts. Sorts and terms share one namespace. |
| `define-const` | Type-checked nonrecursive body, equivalent to a definition with no parameters. |
| `define-fun` | Lexical substitution without recursion. Parameterized definitions require Boolean or word sorts and bodies free of native theory operations. |
| `assert` | Boolean term. A `(! term :named symbol)` subterm outside a let introduces a scoped definition visible after the assertion. |
| `push` | Nonnegative level count. Several empty levels can share one record. |
| `pop` | Retracts assertions and names. Removing the base level is an error. |
| `check-sat` | Fresh SAT search by default. Returns sat, unsat or unknown. |
| `check-sat-assuming` | A list of arbitrary supported Boolean terms, including the empty list. The header version does not switch to a legacy parser. |
| `get-value` | Requires enabled models and a current SAT answer. Evaluates a nonempty list of terms in the same model, including previously unseen function calls and array reads. |
| `get-model` | Same model preconditions. Emits definitions of active declared constants and functions. Constant-array values can also be read as input. See [output syntax and defaults](15-models.md). |
| `reset-assertions` | Clears the stack and declarations. Preserves logic and model option. No global declarations option. |
| `reset` | Fresh context and SMT options. External CLI limits and translation mode persist. |
| `echo` | Emits a string, retaining doubled quotes. |
| `exit` | Ends input processing. Clean EOF also ends a session. |

## Explicit gaps

| Command group | What is missing |
|---|---|
| Parameterized sorts and `declare-sort-parameter` | Sort constructors, parameterized aliases and sort parameters. |
| `declare-datatype`, `declare-datatypes` | Constructors, selectors and datatype semantics. |
| `define-fun-rec`, `define-funs-rec` | Recursive and mutually recursive definitions. |
| `get-info`, `get-assertions`, `get-assignment` | Solver information, assertion stack output and named Boolean assignments. |
| `get-proof`, `get-unsat-core`, `get-unsat-assumptions` | SMT-level evidence. The separate CLI proof option exports a Boolean certificate. |

[main.c](../src/smt/main.c) rejects unsupported commands before executing
them. The CLI permits some scripts outside strict standard command order,
including scripts without a logic selection. It stops on the first error
and writes a diagnostic to stderr. It lacks standardized error responses
and most options. Other open issues include exact lexical rules, annotations
under binders, complete identifier and sort handling, model responses and
the integer conversions discussed in the operator matrix. The
[CLI tests](../tests/test_smt.py) exercise accepted forms, errors, model
lifetime and scope changes. Independent conformance testing remains open.

[Session lesson](05-sessions.md) · [Assumptions and proofs](10-assurance.md)
