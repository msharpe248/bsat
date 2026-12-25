# SMT-LIB command audit

This is the command inventory for the [SMT-LIB 2.7 reference of
9 September 2026, figure 3.7 and chapter 4](https://smt-lib.org/papers/smt-lib-reference-v2.7-r2026-09-09.pdf).
Scope is the native CLI, including the [ground theory fragments](13-ground.md). Read
the [operator matrix](operators.md) separately. Coverage of a command
name alone says little about its term language or valid session states.

The [inventory test](../tests/test_command_inventory.py) exercises at least
one form of 26 of the 32 command names in the [example session](../examples/command-inventory.smt2).
It also checks rejection of all six missing names. The [coverage assessment](coverage.md)
separates these command counts from theory support and release readiness.

The [execution mode tests](../tests/test_order.py) try every recognized
command in each of the four modes. Run with [`--strict-order`](73-command-order.md)
to require logic selection before stack operations and queries and to
close setup when that logic is selected. A full reset reopens setup.
Both modes enforce the value types of standard options, including
read-only options.

## Recognized forms

| Command | Current behavior and limit |
|---|---|
| `set-logic` | Optional by default. Required before using the assertion stack with `--strict-order`. QF_BV, QF_UF, QF_UFBV, QF_ABV or QF_AUFBV within the supported fragments. `ALL` selects the supported QF_AUFBV fragment. Repeating the command without reset is an error. |
| `set-option` | Accepts `:produce-models`, `:produce-assignments`, `:produce-assertions`, `:produce-unsat-cores` and `:produce-unsat-assumptions` during initial setup. With `--strict-order`, set these before `set-logic`. `:print-success`, `:regular-output-channel` and `:diagnostic-output-channel` can change at any time. File selection requires `--output-dir DIR`. The deprecated `:interactive-mode` aliases `:produce-assertions`. |
| `get-option` | Reports six Boolean settings, initially false, and two [channel names](72-channels.md). [Other options](70-solver-info.md) report defaults or `unsupported`. |
| `set-info` | Selected file headers. See [metadata syntax](05-sessions.md#supported-input). Status labels have no effect on solving. |
| `get-info` | [Solver information](70-solver-info.md), logical stack depth, search statistics, reasons for UNKNOWN and a BSAT-specific `:status` flag. Unrecognized flags return `unsupported`. |
| `declare-const` | Any supported sort. No overloading. |
| `declare-fun` | An empty parameter list introduces a constant. UF logics allow scalar function arguments and results, including abstract sorts. |
| `declare-sort` | Nullary abstract sort in a UF logic. |
| `define-sort` | Nullary aliases for supported sorts. Sort and term names have [separate namespaces](71-namespaces.md). A sort can share a spelling with a constant, function or label. |
| `define-const` | Type-checked nonrecursive body, equivalent to a definition with no parameters. The body can introduce [closed labels](66-command-labels.md). |
| `define-fun` | Lexical substitution without recursion. Parameterized definitions require Boolean or word sorts and bodies free of native theory operations. Closed labels in the body cannot capture formal parameters. |
| `assert` | Boolean term. A closed `(! term :named symbol)` subterm introduces a [scoped definition](65-inline-labels.md) visible to later subterms and subsequent commands. [Legacy mode](62-let-labels.md) can substitute outer let bindings first. |
| `push` | Nonnegative level count. Several empty levels can share one record. |
| `pop` | Retracts assertions and names. Removing the base level is an error. |
| `check-sat` | Fresh SAT search by default. Returns sat, unsat or unknown. |
| `check-sat-assuming` | A list of arbitrary supported Boolean terms, including the empty list. [Closed labels](66-command-labels.md) persist at the current assertion level after the check. The header version does not switch to a legacy parser. |
| `get-assertions` | With `:produce-assertions true`, returns [active formulas](69-assertions.md) in input order, including duplicate occurrences and annotations. Strict ordering requires a selected logic. No check required. |
| `get-unsat-core` | Requires `:produce-unsat-cores true` and a current UNSAT answer. Returns labels of selected outermost named assertions. Unlabelled assertions stay in the background. |
| `get-unsat-assumptions` | Requires `:produce-unsat-assumptions true` and a current UNSAT answer. Returns selected temporary assumptions. Both [explanation queries](69-assertions.md) share a sufficient subset with no minimality guarantee. |
| `get-value` | Requires enabled models and a current SAT answer. Evaluates a nonempty list of terms in the same model, including previously unseen function calls and array reads. Can read and introduce [closed labels](67-model-labels.md). In UF modes, new labels here reserve names beginning with one or more `@` characters followed by `bsat!` for abstract values. |
| `get-assignment` | Requires a current SAT answer and `:produce-assignments true`. Reports active [Boolean labels](68-assignments.md), including labels introduced during model inspection. |
| `get-model` | Requires enabled models and a current SAT answer. Emits definitions of active declared constants and functions. Constant-array values can also be read as input. See [output syntax and defaults](15-models.md). |
| `reset-assertions` | Clears the stack and declarations. Preserves logic and options. No global declarations option. |
| `reset` | Fresh context and SMT options. External CLI limits and translation mode persist. |
| `echo` | Emits a string, retaining doubled quotes. |
| `exit` | Ends input processing. Clean EOF also ends a session. |

## Explicit gaps

| Command group | What is missing |
|---|---|
| Parameterized sorts and `declare-sort-parameter` | Sort constructors, parameterized aliases and sort parameters. |
| `declare-datatype`, `declare-datatypes` | Constructors, selectors and datatype semantics. |
| `define-fun-rec`, `define-funs-rec` | Recursive and mutually recursive definitions. |
| `get-proof` | SMT-level proof output. The separate CLI proof option exports a Boolean certificate. |

[main.c](../src/smt/main.c) rejects unsupported commands before executing
them. The default mode accepts some scripts outside standard command order,
including scripts without a logic selection. It stops on the first error
after sending an [error reply](72-channels.md) and a separate diagnostic.
Script-directed output files require explicit access to a directory.
Open issues include exact lexical rules, additional
annotation forms, complete identifier and sort handling, model responses and
the integer conversions discussed in the operator matrix. The
[CLI tests](../tests/test_smt.py) exercise accepted forms, errors, model
lifetime and scope changes. Independent conformance testing remains open.

[Session lesson](05-sessions.md) · [Assumptions and proofs](10-assurance.md)
