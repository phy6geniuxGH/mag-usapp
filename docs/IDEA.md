# IDEA: Mag-usapp

> IDEA.md is human-owned (FSDC). Agents: align README.md, docs/PLAN.md, docs/ARCHITECTURE.md and AGENTS.md with the **MVP by Dec 18** column of the Scope boundary section at the end of this file only. Post-MVP items are the vision: do not build them before v0.1.0.0. [edited 2026-12-16]

## I - Initiate (What?)

Mag-usapp is an conversational voice assistant application that a Filipino e-wallet or banking customer can talk to in Tagalog, English or 'Taglish' (mixed Tagalog and English sentence construction). It checks balances and related banking details, blocks and flags cards, tracks transfers with short details, answers fee and limit questions, and sends scam reports to a fraud path before anything else.

Built as a 1-week technical demonstration aligned with a design and pipeline proposal for a senior machine learning engineer position application, on a fictional e-wallet (CurieMeowPay) [edited 2026-12-16, S1] with synthetic customers only.

## D - Design (How, part 1)

**Main Pipeline (entire conversation)**
```
						 ____________			
Input: customer call --> | voicebot | --> Output: voicebot response
						 ------------
								|
					real-time: voicebot pipeline
								|
			post-processing: transcription/speech analytics
```

**Voicebot Pipeline (one spoken turn):**

```
microphone -> VAD / turn detection -> STT -> normalize -> PII redaction -> multi-query split
    -> scam check -> multi-agent -> voice response policy -> TTS -> speaker
```

VAD: voice activity detection. STT: speech-to-text. PII: personally identifiable information. TTS: text-to-speech.

Multi-agent Approach:
```
scam check
	|
multi-agent
	|-- orchestrator agent
		|-- agent tools
		|-- records agent
			|-- database (SQLite)
		|-- policy agent
			|-- knowledge bases, RAG
		|-- refund agent
		|-- communication agent -> voice response policy
	|
voice response policy
```

**Input and output:**

| | Description |
|---|---|
| Input | Caller audio from the browser (push-to-talk now, streaming WebRTC with barge-in next) |
| Output | Short spoken reply in the caller's language mix, with amounts read as words and sensitive values masked |
| Side outputs | Redacted transcripts and per-stage timings for evals; never raw PII |

**Architecture:**

- Frontend: NiceGUI-based application that can be hosted in web or be deployed as a desktop application.
- Backend: a text core in plain Python (normalize, redact, split, orchestrate, respond), speech adapters for two hosts, a mock bank tool layer, a versioned knowledge base with hybrid retrieval, and various local LLMs (large language model) hosted using Macbook Pro M5 24GB, Mac Mini M6 24GB, Beelink SER5 Max, and RTX 4060 enabled-Minisforum Desktop computer, all connected within the same network. Also, local LLMs can be used for grounded answers and unlabeled segments. A cloud-based LLM API (Claude, OpenAI, or Gemini) can be utilized for better agentic orchestration performance but cost must be monitored. 
- Trust boundary: raw values live only in a per-session vault that tools read; the LLM, logs and TTS see placeholders.

**Project structure:** `app/` (frontend) `src/voicebot/` (bot), `src/ts_analytics/` (transcription/speech analytics) ,`data/kb/` (knowledge base), `synth/` (synthetic data), `evals/` (WER and text evals), `tests/`, `configs/` (one env file per host), `docs/` (plan, architecture, decisions, eval log, proposal). `models/` (Hugging Face foundation models, LLMs)

## E - Execute (How, part 2)

| Area                 | Choice                                                                                                                                                                                                                      |
| -------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Language             | Python 3.11+, type hints, functional style                                                                                                                                                                                  |
| Speech               | faster-whisper (CUDA) and mlx-whisper (Mac), Whisper large-v3-turbo with a Taglish banking prompt; Edge Filipino voices for TTS, MMS Tagalog as local fallback (both demo-only)                                             |
| Streaming            | Pipecat with Silero VAD and barge-in (gated on Dec 16)                                                                                                                                                                      |
| Local LLM            | Ollama with a Filipino-tuned Gemma SEA-LION model or LMStudio deployed local LLM reachable through OpenAI API format                                                                                                        |
| Retrieval            | BM25 + dense embeddings, fused with RRF (reciprocal rank fusion)                                                                                                                                                            |
| Hardware             | RTX 4060 mini-desktop (CUDA, on by demand), Mac mini M6 (Apple Silicon, 24 GB,  always on for LLM inteference), Macbook Pro M5 (Apple Silicon, 24GB, on by demand), Beelink SER5 Max (AMD, 32 GB DDR5, always-on demo host) |
| Data                 | Synthetic Taglish text and voice with fake Philippine PII; handwritten held-out sets never used for tuning                                                                                                                  |
| Safety               | Redact before any model sees text; scam check first; the bot never asks for an OTP, PIN, MPIN or password                                                                                                                   |
| Testing              | pytest with strict xfail tests as the merge gate; text, STT and privacy evals logged in `docs/EVAL_LOG.md`, actual real-time conversation: developer vs. application.                                                       |
| Workflow             | Orca with three AI agents (one builds, one reviews, one owns data and language); FSDC approves every merge                                                                                                        |
| Deploy               | Desktop application,                                                                                                                                                                                                        |
| Database             | SQLite (for text-based data)                                                                                                                                                                                                |
| Storage              | Local filesystem                                                                                                                                                                                                            |
| Cloud-based LLM APIs | Claude, OpenAI, Gemini (only for unreachable local LLM interference)                                                                                                                                                        |
| Secret scope         | API keys, tokens, and secrets must be secured in an untracked .env                                                                                                                                                          |
| Output               | Technical Demonstration, recorded video of the application working in real time, GitHub repo for the source code.                                                                                                           |


## A - Apply (Why?)

Filipino e-wallet customers switch between Tagalog and English mid-sentence, read numbers aloud in either language, and often ask for several things in one breath. A scam report has to override every other request in the call, and a wrong card block or a leaked number costs the customer money. A voice channel that handles Taglish, splits multiple requests, puts fraud first and never exposes PII would let customers get answers and freeze cards without waiting for a human agent. Also, an voicebot application that has post-processing of transcribed speech using NLP (Natural Language Processing) through foundation and large-language models can help verify and further analyze the customer speech, sentiments, and theme understanding. 

For this application, the demo shows the four topics the interviewer asked about (WER on Taglish, multiple queries in one utterance, processing LLM output for the customer, real-time PII handling) as working code with honest measurements.

## Scope boundary [added 2026-12-16]

Decisions S1 to S11 are logged in `docs/reviews/DECISIONS.md` (local only, not in the public repo) [edited 2026-12-16, N18, S11].

| Area | MVP by Dec 18 (v0.1.0.0) | Post-MVP vision | Decision |
|---|---|---|---|
| Brand | CurieMeowPay, applied in `feature/fsdc-a0011-rebrand` before the demo video [edited 2026-12-16, N20] | - | S1 |
| Orchestration | Deterministic orchestrator. The existing modules are described as agents: orchestrator agent = `orchestrator.py`, records agent = `tools.py`, policy agent = `kb.py` + `llm.py`, communication agent = `respond.py` | LLM-driven multi-agent orchestration; refund agent and refund intent | S2 |
| Records | In-memory mock bank (`tools.py`) | SQLite records database | S3 |
| Post-processing | Redacted transcripts and per-stage timings saved for evals | Speech analytics (`src/ts_analytics/`): sentiment, themes and verification with foundation models and LLMs | S4 |
| Frontend | FastAPI web demo (push-to-talk, or Pipecat if T1 passes) through Cloudflare Tunnel | NiceGUI app (`app/`) for web and desktop | S5, S9 |
| Hardware | RTX 4060 (CUDA, demo host, on for tests and the demo); Mac mini and MacBook Pro M5 (Apple Silicon, MLX path) | Beelink SER5 Max as always-on host (needs a CPU-only STT path) | S6 |
| LLM runtime | Ollama through an OpenAI-format client (`feature/fsdc-a0012-llm_client` [edited 2026-12-16, N20]); can run on the Mac mini over the LAN | Benchmark llama.cpp and LM Studio (MLX) against Ollama; Unsloth for fine-tuning | S7 |
| Cloud LLM | None | Claude, OpenAI or Gemini fallback with placeholders only, cost logging, keys in an untracked `.env` | S8 |
| Deliverables | Live web link, demo video, GitHub repo, proposal | Desktop app | S9 |
| Models folder | Not needed | `models/` for Hugging Face models, git-ignored | S10 |

Kept in the MVP from this IDEA: secrets only in an untracked `.env`, a live developer-vs-app conversation test (used for the demo video), and "e-wallet or banking" wording.
