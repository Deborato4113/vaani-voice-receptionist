"""LetterSpot inside the call: when it steps in, and when it stays out of the way."""

import asyncio
from types import SimpleNamespace

import numpy as np
from pipecat.frames.frames import InputAudioRawFrame, TranscriptionFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from receptionist.letter_tap import LetterTap, is_not_a_letter, split_letters

SR = 16000


def burst(secs=0.3, f=300.0):
    t = np.arange(int(SR * secs)) / SR
    return (0.4 * np.sin(2 * np.pi * f * t) * np.hanning(len(t))).astype("float32")


def gap(secs=0.3):
    return np.zeros(int(SR * secs), "float32")


def test_split_at_pauses():
    x = np.concatenate([gap(0.2), burst(), gap(), burst(0.25), gap(), burst(0.35), gap(0.2)])
    assert len(split_letters(x)) == 3
    assert split_letters(np.zeros(SR, "float32")) == []


def test_which_transcripts_get_a_second_opinion():
    for t in ["Hello", "Mm-hmm", "Yes", "You are right", "Cool", "and"]:
        assert is_not_a_letter(t), t
    for t in ["D E B", "R", "R for Red", "আমার নাম দেবরাত", "I would like to book it tomorrow please",
              "for"]:
        assert not is_not_a_letter(t), t


class FakeSpotter:
    def __init__(self, letters, conf=0.9):
        self.letters, self.conf, self.i = list(letters), conf, 0

    def scores(self, x):
        L = self.letters[self.i % len(self.letters)]
        self.i += 1
        return [(L, self.conf), ("Z", 0.01)]


def run(tap: LetterTap, audio: np.ndarray, text: str, times=None) -> str:
    out = []

    async def capture(frame, direction=FrameDirection.DOWNSTREAM):
        out.append(frame)

    tap.push_frame = capture

    async def go():
        orig = FrameProcessor.process_frame

        async def noop(self, frame, direction):
            return None
        FrameProcessor.process_frame = noop
        try:
            pcm = (audio * 32767).astype(np.int16).tobytes()
            for k in range(0, len(pcm), 640):
                await tap.process_frame(InputAudioRawFrame(audio=pcm[k:k + 640], sample_rate=SR, num_channels=1),
                                        FrameDirection.DOWNSTREAM)
            result = SimpleNamespace(data=SimpleNamespace(speech_start=times[0], speech_end=times[1])) if times else None
            await tap.process_frame(TranscriptionFrame(text, "", "", result=result), FrameDirection.DOWNSTREAM)
        finally:
            FrameProcessor.process_frame = orig

    asyncio.run(go())
    return [f for f in out if isinstance(f, TranscriptionFrame)][0].text


two_letters = np.concatenate([gap(0.3), burst(), gap(), burst(), gap(0.3)])


def test_non_letter_is_replaced_while_spelling():
    tap = LetterTap(active=lambda: True, spotter=FakeSpotter("RY"))
    assert run(tap, two_letters, "You are right") == "R Y"


def test_sarvam_times_pick_the_right_audio():
    noise_then_letters = np.concatenate([burst(0.4, 200), gap(1.0), two_letters])
    tap = LetterTap(active=lambda: True, spotter=FakeSpotter("RY"))
    start = 1.4
    assert run(tap, noise_then_letters, "You are right", times=(start, len(noise_then_letters) / SR)) == "R Y"


def test_left_alone_when_not_spelling_or_unsure_or_already_letters():
    assert run(LetterTap(active=lambda: False, spotter=FakeSpotter("RY")), two_letters, "You are right") == "You are right"
    assert run(LetterTap(active=lambda: True, spotter=FakeSpotter("RY", conf=0.05)), two_letters, "Hello") == "Hello"
    assert run(LetterTap(active=lambda: True, spotter=FakeSpotter("RY")), two_letters, "D E") == "D E"
    assert run(LetterTap(active=lambda: True, spotter=FakeSpotter("RY")), two_letters, "আমার নাম") == "আমার নাম"


def test_spell_request_is_recognised():
    from bot import SPELL_ASK

    for q in ["Could you spell your name?", "দয়া করে নামের বানান বলবেন?", "Naam ki spelling bataiye?",
              'যেমন "D for Dog"', "अपने नाम के अक्षर बताइए?"]:
        assert SPELL_ASK.search(q), q
    assert not SPELL_ASK.search("Kal 10 AM chalega?")
