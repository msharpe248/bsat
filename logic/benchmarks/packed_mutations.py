"""Confirm that the small arithmetic tests detect each omitted division premise."""
from pathlib import Path
import subprocess
import sys
import tempfile

from ablate import build
from holdout import require
from run import LOGIC

sys.path.insert(0, str(LOGIC / "tests"))
from test_rewrites import packed_products, padded_products

# Only compile temporary copies. Each variant is deliberately incorrect.
OMISSIONS = {
    "dividend": ("int guard = equal_bits(f, wires(f, pair->a), wires(f, sum->result), w);", "int guard = 1;"),
    "divisor": ("guard = conjunction(f, guard, equal_bits(f, wires(f, pair->b), b, w));", ""),
    "carry": ("guard = conjunction(f, guard, -wires(f, sum->carry)[w-1]);", ""),
    "high": ("for (unsigned i = w; i < 2*w; ++i) guard = conjunction(f, guard, -product[i]);", ""),
    "range": ("guard = conjunction(f, guard, sliced_less(f, r, b, w));", ""),
    "padding": ("if (k != p) continue;", ""),
}


def check(tmp):
    src = (LOGIC / "src/lower.c").read_text()
    scripts, answers = zip(*[*packed_products(), *padded_products()])
    text = "\n(reset)\n".join(scripts)
    expected = [a for group in answers for a in group]
    for label, (site, replace) in OMISSIONS.items():
        require(src.count(site) == 1, f"review {label} premise")
        exe = build(tmp, label, src.replace(site, replace))
        result = subprocess.run([exe, "--simplify"], input=text, capture_output=True, text=True,
                                timeout=30, check=True)
        actual = result.stdout.split()
        require(len(actual) == len(expected) and not result.stderr, label)
        differences = [(a, b) for a, b in zip(expected, actual) if a != b]
        require(set(differences) == {("sat", "unsat")}, f"review coverage for {label}")
        print(label, len(differences), "lost counterexamples")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
