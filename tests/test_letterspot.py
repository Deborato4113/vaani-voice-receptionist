"""letterspot: labels, audio processing, speaker split, model shape."""

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")
pytest.importorskip("soundfile")

from letterspot.audio import CLIP_SECS, N_MELS, SR, augment, features, fit, phone_line, save, trim  # noqa: E402
from letterspot.data import find_clips, split  # noqa: E402
from letterspot.labels import LETTERS, TTS_TEXT, letter_from_transcript  # noqa: E402


def test_every_letter_has_text_in_every_language():
    for lang, table in TTS_TEXT.items():
        assert sorted(table) == LETTERS, lang


@pytest.mark.parametrize("text,letter", [
    ("R", "R"), ("are", "R"), ("Art.", "R"), ("you", "U"), ("why", "Y"), ("see", "C"), ("double you", "W"),
    ("Zed", "Z"), ("आर", "R"), ("আর", "R"), ("এইচ", "H"), ("ok", "K"), ("hello there friend", None), ("", None),
])
def test_reading_a_letter_from_a_transcript(text, letter):
    assert letter_from_transcript(text) == letter


def tone(secs=0.4, f=440.0):
    t = np.arange(int(SR * secs)) / SR
    return (0.5 * np.sin(2 * np.pi * f * t)).astype("float32")


def test_trim_fit_and_features_shapes():
    x = np.concatenate([np.zeros(8000, "float32"), tone(), np.zeros(8000, "float32")])
    assert len(trim(x)) < len(x)
    y = fit(trim(x))
    assert len(y) == int(CLIP_SECS * SR)
    f = features(y)
    assert f.shape[0] == N_MELS and f.shape[1] > 100 and abs(f.mean()) < 1e-3


def test_augment_keeps_length_and_range():
    rng = np.random.default_rng(0)
    for _ in range(5):
        y = augment(tone(), rng, [tone(1.0, 200)])
        assert len(y) == int(CLIP_SECS * SR) and np.abs(y).max() <= 1.0
    assert len(phone_line(tone())) == len(tone())


def test_split_never_puts_one_speaker_in_two_sets(tmp_path):
    for src, name in [("tts", f"v{i}_en-IN") for i in range(5)] + [("tts", "v0_hi-IN"), ("human", "akash"), ("human", "ria")]:
        for L in "ABC":
            save(tmp_path / src / name / L / "0.wav", tone())
    tr, va, te = split(find_clips(tmp_path), ["akash"])
    spk = [{c.speaker for c in s} for s in (tr, va, te)]
    assert not (spk[0] & spk[1]) and not (spk[0] & spk[2]) and not (spk[1] & spk[2])
    assert spk[2] == {"human:akash"} and "human:ria" in spk[0]
    assert "tts:v0" not in spk[0] or not any(c.speaker == "tts:v0" for c in va)  # a voice's languages stay together


def test_model_shape():
    torch = pytest.importorskip("torch")
    from letterspot.model import LetterNet

    out = LetterNet()(torch.zeros(2, 1, N_MELS, 118))
    assert out.shape == (2, 26)
