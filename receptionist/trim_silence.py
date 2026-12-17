"""Cut the quiet start off each spoken reply.

Sarvam's audio for a reply begins with 0.2-0.5 s of near-silence (pipecat logs it as
"TTFA ... leading silence"). The caller hears that as Priya being slow to answer, on every turn.
Only the start of each reply is trimmed; the pauses between its sentences are left alone.
"""

from __future__ import annotations

import numpy as np
from loguru import logger
from pipecat.frames.frames import Frame, TTSAudioRawFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor


def first_sound(audio: bytes, channels: int, threshold: int) -> int | None:
    """Byte offset of the first sample louder than threshold (16-bit PCM), or None if it's all quiet."""
    x = np.frombuffer(audio, dtype=np.int16)
    loud = np.flatnonzero(np.abs(x.astype(np.int32)) > threshold)
    if len(loud) == 0:
        return None
    sample = int(loud[0]) // channels * channels  # start of that frame, across channels
    return sample * 2


class LeadingSilenceTrimmer(FrameProcessor):
    def __init__(self, threshold: int = 300, keep_secs: float = 0.03, max_trim_secs: float = 0.8, **kwargs):
        """threshold: 16-bit level counted as sound (~-40 dBFS); keep_secs: kept before the first sound
        so the first syllable isn't clipped; max_trim_secs: never cut more than this."""
        super().__init__(**kwargs)
        self.threshold, self.keep_secs, self.max_trim_secs = threshold, keep_secs, max_trim_secs
        self._ctx: str | None = None   # reply being trimmed
        self._done: set = set()        # replies whose first sound already went out
        self._cut = 0.0                # seconds cut from the current reply
        self.total_cut = 0.0

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if not isinstance(frame, TTSAudioRawFrame) or frame.context_id in self._done:
            return await self.push_frame(frame, direction)
        if frame.context_id != self._ctx:
            self._ctx, self._cut = frame.context_id, 0.0
        bytes_per_sec = frame.sample_rate * frame.num_channels * 2
        start = first_sound(frame.audio, frame.num_channels, self.threshold)
        room = self.max_trim_secs - self._cut
        if start is None and len(frame.audio) / bytes_per_sec <= room:
            self._cut += len(frame.audio) / bytes_per_sec  # all quiet: drop it
            return
        if start is None:
            start = len(frame.audio)
        keep = int(self.keep_secs * frame.sample_rate) * frame.num_channels * 2
        start = max(0, min(start - keep, int(room * frame.sample_rate) * frame.num_channels * 2))
        start -= start % (2 * frame.num_channels)
        self._cut += start / bytes_per_sec
        self.total_cut += self._cut
        self._done.add(frame.context_id)
        if len(self._done) > 500:
            self._done = {frame.context_id}
        if self._cut > 0.05:
            logger.debug(f"trimmed {self._cut:.2f}s of silence before the reply")
        if start:
            frame = TTSAudioRawFrame(audio=frame.audio[start:], sample_rate=frame.sample_rate,
                                     num_channels=frame.num_channels, context_id=frame.context_id)
        await self.push_frame(frame, direction)
