"""List every historical Kissat-only solve, keeping budgets and seeds separate."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"ai"))
from study_report import records, validated


def gaps(stage, seconds):
    path = Path(__file__).resolve().parents[1]/f"ai/results/study-{stage}.jsonl.gz"
    groups, _ = validated(stage, records([path]))[seconds]
    misses = {}
    for (family, index, seed), runs in groups.items():
        ref, base = runs["kissat"], runs["default"]
        if ref["status"] and not base["status"]:
            misses[index] = family
            print(seconds, seed, index, family, "SAT" if ref["status"] == 10 else "UNSAT",
                  round(ref["par2"], 3))
    return misses


if __name__ == "__main__":
    print("limit seed index family Kissat-answer seconds")
    short = gaps("classic", 5)
    follow = gaps("classic", 30)
    selected = short.keys() | follow.keys()
    path = Path(__file__).resolve().parents[1]/"ai/results/study-baseline.jsonl.gz"
    panel, _ = validated("baseline", records([path]))[90]
    print("90s follow-up on the same formulas with a different seed")
    for (family, index, seed), runs in panel.items():
        if index in selected:
            print(index, family, seed, *[f"{m}={runs[m]['par2']:.3f}" if runs[m]["status"]
                                        else f"{m}=timeout" for m in ("default", "kissat")])
