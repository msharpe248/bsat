"""Build and check a source package in the sequential competition image."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import tarfile
import tempfile


IMAGE = "registry.gitlab.com/sosy-lab/benchmarking/competition-scripts/user:latest"
CHECKER_HASH = "d834b649f437e091597f5347f259b9f681087f89ca0844d0cee250a1a1a0c2ee"
CHECK = """
cd "$(mktemp -d)"
tar xf -
mkdir source
tar xzf entry.tar.gz -C source
cc -O2 drat-trim.c -o checker
./source/build.sh
python3 -B source/competition/c/tests/competition_entry.py --checker ./checker --cases 500 --seed 2134
"""


def prepare(stream, package, checker):
    if sha256(checker.read_bytes()).hexdigest() != CHECKER_HASH:
        raise ValueError("expected the pinned DRAT-trim source")
    with tarfile.open(fileobj=stream, mode="w", dereference=True) as archive:
        archive.add(package, "entry.tar.gz", recursive=False)
        archive.add(checker, "drat-trim.c", recursive=False)
    stream.seek(0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("checker_source", type=Path)
    parser.add_argument("--runtime", choices=("docker", "podman"), default="docker")
    args = parser.parse_args()
    print("source", sha256(args.package.read_bytes()).hexdigest(), flush=True)
    with tempfile.TemporaryFile() as stream:
        prepare(stream, args.package, args.checker_source)
        subprocess.run([args.runtime, "pull", "--platform", "linux/amd64", IMAGE], check=True)
        image = subprocess.check_output([args.runtime, "image", "inspect", "--format",
                                         "{{.Id}}", IMAGE], text=True).strip()
        print("image", image, flush=True)
        subprocess.run([args.runtime, "run", "--rm", "-i", "--platform", "linux/amd64",
                        "--network", "none", "--entrypoint", "/bin/sh", image,
                        "-ec", CHECK], stdin=stream, check=True)
