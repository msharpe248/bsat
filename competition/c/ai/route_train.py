"""Train on generated structure classes. No production inputs or solver labels."""
import hashlib
import json
from pathlib import Path
import sys
import torch
from walk_train import Cooling, export, fit

if __name__ == "__main__":
    torch.manual_seed(1553)
    torch.backends.cuda.matmul.allow_tf32 = False
    path = Path(__file__).resolve().parents[1]/"route.json"
    rows = json.loads(path.read_text())
    if len(rows) != 1600:
        raise ValueError("incomplete router training data")
    with Cooling(torch.cuda.synchronize) as guard:
        state, metrics = fit("router", rows[:1280], rows[1280:], guard, 4)
        metrics["data_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        export(Path(sys.argv[1]), "router", {"router": state}, metrics)
