"""Prepare the pinned development inputs. Network access is opt-in."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
CACHE = HERE.parent / "build" / "bench"
MANIFEST = HERE / "qfbv-dev-1.json"
REFERENCES = HERE / "linux-x86_64.json"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def obtain(path, url, checksum, download):
    if not path.exists() and download:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent) as tmp:
            subprocess.run(["curl", "-fsSL", "--retry", "2", "--max-time", "120",
                            "-o", tmp.name, url], check=True)
            data = Path(tmp.name).read_bytes()
            if hashlib.sha256(data).hexdigest() != checksum:
                raise ValueError(f"download checksum mismatch for {url}")
            path.write_bytes(data)
    if digest(path) != checksum:
        raise ValueError(f"checksum mismatch for {path}")


def cases(download=False):
    spec = json.loads(MANIFEST.read_text())
    root = f"https://raw.githubusercontent.com/{spec['repository']}/{spec['revision']}"
    seen = set()
    for case in spec["cases"]:
        name = Path(case["path"]).name
        if name in seen or not name.endswith(".smt2") or case["commands"]["check-sat"] != 1:
            raise ValueError(f"expected unique, single-query cases, got {name}")
        seen.add(name)
        path = CACHE / "cases" / name
        obtain(path, root + "/" + case["path"], case["sha256"], download)
        if path.stat().st_size != case["bytes"] or case["expected"] not in ("sat", "unsat"):
            raise ValueError(f"invalid manifest entry for {name}")
        yield case, path


def references(download=False):
    binaries = {}
    for name, asset in json.loads(REFERENCES.read_text()).items():
        exe = CACHE / "bin" / name
        if download:
            archive = CACHE / (name + ".zip")
            obtain(archive, asset["url"], asset["sha256"], True)
            with zipfile.ZipFile(archive) as package:
                data = package.read(asset["member"])
            if hashlib.sha256(data).hexdigest() != asset["binary_sha256"]:
                raise ValueError(f"bad executable in {archive}")
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_bytes(data)
            exe.chmod(0o755)
        if digest(exe) != asset["binary_sha256"]:
            raise ValueError(f"checksum mismatch for {exe}")
        binaries[name] = exe
    return binaries


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="fetch missing files with curl")
    parser.add_argument("--references", action="store_true", help="include Linux x86-64 tools")
    args = parser.parse_args()
    print(f"Verified {len(list(cases(args.download)))} inputs")
    if args.references:
        print("Verified", ", ".join(references(args.download)))
