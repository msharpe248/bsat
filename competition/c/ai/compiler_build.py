"""Isolated release and profile-guided Linux builds for the CPU comparison."""
from hashlib import sha256
import json
import lzma
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from study import ROOT, FRESH, archive_cases, digest

# One middle-ranked fresh formula per selected family. No school or block puzzles.
TRAIN = (1, 4, 7, 16, 19, 22, 25, 34, 37, 43, 52, 61)
COMPILERS = ("gcc", "clang")
VARIANTS = ("release", "o2", "no-lto", "generic", "no-contract", "pgo")
MODES = tuple(f"{cc}-{v}" for cc in COMPILERS for v in VARIANTS)


def source_digest(root=ROOT):
    paths = [root/"Makefile", root/"VERSION", *(root/"src").glob("*.c"),
             *(root/"src").rglob("*.h"), *(root/"include").rglob("*.h"),
             *(root/"ai").rglob("*.h")]
    h = sha256()
    for p in sorted(paths):
        h.update(f"{p.relative_to(root)} {digest(p)}\n".encode())
    return h.hexdigest()


def unpack(folder, case, path):
    src = folder/(case["gbd"]+".cnf.xz")
    if digest(src) != case["sha256"]:
        raise ValueError(src)
    with lzma.open(src) as f, path.open("wb") as out:
        shutil.copyfileobj(f, out)


def flags(variant):
    opts = ["-O2" if variant == "o2" else "-O3"]
    if variant != "generic":
        opts.append("-march=native")
    if variant != "no-lto":
        opts.append("-flto")
    if variant == "no-contract":
        opts.append("-ffp-contract=off")
    if variant == "contract":
        opts.append("-ffp-contract=on")
    return opts + ["-DNDEBUG"]


def build(cc, variant, target, inputs, log):
    opts = flags(variant)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        work = Path(tmp)
        binary = work/"bin/bsat"

        def compile_with(extra):
            # Reuse identical object paths for GCC's generation and use passes.
            subprocess.run(["make", "-s", "-j6", "-B", "all", "CC="+cc,
                            f"OBJDIR={work}/obj", f"BINDIR={work}/bin",
                            "OPTFLAGS="+" ".join(opts+extra)], cwd=ROOT,
                           stdout=log, stderr=subprocess.STDOUT, check=True)

        extra = []
        if variant == "pgo":
            profile = work/"profile"
            profile.mkdir()
            env = os.environ.copy()
            if cc == "gcc":
                compile_with([f"-fprofile-generate={profile}"])
                extra = [f"-fprofile-use={profile}", "-Werror=missing-profile"]
            else:
                compile_with(["-fprofile-instr-generate"])
                env["LLVM_PROFILE_FILE"] = str(profile/"%p.profraw")
            for path in inputs:
                result = subprocess.run([binary, "--seed=701", "-c", "4000",
                                         "--binary-proof", "--proof", work/"train.drat", path],
                                        env=env, stdout=subprocess.DEVNULL, stderr=log, timeout=120)
                if result.returncode not in (0, 10, 20):
                    raise ValueError((path, result.returncode))
            if cc == "clang":
                tool = Path(subprocess.check_output([cc, "-print-resource-dir"], text=True).strip())
                profdata = tool.parents[2]/"bin/llvm-profdata"
                raw = sorted(profile.glob("*.profraw"))
                if len(raw) != len(inputs):
                    raise ValueError("missing Clang profiles")
                subprocess.run([profdata, "merge", "-o", work/"train.profdata", *raw],
                               stdout=log, stderr=subprocess.STDOUT, check=True)
                extra = [f"-fprofile-instr-use={work}/train.profdata",
                         "-Werror=profile-instr-out-of-date", "-Werror=profile-instr-unprofiled"]
            elif not list(profile.rglob("*.gcda")):
                raise ValueError("missing GCC profile")
        compile_with(extra)
        binary.rename(target)
        return dict(flags=[o.replace(str(work), "$BUILD") for o in opts+extra],
                    sha256=digest(target), size=target.stat().st_size)


def main(host, run):
    cases = archive_cases(ROOT, "fresh", FRESH)
    output = Path("scratch", run.name).resolve()
    output.mkdir()
    info = dict(host=host, source=source_digest(), directory=run.name, train=TRAIN,
                cpu=next(l.split(":", 1)[1].strip() for l in Path("/proc/cpuinfo").read_text().splitlines()
                         if l.startswith("model name")),
                versions={cc: subprocess.check_output([cc, "--version"], text=True).splitlines()[0]
                          for cc in COMPILERS}, builds={})
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        inputs = []
        for i in TRAIN:
            inputs.append(Path(tmp)/f"{i}.cnf")
            unpack(ROOT/"fresh", cases[i], inputs[-1])
        for variant in VARIANTS:
            for cc in COMPILERS:
                mode = f"{cc}-{variant}"
                print("building", mode, flush=True)
                with (run/f"{mode}.log").open("w") as log:
                    info["builds"][mode] = build(cc, variant, output/mode, inputs, log)
    record = json.dumps(info, sort_keys=True, indent=2)+"\n"
    (run/"build.json").write_text(record)
    Path("scratch/compiler.json").write_text(record)
    print("completed builds", host)


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
