"""Speech-to-text backends with one interface: `transcribe(audio_16k) -> (text, info)`.

- CUDA (RTX 4060 box): faster-whisper (CTranslate2), large-v3-turbo, float16.
- Apple Silicon (Mac mini): mlx-whisper with the MLX build of the same model.
- "text" backend: for tests and the eval harness without a GPU.

Language: Whisper picks ONE language per 30 s window. On Taglish it may drop or
translate the other language's words, so we pass language="tl" with an initial
prompt full of Taglish banking terms, and report WER per language bucket.
"""

from __future__ import annotations

import os
import platform
import threading
import time
from functools import lru_cache

import numpy as np

PROMPT = (
    "CurieMeowPay, InstaPay, PESONet, balance, card, i-block, transfer, reference number, OTP, "
    "magkano, po, opo, tapos, yung, na-scam, "
    "zero, one, two, three, four, five, six, seven, eight, nine, "
    "isa, dalawa, tatlo, apat, lima, anim, pito, walo, siyam"
)
MODEL_CUDA = os.environ.get("STT_MODEL_CUDA", "large-v3-turbo")
MODEL_MLX = os.environ.get("STT_MODEL_MLX", "mlx-community/whisper-large-v3-turbo")


def default_backend() -> str:
    """Pick the backend for this machine (override with STT_BACKEND)."""
    if os.environ.get("STT_BACKEND"):
        return os.environ["STT_BACKEND"]
    return "mlx" if platform.system() == "Darwin" and platform.machine() == "arm64" else "faster-whisper"


def _cuda_dll_dirs() -> None:
    """On Windows, make the pip-installed CUDA libraries (nvidia-cublas, nvidia-cudnn) loadable.

    CTranslate2 loads cublas64_12.dll / cudnn*64_9.dll at the first encode, and Windows does not
    search site-packages/nvidia/*/bin on its own.
    """
    if os.name != "nt":
        return
    import importlib.util

    spec = importlib.util.find_spec("nvidia")
    for root in (spec.submodule_search_locations or []) if spec else []:
        for sub in ("cublas", "cudnn", "cuda_runtime", "cuda_nvrtc"):
            d = os.path.join(root, sub, "bin")
            if os.path.isdir(d):
                os.add_dll_directory(d)
                if d not in os.environ.get("PATH", ""):
                    os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")


_FW_LOCK = threading.Lock()


def _fw_model():
    """The one shared faster-whisper model. The lock makes overlapping first calls load it only once."""
    with _FW_LOCK:
        return _load_fw()


@lru_cache(maxsize=1)
def _load_fw():
    _cuda_dll_dirs()
    from faster_whisper import WhisperModel  # imported lazily: only needed on the CUDA host

    return WhisperModel(MODEL_CUDA, device="cuda", compute_type="float16")


_fw_model.cache_clear = _load_fw.cache_clear  # tests reset the shared model through the public name


def transcribe(audio: np.ndarray, backend: str | None = None, language: str | None = "tl") -> tuple[str, dict]:
    """Transcribe 16 kHz mono float32 audio.

    Args:
        audio: Samples in [-1, 1].
        backend: "faster-whisper", "mlx" or "text"; default picks per machine.
        language: Whisper language code; None lets Whisper detect it.

    Returns:
        (text, info) where info has the backend, detected language and latency in ms.
    """
    backend = backend or default_backend()
    t0 = time.perf_counter()
    if backend == "faster-whisper":
        segments, info = _fw_model().transcribe(
            audio, language=language, initial_prompt=PROMPT,
            beam_size=1, vad_filter=False, condition_on_previous_text=False,
        )
        text = " ".join(s.text.strip() for s in segments)
        lang = info.language
    elif backend == "mlx":
        import mlx_whisper

        out = mlx_whisper.transcribe(audio, path_or_hf_repo=MODEL_MLX, language=language, initial_prompt=PROMPT,
                                     condition_on_previous_text=False)
        text, lang = out["text"].strip(), out.get("language", language)
    elif backend == "text":
        raise ValueError("the 'text' backend has no audio path; pass transcripts directly")
    else:
        raise ValueError(f"unknown STT backend {backend}")
    return text, {"backend": backend, "language": lang, "ms": round((time.perf_counter() - t0) * 1000, 1)}
