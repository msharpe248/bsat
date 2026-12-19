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


def fit_policy(x, times, guard, *, absolute=False):
    # Smooth differences near the process startup floor. All-timeout rows
    # carry no preference. Use a soft target to avoid unstable near-ties.
    costs = (times + .002).log()
    advantage = costs.min(1, keepdim=True).values - costs
    if absolute:
        weights = times.max(1).values - times.min(1).values
    else:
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


def fit_scaled(rows, guard):
    # Compare the timing loss with a version weighted by absolute CPU
    # seconds at stake. Each fold holds out a complete measurement host.
    x, costs = timing_rows(rows)
    large = tensor(["variables" in r for r in rows], torch.bool)
    odd = tensor([r["index"] % 2 for r in rows], torch.bool)
    solved = tensor([[sum(bool(p[0]) for p in r["runs"][a]) for a in ARMS] for r in rows])
    base = fit_policy(x[~large], costs[~large], guard)
    policies = {"timed": base(x).argmax(1)}
    for name, absolute in [("expanded", False), ("scaled", True)]:
        chosen = torch.zeros(len(rows), device="cuda", dtype=torch.long)
        for parity in (False, True):
            test = large & (odd == parity)
            torch.manual_seed(142)
            model = fit_policy(x[~test], costs[~test], guard, absolute=absolute)
            chosen[test] = model(x[test]).argmax(1)
        policies[name] = chosen
    for i, arm in enumerate(ARMS):
        policies[arm] = torch.full_like(chosen, i)
    print("policy,subset,runs,solved,mean_cpu_par2," + ",".join(ARMS))
    for name, choices in policies.items():
        for label, mask in [("ai01", large & ~odd), ("ai02", large & odd), ("both", large)]:
            selected = costs.gather(1, choices[:, None])[mask]
            count = int(solved.gather(1, choices[:, None])[mask].sum().item())
            print(name, label, 2*len(selected), count, round(selected.mean().item(), 6),
                  *choices[mask].bincount(minlength=len(ARMS)).tolist(), sep=",")
    print("oracle mean", costs[large].min(1).values.mean().item())
    torch.manual_seed(142)
    model = fit_policy(x, costs, guard, absolute=True)
    print("reference", model(tensor([(i+1)/16 for i in range(10)])).tolist())
    return {"scaled": model}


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


def fit_competition(rows, guard):
    keys = {(r["family"], r["index"]) for r in rows}
    if len(keys) != 155 or len(rows) != len(keys) or any(
            family not in {"satcomp-a89ca16", "satcomp-validation"} for family, _ in keys):
        raise ValueError("unexpected competition split")
    x, costs = timing_rows(rows)
    print("fixed CPU PAR-2", dict(zip(ARMS, costs.mean(0).tolist())))
    print("oracle", costs.min(1).values.mean().item())
    # Use the second development pack for a disjoint diagnostic, then
    # refit on both packs before evaluating the two reserved manifests.
    held = tensor([r["family"] == "satcomp-validation" for r in rows], torch.bool)
    probe = fit_policy(x[~held], costs[~held], guard, absolute=True)
    chosen = probe(x[held]).argmax(1)
    print("validation", costs[held].gather(1, chosen[:, None]).mean().item(),
          "fixed", costs[held].mean(0).tolist())
    torch.manual_seed(142)
    model = fit_policy(x, costs, guard, absolute=True)
    print("choices", model(x).argmax(1).bincount(minlength=len(ARMS)).tolist())
    return {"race": model}


def fit_partial(rows, guard):
    # Split by formula before flattening the variable labels.
    def subset(validation):
        examples = tensor([sample for row in rows if (row["index"] % 5 == 0) == validation
                           for sample in row["samples"]])
        return examples[:, :8], examples[:, 8]

    x, y = subset(False)
    vx, vy = subset(True)
    model = nn.Sequential(nn.Linear(8, 8), nn.Tanh(), nn.Linear(8, 1)).cuda()
    optimizer = torch.optim.AdamW(model.parameters(), lr=.025)
    for _ in range(240):
        guard.check()
        optimizer.zero_grad()
        loss = F.binary_cross_entropy_with_logits(model(x).flatten(), y)
        loss.backward()
        optimizer.step()
    with torch.no_grad():
        logits = model(vx).flatten()
        change = (logits.abs() > 1.4) & ((logits > 0) != (vx[:, 0] > 0))
        print("samples", len(x), len(vx), "changes", int(change.sum()))
        print("saved", ((vx[:, 0] > 0) == vy).float().mean().item(),
              "network", ((logits > 0) == vy).float().mean().item(),
              "gated", ((torch.where(change, logits, vx[:, 0]) > 0) == vy).float().mean().item())
        for i in range(4):
            print("probe", *vx[i].tolist(), logits[i].item())
    return {"partial": model}
