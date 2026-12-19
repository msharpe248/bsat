"""Compare a linear policy and ReLU policy on the same measured decisions."""
from hashlib import sha256
from pathlib import Path
import sys

import torch
from torch import nn

from cooling import Cooling
from decision_data import ACTIONS, FIT
from decision_report import examples
from diverse_report import RESULTS
from walk_train import export


def tensors(pairs):
    return tuple(torch.tensor(v, dtype=torch.float32) for v in zip(*pairs))


def fit(net, train, validation, guard):
    x, y = train
    xv, yv = validation
    mean, scale = x.mean(0), x.std(0).clamp_min(.01)
    x = ((x-mean)/scale).cuda()
    test = ((xv-mean)/scale).cuda()
    yv = yv.cuda()
    # A constant row shift cancels in the gradient. Keep the time scale,
    # including timeout penalties, so consequential choices matter more.
    regret = (1000*(y-y.amin(1, keepdim=True))).cuda()
    torch.manual_seed(31981)
    layers = [nn.Linear(16, 24), nn.ReLU(), nn.Linear(24, 4)] if net else [nn.Linear(16, 4)]
    model = nn.Sequential(*layers).cuda()
    optimizer = torch.optim.AdamW(model.parameters(), lr=.015, weight_decay=.05)
    best = float("inf")
    for epoch in range(1, 301):
        guard.check()
        optimizer.zero_grad()
        loss = (model(x).softmax(1)*regret).sum(1).mean()
        loss.backward()
        optimizer.step()
        if epoch % 5:
            continue
        with torch.no_grad():
            action = model(test).argmax(1, keepdim=True)
            cost = yv.gather(1, action).mean().item()
            if cost < best:
                stop, best = epoch, cost
                state = {k: p.detach().cpu().clone() for k, p in model.state_dict().items()}
    state["0.weight"] /= scale
    state["0.bias"] -= state["0.weight"] @ mean
    model.cpu().load_state_dict(state)
    with torch.no_grad():
        scores = model(xv)
        if not scores.isfinite().all():
            raise ValueError("invalid model")
        action = scores.argmax(1, keepdim=True)
        cost = validation[1].gather(1, action).mean().item()
        return state, dict(epoch=stop, par2=cost, logits=scores[0].tolist(),
                           counts=action.flatten().bincount(minlength=4).tolist())


def train_models(run):
    data = examples()
    train, val = tensors(data["train"]), tensors(data["validation"])
    archive = RESULTS/(FIT[0]+".jsonl.gz")
    meta = dict(archive=sha256(archive.read_bytes()).hexdigest(), actions=ACTIONS,
                train=len(train[0]), validation=len(val[0]), fixed=val[1].mean(0).tolist(),
                features=val[0][0].tolist())
    torch.backends.cuda.matmul.allow_tf32 = False
    with Cooling(torch.cuda.synchronize) as guard:
        states = {}
        for key in ("pick_linear", "pick_net"):
            states[key], meta[key] = fit(key == "pick_net", train, val, guard)
            print(key, meta[key])
        export(run, "decision", states, meta)


if __name__ == "__main__":
    train_models(Path(sys.argv[1]))
