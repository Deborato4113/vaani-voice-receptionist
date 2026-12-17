"""Record every end-of-turn decision as a WAV clip, for labelling and training.

Turn on with TURN_CLIP_LOG=1. Each time the turn model decides whether the
caller has finished, the audio it looked at is saved to data/turn_clips/:

    20261214-174501-123_complete_p0.83.wav
                        ^ model's guess  ^ its confidence that the turn was complete

Then label them with scripts/label_turns.py. (Pipecat's own clip logging uses
':' in file names, which Windows can't save, so this replaces it.)
"""

from __future__ import annotations

import threading
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3

CLIP_DIR = Path(__file__).resolve().parents[1] / "data" / "turn_clips"
MODEL_RATE = 16000


def save_wav(path: Path, audio: np.ndarray, rate: int = MODEL_RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(np.rint(audio * 32767), -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())


class RecordingSmartTurnAnalyzer(LocalSmartTurnAnalyzerV3):
    def __init__(self, *args, clip_dir: Path = CLIP_DIR, **kwargs):
        super().__init__(*args, **kwargs)
        self._log_data = False  # never use Pipecat's own (Windows-unsafe) logging
        self._clip_dir = clip_dir

    def _predict_endpoint(self, audio_array: np.ndarray) -> dict:
        result = super()._predict_endpoint(audio_array)
        audio16k = self._resample_to_model_rate(audio_array)  # store at the model's own rate
        label = "complete" if result["prediction"] == 1 else "incomplete"
        name = f"{datetime.now():%Y%m%d-%H%M%S-%f}"[:-3] + f"_{label}_p{result['probability']:.2f}.wav"
        threading.Thread(target=save_wav, args=(self._clip_dir / name, audio16k.copy()), daemon=True).start()
        return result
