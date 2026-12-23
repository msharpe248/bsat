"""Exercise the actual solver against all independently enumerated inputs."""
import subprocess
import sys

from compare import MIXED, require
from mixed import fingerprint, generate


def main(program):
    cases = list(generate())
    require(fingerprint(cases) == MIXED, "input drift")
    script = "(reset)\n".join(p.text.removesuffix("(exit)\n") for p in cases)
    for flags in ([], ["--incremental", "--simplify"]):
        result = subprocess.run([program, *flags], input=script, text=True, capture_output=True,
                                check=True, timeout=60)
        lines = iter(result.stdout.splitlines())
        for case in cases:
            reply = next(lines, "")
            if case.expected == "sat":
                reply += "\n" + next(lines, "")
            require(case.accepts(reply), (case.name, reply))
        require(next(lines, None) is None and not result.stderr, "unexpected extra output")
    print("PASS: 128 checked models and 128 exhaustive UNSAT cases in both modes")


if __name__ == "__main__":
    main(sys.argv[1])
