"""Smoke-test the command inventory from SMT-LIB 2.7 figure 3.7."""
from pathlib import Path
import re

LOGIC = Path(__file__).parents[1]
# A representative form for each command outside the native subset.
MISSING = [
    "(declare-datatype Color ((red) (blue)))",
    "(declare-datatypes ((Color 0)) (((red) (blue))))",
    "(declare-sort-parameter U)",
    "(define-fun-rec id ((x Bool)) Bool x)",
    "(define-funs-rec ((id ((x Bool)) Bool)) (x))",
    "(get-proof)",
]


def check(run):
    script = (LOGIC / "examples/command-inventory.smt2").read_text()
    accepted = set(re.findall(r"^\(([a-z-]+)", script, re.MULTILINE))
    rejected = {command[1:].split()[0].rstrip(")") for command in MISSING}
    assert len(accepted) == 26 and len(rejected) == 6 and accepted.isdisjoint(rejected)
    audit = (LOGIC / "docs/commands.md").read_text().split("## Explicit gaps")[0]
    assert accepted == set(re.findall(r"^\| `([a-z-]+)` \|", audit, re.MULTILINE))
    run(script, output="""true
(:assertion-stack-levels 1)
sat
((held true))
((x false) (y true))
(
  (define-fun x () Bool false)
  (define-fun y () Bool true))
((! (invert copy) :named held))
unsat
(held)
(x)
sat
"done"
""")
    for command in MISSING:
        run(command, output="", error="unknown command")
