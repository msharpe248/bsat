"""Offline signed graph teacher and CPU student. Run through ai/host."""
from pathlib import Path
import json
import random
import sys

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from cooling import Cooling

DATA = Path("scratch/general")
SEED = 62319


class Teacher(nn.Module):
    """Two rounds on a signed bipartite graph, then three variable logits."""
    def __init__(self, width=32):
        super().__init__()
        self.start = nn.Linear(8, width)
        self.clause = nn.ModuleList(nn.Linear(2*width, width) for _ in range(2))
        self.update = nn.ModuleList(nn.Linear(3*width, width) for _ in range(2))
        self.out = nn.Linear(width, 3)

    def forward(self, x, v, c, sign, nc):
        h = F.relu(self.start(x))
        # Absolute counts plus signed messages distinguish both polarities.
        ones = sign.new_ones(sign.shape)
        vd = x.new_zeros((len(x), 1)).index_add_(0, v, ones).clamp_min_(1)
        cd = x.new_zeros((nc, 1)).index_add_(0, c, ones).clamp_min_(1)
        for clause, update in zip(self.clause, self.update):
            a = h.index_select(0, v)
            msg = torch.cat((a, sign*a), 1)
            b = x.new_zeros((nc, msg.size(1))).index_add_(0, c, msg) / cd
            b = F.relu(clause(b)).index_select(0, c)
            back = x.new_zeros((len(x), msg.size(1))).index_add_(0, v, torch.cat((b, sign*b), 1))
            h = F.relu(h + update(torch.cat((h, back/vd), 1)))
        return self.out(h)


def batch(path):
    with np.load(path) as d:
        x, y, lit, cid, lengths = (d[k] for k in ("x", "y", "lit", "cid", "lengths"))
    args = (torch.from_numpy(x).cuda(), torch.from_numpy(abs(lit)-1).cuda(),
            torch.from_numpy(cid).cuda(), torch.from_numpy(np.sign(lit)[:, None].astype('f')).cuda(),
            int(cid[-1])+1)
    return args, torch.from_numpy(y).cuda(), lengths


def errors(logits, y):
    weight = y[:, 3:6]
    loss = F.binary_cross_entropy_with_logits(logits, y[:, :3], reduction="none")
    return (loss*weight).sum(0), weight.sum(0)


def teacher(run, cooling):
    counts = json.loads((DATA/"complete.json").read_text())
    assert counts["train"] >= 95000 and counts["valid"] == 5000
    train = sorted(DATA.glob("train-*.npz"))
    valid = sorted(DATA.glob("valid-*.npz"))
    model = Teacher().cuda()
    optim = torch.optim.AdamW(model.parameters(), lr=.002)
    print("parameters", sum(p.numel() for p in model.parameters()), counts)
    best = float("inf")
    for epoch in range(5):
        random.shuffle(train)
        for path in train:
            cooling.check()
            args, y, _ = batch(path)
            loss, weight = errors(model(*args), y)
            optim.zero_grad(set_to_none=True)
            (loss / weight.clamp_min(1)).sum().backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 2.)
            optim.step()
        with torch.no_grad():
            totals = torch.zeros((2, 3), device="cuda")
            for path in valid:
                cooling.check()
                args, y, _ = batch(path)
                totals += torch.stack(errors(model(*args), y))
            metric = totals[0]/totals[1].clamp_min(1)
            print("epoch", epoch, "validation BCE", metric.tolist())
            if metric.sum().item() < best:
                best = metric.sum().item()
                torch.save(model.state_dict(), run/"teacher.pt")
    model.load_state_dict(torch.load(run/"teacher.pt", weights_only=True))
    rng = np.random.default_rng(SEED)
    exports = {}
    with torch.no_grad():
        for name, paths in (("train", train), ("valid", valid)):
            chunks = []
            for path in paths:
                cooling.check()
                args, y, lengths = batch(path)
                logits = model(*args)
                start = lengths.cumsum()-lengths
                ix = rng.integers(start, start+lengths, size=(16, len(start))).ravel()
                rows = torch.cat((args[0], y, logits), 1).index_select(0, torch.from_numpy(ix).cuda())
                chunks.append(rows.half().cpu().numpy())
            exports[name] = np.vstack(chunks)
            print(name, exports[name].shape)
    np.savez(DATA/"export.npz", **exports)
    (DATA/"export.npz").replace(DATA/"student.npz")
    print("export complete")


if __name__ == "__main__":
    random.seed(SEED)
    torch.manual_seed(SEED)
    with Cooling(torch.cuda.synchronize) as cooling:
        teacher(Path(sys.argv[1]), cooling)
