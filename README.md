# Mag-usapp

**Mag-usapp** (from the Tagalog *mag-usap*, "to talk", plus a "p" for app) is a cascaded voice assistant for **CurieMeowPay**, a fictional Philippine e-wallet. Callers speak Tagalog, English or Taglish. The bot checks balances, blocks cards, tracks transfers, answers fee and limit questions from a knowledge base, and routes scam reports to a fraud path first. It runs on your own hardware: an NVIDIA CUDA machine or an Apple Silicon Mac.

## Try it

- **Live voice call:** [https://mag-usapp.stream](https://mag-usapp.stream). Use Chrome or Edge on a computer, allow the microphone, click **Start call**, and talk. Headphones help.
- **Push-to-talk page** (fallback, turn by turn, or type instead): [https://mag-usapp.stream/ptt](https://mag-usapp.stream/ptt).
- **Five-minute guide:** [docs/TRY_IT.md](docs/TRY_IT.md) has eight calls to try and what each should do. The full 56-scenario test script is [docs/UAT_SCRIPT.md](docs/UAT_SCRIPT.md).
- **Proposal:** [docs/PROPOSAL.md](docs/PROPOSAL.md) ([PDF](docs/Mag-usapp_Proposal.pdf)), with the full version in [docs/PROPOSAL_FULL.md](docs/PROPOSAL_FULL.md) ([PDF](docs/Mag-usapp_Proposal_Full.pdf)).

The demo runs on two home machines through a Cloudflare Tunnel: an RTX 4060 desktop runs speech, the web server and the text core, and a MacBook runs the local language model, with the desktop's own model as the backup. All data is fictional; please don't say real personal details.

```
mic -> VAD / turn detection -> STT (Whisper) -> normalize -> PII redaction -> multi-query split
    -> orchestrator (scam precedence, tools, knowledge base, confirmations) -> voice response policy -> TTS -> speaker
```

STT is speech-to-text. TTS is text-to-speech. VAD is voice activity detection. PII is personally identifiable information.

## Releases and development

The current release is **v1.0.0.0** (2026-12-18). [CHANGELOG.md](CHANGELOG.md) lists what each version changed and how it was measured. Development happens in a private repository, because it holds the held-out evaluation sets used only for scoring. This public repository receives one tested snapshot per release.

## What works in v1.0.0.0

| Part | Status | Where |
|---|---|---|
| Real-time voice call in the browser (Pipecat over a WebSocket: Silero VAD, Whisper STT, text core, TTS) | Barge-in median reaction `159 ms`, with `0` false stops on steady noise (synthetic caller, local socket, measured). A number read in groups is answered as one turn. Push-to-talk inside the call. | `src/voicebot/live/`, page at `/` |
| Call screen | Call-state banner, microphone level meter, transcript with privacy badges and language tags, clear errors and reconnect | `src/voicebot/web/live.html` |
| Push-to-talk page (fallback) | Spoken replies, a typed-turn option, race-safe recording | `src/voicebot/web/`, page at `/ptt` |
| Text core: normalization, PII vault, multi-query split, orchestrator, voice response policy | Two requests in one sentence are handled in order; confirmations need a clean yes and expire; replies are capped for the ear | `src/voicebot/` |
| Fraud first | The whole turn is checked for a scam or fraud incident before any pending action or tool | `nlu.fraud_signal`, `orchestrator.turn` |
| Privacy | Card, phone, account, email and name redaction before any model, log or TTS; OTP, PIN, MPIN and passwords discarded, with a spoken warning; the bot never asks for them. `3` of `209` spans leaked on a scoring-only synthetic set (measured). | `normalize.py`, `pii.py`, outbound guard in `orchestrator.py` and `llm.py` |
| Knowledge base | English and Tagalog guides (fees, limits, transfers, cards, security) with hybrid retrieval (BM25 plus dense, RRF). Topics it does not cover get an honest offer of a live agent. | `src/voicebot/kb.py`, `data/kb/` |
| Mock bank tools | Balances, card blocks, transfer lookups and cases, with ownership checks | `src/voicebot/tools.py` |
| Model gateway | Several local Ollama machines with failover or round robin, a hard per-call deadline and health checks | `src/voicebot/llm.py`, `docs/LLM_GATEWAY.md` |
| Web security | Per-address limits, call caps, idle timeout, bounded uploads, expiring sessions, security headers with a per-response nonce CSP | `src/voicebot/web/` |
| Tests and evals | 1133 tests with CI on Ubuntu and Windows; UAT script 45/45 automatic scenarios; dialog eval 20/20 calls | `tests/`, `evals/` |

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

## Results

All numbers are measured; `docs/EVAL_LOG.md` has the setup and caveats. Speech numbers use synthetic voices until the real-voice set is scored.

| Eval | Data | Result |
|---|---|---|
| UAT script (rules only, every turn safety-checked) | 45 automatic scenarios | 45 pass, 0 known gaps |
| Scripted dialog eval | 20 multi-turn calls, 45 turns | tasks 20/20, turn actions 45/45, mid-call fraud overrides 5/5 |
| Privacy (redaction before any model, log or TTS) | 200 synthetic rows held out from tuning, 209 PII spans | 3 spans leaked (1.4%), 0 of 30 clean rows falsely redacted |
| Speech-to-text (`large-v3-turbo`, RTX 4060) | 360 synthetic clips (clean, noisy, phone) | word error rate 0.113, ID-digit accuracy 0.864 (Tagalog 0.792) |
| Barge-in | synthetic caller, local socket | median reaction 159 ms, 0 false stops on steady noise |

Early text-core results, kept because they shaped the later work:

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
