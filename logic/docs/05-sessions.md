# 5. Running SMT-LIB sessions

A request can run locally or remotely. Exactly one location must handle
it. What happens if we require local execution, then also require remote
execution? Can we retract both requirements and try remote alone?

## Run the session

From the repository root, build the CLI and run the
[scope example](../examples/scopes.smt2).

```sh
make -C logic -j4 smt
logic/build/release/bsat-smt logic/examples/scopes.smt2
```

```text
sat
((local true) (remote false))
unsat
sat
((local false) (remote true))
```

To experiment interactively, run `logic/build/release/bsat-smt` without
arguments. You can also pipe a script into the program or pass `-` as
the input path. The program flushes each reply as soon as a command
finishes. Enter the commands below in sequence.

```smt2
(set-logic QF_UF)
(set-option :produce-models true)
(declare-const local Bool)
(declare-fun remote () Bool)
(define-fun selected () Bool (xor local remote))
(assert selected)
```

Here we use only the Boolean part of QF_UF. A declaration introduces a
symbol for the solver to interpret. A function with an empty argument
list is a constant. A definition gives an existing expression a name.
Declaring local and remote leaves all four input pairs possible. After
asserting selected, only the two pairs with different values survive.

```smt2
(push 1)
(assert local)
(check-sat)
(get-value (local remote))
(push 1)
(assert remote)
(check-sat)
(pop 2)
(assert remote)
(check-sat)
(get-value (local remote))
(exit)
```

| Point in the script | Active assertions | Answer |
|---|---|---|
| After the first push and assertion | selected, local | SAT with local true |
| After the second push and assertion | selected, local, remote | UNSAT |
| After popping both levels and asserting remote | selected, remote | SAT with remote true |

Think of each push as saving the current list of declarations, definitions
and assertions. Pop restores that list. Pop removes whole levels. Removing
just the last assertion would incorrectly leave local required in our
third query. The base assertion selected survives because it was already
present before either push.

## Names have two kinds of scope

Command scopes live across commands. A **lexical scope** is limited to
part of an expression or definition. Consider this separate session.

```smt2
(set-logic QF_BV)
(set-option :produce-models true)
(declare-const x (_ BitVec 4))
(define-fun inc ((value (_ BitVec 4))) (_ BitVec 4) (bvadd value #x1))
(assert (= x #xf))
(check-sat)
(get-value (x (inc x) (let ((x #x0) (saved x)) saved)))
(exit)
```

The three values are 15, 0 and 15. The parameter value is visible only
in the body of inc. The bindings of one `let` are **simultaneous**. Both
right-hand sides see the surrounding x, so saved refers to the original
15. Only the body of the let sees the local x equal to zero. A sequential
implementation would incorrectly return zero for saved. To express
sequential binding, nest two lets.

Functions can also refer to symbols declared outside their parameter
list. Calling the function from inside a let must preserve the meaning
those symbols had where the function was defined. The compiler assigns
each formal parameter a fresh node and substitutes actual arguments by
node identity. It never searches the caller's environment by spelling
to resolve a free name in the definition.

## Read a model while it is current

Enable `:produce-models` before declarations and assertions. After a SAT
reply, `get-model` prints definitions for active declared constants
and functions. [Lesson 15](15-models.md) explains array defaults and
abstract values.
`get-value` asks for a nonempty list of expressions. A term can be new
to the solver, as with `(inc x)` above. The evaluator uses the current
assignment, including a consistent zero or false for declarations absent
from the assertion graph. Other satisfying choices may be possible.

A new assertion, declaration, definition, push, pop or check ends access
to the previous model. Run `check-sat` again after a change. An UNSAT or
UNKNOWN answer leaves no available model. The C API keeps a narrower
[model contract](../README.md#c-api-ownership-and-errors) for callers that
need to know whether a term actually appeared in the solved expression.

## Supported input

This table describes the current subset of the
[SMT-LIB 2.7 language](https://smt-lib.org/language.shtml). The logic
declarations and [Core operators](https://smt-lib.org/theories-Core.shtml)
define a larger language. Selecting a logic does not enable every feature
of that logic yet.

| Input | Accepted forms and limits |
|---|---|
| Logic | One optional `set-logic` before declarations and queries. QF_BV is the default here. For QF_UF, QF_UFBV, QF_ABV and QF_AUFBV see the [native theory lesson](13-ground.md). |
| Options | `(set-option :produce-models true)` or false during initial setup. Default false. Read it using `(get-option :produce-models)`. |
| Metadata | `set-info` with `:smt-lib-version` (2.0, 2.5, 2.6 or 2.7), `:status` (sat, unsat or unknown), or a string for `:source`, `:license`, `:category`, `:name` or `:notes`. Source also accepts a vertical-bar quoted symbol. |
| Symbols | Simple symbols and vertical-bar quoted names, including spaces and parentheses. `x` and `\|x\|` denote the same name. Built-ins cannot be rebound. Semicolon comments run to the end of the line. |
| Sorts | `Bool` or `(_ BitVec w)` for positive widths representable by C `unsigned`. Nullary aliases use `define-sort`. UF modes add abstract sorts. Array modes add word-indexed arrays of words. See [resource limits](06-wide-words.md#practical-limits). |
| Values | `true`, `false`, binary `#b0101`, hexadecimal `#x5`, indexed `(_ bv5 4)`. The latter three all denote the same four-bit value. Width and fit are checked. |
| Boolean terms | Unary `not`, two or more operands for `and`, `or`, `xor` and right-associative `=>`. |
| Both sorts | Equality chains adjacent operands. `distinct` compares every pair. Both take at least two same-sort arguments. `ite` needs a Boolean condition and two same-sort branches. |
| Bit-vectors | Signed and unsigned comparisons, arithmetic, overflow, shifts and bit manipulation. See [exact forms and arities](operators.md). |
| Names | `declare-const`, `declare-fun` (nullary outside UF modes), `define-const`, nonrecursive `define-fun` with typed parameters, simultaneous `let`. |
| Qualifications | `(as id sort)` checks the result sort of a constant or applied operator. No coercions. |
| Assertions | `assert`, including `(assert (! term :named symbol))`. Named subterms outside a let are also accepted. Labels become visible after the assertion. |
| Checks | `check-sat`, `check-sat-assuming` with a list of Boolean terms. Use `get-value` and `get-model` after SAT with models enabled. |
| Scopes | `push n`, `pop n`. `reset-assertions` clears all declarations, definitions and assertions. `reset` also clears logic selection and SMT options. |
| Other commands | `echo` with a string and `exit`. EOF between commands also ends the session. |

Run the [metadata example](../examples/metadata.smt2). In a string,
two consecutive double quotes represent one embedded quote. Parentheses
and semicolons inside it are ordinary text. A version header describes
the input and leaves the supported language unchanged. The status is the
author's prediction. Changing it to `unsat` still produces `sat` here.
Metadata neither changes active assertions nor invalidates a model.

The [session exercise](10-assurance.md) covers temporary assumptions
and resets. The [command audit](commands.md) lists gaps in annotations under binders,
parameterized sorts, options, information queries, assertion lists, unsat
cores and unsat assumptions. The reader accepts a subset of command
sequences and stops on errors. String terms, quantifiers, array-valued functions
and general theory combinations remain outside this CLI.
See [the plan](../PLAN.md).

## Diagnose a failed request

```sh
printf '(assert (and true #b1))\n(check-sat)\n' | logic/build/release/bsat-smt
```

```text
<stdin>:1:19: sort: operand sorts differ
```

The diagnostic reports the input path, one-based line and byte column,
category and reason on stderr. A one-bit word cannot stand in for a
Boolean. Use an explicit comparison such as `(= #b1 #b1)`. The CLI stops
at the first error with status 1. A failed command emits no answer.
Earlier complete replies remain valid for their original queries. In
particular, a malformed input is never evidence of UNSAT. Successful
sessions return zero for both SAT and UNSAT, and extra CLI arguments
give status 2.

## Follow the implementation

1. [reader.c](../src/smt/reader.c) reads one balanced command at a time.
   Its flat array stores matching parentheses and source positions.
   A span jumps across a subtree. The array can grow without invalidating
   the saved indices of open parentheses.
2. [names.c](../src/smt/names.c) keeps bindings in creation order. A
   hash table finds the most recent matching name. Restoring a scope
   discards a suffix of the bindings and uncovers earlier names.
3. [compile.c](../src/smt/compile.c) uses an explicit traversal stack.
   An operator sees already typed children. A let first visits the
   right-hand sides, then extends the environment for the body and
   restores the earlier environment on the way out. [terms.c](../src/terms.c)
   instantiates definitions while sharing unchanged subexpressions.
4. [main.c](../src/smt/main.c) keeps a Boolean expression for the
   conjunction of active assertions. An empty session starts with true.
   A saved scope holds the previous expression and binding count.
   By default each check sends the active expression to a fresh SAT solver.
   [Counting clauses](09-benchmarks.md) stops before search.
5. [solve.c](../src/solve.c) replays a witness before returning SAT.
   Model queries extend the assignment to additional terms without
   searching again. [The tests](../tests/test_smt.py) compare a scoped
   history with fresh processes and replay printed model definitions.

The reader's buffers retain capacity for the largest command. The CLI
[reclaims temporary expressions](15-models.md) after model requests,
when retiring temporary assumptions and when popping a scope.
Distinctness can generate quadratically many comparisons, and expanding
nested functions can create many terms. Active assertions and definitions
still consume memory until their scope ends or the session resets. The
[optional reuse mode](10-assurance.md) retains compatible SAT prefixes.

## Try it

In the four-bit example, replace the last term requested with
`(let ((x #x0)) (let ((saved x)) (inc saved)))`. What does it return,
and what is the value of x in the next command?

**Answer.** The inner binding sees the local zero. Incrementing it gives
one, printed as `#b0001`. Both lexical scopes end with the expression.
The original x remains 15.

[Previous](04-validation.md) · [Contents](README.md) · [Next, keeping the carry](06-wide-words.md)
