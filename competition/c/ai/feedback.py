"""Second-generation models trained from timing and next-interval use."""
import math

import torch
from torch import nn
from torch.nn import functional as F

from collect import ARMS
from learn import network, tensor


def timing_rows(rows):
    times = []
    for row in rows:
        cap = row["limit"]
        if set(row["runs"]) != set(ARMS):
            raise ValueError("incomplete profile set")
        costs = []
        for arm in ARMS:
            pairs = row["runs"][arm]
            if len(pairs) != 2:
                raise ValueError("two seeds required")
            costs.append(sum(cpu if status else 2*cap for status, cpu, wall in pairs)/2)
        times.append(costs)
    return tensor([row["features"] for row in rows]), tensor(times)


def fit_policy(x, times, guard):
    # Smooth differences near the process startup floor. All-timeout rows
    # carry no preference. Use a soft target to avoid unstable near-ties.
    costs = (times + .002).log()
    advantage = costs.min(1, keepdim=True).values - costs
    weights = (-advantage.min(1).values).clamp(max=1)
    target = (advantage/.4).softmax(1)
    mean = x.mean(0)
    scale = x.std(0).clamp_min(.02)
    inputs = (x-mean)/scale
    model = network(len(ARMS)).cuda()
    optimizer = torch.optim.AdamW(model.parameters(), lr=.015)
    for _ in range(200):
        guard.check()
        optimizer.zero_grad()
        prediction = model(inputs)
        loss = (weights * F.cross_entropy(prediction, target, reduction="none")).mean()
        loss.backward()
        optimizer.step()
    # Fold input normalization into the first layer for native inference.
    with torch.no_grad():
        model[0].weight.div_(scale)
        model[0].bias.sub_(model[0].weight @ mean)
    return model


def fit_timed(rows, guard):
    x, times = timing_rows(rows)
    chosen = torch.empty(len(rows), device="cuda", dtype=torch.long)
    for family in sorted({row["family"] for row in rows}):
        test = tensor([row["family"] == family for row in rows], torch.bool)
        model = fit_policy(x[~test], times[~test], guard)
        chosen[test] = model(x[test]).argmax(1)
        print("held out", family, chosen[test].bincount(minlength=len(ARMS)).tolist())
    selected = times.gather(1, chosen[:, None]).mean().item()
    print("cross-validated mean CPU PAR-2", selected)
    print("fixed means", dict(zip(ARMS, times.mean(0).tolist())))
    print("oracle mean", times.min(1).values.mean().item())
    torch.manual_seed(142)
    model = fit_policy(x, times, guard)
    print("fitted choices", model(x).argmax(1).bincount(minlength=len(ARMS)).tolist())
    return {"timed": model}


def train_reuse(x, y, guard):
    model = nn.Linear(4, 1).cuda()
    optimizer = torch.optim.Adam(model.parameters(), lr=.05)
    for _ in range(500):
        guard.check()
        optimizer.zero_grad()
        loss = F.binary_cross_entropy_with_logits(model(x).flatten(), y)
        loss.backward()
        optimizer.step()
    return model


def fit_reuse(rows, guard):
    samples, labels, held_out = [], [], []
    for row in rows:
        for size, lbd, activity, used, label in row["samples"]:
            samples.append([math.log1p(size), math.log1p(lbd), math.log1p(activity), used])
            labels.append(label)
            held_out.append(row["family"] in ("timetable", "queens"))
    x, y = tensor(samples), tensor(labels)
    test = tensor(held_out, torch.bool)
    print("retention observations", len(y), "positive fraction", y.mean().item())
    if not test.any() or test.all():
        raise ValueError("missing held-out or training observations")
    model = train_reuse(x[~test], y[~test], guard)
    prediction = model(x[test]).flatten().sigmoid()
    constant = y[~test].mean().expand_as(prediction)
    print("held-out examples", len(prediction), "Brier model / constant",
          F.mse_loss(prediction, y[test]).item(), F.mse_loss(constant, y[test]).item())
    torch.manual_seed(142)
    return {"reuse": train_reuse(x, y, guard)}
