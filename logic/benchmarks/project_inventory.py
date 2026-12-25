"""Count archive paths by project without reading any benchmark formulas."""
import argparse
from collections import Counter
import json
import subprocess
import tarfile

from holdout import ARCHIVE, archive_hash, require
from holdout4 import header, retired

# Unlisted directories are outside the positive selection for this evaluation.
REASONS = {
    "20220315-ecrw": "unknown-status",
    "20221012-MCMPC": "related-MCM",
    "20230321-UltimateAutomizerSvcomp2023": "related-Ultimate",
    "dwp_formulas": "utility-subset",
    "stp_samples": "shared-submitter",
    "tacas07": "source-exclusion",
    "stp": "path-or-size-exclusion",
}


def inventory():
    require(archive_hash(False) == header()["archive_sha256"], "unexpected archive")
    prior = Counter(r["path"].split("/")[2] for r in retired())
    groups = Counter()
    with subprocess.Popen(["zstd", "-qdc", ARCHIVE], stdout=subprocess.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdout, mode="r|", bufsize=131072) as archive:
            for entry in archive:
                parts = entry.name.split("/")
                if (entry.isfile() and len(parts) >= 4 and parts[:2] == ["non-incremental", "QF_BV"]
                        and entry.name.endswith(".smt2")):
                    groups[parts[2]] += 1
        proc.stdout.read()
        require(proc.wait() == 0, "zstd failed")
    require(prior.keys() <= groups.keys(), "missing earlier group")
    return {name: dict(files=count, previous=prior[name],
                       disposition="retired" if prior[name] else REASONS.get(name, "outside-selection"))
            for name, count in sorted(groups.items())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    print(json.dumps(inventory(), indent=2))
