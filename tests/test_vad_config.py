"""Speech-start settings: defaults, bounds and bad values fail with a named error before any call."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from voicebot.live.vad_config import FRAME_SECS, MAX_START_SECS, VADSettings, vad_settings

KEYS = ("LIVE_VAD_START_SECS", "LIVE_VAD_CONFIDENCE", "LIVE_VAD_MIN_VOLUME")


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)


def test_defaults():
    assert vad_settings() == VADSettings(0.1, 0.7, 0.4)


def test_blank_values_use_defaults(monkeypatch):
    for k in KEYS:
        monkeypatch.setenv(k, "  ")
    assert vad_settings() == VADSettings(0.1, 0.7, 0.4)


@pytest.mark.parametrize("key,value", [
    ("LIVE_VAD_START_SECS", str(FRAME_SECS)), ("LIVE_VAD_START_SECS", str(MAX_START_SECS)),
    ("LIVE_VAD_CONFIDENCE", "0.01"), ("LIVE_VAD_CONFIDENCE", "0.99"),
    ("LIVE_VAD_MIN_VOLUME", "0"), ("LIVE_VAD_MIN_VOLUME", "0.99"),
])
def test_boundaries_accepted(monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    assert getattr(vad_settings(), {"LIVE_VAD_START_SECS": "start_secs", "LIVE_VAD_CONFIDENCE": "confidence",
                                    "LIVE_VAD_MIN_VOLUME": "min_volume"}[key]) == float(value)


@pytest.mark.parametrize("key,value", [
    ("LIVE_VAD_START_SECS", "abc"), ("LIVE_VAD_START_SECS", "nan"), ("LIVE_VAD_START_SECS", "inf"),
    ("LIVE_VAD_START_SECS", "-0.1"), ("LIVE_VAD_START_SECS", "0"), ("LIVE_VAD_START_SECS", "0.01"),
    ("LIVE_VAD_START_SECS", "1.5"),
    ("LIVE_VAD_CONFIDENCE", "nan"), ("LIVE_VAD_CONFIDENCE", "1"), ("LIVE_VAD_CONFIDENCE", "1.5"),
    ("LIVE_VAD_CONFIDENCE", "0"), ("LIVE_VAD_CONFIDENCE", "-inf"), ("LIVE_VAD_CONFIDENCE", "0.7x"),
    ("LIVE_VAD_MIN_VOLUME", "-0.1"), ("LIVE_VAD_MIN_VOLUME", "1"), ("LIVE_VAD_MIN_VOLUME", "inf"),
    ("LIVE_VAD_MIN_VOLUME", "NaN"),
])
def test_bad_values_raise_a_named_error(monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(ValueError, match=key):
        vad_settings()


def test_server_refuses_to_start_with_a_bad_setting():
    env = {**os.environ, "LIVE_VAD_CONFIDENCE": "1.5",
           "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
    r = subprocess.run([sys.executable, "-c", "import voicebot.web.server"], env=env, capture_output=True,
                       text=True, timeout=120, check=False)
    assert r.returncode != 0 and "LIVE_VAD_CONFIDENCE" in r.stderr


def test_live_detector_uses_the_validated_settings():
    pytest.importorskip("pipecat")
    from voicebot.live import bot

    analyzer = bot.make_vad()._vad_controller._vad_analyzer
    p = analyzer.params
    assert (p.start_secs, p.confidence, p.min_volume, p.stop_secs) == (*bot.VAD, 0.6)
