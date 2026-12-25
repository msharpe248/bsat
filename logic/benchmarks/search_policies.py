"""Record the first SAT handle requested on each retired Linux input."""
import argparse
from collections import Counter
from pathlib import Path
import platform
import tempfile

from fetch import digest
from holdout import MANIFEST, inputs, require
from holdout_run import CORES, parallel, save
from mask_profile import compile_probe
from run import LOGIC, MEMORY, classify, source_digest
import timed


def instrument(folder):
    # Stop before submission. A decision without a handle is also evidence.
    src = (LOGIC / "src/solve.c").read_text()
    site = "solver = bsat_create(BSAT_ABI_VERSION, flags);"
    require(src.count(site) == 1, "backend creation changed")
    src = src.replace(site, r'printf("flags %u\n", (unsigned)flags); exit(0);')
    return compile_probe(folder, "#include <stdio.h>\n#include <stdlib.h>\n" + src)


def measure(output):
    require(not output.exists(), "choose a new output")
    timed.setup(False)
    with tempfile.TemporaryDirectory() as folder:
        probe = instrument(Path(folder))
        header = dict(host=platform.node().split(".")[0], manifest=digest(MANIFEST),
                      runner=digest(Path(__file__)), sources=source_digest(), probe=digest(probe),
                      cores=CORES, wall_s=10, address_space=MEMORY)

        def inspect(i, pair):
            case, path = pair
            metrics, out, err, late = timed.linux([probe, "--simplify", path], header["wall_s"])
            if late or metrics["exit"]:
                value = classify(metrics["exit"], out, err, late, case["expected"])
                require(value in ("timeout", "resource"), (case["path"], metrics, err[:120]))
            else:
                require(not err, (case["path"], metrics, err[:120]))
                if out.startswith(b"flags "):
                    value = int(out[6:])
                else:
                    require(out in (case["expected"].encode(), b"unknown"), (case["path"], out[:120]))
                    value = out.decode()
            return case["sha256"], value

        rows = dict(parallel(list(inputs()), inspect))
        save(output, header, rows=rows)
        print(header["host"], Counter(rows.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    measure(parser.parse_args().output)
