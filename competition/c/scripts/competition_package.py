"""Create a reproducible source-only archive for the sequential competition entry."""
import argparse
import gzip
import hashlib
from pathlib import Path
import tarfile

ROOT = Path(__file__).resolve().parents[3]
C = ROOT / "competition/c"


def sources():
    yield from (ROOT / name for name in ("build.sh", "run.sh", "LICENSE"))
    yield from (C / name for name in ("VERSION", "Makefile", "THIRD_PARTY_NOTICES",
                                      "ai/walk_table.h", "tests/validate.py", "tests/competition_entry.py"))
    for pattern in ("src/*.c", "src/*.h", "include/*.h", "ai/models/*.h"):
        yield from sorted(C.glob(pattern))


def package(destination):
    files = list(sources())
    for path in files:
        if path.is_symlink() or not path.is_file() or path.resolve() != path:
            raise ValueError(f"expected regular file: {path}")
    with destination.open("xb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.USTAR_FORMAT) as archive:
            for path in files:
                entry = tarfile.TarInfo(path.relative_to(ROOT).as_posix())
                entry.mode = 0o755 if path.suffix == ".sh" else 0o644
                entry.size = path.stat().st_size
                with path.open("rb") as fp:
                    archive.addfile(entry, fp)
    return hashlib.sha256(destination.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output
    print(package(output), output)
