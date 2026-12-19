"""Build size-stratified historical and disjoint 2026 packs from the pinned mirror."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

PIN = "fe6545dfd418e90da4389809b047bbaf88f370492424dc2fb05f7c29cbe246aa"
FAMILIES = """battleship blockpuzzle clqcolor driverlog fclqcolor ferry frb grid
gripper j30 mchess mrpp pcmax php rook rovers rphp rubikcube satellite
SC23_Timetable Schur sokoban tseitingrid VanDerWaerden""".split()
FINAL = re.compile(r"^(lightsout|schooltt|vdw|mexam|exam|mulsol|adv_gc|clqcl|"
                   r"BubbleVsPancakeSort|sembuster|php_sudoku|GreenTao|latin|"
                   r"QuasiGroup|clique|baseballcover|miles|fpsol|"
                   r"(?:n\d+p.*|Large-result_.*|Medium-result_.*|ER_.*|WS_.*)\.af_)", re.I)


def historical(rows, archive, fresh=False, wide=False):
    for family in FAMILIES:
        if (fresh or wide) and family == "blockpuzzle":  # The packing study already used these cases.
            continue
        pool = sorted((archive.getinfo(r["member"]).file_size, r["gbd"], r["member"])
                      for r in rows if r["split"] == "historical" and not r["main_tracks"]
                      and r["member"].lower().startswith(family.lower())
                      and archive.getinfo(r["member"]).file_size <= 2**21)
        if len(pool) < 6:
            raise ValueError(family)
        count = 6
        if fresh or wide:
            original = {pool[(2*i+1)*len(pool)//12][1] for i in range(6)}
            pool = [row for row in pool if row[1] not in original]
            count = 3
            if len(pool) < count:
                raise ValueError(family)
        if wide:
            prior = {pool[(2*i+1)*len(pool)//6][1] for i in range(3)}
            pool = [row for row in pool if row[1] not in prior]
            count = 2
            if len(pool) < count:
                continue
        for i in range(count):
            size, gbd, name = pool[(2*i+1)*len(pool)//(2*count)]
            yield family, gbd, name, archive.read(name)


def reserved(rows, root):
    cases = [r for r in rows if r["split"] == "reserved"]
    if len(cases) != 278:
        raise ValueError("unexpected holdout")
    for r in cases:
        name = r["name"][33:]
        match = FINAL.match(name)
        if match and r["bytes"] <= 2**23 and r["variables"] <= 10**6 and r["clauses"] <= 2*10**6:
            data = (root/r["path"]).read_bytes()
            if sha256(data).hexdigest() != r["sha256"]:
                raise ValueError(name)
            family = match[0].lower()
            yield "argumentation" if ".af_" in family else family, r["gbd"], name, data


def build(root, out, split):
    raw = (root/"manifest.jsonl").read_bytes()
    if sha256(raw).hexdigest() != PIN or split not in ("baseline", "final", "fresh", "wide"):
        raise ValueError("wrong archive or pack")
    rows = list(map(json.loads, raw.splitlines()))
    out = out/split
    out.mkdir(parents=True, exist_ok=True)
    cases = []
    with ZipFile(root/"archives/sc02to24.zip") as archive:
        stream = reserved(rows, root) if split == "final" else historical(rows, archive, split == "fresh", split == "wide")
        for family, gbd, name, data in stream:
            (out/(gbd+".cnf.xz")).write_bytes(data)
            cases.append(dict(family=family, gbd=gbd, name=name, sha256=sha256(data).hexdigest()))
    if len({r["gbd"] for r in cases}) != len(cases) or not cases:
        raise ValueError("invalid selection")
    manifest = json.dumps(cases, sort_keys=True)+"\n"
    (out/"manifest.json").write_text(manifest)
    print(split, len(cases), sha256(manifest.encode()).hexdigest())


if __name__ == "__main__":
    build(Path("keep/competition"), Path("scratch/study"), sys.argv[1])
