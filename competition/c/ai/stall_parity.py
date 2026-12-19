"""Check the embedded C student against all reserved GPU outputs."""
import csv
import math
from pathlib import Path
import subprocess
import sys
import tempfile

from stall_data import read

DRIVER = """
#include "advice.h"
#include <stdio.h>
int main(void) {
    float x[26], scores[4];
    while (scanf("%f", x) == 1) {
        for (int i = 1; i < 26; ++i)
            if (scanf("%f", x + i) != 1) return 1;
        if (!ai_stall_scores(x, scores)) return 2;
        printf("%.9g %.9g %.9g %.9g\\n", scores[0], scores[1], scores[2], scores[3]);
    }
    return 0;
}
"""


def compare(folder):
    data = [r for r in read(folder) if r["valid"]]
    inputs = "".join(" ".join(map(str, r["x"]))+"\n" for r in data)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp)/"driver.c"
        src.write_text(DRIVER)
        driver = src.with_suffix("")
        objects = [p for p in Path("build/release").glob("*.o") if p.name != "main.o"]
        subprocess.run(["cc", "-std=c11", "-D_POSIX_C_SOURCE=200809L", "-Iinclude", "-flto",
                        "-pthread", src, *objects, "-lm", "-o", driver], check=True)
        output = subprocess.check_output([driver], text=True, input=inputs).splitlines()
    error = 0.
    with (folder/"predictions.csv").open() as fp:
        predictions = list(csv.DictReader(fp))
        if not data or len(data) != len(output) or len(data) != len(predictions):
            raise ValueError("incomplete validation vectors")
        for r, line, expected in zip(data, output, predictions):
            key = r["family"], r["index"], r["step"]
            if key != (expected["family"], int(expected["index"]), int(expected["step"])):
                raise ValueError(key)
            if len(line.split()) != 4:
                raise ValueError("missing score")
            for name, actual in zip(("logit", "keep", "queue", "burst"), line.split()):
                diff = abs(float(expected[name])-float(actual))
                if not math.isfinite(diff) or diff > .0001:
                    raise ValueError((key, name, diff))
                error = max(error, diff)
    print(len(output), "validation vectors, max absolute difference", error)


if __name__ == "__main__":
    compare(Path(sys.argv[1]))
