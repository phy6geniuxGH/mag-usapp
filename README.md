# Mag-usapp

**Mag-usapp** (from the Tagalog *mag-usap*, "to talk", plus a "p" for app) is a cascaded voice assistant for **CurieMeowPay**, a fictional Philippine e-wallet. Callers speak Tagalog, English or Taglish. The bot checks balances, blocks cards, tracks transfers, answers fee and limit questions from a knowledge base, and routes scam reports to a fraud path first. It runs on your own hardware: an NVIDIA CUDA machine or an Apple Silicon Mac.

```
mic -> VAD / turn detection -> STT (Whisper) -> normalize -> PII redaction -> multi-query split
    -> orchestrator (scam precedence, tools, knowledge base, confirmations) -> voice response policy -> TTS -> speaker
```

STT is speech-to-text. TTS is text-to-speech. VAD is voice activity detection. PII is personally identifiable information.

## Releases and development

The current release is **v1.0.0.0** (2026-12-18). [CHANGELOG.md](CHANGELOG.md) lists what each version changed and how it was measured. Development happens in a private repository, because it holds the held-out evaluation sets used only for scoring. This public repository receives one tested snapshot per release.

## Components (status as of v0.0.1.3; later work is in the changelog)

| Part | Status | Where |
|---|---|---|
| Text core: normalization, PII vault, multi-query split, orchestrator, voice response policy | done, unit-tested | `src/voicebot/` |
| Fraud first: the whole turn is checked for a fraud incident before any pending action or tool (PRI0 #2) | done | `nlu.fraud_signal`, `orchestrator.turn` |
| PII coverage: +63 and landline numbers, spoken emails, names, comma-paused digits; OTP, PIN and passwords discarded; pending actions hold vault handles (PRI0 #4) | done | `normalize.py`, `pii.py` |
| Test harness: strict xfails as the merge gate, multi-turn scenarios, no network in tests, CI on every PR (Ubuntu 3.11, Windows 3.13) | done | `tests/`, `.github/workflows/tests.yml` |
| Knowledge base with hybrid retrieval (BM25 + dense, RRF) and versioned docs | done | `src/voicebot/kb.py`, `data/kb/` |
| Mock bank tools with ownership checks and confirmations | done | `src/voicebot/tools.py` |
| Synthetic Taglish text generator with labels and fake PH PII | done | `synth/text_gen.py` |
| Text eval (intents, query count, PII leak, scam precedence) | done | `evals/run_text_eval.py` |
| STT backends (faster-whisper on CUDA, mlx-whisper on Mac), TTS (Edge Filipino voices, local MMS fallback) | CUDA path measured on the RTX 4060 (large-v3-turbo, 0.28 s warm for a 4.4 s clip); Mac path not yet run | `src/voicebot/speech/` |
| Synthetic voice generator (voices, rates, noise, 8 kHz phone channel) and STT eval (WER, CER, entity accuracy per bucket) | written, run on your hardware | `synth/voice_gen.py`, `evals/run_stt_eval.py` |
| Real-time voice call in the browser (Pipecat 1.18.0 over a WebSocket: Silero VAD, STT, text core, Edge TTS, barge-in, push-to-talk mode as a forced end of turn) | works on the RTX 4060 (synthetic caller: STT 0.5 to 0.7 s per turn, core under 4 ms, barge-in flushes the reply; one shared STT model, 3.9 GB of 8 GB VRAM in use) | `src/voicebot/live/`, page at `/` |
| Push-to-talk web demo (fallback) | spoken replies with asynchronous synthesis and a bounded recording deadline | `src/voicebot/web/`, page at `/ptt` |
| Web limits (PRI0 #7) | per-address request and call limits, live idle timeout, in-memory upload cap, expiring push-to-talk sessions | `src/voicebot/web/` |

## Quick start

```bash
# 1. Text core only (any machine, no GPU, no network)
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m pytest -q
python -m voicebot.cli --no-llm --trace

# 2. Synthetic data and the text eval
python synth/text_gen.py --n 600 --out data/synth/text.jsonl
python -m evals.run_text_eval --data data/synth/text.jsonl
python -m evals.run_text_eval --data data/heldout_handwritten.jsonl   # scoring only, never tuning

# 3. Voice on the RTX 4060 box
pip install -e ".[voice-cuda,synth,dev]" fastapi uvicorn python-multipart
set -a; source configs/cuda.env; set +a                 # PowerShell: load the variables manually
ollama pull aisingapore/Gemma-SEA-LION-v4.5-E2B-IT
uvicorn voicebot.web.server:app --host 127.0.0.1 --port 8000 --no-proxy-headers --ws-max-size 65536

# 3b. Voice on the Mac mini
pip install -e ".[voice-mac,synth,dev]" fastapi uvicorn python-multipart
set -a; source configs/mac.env; set +a
uvicorn voicebot.web.server:app --host 127.0.0.1 --port 8000 --no-proxy-headers --ws-max-size 65536

# 4. Synthetic voice and the STT eval
python synth/voice_gen.py --text data/synth/text.jsonl --n 120 --out data/synth/audio
python evals/run_stt_eval.py --manifest data/synth/audio/manifest.jsonl
```

`ffmpeg` must be on PATH (Windows: `winget install Gyan.FFmpeg`). Microphone access in the browser needs `localhost` or HTTPS (Cloudflare Tunnel gives HTTPS).

### Windows and CUDA notes

- faster-whisper needs CUDA 12 cuBLAS and cuDNN 9: `pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"`. The STT module adds their `bin` folders to the DLL search path itself, so PATH needs no change.
- Both the live call and push-to-talk page speak their replies. Set `TTS_BACKEND=none` for text-only replies on `/ptt`.
- The live server logs only warnings and errors (`LIVE_LOG_LEVEL`). At any level, raw transcripts stay out of the log: transcript frames print without their text and Pipecat's RTVI messages are off (checked at TRACE).
- A call closes after 60 seconds of silence after the last caller speech or bot reply, or after 600 seconds total.

### Web limits

Limits and sessions are process-local. Run one worker per origin. For the named Cloudflare Tunnel, keep the
origin bound to `127.0.0.1`, point the tunnel at `http://127.0.0.1:8000`, and start Uvicorn with
`--no-proxy-headers --no-access-log`. Set `WEB_TRUST_CLOUDFLARE=1` only for that setup so the app
can read `CF-Connecting-IP` from the loopback peer. Local runs use the socket peer by default.

| Environment variable | Default | Limit |
|---|---:|---|
| `WEB_API_REQUESTS_PER_MIN` | 60 | Requests per client address in a rolling minute across the API and push-to-talk uploads. Session close uses a separate allowance. |
| `WEB_MAX_CALLS`, `WEB_MAX_CALLS_PER_IP` | 4, 1 | Concurrent calls per process and per client address |
| `WEB_CALLS_PER_10_MIN` | 8 | Admitted calls per client address in a rolling ten minutes |
| `LIVE_IDLE_SECS`, `LIVE_SESSION_SECS` | 60, 600 | Idle and absolute live call deadlines in seconds |
| `LIVE_IDLE_PCM_RMS`, `LIVE_MAX_FRAME_BYTES` | 128, 32000 | Caller audio activity threshold and max accepted frame size |
| `WEB_MAX_UPLOAD_BYTES` | 2097152 | Encoded audio bytes per push-to-talk upload. Larger uploads return HTTP 413. |
| `AUDIO_DECODE_TIMEOUT_SECS`, `PTT_AUDIO_TIMEOUT_SECS` | 10, 20 | Decoder subprocess deadline and push-to-talk decode plus recognition deadline in seconds |
| `PTT_TTS_TIMEOUT_SECS` | 10 | Maximum push-to-talk speech synthesis wait in seconds. If synthesis fails, the page still shows the text reply. |
| `WEB_SESSION_SECS`, `WEB_MAX_SESSIONS` | 600, 128 | Push-to-talk inactivity limit in seconds and stored session cap |
| `WEB_MAX_TRACKED_IPS` | 2048 | Max client addresses tracked per rate-limit window |

Push-to-talk creates a random session token and keeps the session in memory until it closes or expires.
End session closes it explicitly. The page also tries to close it when you leave. Live calls each have a fresh
session that is released with the call. Audio uploads are processed in memory.

A push-to-talk deadline returns HTTP 504. Native recognition has one worker slot, which becomes available when the underlying call finishes. In the meantime a new audio request returns HTTP 503.

Ollama calls use `VOICEBOT_LLM_TIMEOUT` (default 8 seconds). After a failed call the app uses deterministic fallback for `VOICEBOT_LLM_RETRY_SECS` (default 30 seconds). One request probes Ollama when the cooldown ends. Model thinking is off by default (`VOICEBOT_LLM_THINK=1` turns it on; it adds about 4 seconds per answer), and Ollama keeps the model loaded for `VOICEBOT_LLM_KEEP_ALIVE` (default `30m`) because a cold load takes longer than the timeout.

## Results so far

| Eval | Data | Exact intent match | PII leak rate | Scam precedence |
|---|---|---|---|---|
| Text core v0 | 600 synthetic (templates) | 0.915 | 0.0 | 1.0 |
| Text core v1 | same 600 | 0.992 | 0.0 | 1.0 |
| Text core v1 | 30 handwritten, never used for tuning | 0.567 | 0.0 | 0.5 |
| Fraud first (PRI0 #2) | same 30 handwritten | 0.567 | 0.0 (not meaningful: no PII labels) | 1.0 (see the caveat in `docs/EVAL_LOG.md`) |

The gap between 0.992 and 0.567 was the main early finding: the rules fit the templates that generated the data. Later results (speech, dialog, privacy, UAT) are in [CHANGELOG.md](CHANGELOG.md) and `docs/EVAL_LOG.md`.

## Repo map

- `src/voicebot/`: the bot (text core, speech, web)
- `data/kb/`: knowledge base documents (versioned front matter)
- `synth/`: synthetic text and voice generators
- `evals/`: WER and eval runners
- `docs/`: architecture, plan, PRD, proposals, eval log, UAT script, datasets, model gateway, learning path, diagrams

## Privacy

All customer data is fake. Transcripts are redacted before they reach the LLM, the logs or TTS. Only the final redacted reply text is sent to the Edge TTS service. Set `TTS_BACKEND=mms` to keep everything on the machine.

## License

Apache License 2.0. See [LICENSE](LICENSE). The demo voices are for demonstration only: `edge-tts` uses a consumer endpoint with no commercial terms, and `facebook/mms-tts-tgl` is CC-BY-NC 4.0.
