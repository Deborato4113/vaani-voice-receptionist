"""Audio in, features out: loading, trimming, phone-line simulation, noise, and log-mel features.
numpy + scipy only, so it installs anywhere (no torchaudio)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, resample_poly, sosfilt

SR = 16000
CLIP_SECS = 1.2          # every example is padded/cropped to this
N_MELS = 40
WIN, HOP = 400, 160      # 25 ms window, 10 ms hop at 16 kHz


def load(path: str | Path) -> np.ndarray:
    x, sr = sf.read(str(path), dtype="float32", always_2d=True)
    x = x.mean(axis=1)
    if sr != SR:
        g = np.gcd(sr, SR)
        x = resample_poly(x, SR // g, sr // g).astype("float32")
    return x


def save(path: str | Path, x: np.ndarray) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), x, SR, subtype="PCM_16")


def trim(x: np.ndarray, top_db: float = 35.0, pad: float = 0.08) -> np.ndarray:
    """Cut the silence around the spoken part."""
    if len(x) == 0:
        return x
    frame = 320
    n = max(1, len(x) // frame)
    energy = np.array([np.sqrt(np.mean(x[i * frame:(i + 1) * frame] ** 2) + 1e-10) for i in range(n)])
    db = 20 * np.log10(energy / (energy.max() + 1e-10) + 1e-10)
    voiced = np.where(db > -top_db)[0]
    if len(voiced) == 0:
        return x
    p = int(pad * SR)
    return x[max(0, voiced[0] * frame - p): min(len(x), (voiced[-1] + 1) * frame + p)]


def fit(x: np.ndarray, rng: np.random.Generator | None = None) -> np.ndarray:
    """Pad or crop to CLIP_SECS; with rng, the speech lands at a random spot (augmentation)."""
    n = int(CLIP_SECS * SR)
    if len(x) >= n:
        start = (len(x) - n) // 2 if rng is None else int(rng.integers(0, len(x) - n + 1))
        return x[start:start + n]
    out = np.zeros(n, dtype="float32")
    start = (n - len(x)) // 2 if rng is None else int(rng.integers(0, n - len(x) + 1))
    out[start:start + len(x)] = x
    return out


_PHONE = butter(4, [300, 3400], btype="band", fs=SR, output="sos")


def phone_line(x: np.ndarray) -> np.ndarray:
    """Sound like a phone call: 8 kHz and 300-3400 Hz."""
    y = resample_poly(resample_poly(x, 1, 2), 2, 1)[: len(x)]
    return sosfilt(_PHONE, y).astype("float32")


def augment(x: np.ndarray, rng: np.random.Generator, noises: list[np.ndarray] | None = None) -> np.ndarray:
    """Random speed, gain, phone line and background noise."""
    speed = rng.uniform(0.88, 1.12)
    up, down = int(round(100 / speed)), 100
    x = resample_poly(x, up, down).astype("float32")
    x = x * rng.uniform(0.4, 1.4)
    if rng.random() < 0.5:
        x = phone_line(x)
    x = fit(x, rng)
    if rng.random() < 0.8:
        snr = rng.uniform(5, 30)
        if noises and rng.random() < 0.6:
            nz = noises[int(rng.integers(len(noises)))]
            nz = np.resize(nz, len(x))
        else:
            nz = rng.standard_normal(len(x)).astype("float32")
        p_sig = np.mean(x ** 2) + 1e-8
        p_n = np.mean(nz ** 2) + 1e-8
        x = x + nz * np.sqrt(p_sig / (p_n * 10 ** (snr / 10)))
    return np.clip(x, -1, 1).astype("float32")


def _mel_bank() -> np.ndarray:
    def hz2mel(f):
        return 2595 * np.log10(1 + f / 700)

    def mel2hz(m):
        return 700 * (10 ** (m / 2595) - 1)

    n_fft = 512
    mels = np.linspace(hz2mel(60), hz2mel(7600), N_MELS + 2)
    bins = np.floor((n_fft + 1) * mel2hz(mels) / SR).astype(int)
    bank = np.zeros((N_MELS, n_fft // 2 + 1), dtype="float32")
    for m in range(1, N_MELS + 1):
        a, b, c = bins[m - 1], bins[m], bins[m + 1]
        for k in range(a, b):
            bank[m - 1, k] = (k - a) / max(1, b - a)
        for k in range(b, c):
            bank[m - 1, k] = (c - k) / max(1, c - b)
    return bank


_BANK = _mel_bank()
_WINDOW = np.hanning(WIN).astype("float32")


def features(x: np.ndarray) -> np.ndarray:
    """Log-mel spectrogram, shape (N_MELS, frames), normalised per clip."""
    x = np.append(x[0], x[1:] - 0.97 * x[:-1])  # pre-emphasis
    frames = 1 + (len(x) - WIN) // HOP
    idx = np.arange(WIN)[None, :] + HOP * np.arange(frames)[:, None]
    spec = np.abs(np.fft.rfft(x[idx] * _WINDOW, n=512)) ** 2
    mel = np.log(spec @ _BANK.T + 1e-6).T
    return ((mel - mel.mean()) / (mel.std() + 1e-5)).astype("float32")
