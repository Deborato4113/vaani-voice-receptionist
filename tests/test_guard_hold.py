"""SpeechGuard keeps quiet while the caller is spelling, and speaks normally otherwise."""

import asyncio

from pipecat.frames.frames import LLMFullResponseEndFrame, LLMFullResponseStartFrame, LLMTextFrame
from pipecat.processors.frame_processor import FrameDirection

from receptionist.speech_guard import SpeechGuard


def spoken(hold_value: bool, chunks: list[str]) -> str:
    guard = SpeechGuard(hold=lambda: hold_value)
    out: list[str] = []

    async def capture(frame, direction=FrameDirection.DOWNSTREAM):
        if isinstance(frame, LLMTextFrame):
            out.append(frame.text)

    guard.push_frame = capture

    async def run():
        from pipecat.processors.frame_processor import FrameProcessor

        async def noop(self, frame, direction):
            return None
        orig = FrameProcessor.process_frame
        FrameProcessor.process_frame = noop  # skip the base class bookkeeping (no pipeline here)
        try:
            await guard.process_frame(LLMFullResponseStartFrame(), FrameDirection.DOWNSTREAM)
            for c in chunks:
                await guard.process_frame(LLMTextFrame(c), FrameDirection.DOWNSTREAM)
            await guard.process_frame(LLMFullResponseEndFrame(), FrameDirection.DOWNSTREAM)
        finally:
            FrameProcessor.process_frame = orig

    asyncio.run(run())
    return "".join(out)


def test_reply_is_silent_while_caller_spells():
    assert spoken(True, ["Please continue ", "with the next letter."]) == ""


def test_reply_is_spoken_otherwise():
    assert "Kal 10 AM" in spoken(False, ["Kal 10 AM ", "free hai. Chalega?"])


def test_model_spelling_a_name_is_cut():
    said = spoken(False, ["Theek hai. ", "D for Dog E for Egg ", "B for Boy A for Apple"])
    assert "Boy" not in said and "Apple" not in said
