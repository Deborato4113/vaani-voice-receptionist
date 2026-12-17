"""LetterSpot inside the call: a second opinion on spoken letters.

Between speech-to-text and the conversation. While the caller is spelling, if speech-to-text
returns something that is not a letter ("Hello", "Yes", "Mm-hmm", "You are right"), the
matching audio is cut into letters and LetterSpot names them. When speech-to-text did hear a
letter, it is kept. This is the rule measured offline (letterspot.evaluate): on phone-quality
audio from two speakers it never trained on, it took letter accuracy from 85.6% to 92.3%.

Off automatically if PyTorch or the trained model (letterspot/out/letterspot.pt) is missing.
"""

from __future__ import annotations

import os
import re
from collections import deque
from pathlib import Path

import numpy as np
from loguru import logger
from pipecat.frames.frames import Frame, InputAudioRawFrame, TranscriptionFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

MODEL = Path(__file__).resolve().parents[1] / "letterspot" / "out" / "letterspot.pt"
SR = 16000
KEEP_SECS = 12.0
# Common words speech-to-text writes instead of a letter. Treated as "not a letter", even where a
# letter sounds similar ("yes" ~ S), because LetterSpot judges these better (see the baseline).
NOT_LETTERS = {"yes", "yeah", "ok", "okay", "and", "hello", "hi", "hmm", "mm", "hmm", "cool", "in", "key", "no",
               "you", "are", "right", "the", "a", "an", "is", "it", "be", "see", "why", "oh", "ah", "uh"}


def split_letters(x: np.ndarray, sr: int = SR, min_gap: float = 0.12) -> list[np.ndarray]:
    """Cut audio of separately spoken letters ("D ... E ... B") at the pauses between them."""
    hop = int(0.02 * sr)
    if len(x) < hop:
        return []
    n = len(x) // hop
    rms = np.sqrt(np.mean(x[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-10)
    voiced = rms > max(rms.max() * 0.12, 0.004)
    chunks, start, gap = [], None, 0
    for i, v in enumerate(voiced):
        if v:
            if start is None:
                start = i
            gap = 0
        elif start is not None:
            gap += 1
            if gap * 0.02 >= min_gap:
                chunks.append((start, i - gap + 1))
                start, gap = None, 0
    if start is not None:
        chunks.append((start, n - gap))
    pad = int(0.06 * sr)
    out = []
    for a, b in chunks:
        if (b - a) * 0.02 < 0.08:  # a click, not a letter
            continue
        out.append(x[max(0, a * hop - pad): min(len(x), b * hop + pad)])
    return out


def is_not_a_letter(text: str) -> bool:
    """Short English-only transcripts that aren't letters: worth a second opinion."""
    if re.search(r"[^\x00-\x7F]", text):  # Indian-script text is a real sentence
        return False
    words = re.findall(r"[A-Za-z]+", text)
    if not words or len(words) > 3:
        return False
    if any(len(w) == 1 for w in words):  # speech-to-text already wrote letters
        return False
    if any(w.lower() in ("for", "as") for w in words):  # "D for Dog" is handled by the word
        return False
    return all(w.lower() in NOT_LETTERS or len(w) <= 6 for w in words)


class LetterTap(FrameProcessor):
    def __init__(self, active, spotter=None, min_conf: float | None = None, **kwargs):
        """active: returns True while the caller is spelling (or was just asked to)."""
        super().__init__(**kwargs)
        self._active = active
        self._spotter = spotter
        # The measured rule had no threshold: LetterSpot decides whenever speech-to-text heard no letter.
        # A low floor only rejects noise (a random guess among 26 letters scores ~0.04).
        self._min_conf = float(os.getenv("LETTERSPOT_MIN_CONF", "0.12")) if min_conf is None else min_conf
        self._audio: deque[np.ndarray] = deque()
        self._samples = 0          # 16 kHz samples kept in the buffer
        self._total = 0            # 16 kHz samples seen since the call started
        self._last_cut = 0         # where the previous transcription's audio ended

    @staticmethod
    def load():
        """A LetterTap with the trained model, or None (and Vaani carries on without it)."""
        if not MODEL.exists():
            logger.info("LetterSpot: no trained model at letterspot/out/letterspot.pt; letters use speech-to-text only")
            return None
        try:
            from letterspot.predict import LetterSpotter

            spotter = LetterSpotter(MODEL)
        except Exception as e:  # PyTorch or scipy not installed, or an old model file
            logger.warning(f"LetterSpot not loaded ({e}); letters use speech-to-text only")
            return None
        logger.info("LetterSpot loaded: second opinion on spoken letters")
        return spotter

    def _add_audio(self, frame: InputAudioRawFrame) -> None:
        x = np.frombuffer(frame.audio, dtype=np.int16).astype("float32") / 32768
        if frame.num_channels > 1:
            x = x.reshape(-1, frame.num_channels).mean(axis=1)
        if frame.sample_rate != SR:
            idx = np.arange(0, len(x), frame.sample_rate / SR)
            x = np.interp(idx, np.arange(len(x)), x).astype("float32")
        self._audio.append(x)
        self._samples += len(x)
        self._total += len(x)
        while self._samples > KEEP_SECS * SR and len(self._audio) > 1:
            self._samples -= len(self._audio.popleft())

    def _span(self, frame: TranscriptionFrame) -> np.ndarray:
        """The audio this transcription came from: Sarvam's own times when it gives them."""
        buf = np.concatenate(list(self._audio)) if self._audio else np.zeros(0, "float32")
        first = self._total - len(buf)  # call position of buf[0]
        data = getattr(frame.result, "data", frame.result)
        s, e = getattr(data, "speech_start", None), getattr(data, "speech_end", None)
        if isinstance(s, (int, float)) and isinstance(e, (int, float)) and e > s and e * SR <= self._total + SR:
            a, b = int((s - 0.15) * SR), int((e + 0.15) * SR)
        else:  # no times: everything since the last transcription
            a, b = self._last_cut, self._total
        self._last_cut = self._total
        a, b = max(a, first), min(b, self._total)
        return buf[a - first: b - first] if b > a else np.zeros(0, "float32")

    def second_opinion(self, text: str, audio: np.ndarray) -> str | None:
        """Letters LetterSpot hears in the audio, or None if it isn't sure."""
        chunks = split_letters(audio)
        if not 1 <= len(chunks) <= 8 or any(len(c) > 1.2 * SR for c in chunks):
            return None
        picks = [self._spotter.scores(c)[0] for c in chunks]
        if min(p for _, p in picks) < self._min_conf:
            return None
        return " ".join(L for L, _ in picks)

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, InputAudioRawFrame):
            self._add_audio(frame)
        elif isinstance(frame, TranscriptionFrame) and frame.text:
            audio = self._span(frame)
            if self._spotter and self._active() and is_not_a_letter(frame.text):
                letters = self.second_opinion(frame.text, audio)
                if letters:
                    logger.info(f"LetterSpot: speech-to-text heard {frame.text!r}, letters {letters!r}")
                    frame.text = letters
        await self.push_frame(frame, direction)
