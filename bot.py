"""Voice receptionist: browser (WebRTC) or phone, built on Pipecat.

    python bot.py            # open http://localhost:7860 and talk
    python bot.py --check    # build the pipeline without connecting (no keys needed)

Design choices that target the three goals:

Natural turn-taking
  - Silero VAD notices speech quickly (stop_secs 0.2).
  - Smart Turn v3 (a small audio model) decides whether the caller has finished
    or is only pausing, instead of a fixed silence timer. A fine-tuned model can
    be swapped in with SMART_TURN_MODEL_PATH.
  - While the bot speaks, the caller must say 2+ words to interrupt it, so "hmm"
    or background noise doesn't cut it off. The bot stops at once when they do.
  - A short filler ("Ek second...") covers tool calls so there are no dead gaps.

Latency
  - Everything streams: Deepgram STT, Groq LLM tokens, ElevenLabs Flash audio.
  - Every turn's delay is logged with a per-stage breakdown to logs/latency.jsonl.
    `python scripts/latency_report.py` prints p50 / p95.

Task completion
  - The LLM only talks; receptionist/booking.py checks every rule and books.
  - Booking is two steps (prepare -> read back -> confirm), enforced in code.
  - The caller can't interrupt while a tool runs, so half-finished calls can't happen.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import re
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from loguru import logger

from pipecat.audio.turn.smart_turn.base_smart_turn import SmartTurnParams
from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.frames.frames import EndFrame, FunctionCallResultProperties, LLMRunFrame, TTSSpeakFrame
from pipecat.observers.user_bot_latency_observer import UserBotLatencyObserver
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.runner.types import RunnerArguments
from pipecat.runner.utils import create_transport
from pipecat.services.llm_service import FunctionCallParams
from pipecat.transports.base_transport import BaseTransport, TransportParams
from pipecat.turns.user_mute import FunctionCallUserMuteStrategy
from pipecat.turns.user_start import MinWordsUserTurnStartStrategy
from pipecat.turns.user_stop import TurnAnalyzerUserTurnStopStrategy
from pipecat.turns.user_turn_strategies import UserTurnStrategies, default_user_turn_start_strategies
from pipecat.workers.runner import WorkerRunner

from receptionist import Business, BookingEngine, GoogleCalendar, LocalCalendar
from receptionist.languages import SPOKEN_NAME, asks_to_switch, choice_greeting, named_language
from receptionist.languages import detect as detect_language, filler_for
from receptionist.guard import CallCounter, CallGuard, mask_phones
from receptionist.letter_tap import LetterTap
from receptionist.trim_silence import LeadingSilenceTrimmer
from receptionist.notify import cancellation_text, confirmation_text, make_notifier
from receptionist.prompt import build_system_prompt
from receptionist.speech_guard import SpeechGuard, SpellingFixer
from receptionist.telephony import transfer_call
from receptionist.tools import call_tool, pipecat_tools

load_dotenv(override=True)

if os.getenv("LOG_PHONES", "mask") != "show":
    # Logs get pasted into chats and issues: phone numbers in them become 97XXXXX530.
    logger.configure(patcher=lambda record: record.update(message=mask_phones(record["message"])))

ROOT = Path(__file__).resolve().parent
LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(exist_ok=True)
BUSINESS = Business.load(os.getenv("BUSINESS_FILE", ROOT / "business.json"))

SLOW_TOOLS = {"check_availability", "prepare_booking", "confirm_booking", "find_booking", "cancel_booking"}


# ---------- service factories (swap providers with env vars) ----------

def make_stt():
    provider = os.getenv("STT_PROVIDER", "deepgram")
    if provider == "deepgram":
        from pipecat.services.deepgram.stt import DeepgramSTTService

        return DeepgramSTTService(
            api_key=os.getenv("DEEPGRAM_API_KEY", ""),
            settings=DeepgramSTTService.Settings(
                model=os.getenv("DEEPGRAM_MODEL", "nova-3"),
                language=os.getenv("STT_LANGUAGE", "multi"),  # "multi" handles Hindi-English code switching
                interim_results=True,
                smart_format=True,
                numerals=True,  # "nine eight seven..." becomes digits, which helps phone numbers
            ),
        )
    if provider == "sarvam":
        # Built for Indian speech. "translit" returns Hindi in Roman script, which the LLM handles best.
        from pipecat.services.sarvam.stt import SarvamSTTService

        return SarvamSTTService(
            api_key=os.getenv("SARVAM_API_KEY", ""),
            # "transcribe" writes each language in its own script, which is how we tell what the caller speaks.
            mode=os.getenv("SARVAM_STT_MODE", "transcribe" if language_mode() == "multi" else "translit"),
            settings=SarvamSTTService.Settings(model=os.getenv("SARVAM_STT_MODEL", "saaras:v3")),
        )
    if provider == "groq":
        # Free but not streaming: it transcribes after the caller stops, adding latency.
        from pipecat.services.groq.stt import GroqSTTService

        return GroqSTTService(api_key=os.getenv("GROQ_API_KEY", ""))
    raise ValueError(f"Unknown STT_PROVIDER {provider}")


def make_llm(system_prompt: str):
    from receptionist.llm_rotation import RotatingLLMService, configured_routes

    # Several models, each with its own free-tier limit: Groq first, then Gemini if
    # GEMINI_API_KEY is set. A limited or failing one is skipped at once instead of waited for.
    routes = configured_routes()
    logger.info("LLM models, in order: " + ", ".join(str(r) for r in routes))
    return RotatingLLMService(
        api_key=os.getenv("GROQ_API_KEY", ""),
        models=routes,
        settings=RotatingLLMService.Settings(
            model=routes[0].model,
            system_instruction=system_prompt,
            temperature=0.3,
            reasoning_effort=os.getenv("LLM_REASONING_EFFORT", "low"),
            # Replies are a sentence or two; the cap stops a degenerate reply running on for pages.
            max_completion_tokens=int(os.getenv("LLM_MAX_TOKENS", "400")),
        ),
    )


def make_tts():
    provider = os.getenv("TTS_PROVIDER", "elevenlabs")
    if provider == "elevenlabs":
        from pipecat.services.elevenlabs.tts import ElevenLabsTTSService

        return ElevenLabsTTSService(
            api_key=os.getenv("ELEVENLABS_API_KEY", ""),
            settings=ElevenLabsTTSService.Settings(
                voice=os.getenv("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM"),
                model=os.getenv("ELEVENLABS_MODEL", "eleven_flash_v2_5"),  # the low-latency model
            ),
        )
    if provider == "deepgram":
        # Uses the same Deepgram key as speech-to-text. Low latency; English voices,
        # so Hinglish replies are read with an English accent.
        from pipecat.services.deepgram.tts import DeepgramTTSService

        return DeepgramTTSService(
            api_key=os.getenv("DEEPGRAM_API_KEY", ""),
            settings=DeepgramTTSService.Settings(voice=os.getenv("DEEPGRAM_VOICE", "aura-2-helena-en")),
        )
    if provider == "sarvam":
        # Indian voices that speak Hindi, Hinglish and Indian English properly.
        from pipecat.services.sarvam.tts import SarvamTTSService
        from pipecat.services.tts_service import TextAggregationMode
        from pipecat.transcriptions.language import Language

        return SarvamTTSService(
            api_key=os.getenv("SARVAM_API_KEY", ""),
            # TTS_STREAM_TOKENS=1: start speaking before the sentence is complete (faster, may sound choppier)
            **({"text_aggregation_mode": TextAggregationMode.TOKEN} if os.getenv("TTS_STREAM_TOKENS") == "1" else {}),
            settings=SarvamTTSService.Settings(
                model=os.getenv("SARVAM_TTS_MODEL", "bulbul:v3"),
                voice=os.getenv("SARVAM_VOICE", "priya"),
                language=Language.HI,
                enable_preprocessing=True,  # reads numbers, dates and Roman-script Hindi naturally
            ),
        )
    if provider == "kokoro":
        # Free and local, good for development. Slower on CPU and English only.
        from pipecat.services.kokoro.tts import KokoroTTSService

        return KokoroTTSService(settings=KokoroTTSService.Settings(voice=os.getenv("KOKORO_VOICE", "af_heart")))
    raise ValueError(f"Unknown TTS_PROVIDER {provider}")


def language_mode() -> str:
    """english | hinglish | multi (follow whatever language the caller speaks).

    English-only voices can't pronounce Hindi, so with them the whole call stays in English.
    """
    mode = os.getenv("LANGUAGE_MODE", "auto").lower()
    if mode in ("english", "hinglish", "multi"):
        return mode
    return "multi" if os.getenv("TTS_PROVIDER", "elevenlabs") in ("sarvam", "elevenlabs") else "english"


def make_calendar():
    if os.getenv("CALENDAR", "local") == "google":
        return GoogleCalendar(
            os.environ["GOOGLE_SERVICE_ACCOUNT_FILE"], os.environ["GOOGLE_CALENDAR_ID"], BUSINESS.timezone
        )
    return LocalCalendar(LOG_DIR / "bookings.json")


def make_turn_strategies() -> UserTurnStrategies:
    model_path = os.getenv("SMART_TURN_MODEL_PATH") or None
    analyzer_cls = LocalSmartTurnAnalyzerV3
    if os.getenv("TURN_CLIP_LOG", "").lower() in ("1", "true", "yes"):
        from receptionist.turn_clips import RecordingSmartTurnAnalyzer  # saves clips for labelling

        analyzer_cls = RecordingSmartTurnAnalyzer
    analyzer = analyzer_cls(
        smart_turn_model_path=model_path,
        # Longest silence before the turn ends anyway, even if the model thinks
        # the caller isn't finished. Keeps the "waits forever" bug impossible.
        params=SmartTurnParams(stop_secs=float(os.getenv("MAX_SILENCE_SECS", "1.2"))),
    )
    # Default: the caller's turn starts as soon as VAD hears speech, so nothing
    # they say is lost. INTERRUPT_MIN_WORDS > 0 instead waits for that many words
    # before interrupting the agent (ignores "hmm" and noise), but the first word
    # of a turn can then arrive before the turn starts and be dropped.
    min_words = int(os.getenv("INTERRUPT_MIN_WORDS", "0"))
    start = [MinWordsUserTurnStartStrategy(min_words=min_words)] if min_words > 0 else default_user_turn_start_strategies()
    return UserTurnStrategies(start=start, stop=[TurnAnalyzerUserTurnStopStrategy(turn_analyzer=analyzer)])


# ---------- the call ----------

async def run_bot(transport: BaseTransport, *, call: dict | None = None, check_only: bool = False):
    """call: for phone calls, {"call_id": Twilio CallSid, "from": caller's number}; None in the browser."""
    call_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    engine = BookingEngine(BUSINESS, make_calendar(), name_spelling=os.getenv("NAME_SPELLING", "new"))
    caller_phone = BookingEngine.normalize_phone((call or {}).get("from"))  # None for withheld or foreign numbers
    stt, tts = make_stt(), make_tts()
    known = engine.known_name(caller_phone) if caller_phone else None  # returning caller: name already on file
    llm = make_llm(build_system_prompt(BUSINESS, engine.now(), language_mode(), caller_phone, known))

    context = LLMContext(tools=pipecat_tools())
    aggregators = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(params=VADParams(stop_secs=0.2)),
            user_turn_strategies=make_turn_strategies(),
            user_mute_strategies=[FunctionCallUserMuteStrategy()],
        ),
    )

    # Unknown until the caller speaks (or chooses), so the first language always reaches the model.
    state = {"lang": "en" if language_mode() == "english" else "", "last_filler": 0.0}
    state["asked"] = False  # Priya asked something and the caller hasn't answered yet

    # Ask the caller's language first (multi mode), then keep to it; the caller can still switch on purpose.
    options = [c.strip() for c in os.getenv("LANGUAGE_OPTIONS", "en,hi,bn").split(",") if c.strip()]
    state["choosing"] = language_mode() == "multi" and os.getenv("LANGUAGE_CHOICE", "ask") == "ask"
    state["locked"] = False
    state["choice_note"] = ""
    llm.notes = lambda: [engine.spelling_note(), engine.phone_note(), state["choice_note"]]
    state["hold"] = False      # caller is mid-spelling: Priya stays quiet and acts on nothing
    state["expect_spelling"] = False  # Priya just asked the caller to spell
    state["spell_timer"] = None

    def stop_spell_timer() -> None:
        if state["spell_timer"]:
            state["spell_timer"].cancel()
            state["spell_timer"] = None

    async def finish_spelling_after_pause(secs: float | None = None) -> None:
        # Spelling comes in pieces with pauses ("D for" | "Dog" | "E for" ...). Answering each piece
        # interrupts the caller, so Priya waits until they stop, then reads back everything at once.
        try:
            await asyncio.sleep(secs or float(os.getenv("SPELLING_PAUSE_SECS", "2.5")))
        except asyncio.CancelledError:
            return
        state["spell_timer"] = None
        state["hold"] = False
        state["expect_spelling"] = False
        engine.end_spelling()
        logger.info(f"caller finished spelling: {engine.spellings[-1] if engine.spellings else '?'}")
        await worker.queue_frames([LLMRunFrame()])

    def on_question(text: str = "") -> None:
        state["asked"] = True
        if SPELL_ASK.search(text):
            state["expect_spelling"] = True  # LetterSpot listens to the next letters
        engine.end_spelling()  # whatever the caller spelled before this is one finished word

    async def set_voice_language(code: str) -> None:
        """Sarvam's voice is told which language to speak; ElevenLabs works it out from the text."""
        if os.getenv("TTS_PROVIDER", "elevenlabs") != "sarvam":
            return
        from pipecat.frames.frames import TTSUpdateSettingsFrame
        from pipecat.services.sarvam.tts import SarvamTTSService
        from pipecat.transcriptions.language import Language

        await worker.queue_frame(TTSUpdateSettingsFrame(delta=SarvamTTSService.Settings(language=Language(code))))

    notifier = make_notifier()

    def send_text(phone: str, text: str) -> None:
        # In the background: the caller never waits for an SMS to go out.
        asyncio.get_running_loop().run_in_executor(None, notifier.send, phone, text)

    async def handle_tool(params: FunctionCallParams):
        await asyncio.sleep(0.05)  # let the spoken part of this reply pass the SpeechGuard first
        if state["hold"]:
            logger.info(f"tool {params.function_name} refused: caller is still spelling")
            await params.result_callback(
                {"ok": False, "problems": ["The caller is still spelling. Wait."]},
                properties=FunctionCallResultProperties(run_llm=False))
            return
        if state["asked"]:
            # The model asked the caller something and acted in the same breath (e.g. asked for the
            # spelling, then re-booked with the old name). Refuse, and wait for the caller instead.
            logger.info(f"tool {params.function_name} refused: waiting for the caller's answer")
            await params.result_callback(
                {"ok": False, "problems": ["You just asked the caller a question. Wait for their answer first."]},
                properties=FunctionCallResultProperties(run_llm=False))
            return
        started = time.perf_counter()
        args = dict(params.arguments or {})
        before = engine.cal.get(args["booking_id"]) if params.function_name == "cancel_booking" and args.get("booking_id") else None
        result = await asyncio.to_thread(call_tool, engine, params.function_name, args)
        ms = (time.perf_counter() - started) * 1000
        logger.info(f"tool {params.function_name}({params.arguments}) -> {result} [{ms:.0f} ms]")
        await params.result_callback(result)
        if result.get("ok") and params.function_name == "confirm_booking":
            booked = engine.cal.get(result["booking_id"])
            if booked:
                send_text(booked.phone, confirmation_text(booked, BUSINESS))
        elif result.get("ok") and params.function_name == "cancel_booking" and before:
            send_text(before.phone, cancellation_text(before, BUSINESS))
        elif params.function_name == "transfer_to_human" and call and os.getenv("TRANSFER_NUMBER"):
            asyncio.create_task(forward_call())

    async def forward_call():
        # Give the agent a moment to say "connecting you", then hand the live call to staff.
        await asyncio.sleep(float(os.getenv("TRANSFER_DELAY_SECS", "4")))
        ok = await asyncio.to_thread(transfer_call, call["call_id"], os.environ["TRANSFER_NUMBER"],
                                     caller_id=os.getenv("TWILIO_FROM") or None)
        engine.log.add("transfer_forwarded" if ok else "transfer_failed", to=os.environ["TRANSFER_NUMBER"])

    llm.register_function(None, handle_tool)  # one handler for every tool

    @llm.event_handler("on_function_calls_started")
    async def on_function_calls_started(service, function_calls):
        # A short filler so the caller isn't left in silence while the tool runs.
        names = {fc.function_name for fc in function_calls}
        if names & SLOW_TOOLS and not state["hold"] and time.monotonic() - state["last_filler"] > 15:
            state["last_filler"] = time.monotonic()
            # Spoken only: kept out of the history so the model doesn't start imitating it.
            await service.push_frame(TTSSpeakFrame(random.choice(filler_for(state["lang"])), append_to_context=False))

    letter_tap = None
    if os.getenv("LETTERSPOT", "auto") != "off" and (spotter := LetterTap.load()):
        letter_tap = LetterTap(active=lambda: engine.spelling_now or state["expect_spelling"], spotter=spotter)

    pipeline = Pipeline([
        transport.input(),
        stt,
        SpellingFixer(),        # "सी एच ए यू" -> "C H A U" before the model sees it
        *([letter_tap] if letter_tap else []),  # LetterSpot: second opinion on spoken letters
        aggregators.user(),
        llm,
        SpeechGuard(on_question=on_question, hold=lambda: state["hold"]),          # strips junk and stage directions before anything is spoken
        tts,
        *([LeadingSilenceTrimmer()] if os.getenv("TRIM_TTS_SILENCE", "on") != "off" else []),  # Priya answers sooner
        transport.output(),
        aggregators.assistant(),
    ])

    latency = UserBotLatencyObserver()
    latency_file = LOG_DIR / "latency.jsonl"

    @latency.event_handler("on_latency_breakdown")
    async def on_latency_breakdown(observer, breakdown):
        for line in breakdown.turn_contribution_lines():
            logger.info(f"latency {line}")
        with latency_file.open("a") as f:
            f.write(json.dumps({"call_id": call_id, "ts": time.time(), **breakdown.model_dump(mode="json")}) + "\n")

    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(enable_metrics=True, enable_usage_metrics=True),
        observers=[latency],
        idle_timeout_secs=120,
    )

    notice = os.getenv("RECORDING_NOTICE", "on") != "off"  # callers are told the call is recorded
    if state["choosing"]:
        greeting = (f"Namaste! {BUSINESS.name}, main {BUSINESS.agent_name} bol rahi hoon. "
                    + ("Yeh call record ki ja rahi hai. " if notice else "") + choice_greeting(options))
    elif language_mode() in ("hinglish", "multi"):
        greeting = (f"Namaste! {BUSINESS.name}, main {BUSINESS.agent_name} bol rahi hoon. "
                    + ("Yeh call record ki ja rahi hai. " if notice else "") + "Bataiye, kaise madad karun?")
    else:
        greeting = (f"Hello! {BUSINESS.name}, this is {BUSINESS.agent_name}. "
                    + ("This call is recorded. " if notice else "") + "How can I help you today?")

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        # A fixed greeting is instant and consistent; no need to wait for the LLM.
        await worker.queue_frames([TTSSpeakFrame(greeting)])

    @aggregators.user().event_handler("on_user_turn_started")
    async def on_user_turn_started(aggregator, strategy):
        stop_spell_timer()  # still spelling: wait for the next pause
        if state["hold"]:  # safety net, in case this turn never finishes (a noise blip)
            state["spell_timer"] = asyncio.create_task(finish_spelling_after_pause(8.0))

    @aggregators.user().event_handler("on_user_turn_stopped")
    async def on_user_turn_stopped(aggregator, strategy, message):
        text = getattr(message, "content", "") or ""
        if text:
            state["asked"] = False
            engine.note_caller(text)
            stop_spell_timer()
            state["hold"] = engine.spelling_now
            if state["hold"]:
                state["spell_timer"] = asyncio.create_task(finish_spelling_after_pause())  # lets the booking engine check dates against what was said
            state["choice_note"] = ""  # only for the reply right after the choice
            mode = language_mode()
            if mode == "english":
                pass
            elif state["choosing"]:
                # First answer after "which language?": a named language, or else the one they speak.
                chosen = named_language(text) or detect_language(text, "en")
                state["choosing"], state["locked"] = False, True
                name = SPOKEN_NAME.get(chosen, chosen)
                state["choice_note"] = (f"The caller chose {name} for this call. If they only named the language, "
                                        f"say a short welcome in {name} and ask how you can help. Never ask about "
                                        "language again.")
                await use_language(chosen, "chosen")
            elif state["locked"]:
                wanted = asks_to_switch(text)  # "can we talk in Bengali", "Hindi mein bolo"
                if wanted and wanted != state["lang"]:
                    await use_language(wanted, "asked to switch")
            else:
                new_lang = detect_language(text, state["lang"] or "hi")  # the greeting was Hinglish
                if mode == "hinglish" and new_lang != "en":
                    new_lang = "hi"  # that mode only knows Hindi and English
                if new_lang != state["lang"]:
                    await use_language(new_lang, "detected")

    async def use_language(code: str, why: str) -> None:
        logger.info(f"Caller language: {state['lang']} -> {code} ({why})")
        state["lang"] = code
        llm.reply_language = code     # reminder at the end of every request
        engine.reply_language = code  # read-backs come in this language
        await set_voice_language(code)

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        save_call(call_id, context, engine)
        await worker.cancel()

    if check_only:
        logger.info("Pipeline built successfully (check mode, not connecting).")
        return pipeline

    async def end_when_too_long() -> None:
        # A runaway or abusive call can't burn credits forever.
        limit = float(os.getenv("MAX_CALL_SECS", "420"))
        await asyncio.sleep(limit)
        logger.info(f"call reached the {limit:.0f}s limit; ending it")
        goodbye = {"en": "Sorry, we have to end the call here. Please call again. Goodbye!",
                   "bn": "দুঃখিত, এখানে কলটি শেষ করতে হচ্ছে। আবার কল করবেন। ধন্যবাদ!"}.get(
            state["lang"], "Maaf kijiye, call yahin khatam karni hogi. Dobara call kijiye. Dhanyavaad!")
        await worker.queue_frames([TTSSpeakFrame(goodbye), EndFrame()])

    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    CallCounter.active += 1
    limit_task = asyncio.create_task(end_when_too_long())
    try:
        await runner.run()
    finally:
        limit_task.cancel()
        CallCounter.active = max(0, CallCounter.active - 1)


# Priya asking the caller to spell (any language): LetterSpot then listens to the next letters.
SPELL_ASK = re.compile(r"spell|spelling|letter|for dog|for egg|स्पेलिंग|वर्तनी|अक्षर|বানান|অক্ষর|எழுத்து|అక్షర", re.I)


def save_call(call_id: str, context: LLMContext, engine: BookingEngine) -> None:
    out = LOG_DIR / "calls"
    out.mkdir(exist_ok=True)
    messages = [m for m in context.get_messages() if isinstance(m, dict) and m.get("role") != "system"]
    (out / f"{call_id}.json").write_text(json.dumps({"messages": messages, "events": engine.log.events}, indent=2, default=str))
    logger.info(f"Saved call log {call_id}")


async def bot(runner_args: RunnerArguments):
    """Entry point used by Pipecat's development runner."""
    transport_params = {
        "webrtc": lambda: TransportParams(audio_in_enabled=True, audio_out_enabled=True),
    }
    try:
        from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams

        phone = lambda: FastAPIWebsocketParams(audio_in_enabled=True, audio_out_enabled=True)  # noqa: E731
        transport_params.update(twilio=phone, plivo=phone, exotel=phone)
    except ImportError:
        pass
    transport = await create_transport(runner_args, transport_params)
    call_data = getattr(runner_args, "call_data", None)  # filled in for phone calls only
    call = None
    if call_data:
        call = {"call_id": call_data["call_id"], "from": getattr(call_data, "from_number", None)}
        logger.info(f"Phone call {call['call_id']} from {call['from']}")
    await run_bot(transport, call=call)


if __name__ == "__main__":
    if "--check" in sys.argv:
        from unittest.mock import MagicMock

        fake = MagicMock(spec=BaseTransport)
        fake.event_handler = lambda name: (lambda fn: fn)
        asyncio.run(run_bot(fake, check_only=True))
    else:
        from pipecat.runner.run import app, main

        app.add_middleware(CallGuard)  # call limits (and optional bot check) before any call starts
        main()
