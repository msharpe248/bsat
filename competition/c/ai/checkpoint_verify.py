"""CPU-only audit of the shipped PyTorch parameters against their C exports."""
from pathlib import Path
import re
import sys

import torch

from backbone_train import Phase

AI = Path(__file__).resolve().parent


def arrays(name):
    text = (AI/"models"/(name+".h")).read_text()
    for key, part in re.findall(r"(\w+)(?:\[\d+\])+ = \{(.*?)\};", text, re.S):
        yield key, torch.tensor([float(x) for x in part.replace("f", "").replace("{", "").replace("}", "").split(",")
                                 if x.strip()])


def load(name):
    return torch.load(AI/"checkpoints"/(name+".pt"), weights_only=True, map_location="cpu")


def backbone(output):
    """The first run exported every float32 parameter directly to C."""
    values = dict(arrays("backbone"))["backbone_weights"].reshape(3, 120)
    states = {}
    for name, row in zip(("pooled", "planted", "listcolor"), values):
        model = Phase()
        torch.nn.utils.vector_to_parameters(row, model.parameters())
        states[name] = model.state_dict()
    torch.save(states, output)


def parameters(name, ckpt):
    if name == "backbone":
        chunks = []
        for key in ("pooled", "planted", "listcolor"):
            model = Phase()
            model.load_state_dict(ckpt[key])
            chunks.append(torch.nn.utils.parameters_to_vector(model.parameters()))
        yield "backbone_weights", torch.cat(chunks)
    elif name in ("heap", "horizon", "stall"):
        for key in ("low", "high", "mean", "scale"):
            yield name+"_"+key, ckpt[key]
        models = [ckpt["student"]] if name == "stall" else ckpt["models"]
        for i in (0, 2):
            for k in ("weight", "bias"):
                yield f"{name}_{k}{i}", torch.stack([m[f"{i}.{k}"] for m in models])
    elif name in ("general", "general_policy"):
        for i, key in enumerate(("hidden", "out") if name == "general" else ("policy", "action")):
            w = ckpt[f"{2*i}.weight"]
            if name == "general":
                scale = w.abs().amax(1).clamp_min(1e-9)/127
                w = (w/scale[:, None]).round().T
                yield "general_"+key+"_scale", scale
            yield "general_"+key, w
            yield "general_"+key+"_bias", ckpt[f"{2*i}.bias"]
    else:
        for key, state in ckpt.items():
            if name == "online" and key != "online":
                continue
            for param, value in state.items():
                yield "ai_"+key+"_"+param.replace(".", "_"), value


def verify():
    torch.set_num_threads(1)
    for path in sorted((AI/"models").glob("*.h")):
        name = path.stem
        exported = dict(arrays(name))
        for key, value in parameters(name, load(name)):
            expected = exported.pop(key)
            torch.testing.assert_close(expected, value.detach().flatten().float(), rtol=1e-6, atol=1e-8,
                                       msg=f"{name} {key}")
        if set(exported) != ({"ai_online_min", "ai_online_max"} if name == "online" else set()):
            raise ValueError((name, list(exported)))
        print(name, "verified")
    teacher = load("teacher")
    if not teacher or not all(t.isfinite().all() for t in teacher.values()):
        raise ValueError("invalid offline teacher")
    print("offline teacher loaded")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "recover-backbone":
        backbone(Path(sys.argv[2]))
    else:
        verify()
