"""Check profile selection on both pinned packs and verify new proofs."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from types import SimpleNamespace

from compiler_build import unpack
from general_eval import trial
from study import archive_cases, BASE, WIDE, digest


def routes(root, solver, checker):
    config = SimpleNamespace(solver=solver, checker=checker, seconds=6)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"anonymous.cnf"
        for pack, pin in (("baseline", BASE), ("wide", WIDE)):
            for i, case in enumerate(archive_cases(root, pack, pin)):
                unpack(root/pack, case, path)
                output = subprocess.check_output(
                    [solver, "--profile", "specialists", "--features", "--stats",
                     "--show-profile", path], text=True, timeout=30)
                choice, = [line.split()[-1] for line in output.splitlines()
                           if line.startswith("c route ")]
                if choice != "pair-resolution":
                    continue
                fingerprints = set()
                for mode in ("specialists", choice):
                    run = trial(config, path, 863, mode)
                    text = path.with_suffix(".out").read_text()
                    if run["status"] != 20 or not re.search(r"^c Conflicts +: 0$", text, re.M):
                        raise ValueError((pack, i, mode, run))
                    if mode == "specialists" and "c route pair-resolution\n" not in text:
                        raise ValueError(("route changed during solve", pack, i))
                    count = int(re.search(r"^c Pair resolvents +: (\d+)$", text, re.M)[1])
                    fingerprints.add((count, digest(path.with_suffix(".drat"))))
                if len(fingerprints) != 1 or not count:
                    raise ValueError(("proof mismatch", pack, i))
                yield dict(pack=pack, index=i, resolvents=count, proof=fingerprints.pop()[1])


if __name__ == "__main__":
    rows = list(routes(*map(Path, sys.argv[1:])))
    if [(r["pack"], r["index"]) for r in rows] != [
            ("baseline", 43), ("baseline", 44), ("baseline", 47), ("wide", 12), ("wide", 13)]:
        raise ValueError(("unexpected selections", rows))
    print(json.dumps(rows, indent=2))
