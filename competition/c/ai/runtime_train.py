"""Minimize the expected measured end-to-end PAR-2 of a one-shot CPU policy."""
import json
from pathlib import Path
import sys

import torch
from torch import nn
from cooling import Cooling
from study import ROOT, COST, COST_MODES, archive_cases, digest
from study_report import records, validated
from walk_train import export


def panel():
    path = ROOT/"ai/results/study-cost.jsonl.gz"
    groups, modes = validated("cost", records([path]))[.25]
    if set(modes) != set(COST_MODES):
        raise ValueError("wrong training roster")
    x, y = [], []
    for i, case in enumerate(archive_cases(ROOT, "cost", COST)):
        x.append(case["features"])
        # Median over three launches, mean over two seeds. All modes
        # ran on the same core, with all formula seeds in the same split.
        y.append([sum(groups[case["family"], i, seed][m]["par2"]
                      for seed in (433, 439))/2 for m in COST_MODES])
    return torch.tensor(x), torch.tensor(y), digest(path)


def train(run):
    torch.manual_seed(22391)
    torch.backends.cuda.matmul.allow_tf32 = False
    features, costs, pin = panel()
    # The last 48 formulas are for checkpoint selection only. The separate
    # runtime pack is never read by the trainer.
    split = 168
    mean = features[:split].mean(0)
    std = features[:split].std(0).clamp_min(.01)
    x = ((features-mean)/std).cuda()
    y = costs.cuda()
    best, state = float("inf"), None
    metrics = dict(timings=pin, actions=COST_MODES, train=split, validation=len(x)-split,
                   fixed_validation=costs[split:].mean(0).tolist())
    with Cooling(torch.cuda.synchronize) as guard:
        model = nn.Sequential(nn.Linear(8, 12), nn.ReLU(), nn.Linear(12, len(COST_MODES))).cuda()
        opt = torch.optim.AdamW(model.parameters(), lr=.015, weight_decay=.03)
        for epoch in range(1, 241):
            guard.check()
            logits = model(x[:split])
            # Full-information contextual bandit. A row baseline reduces
            # common timing offsets without changing the gradient. Scale to ms.
            excess = y[:split] - y[:split].amin(1, keepdim=True)
            loss = 1000*(logits.softmax(1)*excess).sum(1).mean()
            opt.zero_grad()
            loss.backward()
            opt.step()
            if epoch % 5:
                continue
            with torch.no_grad():
                indices = model(x[split:]).argmax(1, keepdim=True)
                score = y[split:].gather(1, indices).mean().item()
                if score < best:
                    best = score
                    state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
                    metrics.update(epoch=epoch, validation_par2=score)
        # Fold train-only normalization into layer one for CPU deployment.
        state["0.weight"] /= std
        state["0.bias"] -= state["0.weight"] @ mean
        model.cpu().load_state_dict(state)
        with torch.no_grad():
            pred = model(features)
            if not pred.isfinite().all():
                raise ValueError("nonfinite predictions")
            counts = pred[split:].argmax(1).bincount(minlength=len(COST_MODES))
            metrics.update(validation_counts=counts.tolist(), features=features[split].tolist(),
                           logits=pred[split].tolist())
        print(metrics)
        export(run, "runtime", {"runtime": state}, metrics)


if __name__ == "__main__":
    train(Path(sys.argv[1]))
