"""Find the clips, split them by speaker, and feed them to training with augmentation.

Folders:  data/human/<person>/<LETTER>/*.wav   data/tts/<voice>_<lang>/<LETTER>/*.wav
The split is by speaker, never by clip: a voice in the test set is never heard in training,
so the accuracy is what a new caller would get.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from letterspot.audio import augment, features, fit, load
from letterspot.labels import LETTERS

DATA = Path(__file__).resolve().parent / "data"
INDEX = {L: i for i, L in enumerate(LETTERS)}


@dataclass
class Clip:
    path: Path
    letter: str
    speaker: str   # "human:akash" or "tts:priya"
    source: str    # "human" or "tts"


def find_clips(root: Path = DATA) -> list[Clip]:
    clips = []
    for source in ("human", "tts"):
        for spk_dir in sorted((root / source).glob("*")) if (root / source).exists() else []:
            name = spk_dir.name.split("_")[0] if source == "tts" else spk_dir.name  # one voice, any language
            for wav in sorted(spk_dir.glob("*/*.wav")):
                if wav.parent.name in INDEX:
                    clips.append(Clip(wav, wav.parent.name, f"{source}:{name}", source))
    return clips


def split(clips: list[Clip], test_speakers: list[str] | None, val_voices: int = 2, seed: int = 7):
    """train / val / test. Test = the named people (default: every recorded person);
    val = a couple of TTS voices held out, to pick the best epoch without touching test."""
    humans = sorted({c.speaker for c in clips if c.source == "human"})
    # None: every recorded person is test; []: nobody (train on everyone, for the live model)
    test = set(humans) if test_speakers is None else {f"human:{s}" for s in test_speakers}
    voices = sorted({c.speaker for c in clips if c.source == "tts"})
    val = set(random.Random(seed).sample(voices, min(val_voices, max(0, len(voices) - 1))))
    tr = [c for c in clips if c.speaker not in test | val]
    va = [c for c in clips if c.speaker in val]
    te = [c for c in clips if c.speaker in test]
    return tr, va, te


class LetterSet:
    """A torch-style dataset; `repeat` serves each training clip several times with fresh augmentation."""

    def __init__(self, clips: list[Clip], train: bool, repeat: int = 1, seed: int = 0):
        self.clips, self.train, self.repeat = clips, train, repeat
        self.audio = [load(c.path) for c in clips]
        self.rng = np.random.default_rng(seed)
        self.noises = self.audio if train else None  # other clips double as background talk

    def __len__(self):
        return len(self.clips) * (self.repeat if self.train else 1)

    def __getitem__(self, i):
        k = i % len(self.clips)
        x = self.audio[k]
        x = augment(x, self.rng, self.noises) if self.train else fit(x)
        return features(x)[None], INDEX[self.clips[k].letter]
