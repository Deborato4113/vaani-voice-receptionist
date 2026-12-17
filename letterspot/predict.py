"""Load the trained model and name the letter in a clip.

    python -m letterspot.predict some_clip.wav
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import torch

from letterspot.audio import features, fit, load, trim
from letterspot.model import LetterNet

MODEL = Path(__file__).resolve().parent / "out" / "letterspot.pt"


class LetterSpotter:
    def __init__(self, path: str | Path = MODEL):
        ck = torch.load(path, map_location="cpu")
        self.letters = ck["letters"]
        self.model = LetterNet(len(self.letters), ck["width"])
        self.model.load_state_dict(ck["state"])
        self.model.eval()

    def scores(self, x: np.ndarray) -> list[tuple[str, float]]:
        """All letters with probabilities, best first. x: 16 kHz mono float audio."""
        f = torch.from_numpy(features(fit(trim(x))))[None, None]
        with torch.no_grad():
            p = torch.softmax(self.model(f), 1)[0].numpy()
        order = np.argsort(-p)
        return [(self.letters[i], float(p[i])) for i in order]


def main():
    spotter = LetterSpotter()
    for f in sys.argv[1:]:
        top = spotter.scores(load(f))[:3]
        print(f"{f}: " + "  ".join(f"{L} {p:.0%}" for L, p in top))


if __name__ == "__main__":
    main()
