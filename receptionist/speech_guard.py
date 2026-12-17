"""Clean the LLM's words before they are spoken (and before they go into the chat history).

Free-tier models sometimes degenerate mid-reply into pages of "... … We... Okay..."
or write stage directions like "(Waiting for the caller's response.)". Spoken, that is
silence or nonsense; Deepgram's voice even rejects it. Worse, once it is in the history
the model copies its own junk on the next turn.

SpeechGuard sits between the LLM and the voice. Text is cleaned as it streams:
  - runs of dots and ellipses, non-breaking spaces and blank lines are removed,
  - anything in (round brackets) or [square brackets] is dropped (stage directions),
  - if a reply turns into junk, the rest of that reply is cut off,
  - a reply ends at its first question mark: Priya asks one thing, then waits. Models sometimes
    carry on and answer their own question ("Which time? ... Great. May I have your name?").
Because the history is built from what is actually spoken, it stays clean too.
"""

from __future__ import annotations

import re

from loguru import logger

from pipecat.frames.frames import (
    Frame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    TranscriptionFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from receptionist.letters import spell_out

JUNK_RUN = re.compile(r"(?:\.\s*){2,}|…+|[   ]+")


class SpeechCleaner:
    """The cleaning logic, kept separate from Pipecat so it can be tested on plain strings."""

    def __init__(self, max_junk_chars: int = 40):
        self.max_junk_chars = max_junk_chars
        self.reset()

    def reset(self) -> None:
        self.depth = 0          # inside ( ) or [ ] when > 0
        self.letters = 0        # real letters kept in this reply
        self.junk = 0           # junk characters dropped in this reply
        self.cut = False        # reply has been cut off
        self.asked = False      # the reply has asked its question and must now stop
        self.pending_space = False

    def feed(self, chunk: str) -> str:
        """Clean one streamed piece of a reply. Returns what may be spoken ("" for nothing)."""
        if self.cut or self.asked:
            return ""
        out = []
        for ch in chunk:
            if ch in "([":
                self.depth += 1
                continue
            if ch in ")]":
                self.depth = max(0, self.depth - 1)
                continue
            if self.depth:
                continue
            out.append(ch)
        text = "".join(out)

        before = len(text)
        text = JUNK_RUN.sub(" ", text)
        text = re.sub(r"\s*\n\s*", " ", text)
        self.junk += sum(1 for c in chunk if c in ".…\n  ") - text.count(".")
        self.letters += sum(c.isalpha() for c in text)

        # A reply that is mostly junk has degenerated: stop it here.
        if self.junk > self.max_junk_chars and self.junk > 2 * max(self.letters, 1):
            self.cut = True
            return ""
        if before and not text.strip():
            return " " if text else ""
        text = re.sub(r" {2,}", " ", text)
        if "?" in text:
            self.asked = True
            text = text[: text.index("?") + 1]
        return text


SPELLED_PAIRS = re.compile(r"\b[A-Z] (?:for|as in) [A-Za-z]+")


class SpeechGuard(FrameProcessor):
    def __init__(self, on_question=None, hold=None, **kwargs):
        """on_question: called once when a reply asks the caller something.
        hold: returns True while the caller is mid-spelling; replies started then are not spoken."""
        super().__init__(**kwargs)
        self._hold = hold
        self._cleaner = SpeechCleaner()
        self._warned = False
        self._on_question = on_question
        self._said = ""        # this reply so far
        self._muted = False    # the reply started spelling letters out; say no more of it

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMFullResponseStartFrame):
            self._cleaner.reset()
            self._warned = False
            self._said, self._muted = "", bool(self._hold and self._hold())
            if self._muted:
                logger.debug("caller is spelling; this reply stays silent")
        elif isinstance(frame, LLMTextFrame):
            if self._muted:
                return
            self._said += frame.text
            if len(SPELLED_PAIRS.findall(self._said)) >= 3:
                # The model is spelling a name itself ("D for Dog, E for Egg, ..."): it only ever
                # guesses, and the caller hears a wrong spelling. Names are spelled by the read-back.
                self._muted = True
                logger.warning("reply started spelling letters out; cut it off")
                return
            text = self._cleaner.feed(frame.text)
            if self._cleaner.asked and not self._warned:
                self._warned = True
                logger.debug("reply stopped after its first question")
                if self._on_question:
                    self._on_question(self._said)
            if self._cleaner.cut and not self._warned:
                self._warned = True
                logger.warning("LLM reply degenerated into junk; cut it off")
            if text:
                await self.push_frame(LLMTextFrame(text), direction)
            return
        elif isinstance(frame, LLMFullResponseEndFrame):
            self._cleaner.reset()
        await self.push_frame(frame, direction)


class SpellingFixer(FrameProcessor):
    """Between speech-to-text and the model: spoken letter names ("सी एच ए यू") become C H A U."""

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, TranscriptionFrame) and frame.text:
            fixed = spell_out(frame.text)
            if fixed != frame.text:
                logger.debug(f"spelling: {frame.text!r} -> {fixed!r}")
                frame.text = fixed
        await self.push_frame(frame, direction)
