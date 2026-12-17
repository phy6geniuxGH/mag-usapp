"""Audio helpers: decode any input to 16 kHz mono float32, and channel simulation
for synthetic data (background noise at a target SNR, telephone band, 8 kHz G.711 mu-law).

Decoding uses the ffmpeg binary so browser formats (webm/opus, mp3 from edge-tts)
work on both Windows/Linux (CUDA box) and macOS.
"""

from __future__ import annotations

import os
import subprocess

import numpy as np

SR = 16_000
DECODE_TIMEOUT_SECS = int(os.environ.get("AUDIO_DECODE_TIMEOUT_SECS", "10"))
if DECODE_TIMEOUT_SECS < 1:
    raise ValueError("AUDIO_DECODE_TIMEOUT_SECS must be positive")


def decode(data: bytes, sr: int = SR) -> np.ndarray:
    """Decode encoded audio bytes (webm, ogg, mp3, wav) to mono float32 at `sr`."""
    proc = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar", str(sr), "-f", "f32le",
                           "pipe:1"], input=data, capture_output=True, check=True, timeout=DECODE_TIMEOUT_SECS)
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def to_wav_bytes(x: np.ndarray, sr: int = SR) -> bytes:
    """Encode float32 mono to 16-bit WAV bytes (for the browser or for files)."""
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
    proc = subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", str(sr), "-ac", "1", "-i", "pipe:0",
                           "-f", "wav", "pipe:1"], input=pcm, capture_output=True, check=True)
    return proc.stdout


def add_noise(x: np.ndarray, snr_db: float, rng: np.random.Generator, noise: np.ndarray | None = None) -> np.ndarray:
    """Mix noise at a target signal-to-noise ratio. White noise if no noise clip is given."""
    n = rng.standard_normal(len(x)) if noise is None else np.resize(noise, len(x))
    ps, pn = np.mean(x ** 2) + 1e-12, np.mean(n ** 2) + 1e-12
    return (x + n * np.sqrt(ps / (pn * 10 ** (snr_db / 10)))).astype(np.float32)


def mulaw(x: np.ndarray, mu: int = 255) -> np.ndarray:
    """G.711 mu-law companding and 8-bit quantization, then expansion (encode-decode round trip)."""
    y = np.sign(x) * np.log1p(mu * np.abs(np.clip(x, -1, 1))) / np.log1p(mu)
    q = np.round((y + 1) / 2 * mu) / mu * 2 - 1
    return (np.sign(q) * (np.expm1(np.abs(q) * np.log1p(mu)) / mu)).astype(np.float32)


def telephone(x: np.ndarray, sr: int = SR) -> np.ndarray:
    """Simulate a PSTN call: 300-3400 Hz band, 8 kHz sampling, mu-law; returned at `sr` for the STT."""
    from scipy.signal import butter, resample_poly, sosfiltfilt

    sos = butter(6, [300, 3400], btype="bandpass", fs=sr, output="sos")
    band = sosfiltfilt(sos, x)
    narrow = resample_poly(band, 8_000, sr)
    return resample_poly(mulaw(narrow.astype(np.float32)), sr, 8_000).astype(np.float32)
