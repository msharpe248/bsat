"""Prepare the frozen, single-query QF_BV regression sample from source archives."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import tarfile

from fetch import CACHE, HERE, digest, obtain

ROOT = CACHE / "external"
MANIFEST = HERE / "external-1.json"
PROJECTS = {
    "cvc5": dict(url="https://codeload.github.com/cvc5/cvc5/tar.gz/b86f0e920d1439848fee0f579096da201b665ab2",
                 sha256="d02221f666ab5b2f0cbf0ba6274d3dbbdb9cc5eb04821021184854f6669a8a18",
                 license="modified BSD, see COPYING", sat=40, unsat=120),
    "bitwuzla": dict(url="https://codeload.github.com/bitwuzla/bitwuzla/tar.gz/refs/tags/0.11.1",
                     sha256="592d0b33ac73f817df6a394b00d3483a2d3424f86527dc0caed5b7f5c23578fb",
                     license="MIT, see COPYING", sat=150, unsat=202),
}


def select(download):
    seen = set()
    for project, config in PROJECTS.items():
        path = CACHE / (project + ".tar.gz")
        obtain(path, config["url"], config["sha256"], download)
        pool = []
        with tarfile.open(path) as archive:
            for entry in archive:
                name = entry.name.partition("/")[2]
                if not (entry.isfile() and name.endswith(".smt2") and entry.size <= 160000
                        and name.startswith(("test/regress/solver/bv/", "test/regress/rewrite/bv/",
                                             "test/regress/preprocess/bv/", "test/regress/cli/"))):
                    continue
                if re.search(r"/factor[0-9]|crypt|cipher|sha[0-9]|md5|aes", name, re.I):
                    continue
                body = archive.extractfile(entry).read()
                text = body.decode("utf-8")
                if "(set-logic QF_BV)" not in text or text.count("(check-sat)") != 1:
                    continue
                if re.search(r"\((?:get-|set-option|push|pop|reset|check-sat-assuming|echo|include)", text):
                    continue
                labels = set(re.findall(r"\(set-info :status (sat|unsat)\)", text))
                labels.update(re.findall(r";\s*EXPECT:\s*(sat|unsat)\b", text))
                if len(labels) != 1:
                    continue
                identity = re.sub(r"\s+", "", re.sub(r";[^\n]*|\(set-info[^)]*\)", "", text))
                if identity in seen:
                    continue
                seen.add(identity)
                pool.append((hashlib.sha256(body).hexdigest(), name, labels.pop(), body))
        for label in ("sat", "unsat"):
            group = sorted(r for r in pool if r[2] == label)
            if len(group) < config[label]:
                raise ValueError((project, label, len(group)))
            for checksum, name, status, body in group[:config[label]]:
                yield dict(project=project, path=name, expected=status, sha256=checksum), body


def inputs():
    spec = json.loads(MANIFEST.read_text())
    if spec["projects"] != PROJECTS:
        raise ValueError("archive pins changed")
    for case in spec["files"]:
        path = ROOT / (case["sha256"] + ".smt2")
        if digest(path) != case["sha256"]:
            raise ValueError(case["path"])
        yield case, path


def prepare(download):
    ROOT.mkdir(parents=True, exist_ok=True)
    rows = []
    for case, data in select(download):
        rows.append(case)
        (ROOT / (case["sha256"] + ".smt2")).write_bytes(data)
    spec = dict(projects=PROJECTS, files=rows)
    if json.loads(MANIFEST.read_text()) != spec:
        raise ValueError("frozen selection changed")
    print(Counter((c["project"], c["expected"]) for c, _ in inputs()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    prepare(parser.parse_args().download)
