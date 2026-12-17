# Architecture

## One spoken turn

```mermaid
flowchart LR
  A[Browser mic<br/>WebRTC or push-to-talk] --> B[VAD + turn detection<br/>Silero, endpointing, barge-in]
  B --> C[STT<br/>faster-whisper CUDA / mlx-whisper Mac]
  C --> D[Normalize<br/>spoken digits, product terms]
  D --> E[PII redaction<br/>placeholders + session vault, secrets discarded]
  E --> G{Fraud incident<br/>anywhere in the turn?}
  G -- yes --> H[Fraud path<br/>clear pending, open case]
  G -- no --> F[Multi-query split<br/>connectors + intent per segment]
  F --> I[Orchestrator<br/>confirmations, slot filling, ordered handlers]
  I --> J[Tools<br/>balance, card block, transfer status]
  I --> K[Knowledge base<br/>BM25 + dense, RRF, versioned docs]
  K --> L[LLM grounded answer<br/>Ollama, local]
  J --> M[Voice response policy<br/>short, one question, amounts as words, masked PII, safety check]
  L --> M
  H --> M
  M --> N[TTS<br/>Edge fil-PH / MMS local]
  N --> A
  E -.placeholders only.-> O[(Logs and traces)]
  J -.vault values only.-> E
```

## Why each block exists

| Block | Interview question it answers | Design choice |
|---|---|---|
| VAD and turn detection | When has the caller finished? Barge-in? | Silero VAD with a longer silence threshold while a number is being read |
| STT | WER, Taglish | Whisper large-v3-turbo with a Taglish banking prompt; WER reported per language, channel and digits bucket |
| Normalize | Spoken numbers | Digit words in English, Tagalog and Spanish-derived forms become digits before redaction; a comma pause inside a spoken number does not split it |
| PII redaction | PII in real time | Typed placeholders for cards, mobiles and landlines, accounts, emails (written or spoken) and names; raw values only in a session vault (hidden from `repr`) read by tools; pending actions hold handles, resolved at the tool; OTP, PIN, MPIN, CVV and passwords are discarded, never stored; nothing raw in logs, LLM or TTS |
| Multi-query split | Several requests in one breath | Split at connectors (tapos, saka, and then) and at commas or "at/and" only when both sides carry an intent |
| Scam precedence | Safety | Checked on the whole redacted turn before any pending confirmation or tool: an incident cue (scam, hacked, unauthorized, someone asked for or got an OTP or PIN) clears pending actions and opens one fraud case; a safety question ("paano makaiwas sa phishing?") goes to the KB instead |
| Orchestrator | How the LLM output is processed | Deterministic handlers for money actions; LLM only for grounded KB answers and unlabeled segments. The classifier gets a written definition per label, including non-banking turns (greeting, language switch, repeat, complaint, case question), so they are never forced into a banking label. A grounded answer of `NO_ANSWER` becomes the "log a case for a live agent?" offer, so the bot never claims a live hand-off it did not make. Case questions answer from this call's cases |
| Voice response policy | What goes back to the customer | Max sentences, one question, amounts as words, references digit by digit, masked PII, credential-request block |
| TTS | Filipino voice | Edge neural Filipino voices (free); MMS Tagalog as the fully local fallback |

## Hosts

| | RTX 4060 mini-desktop | Mac mini (Apple Silicon, 24 GB) |
|---|---|---|
| STT | faster-whisper, CUDA float16 | mlx-whisper |
| LLM | Ollama (CUDA) | Ollama (Metal) |
| Config | `configs/cuda.env` | `configs/mac.env` |
| Role | always-on host for testers through Cloudflare Tunnel | development, second host, latency comparison; optional LLM server for the 4060 host over the LAN through the LLM gateway (`VOICEBOT_LLM_HOSTS`, failover or round robin; see `docs/LLM_GATEWAY.md`) |

## Latency budget (target, to be measured)

| Stage | Target P50 |
|---|---|
| End of turn (VAD silence) | 300 to 500 ms |
| STT final | 150 to 400 ms |
| Text core | under 10 ms (measured: P95 under 1 ms) |
| LLM first token (KB answers only) | 300 to 800 ms |
| TTS first audio | 200 to 500 ms |
| Voice to voice | under 1.5 s P50, under 2.5 s P95 |

Push-to-talk adds the full STT and TTS time because nothing streams; the Pipecat pipeline streams STT and TTS and starts speaking on the first sentence.
