"""Leading silence is cut from the start of each reply, and only there."""

import asyncio

import numpy as np
from pipecat.frames.frames import TTSAudioRawFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from receptionist.trim_silence import LeadingSilenceTrimmer

SR = 24000


def pcm(secs, loud=False):
    n = int(SR * secs)
    x = (np.sin(np.arange(n) / 5) * 8000).astype(np.int16) if loud else (np.random.default_rng(0).integers(-40, 40, n)).astype(np.int16)
    return x.tobytes()


def run(frames, **kw):
    t = LeadingSilenceTrimmer(**kw)
    out = []

    async def capture(f, d=FrameDirection.DOWNSTREAM):
        out.append(f)

    t.push_frame = capture

    async def go():
        orig = FrameProcessor.process_frame

        async def noop(self, f, d):
            return None
        FrameProcessor.process_frame = noop
        try:
            for f in frames:
                await t.process_frame(f, FrameDirection.DOWNSTREAM)
        finally:
            FrameProcessor.process_frame = orig

    asyncio.run(go())
    return out, t


def frame(audio, ctx):
    return TTSAudioRawFrame(audio=audio, sample_rate=SR, num_channels=1, context_id=ctx)


def secs(frames):
    return sum(len(f.audio) for f in frames) / 2 / SR


def test_quiet_start_is_cut_and_speech_kept():
    out, t = run([frame(pcm(0.2), "a"), frame(pcm(0.15) + pcm(0.3, True), "a"), frame(pcm(0.3, True), "a")])
    assert 0.6 < secs(out) < 0.66            # 0.35 s of silence gone, 30 ms kept before the first sound
    assert abs(t.total_cut - 0.32) < 0.02


def test_pauses_inside_a_reply_are_left_alone():
    out, _ = run([frame(pcm(0.3, True), "a"), frame(pcm(0.4), "a"), frame(pcm(0.3, True), "a")])
    assert abs(secs(out) - 1.0) < 0.001


def test_each_reply_trimmed_separately_and_never_more_than_the_cap():
    out, t = run([frame(pcm(0.3) + pcm(0.2, True), "a"), frame(pcm(2.0) + pcm(0.2, True), "b")], max_trim_secs=0.8)
    assert abs(t.total_cut - (0.27 + 0.8)) < 0.02
