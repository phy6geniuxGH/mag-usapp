"""Text-to-speech backends with one interface: `synthesize(text, voice) -> (mp3_or_wav_bytes, info)`.

- edge: Microsoft Edge online voices, free, no key. Filipino: fil-PH-BlessicaNeural (F),
  fil-PH-AngeloNeural (M); Philippine English: en-PH-RosaNeural, en-PH-JamesNeural.
  The text sent is the final, redacted, speech-ready reply (no PII leaves the machine).
- mms: Meta MMS-TTS Tagalog (facebook/mms-tts-tgl) via transformers, fully local fallback.
"""

from __future__ import annotations

import asyncio
import os
import time
from contextlib import closing
from functools import lru_cache

VOICES = {"tl": os.environ.get("TTS_VOICE_TL", "fil-PH-BlessicaNeural"),
          "en": os.environ.get("TTS_VOICE_EN", "en-PH-RosaNeural")}


async def _edge(text: str, voice: str, rate: str = "+0%") -> bytes:
    import edge_tts

    audio = bytearray()
    async for chunk in edge_tts.Communicate(text, voice, rate=rate).stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])
    return bytes(audio)


@lru_cache(maxsize=1)
def _mms():
    from transformers import AutoTokenizer, VitsModel

    return VitsModel.from_pretrained("facebook/mms-tts-tgl"), AutoTokenizer.from_pretrained("facebook/mms-tts-tgl")


def _local_audio(text: str, backend: str) -> bytes:
    if backend == "mms":
        import torch

        from voicebot.speech.audio import to_wav_bytes

        model, tok = _mms()
        with torch.no_grad():
            wav = model(**tok(text, return_tensors="pt")).waveform[0].numpy()
        return to_wav_bytes(wav, model.config.sampling_rate)
    if backend == "none":
        return b""
    raise ValueError(f"unknown TTS backend {backend}")


def _result(data: bytes, backend: str, started: float) -> tuple[bytes, dict]:
    fmt = {"edge": "mp3", "mms": "wav", "none": "none"}[backend]
    return data, {"backend": backend, "format": fmt, "ms": round((time.perf_counter() - started) * 1000, 1)}


async def synthesize_async(
    text: str, lang: str = "tl", backend: str | None = None, rate: str = "+0%"
) -> tuple[bytes, dict]:
    """Synthesize encoded audio without blocking the caller's event loop."""
    backend = backend or os.environ.get("TTS_BACKEND", "edge")
    started = time.perf_counter()
    if backend == "edge":
        data = await _edge(text, VOICES[lang], rate)
    elif backend == "mms":
        data = await asyncio.to_thread(_local_audio, text, backend)
    else:
        data = _local_audio(text, backend)
    return _result(data, backend, started)


def synthesize(text: str, lang: str = "tl", backend: str | None = None, rate: str = "+0%") -> tuple[bytes, dict]:
    """Synthesize encoded audio for synchronous callers. Async callers use synthesize_async()."""
    backend = backend or os.environ.get("TTS_BACKEND", "edge")
    started = time.perf_counter()
    if backend == "edge":
        with closing(_edge(text, VOICES[lang], rate)) as work:
            data = asyncio.run(work)
    else:
        data = _local_audio(text, backend)
    return _result(data, backend, started)
