# Vaani: Voice AI Receptionist

A phone receptionist for a dental clinic. It books, moves and cancels appointments by voice in English, Hindi or Hinglish, texts confirmations and reminders, hands difficult calls to a person, and comes with a staff dashboard. It's built around three measured goals:

| Goal | Target | How it's measured |
|---|---|---|
| Natural turn-taking | No cutting the caller off, no long silences | `scripts/turn_eval.py` on labelled clips |
| Response time | As low as possible (sub-second typical) | `scripts/latency_report.py` (p50 / p95 per stage) |
| Task completion | 95%+ correct bookings | `python -m sim.simulate` (simulated callers, calendar checked automatically) |

## How it works

```
mic/phone -> Silero VAD -> Deepgram / Sarvam (streaming STT) -> Smart Turn model -> Groq LLM -> Deepgram / Sarvam / ElevenLabs voice
                                                                            |
                                                                  booking tools (code)
                                                                            |
                                                  local JSON or Google Calendar -> SMS / WhatsApp
```

**Turn-taking.** Silence alone can't tell "I'm done" from "umm...". A small audio model (Smart Turn v3) judges whether the caller has finished, with a hard 2-second limit so the agent never waits forever. A short filler ("Ek second.") covers tool calls. The model can be fine-tuned on your own Hinglish clips (below).

**Latency.** Every stage streams. Each turn's delay and its breakdown (endpointing, transcription, LLM, speech) goes to `logs/latency.jsonl`. Three Groq models share the work, with Gemini's free tier behind them: when a model hits its limit, is overloaded, or sends a malformed tool call, the request moves to the next at once instead of waiting. When every Groq model is out of quota for the day, Gemini carries the call (slower, since Gemini 3 always thinks briefly). A model that hasn't started answering within `LLM_START_TIMEOUT` seconds (default 5) is skipped while another is free; `check_keys.py` times each Gemini model so you can put the fastest first.

**Accuracy.** The LLM collects details and talks; `receptionist/booking.py` enforces every rule: opening hours, holidays, past dates, slot length, clashes, 10-digit phone numbers (spoken as words too: "nau aath double saat…"). Dates are resolved by code from the caller's words ("kal", "agle somvar", "18 tarikh"), and a booking for a day the caller never mentioned is refused. Booking takes two calls, `prepare_booking` then `confirm_booking`, so the agent must read the details back and get a "yes".

**Names spelled right.** "Chaudhri" and "Chaudhury" sound identical, so no speech model can hear the difference; only spelling can. The read-back spells new names letter by letter ("Deborato Chaudhury, spelled D E B O R A T O, C H A U D H U R Y"). If it's wrong, the caller spells it and `receptionist/names.py` turns the letters into the name ("Chaudhri, C H A U D H U R Y" → "Chaudhury"; also "C-H-A-U…", "double N", "D apostrophe S O U Z A", initials). A returning caller's number brings back the spelling they confirmed before, so they're never asked twice. `NAME_SPELLING=new|always|off` controls the read-back. Rescheduling is one step (the old slot is released only when the new one is confirmed), and a second booking in the same call replaces the first.

## Setup

Tested on Python 3.13 (Windows and Linux).

```bash
python -m venv .venv
.venv\Scripts\Activate.ps1          # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env              # Mac/Linux: cp; then add your keys
python scripts/check_keys.py        # checks Groq, Deepgram, ElevenLabs (and Gemini, with a test call)
pytest                              # all tests run offline, no keys needed
```

Keys: [Groq](https://console.groq.com) (free tier), [Deepgram](https://console.deepgram.com) (sign-up credits). Optional: [Gemini](https://aistudio.google.com/apikey) (free, no card) as the backup LLM, [Sarvam](https://dashboard.sarvam.ai) for proper Hindi/Hinglish voices, [ElevenLabs](https://elevenlabs.io). Note that Google may use free-tier Gemini traffic to improve its products, so use a paid tier before real patients' details go through it.

## Run it

```bash
python bot.py
```

Open http://localhost:7860, allow the microphone and talk. Bookings go to `logs/bookings.json`; each call's transcript and tool calls go to `logs/calls/`.

Change the clinic (name, hours, services, prices, FAQ, **holidays** and **special hours**) in `business.json`.

### Staff dashboard

```bash
cd dashboard
npm install
npm run dev            # http://localhost:3300
```

- **Today** shows the day sheet: the clinic's appointment book drawn to scale, with opening hours, the lunch break, free gaps and a line for the current time. Click an appointment to open the call that booked it, or step to the previous or next day. Beside it: calls from the last 24 hours that need a person (with the reason, such as "billing dispute"), calls Priya handled on her own, messages sent, and her typical reply time.
- **Appointments** lists everything coming up, by day, with a search box for name, phone or treatment.
- **Calls** can be filtered (needs you, booked or moved, cancelled, questions). Each call opens as a conversation, with what the booking system did shown as short notes between the lines; the raw log is under "Technical details".
- The menu shows whether Priya is online, and pages refresh themselves every 30 seconds. Light and dark mode follow your system setting.

It reads the bot's log files directly (set `VAANI_DIR` if the dashboard isn't inside the project folder). For screenshots or a demo, `python scripts/make_demo_data.py` writes a realistic day of sample calls to `demo/` without touching your real logs; run the dashboard on it with `$env:VAANI_DIR="..\demo"; npm run dev` (PowerShell).

**Talk to Priya** (in the menu) calls the receptionist straight from the dashboard: call / mute / hang up, a mic meter, and a live transcript of both sides. Keep `python bot.py` running in another terminal; the page says so if it can't reach it. If the bot runs on another machine, start the dashboard with `BOT_URL=http://that-machine:7860`.

### Text messages and reminders

`NOTIFY=console` (default, free) writes every message to `logs/messages.log`. For real messages set `NOTIFY=twilio_sms` or `twilio_whatsapp` and the `TWILIO_*` values. On a Twilio trial, messages only reach numbers you've verified in Twilio's console; the WhatsApp sandbox needs each tester to send the join code first.

```bash
python scripts/send_reminders.py --dry-run   # who would get a reminder for tomorrow
python scripts/send_reminders.py --loop      # keeps running; sends each evening from REMINDER_HOUR
```
Each reminder is recorded, so nobody is texted twice.

### Google Calendar

Follow the steps at the top of `scripts/check_calendar.py`, then run it. It reads, creates, finds and deletes a test event and says exactly what's wrong if a step fails. Then set `CALENDAR=google`.

### Real phone calls (Twilio)

1. Get a Twilio number and expose the bot publicly, e.g. `ngrok http 7860`.
2. In Twilio, set the number's "A call comes in" webhook to `https://<your-ngrok-host>/` (HTTP POST).
3. Run `python bot.py -t twilio -x <your-ngrok-host>`.

On a phone call the bot knows the caller's number and offers to use it instead of asking them to read it out. With `TRANSFER_NUMBER` set, "transfer to a person" really forwards the live call to that mobile. Note: Indian Twilio numbers need business verification; for testing, a trial US number works but is an international call from India. Plivo and Exotel are also supported by Pipecat's runner (`-t plivo`, `-t exotel`).

## Measure it

**Latency** after a few calls:
```bash
python scripts/latency_report.py
```

**Task completion** with simulated callers. An LLM plays each caller with a hidden goal: exact times, "evening, any time", a taken slot, a closed day, changing their mind, a wrong phone number corrected at read-back, rescheduling, cancelling, medical emergencies that must go to a human, and info-only calls. Hinglish and English, five personalities.
```bash
python -m sim.simulate --n 20
python -m sim.simulate --n 20 --only exact,taken,reschedule    # chosen categories
python -m sim.simulate --n 20 --asr-noise 0.05                 # add speech-recognition mistakes
```
It prints success rate with a 95% confidence interval, wrong bookings separately, and per-category results. Each call is saved to `results/<run>/calls.jsonl` as soon as it finishes.

Free-tier note: each simulated call uses roughly 15K tokens. Groq's free daily allowance covers a few dozen calls a day; the simulator stops cleanly when every model is out of quota. With `GEMINI_API_KEY` set, the simulated caller runs on Gemini, which roughly halves Groq usage, and the agent falls back to Gemini when Groq is out.

## Fine-tune the turn model for Hinglish (the deep-AI part)

Smart Turn v3 was trained mostly on English. Teaching it how Hinglish speakers pause ("kal… umm… shaam ko") cuts interruptions.

1. **Collect:** set `TURN_CLIP_LOG=1`, talk to the bot naturally (pause mid-sentence on purpose sometimes). Every turn decision is saved to `data/turn_clips/` with the model's guess and confidence.
2. **Label:** `python scripts/label_turns.py` plays each clip; press `c` (finished) or `i` (still talking). It also shows how often the current model agreed with you. Aim for 150+ of each.
3. **Baseline:** `python scripts/turn_eval.py` gives false cut-offs and missed ends for the current model.
4. **Train:** download `smart-turn-v3.2-gpu.onnx` (full precision) from [huggingface.co/pipecat-ai/smart-turn-v3](https://huggingface.co/pipecat-ai/smart-turn-v3) into `models/`, then
   ```bash
   pip install -r requirements-train.txt
   python scripts/train_turn_model.py --base models/smart-turn-v3.2-gpu.onnx
   ```
   Pipecat only publishes ONNX files, so the script rebuilds the model in PyTorch and traces every weight back out of the ONNX graph (the exporter renames them, but records which layer each came from). It checks the copy matches the original, fine-tunes with lower layers frozen and audio augmentation, keeps the best epoch on held-back clips, exports ONNX, and confirms Pipecat loads it. It prints before vs after on clips the model never trained on.
5. **Use it:** `SMART_TURN_MODEL_PATH=models/hinglish-turn.onnx` in `.env`.

## Project layout

```
bot.py                          voice pipeline (Pipecat)
business.json                   clinic details, holidays, special hours
receptionist/booking.py         booking rules and tools
receptionist/dates.py           spoken date/time -> real date/time
receptionist/calendars.py       local and Google Calendar storage
receptionist/tools.py           tool schemas shared by bot and simulator
receptionist/prompt.py          system prompt
receptionist/llm_rotation.py    failover across models and providers (Groq, Gemini): rate limits, outages, bad tool calls
receptionist/notify.py          SMS / WhatsApp messages
receptionist/telephony.py       forwarding live calls to staff
receptionist/turn_clips.py      records turn decisions for labelling
sim/                            simulated callers and grading
scripts/                        latency report, reminders, calendar check, key check,
                                turn labelling, turn evaluation, turn fine-tuning
dashboard/                      staff dashboard (Next.js); fonts in dashboard/public/fonts (Anek, SIL Open Font License)
tests/                          unit tests (run offline)
```

## Put Priya on a website ("Call us" widget)

Run the dashboard somewhere the website can reach, then add one line to the clinic's page:

```html
<script src="https://YOUR-DASHBOARD/embed.js" defer></script>
```

A green button appears at the bottom corner. It opens a small call window (`/embed`), asks for the microphone only when a visitor clicks it, and hangs up when closed. Try it locally at `http://localhost:3300/embed-demo.html`. Options: `data-label="Call us"` and `data-position="left"`.

## Speaking the caller's language

With `TTS_PROVIDER=sarvam` (best for Indian languages) or `elevenlabs`, Priya replies in the language the caller speaks and switches when they do: Hindi/Hinglish, Bengali, Tamil, Telugu, Kannada, Malayalam, Gujarati, Punjabi, Odia and English. The language is read from the script of the transcript, so use `STT_PROVIDER=sarvam` for the Indian languages (Deepgram's speech-to-text covers Hindi and English only). The default Deepgram voice is English only, so with it the whole call stays in English. Set `LANGUAGE_MODE=english` to force that.

## Fine-tune your own model
`finetune/` turns successful simulator calls into training data, fine-tunes a small open model with LoRA on a free GPU, and grades it on the same simulator. See `finetune/README.md`.

## LetterSpot (spoken-letter model)
`letterspot/` trains a small PyTorch model to recognise letters spoken in Indian accents, where speech-to-text struggles. See `letterspot/README.md`.

## Security
- **Dashboard sign-in.** Put `DASHBOARD_PASSWORD=...` in `dashboard/.env.local` (see `.env.local.example`). Every page needs it except the public "Call us" widget. Cookies are signed and http-only; 5 wrong tries lock sign-in for 10 minutes.
- **Call limits on the bot server**: per visitor per hour, calls at once, calls per day, and a maximum call length. Optional Cloudflare Turnstile robot check. All in `.env` (see `.env.example`).
- **Logs** show phone numbers as `97XXXXX530`. Greeting says the call is recorded.

## Response time
`python scripts/latency_report.py` gives the median and worst-case delay per turn and where it goes.
Compare before and after a change with `--before "2026-12-17 16:30"` and `--since "2026-12-17 16:30"`.
Defaults now: the quiet start of each reply is trimmed, and the wait when the turn model is unsure is 1.2 s (was 2 s).
