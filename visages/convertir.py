"""Convertit MagFace iResNet50 (PyTorch) en ONNX, à la construction de l'image seulement.

    python convertir.py magface.pth magface.onnx

Le fichier des auteurs est lu avec `weights_only=True` : des nombres, jamais du code. 4 % des poids
sont si petits (< 1e-20) qu'ils ralentissent beaucoup le processeur : mis à zéro, le modèle va
5 fois plus vite et l'écart mesuré sur sa réponse est nul.
"""
import sys

import torch
from torch import nn

EPS = 2e-5


class Block(nn.Module):
    def __init__(self, i, o, stride=1, down=None):
        super().__init__()
        self.bn1, self.conv1 = nn.BatchNorm2d(i, EPS), nn.Conv2d(i, o, 3, 1, 1, bias=False)
        self.bn2, self.prelu = nn.BatchNorm2d(o, EPS), nn.PReLU(o)
        self.conv2, self.bn3 = nn.Conv2d(o, o, 3, stride, 1, bias=False), nn.BatchNorm2d(o, EPS)
        self.downsample = down

    def forward(self, x):
        y = self.bn3(self.conv2(self.prelu(self.bn2(self.conv1(self.bn1(x))))))
        return y + (x if self.downsample is None else self.downsample(x))


class IResNet50(nn.Module):
    def __init__(self):
        super().__init__()
        self.conv1, self.bn1, self.prelu = nn.Conv2d(3, 64, 3, 1, 1, bias=False), nn.BatchNorm2d(64, EPS), nn.PReLU(64)
        i = 64
        for k, (o, n) in enumerate([(64, 3), (128, 4), (256, 14), (512, 3)], 1):
            down = nn.Sequential(nn.Conv2d(i, o, 1, 2, bias=False), nn.BatchNorm2d(o, EPS))
            setattr(self, f"layer{k}", nn.Sequential(Block(i, o, 2, down), *[Block(o, o) for _ in range(n - 1)]))
            i = o
        self.bn2, self.fc, self.features = nn.BatchNorm2d(512, EPS), nn.Linear(512 * 49, 512), nn.BatchNorm1d(512, EPS)

    def forward(self, x):
        x = self.prelu(self.bn1(self.conv1(x)))
        x = self.layer4(self.layer3(self.layer2(self.layer1(x))))
        return self.features(self.fc(self.bn2(x).flatten(1)))


def main(src, dst):
    state = torch.load(src, map_location="cpu", weights_only=True)["state_dict"]
    prefix = "features.module."
    state = {k.removeprefix(prefix): v for k, v in state.items() if k.startswith(prefix)}
    for v in state.values():
        if v.is_floating_point():
            v[v.abs() < 1e-20] = 0
    model = IResNet50()
    model.load_state_dict(state)  # strict : la moindre différence d'architecture arrête tout
    torch.onnx.export(model.eval(), torch.zeros(1, 3, 112, 112), dst, input_names=["x"], dynamo=False)


if __name__ == "__main__":
    main(*sys.argv[1:])
