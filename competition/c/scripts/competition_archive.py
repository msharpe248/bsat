#!/usr/bin/env python3
"""Mirror historical SAT Competition inputs into the managed Linux workspace."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
import fcntl
import hashlib
import json
import lzma
import os
from pathlib import Path
import re
import shutil
import time
from urllib.request import Request, urlopen
import zipfile

ZENODO = "https://zenodo.org/records/15125952/files/"
ZIP = "sc02to24.zip"
SIZE = 28_698_986_090
MD5 = "0a25469b06bc448e9b1601decd4e876f"
INDEX = "sc02to24-gbd-hashes-filenames.txt"
INDEX_HASH = "411b684c0201d14eab65e270a2a7ddc293a4c3ad601f5a26f562212a3279a0a1"
GBD = "https://benchmark-database.de/file/"
LISTS = {
    2025: ("https://benchmark-database.de/getinstances?query=track%3Dmain_2025&context=cnf",
           "ad88b4c7683945f6e1089dc7a5cf40c1d1ffc122d6644f8ef9b093b3b444b8a3"),
    2026: ("https://satcompetition.github.io/2026/downloads/track_main_2026.uri",
           "75253824e8e68e997a84447dd6ce9f46b92130d96057742ad552e65207c876bd"),
}
CHUNK = 128 * 1024**2
BLOCK = 1024**2


def log(*args):
    print(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), *args, flush=True)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def atomic(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def get(url, **headers):
    req = Request(url, headers={"User-Agent": "BSAT-Corpus-Fetcher/1.0", **headers})
    return urlopen(req, timeout=120)


def retry(fn, *args):
    for attempt in range(8):
        try:
            return fn(*args)
        except Exception as exc:
            if attempt == 7:
                raise
            wait = min(180, 3 * 2**attempt)
            headers = getattr(exc, "headers", None)
            if headers and headers.get("Retry-After", "").isdigit():
                wait = max(wait, int(headers["Retry-After"]))
            log("retry", fn.__name__, args[0], str(exc)[:180], "in", wait, "seconds")
            time.sleep(wait)


def source(path, url):
    if not path.exists():
        with get(url) as response:
            atomic(path, response.read())
    return path.read_bytes()


def catalog(folder):
    data = retry(source, folder/INDEX, ZENODO+INDEX+"?download=1")
    require(hashlib.sha256(data).hexdigest() == INDEX_HASH, "historical index changed")
    history = dict(line.split(maxsplit=1) for line in data.decode().splitlines())
    require(len(history) == len(set(history.values())) == 7330, "invalid historical catalog")
    tracks = {}
    for year, (url, expected) in LISTS.items():
        data = retry(source, folder/f"track_main_{year}.uri", url)
        lines = data.decode().splitlines()
        require(all(re.fullmatch(r"https?://benchmark-database\.de/file/[0-9a-f]{32}", line)
                    for line in lines), f"invalid URI in {year}")
        keys = {line.split("/")[-1] for line in lines}
        signature = hashlib.sha256("\n".join(sorted(keys)).encode()).hexdigest()
        require(len(keys) == len(lines) == 400 and signature == expected, f"changed track {year}")
        tracks[year] = keys
    return history, tracks


def archive_part(bounds, folder):
    start, stop = bounds
    path = folder/f"{start:011d}.part"
    offset = start + (path.stat().st_size if path.exists() else 0)
    require(offset <= stop, f"oversize part {path}")
    if offset == stop:
        return
    with get(ZENODO+ZIP+"?download=1", Range=f"bytes={offset}-{stop-1}") as response:
        expected = f"bytes {offset}-{stop-1}/{SIZE}"
        require(response.status == 206 and response.headers["Content-Range"] == expected,
                f"unmatched range {start}")
        with path.open("ab") as fp:
            shutil.copyfileobj(response, fp, BLOCK)
    require(path.stat().st_size == stop-start, f"short archive range {start}")


def check_zip(path, history):
    require(path.stat().st_size == SIZE, "wrong ZIP size")
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        require(len(names) == len(history) and set(names) == set(history.values()),
                "ZIP and index disagree")
    md5, sha = hashlib.md5(), hashlib.sha256()
    with path.open("rb") as fp:
        for block in iter(lambda: fp.read(4*BLOCK), b""):
            md5.update(block)
            sha.update(block)
    require(md5.hexdigest() == MD5, "Zenodo MD5 mismatch")
    return sha.hexdigest()


def archive(keep, scratch, history, verify):
    dest = keep/"archives"/ZIP
    if dest.exists() or verify:
        return check_zip(dest, history)
    folder = scratch/"chunks"
    folder.mkdir(exist_ok=True)
    parts = [(a, min(SIZE, a+CHUNK)) for a in range(0, SIZE, CHUNK)]
    with ThreadPoolExecutor(4) as pool:
        futures = [pool.submit(retry, archive_part, p, folder) for p in parts]
        for i, future in enumerate(as_completed(futures), 1):
            future.result()
            log("archive chunks", i, "/", len(parts))
    tmp = scratch/(ZIP+".assembling")
    with tmp.open("wb") as out:
        for start, _ in parts:
            with (folder/f"{start:011d}.part").open("rb") as src:
                shutil.copyfileobj(src, out, 4*BLOCK)
    digest = check_zip(tmp, history)
    tmp.replace(dest)
    for start, _ in parts:
        (folder/f"{start:011d}.part").unlink()
    log("verified", ZIP, digest)
    return digest


def check_xz(path):
    sha = hashlib.sha256()
    with path.open("rb") as fp:
        for block in iter(lambda: fp.read(BLOCK), b""):
            sha.update(block)
    header = None
    with lzma.open(path) as fp:
        for line in fp:
            if line.startswith(b"p cnf "):
                header = line.split()
                break
        require(header and len(header) >= 4, f"missing CNF header {path}")
        while fp.read(BLOCK):
            pass
    return dict(sha256=sha.hexdigest(), bytes=path.stat().st_size,
                variables=int(header[2]), clauses=int(header[3]))


def recent_case(key, year, keep, scratch, verify):
    path = keep/"archives"/str(year)/(key+".cnf.xz")
    note = path.with_suffix(".json")
    if path.exists():
        result = check_xz(path)
        metadata = json.loads(note.read_text())
        require(all(metadata[k] == v for k, v in result.items()), f"corrupt file {key}")
        return metadata
    require(not verify, f"missing file {key}")
    tmp = scratch/(key+".tmp")
    with get(GBD+key) as response:
        name = response.headers.get_filename() or ""
        require(response.status == 200 and name.startswith(key+"-"), f"unexpected GBD response {key}")
        with tmp.open("wb") as out:
            shutil.copyfileobj(response, out, BLOCK)
        require(tmp.stat().st_size == int(response.headers["Content-Length"]), f"short download {key}")
    metadata = dict(name=name, **check_xz(tmp))
    atomic(note, (json.dumps(metadata)+"\n").encode())
    tmp.replace(path)
    return metadata


def recent(keep, scratch, history, tracks, verify):
    seen, tasks = set(history), {}
    for year, keys in tracks.items():
        (keep/"archives"/str(year)).mkdir(exist_ok=True)
        for key in sorted(keys - seen):
            tasks[key] = year
        seen.update(keys)
    results, errors = {}, []
    with ThreadPoolExecutor(4) as pool:
        futures = {pool.submit(retry, recent_case, key, year, keep, scratch, verify): key
                   for key, year in tasks.items()}
        for i, future in enumerate(as_completed(futures), 1):
            key = futures[future]
            try:
                results[key] = future.result()
            except Exception as exc:
                log("failed", key, exc)
                errors.append(key)
            if i % 10 == 0 or i == len(tasks):
                log("recent", len(results), "/", len(tasks), "failed", len(errors))
    require(not errors, f"missing {len(errors)} recent files")
    return results


def entries(history, tracks, results):
    keys = set(history).union(*tracks.values())
    for key in sorted(keys):
        years = [y for y, ids in tracks.items() if key in ids]
        row = dict(gbd=key, main_tracks=years)
        if key in history:
            row.update(path="archives/"+ZIP, member=history[key], split="historical")
        else:
            year = years[0]
            row.update(path=f"archives/{year}/{key}.cnf.xz", **results[key],
                       split="development" if year == 2025 else "reserved")
        yield row


@contextmanager
def workspace(root):
    root = root.resolve()
    require((root/"keep/.bsat-ai").is_file(), "use the managed BSAT workspace")
    for name in ("keep", "scratch", "keep/competition", "scratch/competition"):
        require(not (root/name).is_symlink(), f"symlink at {name}")
    keep = root/"keep/competition"
    scratch = root/"scratch/competition"
    with (root/"keep/job.lock").open("a") as job:
        fcntl.flock(job, fcntl.LOCK_SH | fcntl.LOCK_NB)
        keep.mkdir(exist_ok=True)
        with (keep/"mirror.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            for folder in (scratch, keep/"archives", keep/"sources"):
                folder.mkdir(parents=True, exist_ok=True)
            yield keep, scratch


def run(root, verify):
    with workspace(root) as (keep, scratch):
        history, tracks = catalog(keep/"sources")
        log("catalog", len(history), "historical", len(tracks[2025]-history.keys()),
            "development", len(tracks[2026]-history.keys()-tracks[2025]), "reserved")
        with ThreadPoolExecutor(2) as pool:
            old = pool.submit(archive, keep, scratch, history, verify)
            new = pool.submit(recent, keep, scratch, history, tracks, verify)
            results = new.result()
            digest = old.result()
        rows = list(entries(history, tracks, results))
        require(len(rows) == 7908, "unexpected catalog size")
        data = "".join(json.dumps(r, sort_keys=True)+"\n" for r in rows).encode()
        sums = f"{digest}  archives/{ZIP}\n{hashlib.sha256(data).hexdigest()}  manifest.jsonl\n".encode()
        for name, body in (("manifest.jsonl", data), ("SHA256SUMS", sums)):
            path = keep/name
            if verify or path.exists():
                require(path.read_bytes() == body, f"mismatch in {name}")
            else:
                atomic(path, body)
        log("complete", len(rows), "IDs, compressed bytes", SIZE+sum(r["bytes"] for r in results.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    run(args.root, args.verify)
