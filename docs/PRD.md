# Mag-usapp: Product Requirements Document

> Draft by the builder (2026-12-15) from docs/IDEA.md, README.md, docs/PLAN.md, docs/ARCHITECTURE.md, docs/DECISIONS.md, docs/EVAL_LOG.md and a local review note. FSDC confirmed all targets on 2026-12-16 (D11). Template: docs/PRD_TEMPLATE.md (local only, not in the public repo).

---

## 0. Document Control

| Field | Value |
|---|---|
| Product | Mag-usapp (Taglish voicebot for a fictional e-wallet; brand CurieMeowPay) |
| Document version | 0.3 (draft) |
| Status | Draft |
| Owner (accountable) | FSDC (Francis) |
| Contributors and reviewers | An AI builder, an AI code reviewer and an AI language reviewer (data, language, proposal) |
| Last updated | 2026-12-16 |
| Related documents | docs/IDEA.md, docs/INSTRUCTION.md, docs/PLAN.md, docs/ARCHITECTURE.md, docs/reviews/DECISIONS.md (local only, not in the public repo), docs/EVAL_LOG.md |
| Ticket prefix | `fsdc-` (branches `feature/fsdc-xNNNN-title`, x = a, b or c per agent) |

### Change Log

| Date | Version | Section(s) | Change | Ticket |
|---|---|---|---|---|
| 2026-12-15 | 0.1 | All | First draft from existing project docs | - |
| 2026-12-16 | 0.3 | 0, 10, 16, 18, 19 | Targets confirmed (D11); brand CurieMeowPay (S1); Ollama with OpenAI-format client (S7); decision files merged (O4); PRI0 to PRI2 labels (N7) | - |
| 2026-12-16 | 0.2 | 0, 5, 9, 10, 19 | Scope boundary from IDEA.md (S1 to S10): post-MVP items moved to the roadmap; MacBook Pro M5 added as a host | - |

---

## 1. Product Overview

### Product Name

Mag-usapp, from the Tagalog *mag-usap* ("to talk") plus "p" for app.

### Product Type

Voice agent with a web front end (push-to-talk now, streaming WebRTC next).

### One-Sentence Description

Mag-usapp lets e-wallet customers ask for balance checks, card blocks, transfer status and policy answers by speaking Tagalog, English or Taglish, so that they get help without waiting for a human agent and without exposing personal data.

### Problem Statement

Filipino callers mix Tagalog and English, read numbers in either language, and often make several requests in one utterance. Off-the-shelf voice bots built for one language mishear these turns, drop secondary requests and send raw card or phone numbers to models and logs. The Day 1 text core shows the gap: 0.992 exact intent match on template data but 0.567 on 30 handwritten utterances (measured, `docs/EVAL_LOG.md`).

### Target Outcome

1. Taglish turns understood well enough to act on (intent exact match, query count; Sec 16 M-01, M-02).
2. Scam reports always take precedence over other requests (M-03).
3. No raw PII reaches the LLM, logs or TTS (M-04).
4. Speech recognized accurately on digits and amounts (M-05, M-06).
5. Replies start fast enough for a phone-like conversation (M-07, M-08).
6. Testers complete scripted tasks end to end (M-09).

### Non-Goals

- Real money movement, real accounts or real customer data.
- Telephony (SIP or PSTN) in the demo.
- Speaker identification, voiceprints or emotion detection (biometric data).
- Asking the caller for an OTP, PIN, MPIN or password, under any flow.
- Free-form LLM answers about account data; the LLM answers only from versioned knowledge base documents.

---

## 2. Target Users

### Primary Users

Customers of a Philippine e-wallet calling about their own account: balance, lost card, missing transfer, fees and limits, scams.

### Secondary Users

- Fraud and contact-center agents who receive escalated cases (production; mocked in the demo).
- Reviewers of the demo: the interviewer and the conversational AI team.

### User Skill Level

General public; no technical skill assumed. Many speak Taglish by default.

### User Context (where, when, how often)

Mobile phone or browser, often in noisy places, usually during a problem (lost card, missing money, possible scam). Low patience; short sessions.

### Languages and Accessibility Needs

Tagalog, English and Taglish, including numbers read in English or Tagalog. Voice-first; the web page shows the transcript and reply text for users who cannot hear the audio.

### Personas

| Persona | Goal | Context | Top frustration | Success looks like |
|---|---|---|---|---|
| Lost-card caller | Block the card now | Outside, noisy, stressed | Being asked to repeat the card number | Card blocked after one confirmation |
| Scam victim | Stop the loss and reach a person | Just got a suspicious call | Bot asks about something else first | Fraud case opened and hand-off offered in the first reply |
| Fee checker | Know the cost of an InstaPay transfer | At home, calm | Long, generic answers | One-sentence answer from the current fee document |

---

## 3. Core Problem

### Current Workflow

Customer opens the app help section or calls a hotline, navigates menus in English, waits for an agent, repeats account details, and is asked to read sensitive numbers aloud to a person or an IVR (interactive voice response) system.

### Pain Points

- Language mismatch: menus and bots assume one language (no measured number; assumption).
- Multiple requests in one breath are handled one at a time or dropped.
- Scam reports wait in the same queue as fee questions.
- Sensitive numbers spoken aloud end up in transcripts and logs.

### Opportunity

Open Whisper models handle Tagalog, small Filipino-tuned LLMs run locally, and streaming frameworks such as Pipecat make barge-in possible on modest hardware. A cascaded design keeps every step inspectable, which a bank needs for audit (VB-01).

### Jobs To Be Done

| When I... | I want to... | So that... |
|---|---|---|
| lose my card | block it in one short call | nobody can use it |
| get a suspicious call or see a transfer I did not make | report it before anything else | the loss stops and a person helps me |
| send money that has not arrived | check its status with my reference number | I know whether to wait or escalate |
| am unsure about a fee or limit | ask in my own words | I know the cost before I transfer |

---

## 4. Primary Workflow

### Main User Journey

1. Caller opens the demo page and allows microphone access.
2. Caller speaks (push-to-talk; streaming with barge-in after T1).
3. The bot transcribes, normalizes spoken digits, redacts PII and splits the utterance into requests.
4. If any part of the turn reports a fraud incident, the fraud path runs first, before any pending confirmation, and nothing else runs that turn [edited 2026-12-16, PRI0 #2].
5. Otherwise each request is handled in order: tools for account actions (with confirmation for irreversible ones), the knowledge base for policy questions.
6. The bot speaks one short reply with at most one question.
7. Caller confirms, answers the question, adds a request or says goodbye.

### Critical Path

`audio -> STT -> normalize -> redact (privacy gate) -> split -> scam check (safety gate) -> handler -> confirmation (review gate for irreversible actions) -> voice response policy (outbound guard) -> TTS`

### Failure and Recovery Paths

| Step | Failure | What the caller hears | Recovery |
|---|---|---|---|
| STT | Empty or low-confidence transcript | A short re-ask | Caller repeats; session state kept |
| Split or intent | No intent found | Clarifying question | LLM classifier fallback (VB-05) |
| Tool | Card or reference not found or not owned | Says it cannot find it, asks again | Slot repair; escalation after 2 failed tries |
| Knowledge base | Low relevance score | Says it does not know, offers an agent | Abstention (PRI1 #10) |
| LLM | Unavailable or slow | Extractive KB answer | Fallback already in code |
| TTS | Edge unavailable | Reply from MMS local voice | `TTS_BACKEND=mms` |

### Conversation Flow

States in `Session.pending`: none, need_card, need_ref, block_card (awaiting confirmation). A scam signal from any state moves to the fraud path. Confirmation expires or is cancelled by a denial ("hindi", "cancel"). Multi-request turns queue secondary slot prompts. Two failed slot attempts escalate to an agent. Full state diagram: proposal diagram 4.

---

## 5. Features and Scope

### Full Feature Set

1. Speech-to-text on two hosts (CUDA and Apple Silicon).
2. Spoken-digit normalization (English, Tagalog, Spanish-derived forms).
3. PII redaction with a per-session vault.
4. Multi-query splitting with one intent per segment.
5. Scam precedence and fraud case creation.
6. Mock bank tools: balance, card block with confirmation, transfer status, open case.
7. Versioned knowledge base with hybrid retrieval and grounded LLM answers.
8. Voice response policy: short replies, one question, amounts as words, masked PII, credential-request block.
9. TTS with Filipino voices and a local fallback.
10. Push-to-talk web demo.
11. Streaming pipeline with barge-in (Pipecat, T1).
12. Synthetic text and voice generation; text, STT and privacy evals.
13. Latency instrumentation per stage.
14. Public demo through Cloudflare Tunnel with resource limits.
15. Physics-informed acoustic quality layer (T10, stretch).

### Must-Have MVP Features

| ID | Feature | User value | Acceptance criteria (testable) | Linked metric |
|---|---|---|---|---|
| FR-01 | Scam precedence | Fraud handled first | A scam signal anywhere in the turn runs the fraud path before any pending or other action (PRI0 #2 xfails flipped) | M-03 |
| FR-02 | PII redaction and vault | No raw numbers leak | Names, landlines, +63 numbers and comma-paused digits redacted; vault scoped per session (PRI0 #4) | M-04 |
| FR-03 | Confirmation lifecycle | No accidental card block | Confirmation question never cut by the sentence cap; expiry and cancel paths tested (PRI0 #3) | M-09 |
| FR-04 | Outbound guard | Nothing unsafe is spoken | Placeholders and model output checked before TTS; transfer references masked (PRI0 #5) | M-04 |
| FR-05 | Multi-query split | Several requests in one breath | Query count accuracy meets M-02 on held-out data | M-02 |
| FR-06 | Grounded KB answers with abstention | Correct fee and limit answers | Answers cite a KB document version; low relevance gives "I don't know" plus agent offer | M-01 |
| FR-07 | Voice route that runs on both hosts | Demo works on either machine | Async voice route without nested event loops (PRI0 #1); smoke test passes on CUDA and Mac | M-07 |
| FR-08 | Web resource limits | Safe public link | Upload size, duration, rate limit and timeouts enforced (PRI0 #7) | - |
| FR-09 | Honest privacy eval | Trustworthy leak number | PII leak rate reported on PII-labelled held-out data with N and per-type recall (PRI0 #6) | M-04 |

### MVP Execution Boundary

**MVP includes:**
- FR-01 to FR-09, push-to-talk web demo, evals on synthetic and held-out data, two-host smoke results.
- Streaming with barge-in only if T1 passes the Dec 16 gate (D13).

**MVP excludes:**
- Telephony, real authentication, production TTS, NER-based PII (named-entity recognition), T10 acoustics, desktop app, streaming LLM.
- From IDEA.md scope boundary: LLM-driven multi-agent orchestration and refund agent (S2), SQLite records (S3), speech analytics (S4), NiceGUI web and desktop app (S5, S9), Beelink host (S6), cloud LLM fallback (S8).

### Should-Have Features

- Pipecat streaming with barge-in (T1).
- Rules vs LLM vs hybrid intent classification decision (D15).
- Tagalog knowledge base documents (language reviewer task 3).
- Natural Taglish reply templates (language reviewer task 2, D10).

### Could-Have Features

- LLM paraphrase generator for synthetic data (T5).
- Per-stage latency shown in the web page.
- T10 acoustic quality layer.

### Feature Roadmap

| Item | Depends on |
|---|---|
| SIP telephony | Production transport choice (LiveKit or Pipecat cluster) |
| NER-based PII detection | Labelled Taglish PII data |
| Fine-tuned Taglish STT | Consented recorded Taglish banking audio |
| Online evals and monitoring | Production deployment |
| Live agent hand-off | Contact-center integration |
| LLM-driven multi-agent orchestration with a refund agent (S2) | Stable MVP handlers and an agent eval set |
| SQLite records database (S3) | Records schema in Sec 6.5 |
| Speech analytics: sentiment, themes, verification (S4) | Redacted transcript store |
| NiceGUI web and desktop app (S5) | Stable core API |
| Beelink SER5 Max always-on host (S6) | CPU-only STT path and latency check |
| LLM runtime benchmark: llama.cpp and LM Studio (MLX) against Ollama (S7) | OpenAI-format client (`feature/fsdc-a0012-llm_client`) |
| Cloud LLM fallback (S8) | Cost logging, placeholder-only payloads, keys in `.env` |

### Demo vs Production Scope

| Concern | Demo choice | Production equivalent | Why they differ |
|---|---|---|---|
| TTS | Edge fil-PH voices and MMS Tagalog (demo-only) | Managed fil-PH neural TTS under a commercial licence, private endpoint | Licence and service-level terms |
| Transport | Push-to-talk or Pipecat over a WebSocket, through Cloudflare Tunnel | Media cluster in a private network with SIP and WebRTC | No public tunnels in banking; phone lines need SIP |
| Caller authentication | Fixed mock customer in the session | In-app authentication with step-up checks | Prevent account takeover |
| Session and vault | In-memory per process | Encrypted store with short TTL (time to live), no audio on disk | Failover, audit, memory bounds |
| PII detection | Normalizer plus regex rules | Rules plus a Taglish NER model | Regex misses free-form names and addresses |
| STT | Whisper large-v3-turbo, utterance-batched | Streaming STT fine-tuned on consented Taglish audio | Lower WER and latency on real calls |
| LLM | Single-host Ollama, small Filipino-tuned model | Private autoscaled inference with streaming to TTS | Concurrency and latency |
| Agent hand-off | Mock case number | Warm transfer with context | Callers must reach a person without repeating details |
| Monitoring | Offline pytest and eval scripts | CI (continuous integration) evals plus online telemetry | Catch drift and safety regressions |

---

## 6. Data Requirements

### Input Data

Caller audio (16 kHz web, 8 kHz simulated phone), converted to transcripts. Knowledge base markdown files with version front matter.

### Stored Data

Demo: in-memory session state and vault only. Redacted transcripts, intents and timings in eval reports. No raw audio from testers kept after the turn (T8).

### Output Data

Spoken reply audio, reply text, redacted trace per turn, eval reports in `docs/eval/` and `docs/EVAL_LOG.md`.

### Later-Phase Outputs

Per-utterance acoustic measures (T10), tester task-success logs.

### Synthetic and Test Data

- Text: `synth/text_gen.py` templates in three language mixes with fake Philippine PII; labels come from the generator.
- Voice: `synth/voice_gen.py` with several voices, speaking rates, noise and an 8 kHz phone channel; provenance per file (generator, seed, voice, SNR, channel).
- Held-out, never used for tuning: `data/heldout_handwritten.jsonl` (30 rows, v1), `data/heldout_v2.jsonl` (from the language reviewer's draft after FSDC adjudicates 8 rows, D9, with PII labels), multi-turn mt001 to mt020.

## 6.5 Data Model

### Core Entities

#### `Session`: one conversation

| Field | Type | Key | Description |
|---|---|---|---|
| id | str | PK | Session identifier |
| customer | str | FK | Mock customer ID from the session, never from model output |
| pending | str or None | | none, need_card, need_ref, block_card |
| vault | Vault | | Placeholder to raw value map, session-scoped |
| history | list | | Redacted turns only |

#### `Query`: one request inside an utterance

| Field | Type | Key | Description |
|---|---|---|---|
| text | str | | Redacted segment text |
| intent | str or None | | report_scam, talk_to_agent, block_card, kb_question, case_info, transfer_status, check_balance, complaint, language, repeat, greeting, never_mind, goodbye |

#### `KBDoc`: one knowledge base document

| Field | Type | Key | Description |
|---|---|---|---|
| id | str | PK | e.g. fees-transfers |
| version | date | | e.g. 2026-12-01 |
| lang | str | | en or tl |
| type | str | | fees, limits, cards, security |

### Relationship Summary

```
Session 1-* Query
Session 1-1 Vault
KBDoc *-* Query (retrieved per kb_question)
```

### Erasure Path

Demo: the session and its vault are dropped at session end or time-out; nothing raw is written to disk. Production: delete by session ID across the vault store, with audit records holding placeholders only.

### Retention Enforcement

Session time-out in the web server (T8). Production: TTL on the vault store.

---

## 7. Roles and Permissions

### User Roles

Demo: caller (anonymous tester mapped to one mock customer). Production: authenticated customer, agent, fraud specialist.

### Permission Matrix

| Action | Caller | Agent (production) | Fraud specialist (production) |
|---|---:|---:|---:|
| Check own balance | yes | yes | yes |
| Block own card (after confirmation) | yes | yes | yes |
| Check own transfer status | yes | yes | yes |
| Open fraud case | yes | yes | yes |
| Read raw vault values | no | no | audited only |

### Enforcement Rules

Tools check that the card or transfer belongs to the session customer. The customer ID comes from the session.

### Account Management and Session Invalidation

Out of scope for the demo (no accounts). Production: any credential change revokes active voice sessions.

---

## 8. UI/UX Requirements

### Design Direction

Plain single page: talk button, live status, transcript and reply text, per-stage timings.

### Key Screens

One screen: conversation view with push-to-talk (or always-listening once T1 lands).

### Navigation Model

None beyond the single page.

### UX Principles

Fast first response, one question at a time, the caller's own language mix, no sensitive values on screen or in speech.

### Accessibility

Transcript and reply text shown for every turn; keyboard-operable talk button.

### Theme Colors

Not defined for the demo (FSDC to decide if needed).

### Voice and Conversation Design

| Item | Requirement |
|---|---|
| Persona and register | Polite, uses "po/opo", mirrors the caller's language mix |
| Max sentences per turn | 3 (`respond.for_speech`) |
| Questions per turn | 1 |
| Reading numbers, amounts, dates aloud | Amounts as words; references and card digits read digit by digit; dates as words |
| Masking sensitive values in speech | Only the last digits of card or phone numbers, via `mask_for_speech` |
| Confirmation for irreversible actions | Card block needs an explicit yes; expires; "hindi" or "cancel" cancels |
| Silence, no-input and reprompt policy | One short re-ask, then offer an agent |
| Barge-in behavior | Caller speech stops TTS within 300 ms (target, T1); unspoken text dropped from history |
| Escalation wording | Offers an agent and gives the case number |

---

## 9. App Structure

### Top-Level Structure

```text
mag-usapp/
  src/voicebot/        bot: text core, speech adapters, web
  data/kb/             knowledge base documents
  data/heldout_drafts/ held-out drafts (never for tuning)
  synth/               synthetic text and voice generators
  evals/               WER, text and STT eval runners
  tests/               unit, web and strict xfail suites
  configs/             cuda.env, mac.env
  docs/                plan, architecture, decisions, eval log, proposal
  agents/              session logs
```

### Core Modules

| Module | Responsibility and rule |
|---|---|
| `normalize.py` | Spoken digits to digits before redaction |
| `pii.py` | Redact to placeholders; vault per session; leak check |
| `nlu.py` | Split utterances; one intent per segment; scam patterns checked first |
| `orchestrator.py` | Scam precedence, handlers, confirmations, slot filling |
| `tools.py` | Business rules and ownership checks; never in prompts |
| `kb.py` | Hybrid retrieval over versioned documents |
| `llm.py` | Grounded answers and fallback classification; placeholders only |
| `respond.py` | Voice response policy and `is_safe()` credential block |
| `speech/` | STT, TTS and audio utilities for CUDA and MLX |
| `web/` | FastAPI server and demo page |

Agent view (S2, for the proposal diagram): orchestrator agent = `orchestrator.py`, records agent = `tools.py`, policy agent = `kb.py` + `llm.py`, communication agent = `respond.py`. All are deterministic in the MVP except grounded KB answers and fallback classification.

---

## 10. Technical Requirements

### Preferred Stack

| Layer | Choice | Reason | Alternative considered |
|---|---|---|---|
| Transport and turn-taking | Pipecat (T1), push-to-talk fallback | Localhost, no media server (VB-02) | LiveKit Agents (native SIP) |
| STT | Whisper large-v3-turbo, language="tl", Taglish prompt | Tagalog support on open weights (VB-03) | Auto language detection |
| LLM | Gemma SEA-LION (Filipino-tuned) on Ollama, called through an OpenAI-format client | Local, Taglish-aware (VB-07); already wired and tested (S7) | Larger general model on the Mac; llama.cpp or LM Studio runtime (benchmark post-MVP) |
| Retrieval | BM25 + dense, RRF | Works on short policy docs | Dense only |
| TTS | Edge fil-PH, MMS fallback (VB-06) | Quality now, local fallback | Managed TTS (production) |
| Web | FastAPI | Simple async server | - |

### Runtime Modes or Backends

| Display name | Mode | Backend | Use | Dependencies |
|---|---|---|---|---|
| Text only | CLI | Text core | Tests, evals | none heavy |
| CUDA voice | Web | faster-whisper, Ollama CUDA | Demo host | `[voice-cuda]`, ffmpeg |
| Mac voice | Web | mlx-whisper, Ollama Metal | Second host | `[voice-mac]`, ffmpeg |

### Hosts and Environments

| Host | Hardware | Role |
|---|---|---|
| RTX 4060 mini-desktop | NVIDIA RTX 4060 (CUDA) | Demo host behind Cloudflare Tunnel; on for tests and the demo |
| Mac mini | Apple Silicon, 24 GB | Development, MLX host, LLM over the LAN (optional) |
| MacBook Pro M5 | Apple Silicon, 24 GB | Development, MLX host, on demand |
| Beelink SER5 Max (post-MVP, S6) | AMD, 32 GB DDR5 | Future always-on host; needs a CPU-only STT path |

### Concurrency and Jobs

One process; in-memory sessions; one model loaded on the GPU at a time.

### Batching and External Calls

STT is utterance-batched in push-to-talk. The only external call is Edge TTS, which receives the final redacted reply text.

### Performance Requirements

| ID | Requirement | Target | Measured | Status |
|---|---|---|---|---|
| NFR-01 | Text core P95 | under 10 ms | under 1 ms | measured |
| NFR-02 | Voice-to-voice P50, template turns | under 1.5 s | - | target |
| NFR-03 | Voice-to-voice P95 | under 2.5 s | - | target |
| NFR-04 | Barge-in stop | under 300 ms | - | target |

### Latency Budget

| Stage | Target P50 | Target P95 | Measured P50 | Measured P95 |
|---|---|---|---|---|
| End of turn detection | 300 to 500 ms | - | | |
| Speech-to-text final | 150 to 400 ms | - | | |
| Core logic | under 10 ms | - | | under 1 ms |
| LLM first token (KB turns only) | 300 to 800 ms | - | | |
| Text-to-speech first audio | 200 to 500 ms | - | | |
| End to end (voice to voice) | under 1.5 s | under 2.5 s | | |

Measured columns are filled by the reviewer (D14) on both hosts.

### Security Requirements

HTTPS for microphone access; upload size and duration limits; rate limit; session time-out; audio deleted after each turn; no secrets in the repo.

---

## 10.5 Data Privacy and Compliance

### Regulatory Scope

Production would fall under the Philippine Data Privacy Act (RA 10173) and central bank (BSP) rules for e-money issuers; exact obligations to confirm with compliance. The demo processes synthetic data only.

### PII Handling

Normalize, then redact with regex rules for card numbers (Luhn-checked), mobile and landline numbers (including +63 spacing), emails, names after polite introductions, and OTP or PIN values (discarded, never stored). Per-type recall reported on PII-labelled held-out data.

### Data Flow Boundary

| Sees raw values | Sees placeholders only |
|---|---|
| STT output before redaction, the session vault, tools | LLM, logs, traces, TTS, eval reports |

Only the final redacted reply text leaves the machine (Edge TTS). `TTS_BACKEND=mms` keeps everything local.

### Data Retention

| Data type | Retention | Action at expiry |
|---|---|---|
| Tester audio | One turn | Deleted after transcription |
| Session and vault | Until session end or time-out | Dropped from memory |
| Redacted eval records | Project lifetime | Kept in repo |

### Data Subject Rights

Demo: no real data subjects. Production: erasure by session ID (Sec 6.5).

### Cross-Border and Third-Party Processors

Edge TTS receives redacted reply text only (demo). Production uses a contracted processor.

### Access and Audit

Demo: none beyond the repo. Production: audited access to the vault.

### Consent and Legal Basis

Held-out v2 recordings from other people require written consent; stored under `data/real/`, never committed.

### Automated Decision-Making and Human Intervention

Card block needs the caller's explicit confirmation. Scam reports always offer a human agent.

### Backup and Disaster Recovery

Out of scope for the demo.

---

## 11. AI/ML Requirements

### AI Features

STT, intent classification (rules first, LLM fallback; final choice D15), grounded KB answers, TTS.

### Model Inputs and Input Schema

| Field | Type | Required | Description |
|---|---|---:|---|
| audio | bytes | yes | Caller utterance (STT input) |
| segment_text | str | yes | Redacted segment (classifier input) |
| kb_passages | list[str] | for KB answers | Retrieved document passages with versions |

### Model Outputs and Output Schema

| Field | Type | Required | Description |
|---|---|---:|---|
| transcript | str | yes | STT text |
| intent | str | yes | One of the 13 intents or none |
| answer | str | for KB answers | Grounded reply, checked by `is_safe()` and the outbound guard |

### Model Inventory and Versions

| Task | Model | Version or revision | Where it runs | Licence |
|---|---|---|---|---|
| STT | Whisper large-v3-turbo | pin in configs | faster-whisper (CUDA), mlx-whisper (Mac) | MIT |
| LLM | Gemma SEA-LION v4.5 E2B IT | Ollama tag | Ollama, both hosts | to confirm (Gemma terms) |
| TTS | Edge fil-PH voices | service | Microsoft Edge service | demo-only, no commercial rights |
| TTS fallback | MMS TTS Tagalog | Hugging Face revision | local | CC-BY-NC 4.0 (non-commercial) |
| VAD | Silero VAD | pin in pyproject | local | MIT |

### Human Review / Human in the Loop

FSDC adjudicates held-out labels (D9) and template rewrites (D10). Scam turns offer a human agent.

### Evaluation Plan

| ID | Metric | Dataset | Target | Measured | Report cadence |
|---|---|---|---|---|---|
| ML-01 | Intent exact match | Held-out v1 and v2 | see M-01 | 0.567 (v1, rules) | Per classifier change |
| ML-02 | Scam recall | Held-out v1 and v2 | 1.0 | 0.5 (v1, rules) | Per change |
| ML-03 | PII leak rate and per-type recall | Held-out v2 (PII-labelled) | 0 leaks | vacuous on v1 | Per PII change |
| ML-04 | WER, CER, entity accuracy by bucket | Synthetic voice set | see M-05, M-06 | - | Per STT change |

### Safety and Guardrails

Never ask for OTP, PIN, MPIN or password (`is_safe()`); scam precedence; LLM answers only from retrieved documents, otherwise abstain; placeholders and model output checked before TTS.

### LLM Usage Policy

May: answer KB questions from retrieved passages; label segments the rules cannot label. May not: decide money actions, see raw PII, invent account data. If unavailable: extractive KB answer or agent offer.

---

## 11a. Speech Requirements

### Channels and Audio

Web browser microphone (16 kHz mono); simulated 8 kHz phone channel in evals. Maximum utterance length set by the web limits (PRI0 #7).

### Speech-to-Text

| ID | Requirement | Target | Measured |
|---|---|---|---|
| SP-01 | WER per language bucket (Tagalog, English, Taglish) | Report per bucket with bootstrap interval; target set after first measurement | - |
| SP-02 | Entity accuracy (digits, amounts, references), English and Tagalog digits separately | 0.90 | - |
| SP-03 | STT latency P50 and P95 | 150 to 400 ms P50 | - |

### Text-to-Speech

Edge fil-PH voices; MMS Tagalog fallback. Time to first audio 200 to 500 ms (target). Blind listening score 1 to 5 on 10 replies (LEARNING step 10).

### Turn-Taking

Silero VAD; longer silence threshold while digits are being read; barge-in stops TTS. Metrics: cut-off rate and false barge-in rate (after T1).

### Acoustic Quality (optional)

T10 stretch: SNR, bandwidth, clipping, speech rate per utterance; no feature that identifies a speaker.

---

## 12. Integrations

### External Systems

Edge TTS (demo), Ollama (local), Cloudflare Tunnel (demo hosting). Mock bank tools stand in for core banking APIs.

### File and Data Formats

JSONL for datasets and multi-turn cases; markdown with front matter for KB documents; JSON for eval reports; WAV for synthetic audio (git-ignored).

---

## 13. States and Edge Cases

### Required States

Listening, processing, speaking, waiting for confirmation, error (STT, LLM or TTS failure), session expired.

### Partial Failure Semantics

If one request in a multi-request turn fails, the reply says which part was done and which was not; the failed part is never reported as done.

### Edge Cases

Card number read with pauses or mixed-language digits; transfer reference that belongs to another customer; empty audio; very long utterance.

### Conversational Edge Cases

Multiple requests in one utterance; topic change while a confirmation is pending; scam report mid-flow; silence; caller asks for a human; misheard numbers (slot repair); language switch mid-call; caller volunteers an OTP or MPIN (discard, never store).

---

## 14. Testing Requirements

### Minimum Testing Scope

Every behavior change ships with a test. Strict xfail tests from the code reviews define the PRI0 merge gate.

### Test Types

Unit (text core), web route tests, multi-turn parametrized tests (mt001 to mt020), WER tests, text and STT evals, two-host smoke test.

### Regression and Quality Gates

Before merge into `develop`: `python -m pytest` shows only passes and strict xfails; the PR flips exactly its mapped xfails; the reviewer approves. Evals run on demand and are logged in `docs/EVAL_LOG.md`.

### Traceability

| Requirement ID | Test or eval | Status |
|---|---|---|
| FR-01 | PRI0 #2 xfails in tests/test_review_*.py | open |
| FR-02 | PRI0 #4 xfails | open |
| FR-03 | PRI0 #3 xfails | open |
| FR-04 | PRI0 #5 xfails | open |
| FR-07 | PRI0 #1 xfails, scripts/smoke.py | open |
| FR-08 | PRI0 #7 xfails | open |
| FR-09 | PRI0 #6 xfails, privacy eval | open |

The full test-to-item mapping is kept in local review notes; the test files carry the item number in each xfail reason.

---

## 15. Deployment and Operations

### Deployment Target and Milestones

RTX 4060 host behind Cloudflare Tunnel (HTTPS). Milestones: v0.0.1.0 baseline (Dec 15), PRI0 fixes v0.0.1.2 to v0.0.1.8, MVP v0.1.0.0 (Dec 17).

### Environments

Local development on both hosts; public demo on the RTX 4060 host.

### Branching Strategy

`main` (milestones), `develop` (integration), `feature/fsdc-xNNNN-title` (tasks; x = a builder, b reviewer, c language reviewer). PRs merge into `develop` with Squash and merge. See docs/INSTRUCTION.md and AGENTS.md.

### CI/CD Pipeline

None for the demo; tests run locally before each merge. Production: CI evals on every merge.

### Ticket and Commit Workflow

Commit messages: `mag_usapp/fsdc-YYMMDD-HHMM: <message>, app vX.X.X.X`. The builder runs git; FSDC approves each merge and push.

### Monitoring and Alerts

Per-stage timings logged per turn (T6). No alerting in the demo.

### Incident and Rollback Procedure

Revert to the last tagged version on `main`; push-to-talk remains the fallback demo path if streaming fails.

---

## 16. Success Metrics

Targets confirmed by FSDC on 2026-12-16 (D11).

| ID | Metric | Baseline | Target | How measured | Owner |
|---|---|---|---|---|---|
| M-01 | Intent exact match, held-out | 0.567 (v1, rules, measured) | 0.80 on v1 and v2 with the chosen classifier | `evals/run_text_eval.py` | The language reviewer, the builder |
| M-02 | Query count accuracy, held-out | 0.967 (v1, measured) | 0.95 or higher | Text eval | The builder |
| M-03 | Scam recall, held-out | 0.5 (v1, measured) | 1.0 | Text eval | The builder |
| M-04 | PII leak rate, PII-labelled held-out | Not yet measurable (v1 has no PII labels) | 0 leaks, with N and per-type recall | Privacy eval (PRI0 #6) | The reviewer |
| M-05 | WER per language bucket | - | Report with bootstrap interval; set target after first run | `evals/run_stt_eval.py` | The reviewer |
| M-06 | Digit entity accuracy (English and Tagalog separately) | - | 0.90 | STT eval | The reviewer |
| M-07 | Voice-to-voice latency, template turns | - | P50 under 1.5 s, P95 under 2.5 s | Per-stage timestamps (T6) | The reviewer |
| M-08 | Barge-in stop time | - | Under 300 ms | T1 test | The reviewer |
| M-09 | Scripted task success with testers | - | 4 of 5 tasks per tester | Tester log (T8) | FSDC |
| M-10 | PRI0 merge gate | 7 PRI0 items open | All 7 PRI0 xfails flipped by Dec 15 to 16 | pytest | The builder, the reviewer |

---

## 17. Risks, Assumptions, and Mitigations

| ID | Type | Description | Likelihood | Impact | Mitigation | Owner | Trigger to revisit |
|---|---|---|---|---|---|---|---|
| R-01 | Risk | Pipecat setup unstable on one host | Medium | Medium | Push-to-talk demo path (D13) | The builder | Dec 16 gate |
| R-02 | Risk | Whisper drops or translates English words in Taglish | Medium | High | language="tl" plus prompt; per-bucket WER | The reviewer | English-bucket WER much worse |
| R-03 | Risk | Small LLM gives weak Taglish answers | Medium | Medium | Extractive fallback; larger model on the Mac | The builder | KB faithfulness eval |
| R-04 | Risk | Synthetic speech easier than real speech | High | Medium | Held-out v2 with real voices; report both | FSDC | Held-out results |
| R-05 | Risk | Employer names in history or docs | Low | High | Step 0j check and Dec 18 final check | FSDC | Before any push |
| R-06 | Assumption | Testers available Dec 16 | - | Medium | Scripted tasks, small group | FSDC | Dec 16 |
| R-07 | Risk | Edge TTS unavailable during demo | Low | Medium | `TTS_BACKEND=mms` | The builder | Demo day |

---

## 18. Open Questions

| # | Question | Owner | Needed by | Answer | Date settled |
|---|---|---|---|---|---|
| 1 | Confirm proposed targets M-01, M-02, M-05, M-06, M-09 | FSDC | Dec 16 | Confirmed as drafted | 2026-12-16 |
| 2 | Classifier for the demo: rules, LLM or hybrid (D15) | FSDC | Dec 17 | | |
| 3 | Streaming or push-to-talk for the demo (D13) | FSDC | Dec 16 | | |
| 4 | Which channels the team cares about (app voice, phone, both) | Interviewer | Proposal | | |

---

## 19. Decision Register

All decisions are in `docs/reviews/DECISIONS.md` (local only, not in the public repo): technical ADRs VB-01 to VB-07 (section V), and process, sprint and scope decisions D1 to D20, N1 to N8, S1 to S10, O1 to O8.

---

## 20. Build Sequence and Milestones

| Step | Milestone | Done when | Date |
|---|---|---|---|
| 1 | Finalize PRD | FSDC confirms Sec 16 targets | Dec 15 to 16 |
| 2 | Baseline v0.0.1.0 | Step 0 merged and pushed | Dec 15 |
| 3 | PRI0 fixes | 7 PRI0 PRs merged into develop | Dec 15 to 16 |
| 4 | T1 gate | Streaming or push-to-talk decided | Dec 16 |
| 5 | Evals | Rules vs LLM vs hybrid in EVAL_LOG.md; latency on both hosts | Dec 17 |
| 6 | MVP v0.1.0.0 | develop merged into main and tagged | Dec 17 |
| 7 | Send | Proposal, video, repo link emailed | Dec 18 |

---

## Appendix A: Hard Rules

| # | Rule | Where enforced | How it fails loudly |
|---|---|---|---|
| 1 | No real PII | Synthetic data only; `data/real/` git-ignored | Review and git status check |
| 2 | Raw transcripts never reach LLM, logs or TTS | `pii.redact` before everything; outbound guard | Privacy eval leak count above 0 |
| 3 | Business rules in `tools.py` | Code review | The reviewer review |
| 4 | Never ask for OTP, PIN, MPIN or password | `respond.is_safe()` | Unit tests |
| 5 | No tuning on held-out data | AGENTS.md rule 5 | The reviewer review |
| 6 | Both hosts keep working | `configs/*.env`, smoke test | Smoke test fails |
| 7 | No employer names | AGENTS.md rule 7 | Step 0j and Dec 18 checks |

## Appendix B: Glossary

| Term | Meaning |
|---|---|
| Taglish | Tagalog and English mixed in one sentence |
| VAD | Voice activity detection |
| STT / TTS | Speech-to-text / text-to-speech |
| WER / CER | Word error rate / character error rate |
| PII | Personally identifiable information |
| KB | Knowledge base |
| RRF | Reciprocal rank fusion |
| Strict xfail | A test expected to fail until a fix lands; passing early also fails the suite |
| InstaPay, PESONet | Philippine real-time and batch transfer rails |
