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


# Additional historical IDs already referenced by name or ID outside the
# three size-stratified packs at revision 52a583b. Freeze before timing.
PRIOR = set("""
0191a0bf3412ed407ba669f8d69081ee 02066c116dbacc40ec5cca2067db26c0
096ac97e4261eabca440fc7bc135d7c0 177a4ad8fd76ad8240387998112c3168
189e5991b041a89700513106988e720d 2537f10a45d7ab430334dc1de6bfbdf0
27b4fe4cb0b4e2fd8327209ca5ff352c 36c342091848d5d6a1a8eeb3a8b49b86
44092fcc83a5cba81419e82cfd18602c 4517202fdd0ccc8a97d83684b021ea96
54ab5a53d2fdfcda16ec74768b29f901 571a2f223784fb92a53b4cc8cc8b569e
578b5e6a2f0b295168cb6c5420810a72 578f9377bfbfcc6ea3a18eb630667956
7083b70c1976162e2693d7a493717ffd 71270454196ae092b28d0a74300a85e1
83cf6bfa7945b54e8c4ac659d1a4359e 8751f8d1570611ba079dfd862b14c514
a08e66296d00f480e9ccadd79fa8b904 bd8bc25be2b36c64b38459c17e815814
cc30e4eedbcf9c3bc110894d08781246 cd118ff851f95661b2a3adfc3e393c74
e481a97a93fd6b4303f39024d19c2867 eaf2f0803dd2045f1b189ee834ef0c8f
fae08ac5b6d7eeb4f56f1cfac6c51703
""".split())
GENERAL = """battleship clqcolor driverlog fclqcolor ferry frb grid gripper mrpp
pcmax php rook rovers rubikcube satellite SC23_Timetable sokoban VanDerWaerden""".split()


def unseen(rows, archive, split):
    excluded = PRIOR.copy()
    for opts in ({}, {"fresh": True}, {"wide": True}):
        excluded.update(gbd for _, gbd, _, _ in historical(rows, archive, **opts))
    for family in GENERAL if split == "general" else ["j30"]:
        pool = sorted((archive.getinfo(r["member"]).file_size, r["gbd"], r["member"])
                      for r in rows if r["split"] == "historical" and not r["main_tracks"]
                      and r["gbd"] not in excluded and r["member"].lower().startswith(family.lower())
                      and archive.getinfo(r["member"]).file_size <= 2**21)
        if not pool:
            raise ValueError(family)
        # Median compressed size per general family, every remaining J30.
        for _, gbd, name in ([pool[len(pool)//2]] if split == "general" else pool):
            yield family, gbd, name, archive.read(name)


# Additional small combinatorial and planning cases, fixed after the
# general comparison returned only SAT models. Never assume the verdict.
PROOF_CASES = """
battleship-10-10-unsat.cnf.xz
battleship-12-12-unsat.cnf.xz
clqcolor-08-05-06.shuffled-as.sat05-1249.cnf.xz
clqcolor-14-08-09.shuffled-as.sat05-1252.cnf.xz
gripper10u.used-as.sat04-420.cnf.xz
gripper11u.used-as.sat04-422.cnf.xz
php-010-008.shuffled-as.sat05-1171.cnf.xz
php-012-011.shuffled-as.sat05-1186.cnf.xz
rphp_p6_r28.cnf.xz
rphp_p14_r14.cnf.xz
VanDerWaerden_2-3-12_135.cnf.xz
VanDerWaerden_2-3-13_160.cnf.xz
""".split()


# New scheduling families. Use multiple years and school sizes, plus
# course instances and both remaining PCMAX cases.
CALENDAR_CASES = """
SC21_Timetable_C_121_E_34_Cl_8_S_4.cnf.xz
Timetable_C_181_E_34_Cl_12_S_6.cnf.xz
SC23_Timetable_C_483_E_50_Cl_33_D_6_T_50.cnf.xz
SC22_Timetable_C_436_E_39_Cl_29_S_27.cnf.xz
TimetableCNFEncoding_10_UNKNOWN.cnf.xz
course0.12_2018_3_1.cnf.xz
course0.12_2018_3_3.cnf.xz
pcmax-scheduling-m12-8049-55035-SAT.sanitized.cnf.xz
pcmax-scheduling-m43-38782-385402-SAT.sanitized.cnf.xz
""".split()


GRIPPER_CHECK = """
gripper10u.shuffled-as.sat03-389.cnf.xz
gripper10.used-as.sat04-419.cnf.xz
gripper11.used-as.sat04-421.cnf.xz
""".split()


def named_cases(rows, archive, split):
    by_name = {r["member"]: r for r in rows if r["split"] == "historical" and not r["main_tracks"]}
    names = {"calendar": CALENDAR_CASES, "proofs": PROOF_CASES, "gripper-check": GRIPPER_CHECK}
    for name in names[split]:
        family = ("timetable" if "Timetable" in name else
                  next(f for f in FAMILIES + ["course"] if name.startswith(f)))
        yield family, by_name[name]["gbd"], name, archive.read(name)


# Freeze the exclusions and sampling rule before measuring the selector.
CHOICE_PRIOR = """baseline budgets calendar cost final fresh general gripper-check
j30 jobshop proofs runtime startup walk wide""".split()
CHOICE_FAMILIES = """php rphp fphp clqcolor fclqcolor cliquecoloring
color myciel queen school SGI iso qg qwh QuasiGroup SocialGolfers sgp
sudoku rook mchess Ramsey knight hcp connm gripper mrpp grid timetable
tseitingrid urquhart EDP sgen""".split()


# Disjoint evaluation of automatic signed and color matching. Keep all
# remaining pigeonhole cases and take up to ten size quantiles elsewhere.
COMBINED_FAMILIES = """php rphp fphp clqcolor fclqcolor cliquecolouring
myciel SGI iso qg qwh rook mchess hcp connm gripper mrpp grid timetable
tseitingrid urquhart EDP sgen ferry driverlog sokoban rovers satellite
battleship blockpuzzle frb rubikcube VanDerWaerden Schur SCPC vlsat
partial fdmus rbsat gensys hgen modgen gto gt- satsgi gss complete-
randomG hanoi hid- fpga_routing edges- x9- depots Steiner strips
LABS urqh pbl puzzle""".split()


def choice_sample(rows, archive, split):
    excluded = PRIOR.copy()
    for group in CHOICE_PRIOR:
        path = Path(__file__).with_name("results")/f"study-{group}.json"
        excluded.update(r["gbd"] for r in json.loads(path.read_text()))
    for previous in {"transfer": (), "coloring": ("transfer",),
                     "combined": ("transfer", "coloring")}[split]:
        path = Path(__file__).with_name("results")/f"study-{previous}.json"
        excluded.update(r["gbd"] for r in json.loads(path.read_text()))
    if split == "coloring":
        for r in sorted(rows, key=lambda row: row["gbd"]):
            if r["split"] != "historical" or r["main_tracks"] or r["gbd"] in excluded:
                continue
            name = r["member"]
            if ".col." in name.lower() and archive.getinfo(name).file_size <= 2**21:
                yield name.split(".")[0].split("_")[0], r["gbd"], name, archive.read(name)
        return
    if split == "combined":
        # The focus pack stores member names and digests without IDs.
        path = Path(__file__).with_name("results")/"study-focus.json"
        names = {r["name"] for r in json.loads(path.read_text())}
        excluded.update(r["gbd"] for r in rows if r.get("member") in names)
    for family in (COMBINED_FAMILIES if split == "combined" else CHOICE_FAMILIES):
        pool = sorted((archive.getinfo(r["member"]).file_size, r["gbd"], r["member"])
                      for r in rows if r["split"] == "historical" and not r["main_tracks"]
                      and r["gbd"] not in excluded
                      and r["member"].lower().startswith(family.lower())
                      and archive.getinfo(r["member"]).file_size <= 2**21)
        if not pool:
            raise ValueError(family)
        if split == "combined":
            count = len(pool) if family in ("php", "rphp", "fphp") else min(10, len(pool))
        else:
            count = min(len(pool), 6 if family in CHOICE_FAMILIES[:6] else 4)
        for i in range(count):
            _, gbd, name = pool[(2*i+1)*len(pool)//(2*count)]
            yield family, gbd, name, archive.read(name)


def walk_controls(rows, archive):
    """Other historical domain constraints and the prior walk controls."""
    folder = Path(__file__).with_name("results")
    original = {r["gbd"] for group in ("combined", "transfer", "coloring")
                for r in json.loads((folder/f"study-{group}.json").read_text())}
    for r in sorted(rows, key=lambda r: r["gbd"]):
        if r["split"] != "historical" or r["main_tracks"] or r["gbd"] in original:
            continue
        name = r["member"]
        if name.startswith(("connm-", "noL-11-")):
            yield name.split("-")[0], r["gbd"], name, archive.read(name)


def entry_sample(rows, archive, root, split):
    """Recreate a frozen competition sample without resampling."""
    path = Path(__file__).with_name("results")/f"study-{split}.json"
    by_id = {r["gbd"]: r for r in rows}
    for case in json.loads(path.read_text()):
        r = by_id[case["gbd"]]
        if r["split"] == "historical" and not r["main_tracks"]:
            name = r["member"]
            data = archive.read(name)
        elif r["split"] == "reserved":
            name = r["name"][33:]
            data = (root/r["path"]).read_bytes()
        else:
            raise ValueError(("unexpected entry sample split", r["gbd"]))
        if name != case["name"] or sha256(data).hexdigest() != case["sha256"]:
            raise ValueError(("entry sample input changed", name))
        yield case["family"], r["gbd"], name, data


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
    packs = ("baseline", "final", "fresh", "wide", "general", "j30", "proofs",
             "calendar", "gripper-check", "transfer", "coloring", "combined", "walk-controls",
             "entry", "transfer97", "confirm", "refine", "proofgap")
    if sha256(raw).hexdigest() != PIN or split not in packs:
        raise ValueError("wrong archive or pack")
    rows = list(map(json.loads, raw.splitlines()))
    out = out/split
    out.mkdir(parents=True, exist_ok=True)
    cases = []
    with ZipFile(root/"archives/sc02to24.zip") as archive:
        if split in ("entry", "transfer97", "confirm", "refine", "proofgap"):
            stream = entry_sample(rows, archive, root, split)
        elif split == "walk-controls":
            stream = walk_controls(rows, archive)
        elif split in ("transfer", "coloring", "combined"):
            stream = choice_sample(rows, archive, split)
        elif split in ("general", "j30"):
            stream = unseen(rows, archive, split)
        elif split in ("proofs", "calendar", "gripper-check"):
            stream = named_cases(rows, archive, split)
        elif split == "final":
            stream = reserved(rows, root)
        else:
            stream = historical(rows, archive, split == "fresh", split == "wide")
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
