"""Reproduce the family-balanced sample from the 2025 SMT-LIB QF_BV release."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

from fetch import CACHE, HERE, cases, digest
from mixed import generate

ARCHIVE = CACHE / "qfbv-2025.tar.zst"
ROOT = CACHE / "holdout-1"
MANIFEST = HERE / "holdout-1.json"
URL = "https://zenodo.org/records/16740866/files/QF_BV.tar.zst?download=1"
SIZE = 1732883333
MD5 = "9bb268ced812a004edfd9876aea025bb"
SEED = "bsat-qfbv-holdout-1"
PER_STATUS = 512
MAX_BYTES = 1024**2
# Positive selection by project. Related vintages share a single quota.
PROJECTS = {
    "Goel-hwbench": "Averroes",
    "Wolf-fmbench": "fmbench",
    "UltimateAutomizer": "Ultimate",
    "Heizmann-Ultimate": "Ultimate",
    "CPAchecker": "CPAchecker",
    "p4dfa-XiaoqiChen": "P4DFA",
    "kratos_systemC_swmc": "Kratos",
    "BMC_WMM": "BMC-WMM",
    "bmc-bv": "BMC",
    "pipe": "pipe",
    "uclid": "UCLID",
    "uclid_contrib_smtcomp09": "UCLID",
    "wienand-cav2008": "Wienand",
    "float": "float",
    "fft": "FFT",
    "mcm": "MCM",
    "MCMPC": "MCM",
    "gulwani-pldi08": "Gulwani",
    "bruttomesso": "Bruttomesso",
    "bv-term-small-rw-Noetzli": "Noetzli",
    "Hansen-Check": "Hansen",
    "oisc-gurtner": "OISC",
    "grsbits-truby": "GRS",
    "pspace": "PSPACE",
    "BuchwaldFried": "Buchwald",
    "calypto": "Calypto",
    "rubik": "Rubik",
    "asp": "ASP",
    "brummayerbiere": "Brummayer",
    "brummayerbiere2": "Brummayer",
    "brummayerbiere3": "Brummayer",
    "brummayerbiere4": "Brummayer",
    "VS3": "VS3",
    "check2": "Hansen",
    "uum": "UUM",
    "log-slicing": "log-slicing",
    "RWS": "RWS",
    "tacas07": "TACAS07",
    "Weber": "Weber",
}
EXCLUDE = re.compile(r"crypt|cipher|factor|sha[-_]?\d|md5|aes|rsa|ecc|keccak|hash|chacha|"
                     r"attack|exploit|password|vuln|malware|crack|overflow[-_]exploit", re.I)
TOKEN = re.compile(rb';[^\r\n]*|[|][^|]*[|]|"(?:""|[^"])*"|[()]|[^\s();|"]+')
SKIP = {b"set-info", b"set-logic", b"set-option", b"exit", b"check-sat", b"get-value"}
BUILTINS = set(b"""( ) _ Bool BitVec true false declare-fun declare-const define-fun define-const
define-sort let assert ite = distinct not and or xor => concat extract repeat zero_extend
sign_extend rotate_left rotate_right ! as bvnot bvneg bvand bvor bvxor bvnand bvnor bvxnor
bvcomp bvadd bvsub bvmul bvudiv bvurem bvsdiv bvsrem bvsmod bvshl bvlshr bvashr bvult
bvule bvugt bvuge bvslt bvsle bvsgt bvsge bvnego bvuaddo bvsaddo bvumulo bvsmulo
bvusubo bvssubo bvsdivo bvredand bvredor bvredxor bvite""".split())


def require(ok, message):
    if not ok:
        raise ValueError(message)


def identity(data):
    """A conservative screen for overlap, not a semantic equivalence check."""
    tokens = (t for t in TOKEN.findall(data) if not t.startswith(b";"))
    names, normalized = {}, []
    depth = skip = 0
    for token in tokens:
        if not depth:
            require(token == b"(", "expected a command")
            command = next(tokens, None)
            require(command, "missing command")
            depth, skip = 1, command in SKIP
            if not skip:
                normalized.extend([token, command])
            continue
        depth += (token == b"(") - (token == b")")
        if skip:
            continue
        if (token not in BUILTINS and not token.startswith((b"#", b":"))
                and not (token.startswith(b"bv") and token[2:].isdigit())
                and not token.isdigit()):
            key = token.strip(b"|")
            if key not in names:
                names[key] = b"@" + str(len(names)).encode()
            token = names[key]
        normalized.append(token)
    # An empty assertion set is a valid SAT query.
    require(not depth, "unbalanced commands")
    return hashlib.sha256(b" ".join(normalized)).hexdigest()


def archive_hash(download):
    if download and not ARCHIVE.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        part = ARCHIVE.with_suffix(".part")
        subprocess.run(["curl", "-fsSL", "--retry", "2", "--max-time", "3600", "-C", "-",
                        URL, "-o", part], check=True)
        require(part.stat().st_size == SIZE, "incomplete archive")
        part.replace(ARCHIVE)
    require(ARCHIVE.stat().st_size == SIZE, "archive size")
    md5, sha = hashlib.md5(), hashlib.sha256()
    with ARCHIVE.open("rb") as stream:
        for chunk in iter(lambda: stream.read(2**20), b""):
            md5.update(chunk)
            sha.update(chunk)
    require(md5.hexdigest() == MD5, "Zenodo archive checksum")
    return sha.hexdigest()


def family(name):
    parts = name.split("/")
    if len(parts) < 4 or parts[:2] != ["non-incremental", "QF_BV"] or EXCLUDE.search(name):
        return None
    project = re.sub(r"^\d{4,8}-", "", parts[2])
    for prefix in ("UltimateAutomizer", "Heizmann-Ultimate", "CPAchecker", "bmc-bv"):
        if project.startswith(prefix):
            return PROJECTS[prefix]
    return PROJECTS.get(project)


def records():
    # Stream members, never extract paths supplied by the tarball.
    with subprocess.Popen(["zstd", "-qdc", ARCHIVE], stdout=subprocess.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdout, mode="r|", bufsize=131072) as archive:
            for entry in archive:
                if entry.isfile() and entry.name.endswith(".smt2") and entry.size <= MAX_BYTES:
                    group = family(entry.name)
                    if group:
                        yield group, entry.name, archive.extractfile(entry).read()
        proc.stdout.read()
        require(proc.wait() == 0, "zstd failed")


def dev_set():
    from external import inputs
    previous = list(cases()) + list(inputs())
    seen = {identity(p.read_bytes()) for _, p in previous}
    seen.update(identity(p.text.encode()) for p in generate())
    return seen, {Path(item["path"]).name.casefold() for item, _ in previous}


def rank(value):
    return hashlib.sha256((SEED + "/" + value).encode()).hexdigest()


def choose(pool):
    """Take one per family in each round, independently for each status."""
    selected = []
    for status in ("sat", "unsat"):
        groups = defaultdict(list)
        for row in pool:
            if row["expected"] == status:
                groups[row["family"]].append(row)
        for group in groups.values():
            group.sort(key=lambda r: rank(r["sha256"]), reverse=True)
        order = sorted(groups, key=lambda k: rank(status + "/" + k))
        for _ in range(PER_STATUS):
            require(order, f"too few {status} cases")
            key = order.pop(0)
            selected.append(groups[key].pop())
            if groups[key]:
                order.append(key)
    return sorted(selected, key=lambda r: rank("order/" + r["sha256"]))


def select(staging=None):
    seen, old_names = dev_set()
    pool, skipped = [], Counter()
    for group, name, data in records():
        if Path(name).name.casefold() in old_names:
            skipped["basename"] += 1
            continue
        labels = re.findall(rb"\(set-info\s+:status\s+(\w+)\s*\)", data)
        if (labels not in ([b"sat"], [b"unsat"]) or data.count(b"(check-sat)") != 1 or
                b"(set-logic QF_BV)" not in data or
                re.search(rb"\(\s*(?:get-|set-option|push|pop|reset|check-sat-assuming|echo|include)", data)):
            skipped["format"] += 1
            continue
        source = re.search(rb'\(set-info\s+:source\s+(\|[^|]*\||"(?:""|[^"])*")', data)
        if source and EXCLUDE.search(source[1].decode(errors="replace")):
            skipped["source"] += 1
            continue
        key = identity(data)
        if key in seen:
            skipped["overlap"] += 1
            continue
        seen.add(key)
        license_match = re.search(rb'\(set-info\s+:license\s+"([^"]*)"', data)
        license_id = license_match[1].decode() if license_match else "unspecified"
        sha = hashlib.sha256(data).hexdigest()
        if staging:
            (staging / sha).write_bytes(data)
        pool.append(dict(path=name, family=group, expected=labels[0].decode(), bytes=len(data),
                         license=license_id, sha256=sha, normalized=key))
    print("Eligible", Counter((r["family"], r["expected"]) for r in pool), "Skipped", skipped)
    return choose(pool)


def validate(spec):
    require(spec["url"] == URL and spec["seed"] == SEED and spec["md5"] == MD5
            and spec["logic"] == "QF_BV", "changed sampling protocol")
    files = spec["files"]
    require(Counter(r["expected"] for r in files) == {"sat": PER_STATUS, "unsat": PER_STATUS},
            "label counts")
    for field in ("sha256", "normalized", "path"):
        require(len({r[field] for r in files}) == len(files), "duplicate " + field)
    for r in files:
        require(r["family"] and family(r["path"]) == r["family"] and 0 < r["bytes"] <= MAX_BYTES
                and r["path"].endswith(".smt2") and r["license"]
                and all(re.fullmatch("[0-9a-f]{64}", r[f]) for f in ("sha256", "normalized")), r["path"])
    return files


def inputs():
    for item in validate(json.loads(MANIFEST.read_text())):
        path = ROOT / (item["sha256"] + ".smt2")
        require(digest(path) == item["sha256"] and path.stat().st_size == item["bytes"], item["path"])
        yield item, path


def reselect(rows):
    """Audit in a single archive pass, retaining only the selected files."""
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        staging = Path(tmp)
        selected = select(staging)
        require(rows is None or selected == rows, "selection changed")
        ROOT.mkdir(exist_ok=True)
        for item in selected:
            key = item["sha256"]
            (staging / key).replace(ROOT / (key + ".smt2"))
        return selected


def prepare(download=False, audit=False):
    spec = json.loads(MANIFEST.read_text())
    rows = validate(spec)
    require(archive_hash(download) == spec["archive_sha256"], "archive changed")
    if audit:
        reselect(rows)
        return
    wanted = {r["path"]: r for r in rows}
    ROOT.mkdir(exist_ok=True, parents=True)
    for _, name, data in records():
        if name in wanted:
            item = wanted.pop(name)
            require(hashlib.sha256(data).hexdigest() == item["sha256"], name)
            (ROOT / (item["sha256"] + ".smt2")).write_bytes(data)
    require(not wanted, "incomplete extraction")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--audit", action="store_true", help="also reselect with cached development sets")
    args = parser.parse_args()
    prepare(args.download, args.audit)
    print(Counter(r["family"] for r, _ in inputs()))
