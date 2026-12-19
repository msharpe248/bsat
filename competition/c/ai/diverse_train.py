"""Fit elapsed-time policies on the original and expanded training splits."""
from collections import Counter
from hashlib import sha256
import sys
from pathlib import Path

import torch
from torch import nn

from cooling import Cooling
from diverse import MODES
from diverse_report import RESULTS, costs, training_panel
from walk_train import export


def tensors(rows):
    return (torch.tensor([r["features"] for r in rows], dtype=torch.float32),
            torch.tensor([costs(r) for r in rows], dtype=torch.float32))


def fit(rows, validation, guard):
    # Keep the intended equal family mixture when oversampling hard cases.
    counts = Counter(r["family"] for r in rows)
    weights = torch.tensor([1/counts[r["family"]] for r in rows], device="cuda")
    weights /= weights.sum()
    x, costs_train = tensors(rows)
    xv, yv = validation
    mu = x.mean(0)
    scale = x.std(0).clamp_min(.01)
    x = ((x-mu)/scale).cuda()
    xv = ((xv-mu)/scale).cuda()
    yv = yv.cuda()
    excess = (1000*(costs_train-costs_train.amin(1, keepdim=True))).cuda()
    torch.manual_seed(23719)
    model = nn.Sequential(nn.Linear(10, 16), nn.ReLU(), nn.Linear(16, len(MODES))).cuda()
    opt = torch.optim.AdamW(model.parameters(), lr=.02, weight_decay=.02)
    best = float("inf")
    for epoch in range(1, 401):
        guard.check()
        opt.zero_grad()
        loss = weights @ (model(x).softmax(1)*excess).sum(1)
        loss.backward()
        opt.step()
        if epoch % 10:
            continue
        with torch.no_grad():
            choice = model(xv).argmax(1, keepdim=True)
            score = yv.gather(1, choice).mean().item()
            if score < best:
                state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
                best, stop = score, epoch
    state["0.weight"] /= scale
    state["0.bias"] -= state["0.weight"] @ mu
    model.cpu().load_state_dict(state)
    with torch.no_grad():
        logits = model(validation[0])
        if not logits.isfinite().all():
            raise ValueError("invalid fit")
        choice = logits.argmax(1, keepdim=True)
        par2 = validation[1].gather(1, choice).mean().item()
    return state, dict(epoch=stop, validation_par2=par2, families=dict(counts),
                       counts=choice.flatten().bincount(minlength=len(MODES)).tolist(),
                       logits=logits[0].tolist())


def train(run):
    pilot, extra = training_panel()
    train_rows = [r for r in pilot if r["split"] == "train"]
    val = [r for r in pilot if r["split"] == "validation"]
    if (len(train_rows), len(val), len(extra)) != (6000, 1000, 4000) or any(
            r["split"] != "train" for r in extra):
        raise ValueError("training split mismatch")
    validation = tensors(val)
    meta = dict(actions=MODES, validation=len(val), fixed=validation[1].mean(0).tolist(),
                features=validation[0][0].tolist(), trials={},
                data={s: sha256((RESULTS/f"diverse-{s}.jsonl.gz").read_bytes()).hexdigest()
                      for s in ("collect", "expand")})
    torch.backends.cuda.matmul.allow_tf32 = False
    with Cooling(torch.cuda.synchronize) as guard:
        states = {}
        for tag, rows in (("pilot", train_rows), ("expanded", train_rows+extra)):
            state, metrics = fit(rows, validation, guard)
            meta["trials"][tag] = metrics
            states[tag] = state
            print(tag, metrics)
        best = min(states, key=lambda tag: meta["trials"][tag]["validation_par2"])
        meta["selected"] = best
        print("selected", best)
        # Retain both fits as portable floats for paired offline comparisons.
        meta["parameters"] = {tag: {k: v.tolist() for k, v in state.items()}
                              for tag, state in states.items()}
        export(run, "diverse", {"diverse": states[best]}, meta)


if __name__ == "__main__":
    train(Path(sys.argv[1]))
