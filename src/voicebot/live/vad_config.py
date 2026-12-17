"""Speech-start (Silero VAD) settings for the live call, validated when the server starts, before any call.

Kept free of Pipecat imports so the web server can check them at import time.
Pipecat defaults are 0.2 s, confidence 0.7, min volume 0.6 (barge-in ~390 ms in the a0023 sweep).
0.1 s and min volume 0.4 measured ~200 ms with no false stops on steady noise (EVAL_LOG, a0023).
Confidence stays at 0.7: lowering it gained only ~16 ms and is riskier on speech-like noise that was not tested.
"""

from __future__ import annotations

import math
import os
from typing import NamedTuple

FRAME_SECS = 512 / 16_000  # Silero scores 512-sample frames at 16 kHz (32 ms)
MAX_START_SECS = 1.0


class VADSettings(NamedTuple):
    start_secs: float
    confidence: float
    min_volume: float


def _number(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{name} must be a number, got {raw!r}") from None
    if not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number, got {raw!r}")
    return value


def vad_settings() -> VADSettings:
    """Read LIVE_VAD_START_SECS, LIVE_VAD_CONFIDENCE and LIVE_VAD_MIN_VOLUME; raise ValueError if any is unusable."""
    start = _number("LIVE_VAD_START_SECS", 0.1)
    confidence = _number("LIVE_VAD_CONFIDENCE", 0.7)
    volume = _number("LIVE_VAD_MIN_VOLUME", 0.4)
    if not FRAME_SECS <= start <= MAX_START_SECS:
        raise ValueError(f"LIVE_VAD_START_SECS must be between {FRAME_SECS} (one detector frame) "
                         f"and {MAX_START_SECS} seconds, got {start}")
    if not 0 < confidence < 1:  # 1 or above never fires, so callers could not interrupt the bot
        raise ValueError(f"LIVE_VAD_CONFIDENCE must be above 0 and below 1, got {confidence}")
    if not 0 <= volume < 1:
        raise ValueError(f"LIVE_VAD_MIN_VOLUME must be at least 0 and below 1, got {volume}")
    return VADSettings(start, confidence, volume)
