"""Check strict ordering against the unmodified and prepared regression inputs."""
from collections import Counter
import hashlib
import subprocess

import external
from fetch import digest
from holdout import require
from holdout_run import SOLVER
from order_pair import PROTOCOLS
from release import FIFTH, files, sample
from timed_models import prepare


def compare(script, flags, name):
    def run(*options):
        p = subprocess.run([SOLVER, "--simplify", *flags, *options], input=script,
                           timeout=30, capture_output=True)
        return p.returncode, p.stdout, p.stderr

    default = run()
    strict = run("--strict-order")
    require(strict == default, (name, default[2][:160], strict[2][:160]))
    return strict


def tracked():
    counts = Counter()
    for protocol in PROTOCOLS.values():
        flags = ["--expand-let-names"] if protocol == FIFTH else []
        for case in files(protocol):
            path = sample(protocol).ROOT / (case["sha256"] + ".smt2")
            require(digest(path) == case["sha256"], path)
            script = prepare(path.read_bytes(), case["expected"])[0]
            require(hashlib.sha256(script).hexdigest() == case["query"], path)
            status, reply, log = compare(script, flags, path.name)
            require(status == 0 and not log and reply.startswith(case["expected"].encode() + b"\n"), path)
            counts[case["expected"]] += 1
    print("Tracked replies", dict(counts))


def external_sizes():
    counts = Counter()
    for case, path in external.inputs():
        status, reply, log = compare(path.read_bytes(), ["--cnf-stats"], path.name)
        if status == 0:
            require(not log and reply.startswith(b"variables "), case["path"])
            counts["sizes"] += 1
        else:
            require(status == 1 and log and reply.startswith(b'(error "'), case["path"])
            counts["errors"] += 1
    print("External replies", dict(counts))


if __name__ == "__main__":
    tracked()
    external_sizes()
