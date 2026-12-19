"""Build disjoint development inputs for packing, school scheduling and planted SAT."""
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from hashlib import sha256
import json
import lzma
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

PIN = "fe6545dfd418e90da4389809b047bbaf88f370492424dc2fb05f7c29cbe246aa"
SCHOOL_REV = "4a1f5c1a17e4944afaca90d7ec77e4a78f0957af"


def blocks(root, out, excluded):
    raw = (root/"manifest.jsonl").read_bytes()
    if sha256(raw).hexdigest() != PIN:
        raise ValueError("archive mismatch")
    omit = {c["gbd"] for c in json.loads(excluded.read_text())}
    out.mkdir(parents=True, exist_ok=True)
    with ZipFile(root/"archives/sc02to24.zip") as archive:
        for r in map(json.loads, raw.splitlines()):
            name = r.get("member", "")
            if (Path(name).name == name and name.startswith("blockpuzzle_") and not r["main_tracks"] and
                    r["gbd"] not in omit and "-sc2017" not in name):
                (out/name).write_bytes(archive.read(name))


def make(root, out):
    from backbone_data import generate
    from corpus import dimacs
    if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip() != SCHOOL_REV:
        raise ValueError("wrong schooltt revision")
    cases = []

    def add(family, path, data=None):
        if data is not None:
            path.write_bytes(lzma.compress(data, preset=1))
        cases.append(dict(family=family, name=path.name, sha256=sha256(path.read_bytes()).hexdigest()))

    for path in sorted(out.glob("blockpuzzle_*.cnf.xz")):
        add("packing", path)
    if len(cases) != 13:
        raise ValueError("missing historical inputs")

    def school(i):
        seed = 731+i
        if i < 20:
            args = ["5", str(3+i%4), str(8+i%2), "2", "4", "5", "10", "0.1", "0.2", str(seed)]
        else:
            args = ["5", str(5+i%2), str(6+i%3//2), "2", "3", "2", "4", "0.1", "2.2", str(seed)]
        path = out/("schooltt-"+"-".join(args)+".cnf.xz")
        # The generator reads generate/subjects-*.txt relative to its cwd.
        student = subprocess.check_output([root/"generator", *args], cwd=root/"src", timeout=10)
        if b"#Classes\n#Days" in student:
            raise ValueError("missing school subjects")
        with TemporaryDirectory() as folder:
            tmp, cnf = Path(folder)/"input.school", Path(folder)/"school.cnf"
            tmp.write_bytes(student)
            subprocess.run([root/"timetabler", tmp, cnf], check=True, stdout=subprocess.DEVNULL, timeout=180)
            path.write_bytes(lzma.compress(cnf.read_bytes(), preset=1))
        return path

    with ThreadPoolExecutor(6) as pool:
        for path in pool.map(school, range(38)):
            add("school", path)
    for i in range(21):
        n = (3000, 4500, 6000, 7500)[i % 4]
        add("planted", out/f"planted-{n}-{60100+i}.cnf.xz",
            dimacs(n, generate("planted", 60100+i, n)).encode())
    path = out/"manifest.json"
    path.write_text(json.dumps(cases, indent=2)+"\n")
    print(len(cases), sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    if sys.argv[1] == "blocks":
        blocks(Path("keep/competition"), Path("scratch/focus"), Path("scratch/previous.json"))
    else:
        make(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
