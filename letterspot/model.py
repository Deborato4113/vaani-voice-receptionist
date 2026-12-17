"""A small CNN over log-mel features: ~290k parameters, a few ms per clip on a laptop CPU."""

from __future__ import annotations

import torch
from torch import nn


def block(cin: int, cout: int) -> nn.Sequential:
    return nn.Sequential(
        nn.Conv2d(cin, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
        nn.Conv2d(cout, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
        nn.MaxPool2d(2),
    )


class LetterNet(nn.Module):
    def __init__(self, n_classes: int = 26, width: int = 32, dropout: float = 0.3):
        super().__init__()
        self.body = nn.Sequential(block(1, width), block(width, width * 2), block(width * 2, width * 4))
        self.head = nn.Sequential(nn.AdaptiveAvgPool2d(1), nn.Flatten(), nn.Dropout(dropout),
                                  nn.Linear(width * 4, n_classes))

    def forward(self, x: torch.Tensor) -> torch.Tensor:  # x: (batch, 1, mels, frames)
        return self.head(self.body(x))
