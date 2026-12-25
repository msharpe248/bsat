"""Exercise the shift sweeps on altered programs with concrete counterexamples."""
import argparse
from pathlib import Path
import re
import tempfile

from fetch import digest, references
from holdout import inputs, require
from holdout_run import CORES, SOLVER, parallel, save
from holdout_verify import model, setup, timed
from memory_study import selection
from run import MEMORY, classify, source_digest


def controls(text, immediate, width):
    # The four large inputs share the register numbering within each form.
    # Choose register 1 for data, 3 for the destination and 4 for the count.
    text = text.replace("(set-info :status unsat)", "")
    lines = text.splitlines()
    mask, = [i for i, line in enumerate(lines) if "(bvand e96 " in line]
    gate, = re.findall(r"\(ite (e\d+) e\d+ e4\)", lines[mask + 2])
    last, = [i - 1 for i in range(mask + 3, len(lines)) if f"(ite {gate} " in lines[i]]
    read = next(i for i in range(last, len(lines)) if "(bvor (ite " in lines[i])
    require("(ite " in lines[last] and lines[read].split()[1] in lines[read + 1], "program shape")

    for tag, count, slot in (("mask", 31, mask), ("step", 0, last), ("reload", 1, read + 1)):
        # Fix all inputs, leaving the equations and named choices in place.
        # A fixed model is also a witness for the mutation without these pins.
        values = {0: 4, 8: 1 << 31, 11: -8, 17: count}
        if immediate:
            values.update({107: count, 128: 1, 135: 3, 144: 1 << 31, 146: -8, 150: count})
        else:
            values.update({120: 1, 132: 3, 141: 1 << 31, 143: -8, 147: count})
        pins = []
        for name in re.findall(r"\(declare-fun c(\d+) ", text):
            value = values.get(int(name), 0) % (1 << width)
            pins.append(f"(assert (= c{name} (_ bv{value} {width})))")
        variant = lines.copy()
        if tag == "mask":
            variant[slot] = lines[slot].replace("(bvand e96 ", f"(bvand (_ bv15 {width}) ")
        else:
            variant[slot] = re.sub(r" (e\d+)\)\)$", r" (bvnot \1)))", lines[slot])
        require(variant[slot] != lines[slot], tag)
        i = variant.index("(check-sat)")
        variant[i:i] = pins
        yield tag, "\n".join(variant) + "\n"


def prefixes(text):
    # The register version stores and reloads its input before the first
    # shift. Compare the real loop input, then the final accumulator.
    lines = text.replace("(set-info :status unsat)", "").splitlines()
    mask, = [i for i, line in enumerate(lines) if "(bvand e96 " in line]
    gate, = re.findall(r"\(ite (e\d+) e\d+ e4\)", lines[mask + 2])
    last, = [i - 1 for i in range(mask + 3, len(lines)) if f"(ite {gate} " in lines[i]]
    first = next(i for i in range(mask, last) if "(bvshl " in lines[i])
    require(lines[first - 1].split()[1] in lines[first] and "(bvor " in lines[first - 1],
            "unexpected loop input")
    top = lines[first + 4].split()[1]
    for tag, end, left, right in (("input", first + 4, mask - 1, first - 1),
                                  ("result", last, mask + 1, last)):
        x, y = lines[left].split()[1], lines[right].split()[1]
        yield tag, "\n".join(lines[:end + 1] + [f"(assert (or {top} (not {top})))",
                                              f"(assert (distinct {x} {y}))", "(check-sat)", ""])


LIMIT = 15


def run(output):
    require(not output.exists(), "choose a new output")
    refs = references()
    setup()
    big = set(selection())
    programs = {Path(c["path"]).stem: (c, p) for c, p in inputs() if c["expected"] == "unsat"
                and Path(c["path"]).stem.startswith(("SRL-SAFE-", "SRLI-SAFE-"))}
    require(len(programs) == 27, "changed selection")
    header = dict(sources=source_digest(), runner=digest(Path(__file__)), solver=digest(SOLVER),
                  tools={k: digest(v) for k, v in refs.items()}, cores=CORES, limit_s=LIMIT,
                  address_space=MEMORY)

    def reference(path):
        m, out, err, late = timed([refs["bitwuzla"], path], LIMIT)
        status = classify(m["exit"], out, err, late, "unsat")
        require(out in (b"", b"unsat") and status in ("match", "timeout", "resource"),
                (path, m, out, err[:100]))
        return dict(**m, reply="unsat" if status == "match" else status)

    def check(i, name):
        case, path = programs[name]
        row = dict(sha256=digest(path), reference=reference(path))
        print(name, row["reference"]["reply"], flush=True)
        if case["sha256"] not in big:
            return name, row
        text = path.read_text()
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            argv = [SOLVER, "--simplify"]
            for tag, source in controls(text, name.startswith("SRLI"), int(name.split("-")[-1])):
                script = folder / (tag + ".smt2")
                script.write_text(source)
                evidence = model(argv, script, folder, refs)
                require(evidence[0] in refs, (name, tag, evidence))
                row[tag] = dict(sha256=digest(script), checked=evidence)
            for tag, source in prefixes(text):
                script = folder / (tag + ".smt2")
                script.write_text(source)
                m, out, err, late = timed([*argv, "--cnf-stats", script], LIMIT)
                require(not (m["exit"] or err or late), name)
                _, variables, _, clauses = out.split()
                m, out, err, late = timed([*argv, "--sat-ms", "2000", script], LIMIT)
                require(not (m["exit"] or err or late) and out in (b"unsat", b"unknown"), (name, out))
                row[tag] = dict(**m, sha256=digest(script), reference=reference(script),
                                variables=int(variables), clauses=int(clauses), reply=out.decode())
        return name, row

    save(output, header, rows=dict(parallel(list(programs), check)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output)
