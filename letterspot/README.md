# LetterSpot: spoken letters for Indian-accented callers

Speech-to-text is built for words, so it mishears letters said on their own: in Vaani's calls
"R" came back as "Art", and "Egg" (in "E for Egg") as the Bengali word "এক". LetterSpot is a
small model trained only on spoken letters, in Indian accents and over phone-quality audio.

**Status:** pipeline built and tested on generated data. Real accuracy is not measured yet:
it comes from the steps below.

## 1. Install (CPU is enough)
    pip install -r requirements-letterspot.txt

## 2. Make data
    python -m letterspot.synth --voices 12               # Sarvam's Indian voices saying every letter (needs SARVAM_API_KEY)
    python -m letterspot.record --speaker akash          # you, about 8 minutes
    python -m letterspot.record --speaker <friend>       # each extra person makes the model better

## 3. Train and grade
    python -m letterspot.train --test-speakers akash     # akash is never heard in training; other people are
    python -m letterspot.baseline_sarvam --test-speakers akash   # the "before" number: Sarvam on the same clips
    python -m letterspot.evaluate --test-speakers akash  # LetterSpot vs Sarvam, clean and over a phone line

Test speakers are held out completely, so the number is what a new caller would get.
Report it as measured, with how many people and clips it covers.

## How it works
- `audio.py`: trimming, phone-line simulation (8 kHz, 300-3400 Hz), noise, speed changes, log-mel features (numpy/scipy)
- `model.py`: 3-block CNN, ~290k parameters, ~6 ms per clip on a laptop CPU
- `data.py`: split by speaker, never by clip; fresh augmentation every epoch
- `labels.py`: letter names for TTS in English/Hindi/Bengali; reading a letter from a transcript (for the baseline)

## Results so far
Leave-one-speaker-out on 2 real speakers (104 clips), Sarvam saaras:v3 vs Sarvam + LetterSpot:

| | Sarvam alone | Sarvam + LetterSpot |
|---|---|---|
| Phone-quality audio | 85.6% | 92.3% |
| Clean audio | 92.3% | 96.2% |

Small test (2 people), so treat these as a trend; the gain held for one speaker, not the other.

## Inside Vaani
After measuring, train the live model on everyone:

    python -m letterspot.train --final --epochs 20

Then just start `python bot.py`: it finds `letterspot/out/letterspot.pt` and logs "LetterSpot loaded".
While the caller spells, if speech-to-text returns something that isn't a letter ("Hello",
"You are right"), that audio is cut at the pauses and LetterSpot names each letter. Speech-to-text
answers that are letters are kept: the same rule as the results above. Turn it off with
`LETTERSPOT=off` in `.env`. Without PyTorch or the model file, Vaani works as before.
