"""Count the clauses needed for two small ground theory families."""
import argparse
from pathlib import Path
import subprocess


def stores(count):
    text = ["(set-logic QF_ABV)", "(define-sort B () (_ BitVec 8))",
            "(declare-const a0 (Array B B))", "(declare-const j B)"]
    for k in range(count):
        text += [f"(declare-const i{k} B)",
                 f"(define-const a{k+1} (Array B B) (store a{k} i{k} (_ bv{k} 8)))"]
    text += [f"(assert (= (select a{count} j) #x00))", "(check-sat)"]
    return "\n".join(text)


def calls(count):
    text = ["(set-logic QF_UFBV)", "(define-sort B () (_ BitVec 8))",
            "(declare-fun f (B) B)", "(declare-const y B)"]
    for k in range(count):
        text += [f"(declare-const x{k} B)", f"(assert (= x{k} y))",
                 f"(assert (= (f x{k}) #x00))"]
    return "\n".join([*text, "(check-sat)"])


def sizes(program):
    for make, count in [(stores, 8), (stores, 16), (calls, 16), (calls, 32)]:
        text = make(count)
        p = subprocess.run([program, "--cnf-stats"], text=True, input=text,
                           capture_output=True, check=True, timeout=30)
        label, variables, name, clauses = p.stdout.split()
        if label != "variables" or name != "clauses" or p.stderr:
            raise ValueError(p)
        yield make.__name__, count, int(variables), int(clauses)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    for row in sizes(parser.parse_args().program.resolve()):
        print(*row)
