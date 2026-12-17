"""Synthetic voice set: speak each synthetic utterance with several voices and rates,
then degrade copies (noise at a target SNR, telephone channel) to create test buckets.

Writes 16 kHz WAV files and a manifest (JSONL) with the reference text, intents,
PII values, language bucket, voice, rate and channel, for the STT eval.

Runs on either host (needs network for edge-tts and the ffmpeg binary).

Usage:
    python synth/voice_gen.py --text data/synth/text.jsonl --n 120 --out data/synth/audio
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
from pathlib import Path

import numpy as np

from voicebot.speech.audio import add_noise, decode, telephone, to_wav_bytes
from voicebot.speech.tts import _edge

VOICES = ["fil-PH-BlessicaNeural", "fil-PH-AngeloNeural", "en-PH-RosaNeural", "en-PH-JamesNeural"]
RATES = ["-10%", "+0%", "+15%"]
CHANNELS = ["clean", "noise_10db", "phone"]


def main() -> None:
    """Generate audio for the first N text samples."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", type=Path, default=Path("data/synth/text.jsonl"))
    ap.add_argument("--n", type=int, default=120)
    ap.add_argument("--out", type=Path, default=Path("data/synth/audio"))
    ap.add_argument("--seed", type=int, default=11)
    args = ap.parse_args()
    rng, nrng = random.Random(args.seed), np.random.default_rng(args.seed)
    args.out.mkdir(parents=True, exist_ok=True)
    rows = [json.loads(x) for x in args.text.read_text(encoding="utf-8").splitlines()][: args.n]
    manifest = args.out / "manifest.jsonl"
    with manifest.open("w", encoding="utf-8") as f:
        for r in rows:
            # Filipino voices for tl/mixed text; Philippine English voices for en text (accent stays local).
            voice = rng.choice(VOICES[:2] if r["lang"] != "en" else VOICES[2:])
            rate = rng.choice(RATES)
            audio = decode(asyncio.run(_edge(r["text"], voice, rate)))
            for ch in CHANNELS:
                x = audio if ch == "clean" else add_noise(audio, 10, nrng) if ch == "noise_10db" else telephone(audio)
                path = args.out / f"{r['id']}_{ch}.wav"
                path.write_bytes(to_wav_bytes(x))
                f.write(json.dumps({**r, "audio": str(path), "voice": voice, "rate": rate, "channel": ch},
                                   ensure_ascii=False) + "\n")
    print(f"wrote {len(rows) * len(CHANNELS)} clips and {manifest}")


if __name__ == "__main__":
    main()
