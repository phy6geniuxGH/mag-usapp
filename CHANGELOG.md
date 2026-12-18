# Changelog

Development happens in a private repository. This public repository receives one tested snapshot per release, so each section below summarises many smaller changes. Every number is measured, and `docs/EVAL_LOG.md` has the setup, data and caveats for each. Speech numbers use synthetic voices until the real-voice set (T7) is scored.

Versions follow `MAJOR.MINOR.PATCH.BUILD`.

## 1.0.0.0 (2026-12-18)

First public release.

- **Safety and knowledge gaps found by the UAT script, all fixed:**
  - an offered OTP, PIN or MPIN gets a spoken warning and cancels any pending step;
  - scam-prevention questions are answered from the security guide;
  - the verified wallet limit is answered correctly;
  - a limit the guides do not cover (for example a daily limit) gets an honest "I don't have that" and a live-agent offer;
  - requests for unsupported languages (Cebuano, Ilocano, Japanese and others) get "Tagalog and English only".
- **Docs:** proposals v0.5, with two new diagrams (the improvement loop and a system map); Apache-2.0 license.
- **Measured:**
  - UAT script, 45 automatic scenarios: 45 pass, 0 known gaps;
  - scripted dialog eval: tasks 20/20, turn actions 45/45, mid-call fraud overrides 5/5;
  - synthetic unsupported-language rows: 25/30 to 30/30 recognised;
  - tests: 1133 passed, 13 expected failures.

## 0.1.0.7 to 0.1.0.12 (2026-12-18)

- **Live-demo routing fixes**, from text-logged live calls. In a replay of 43 turns:
  - greetings and language requests that ended the call: 5 to 0;
  - false fraud cases: 3 to 0;
  - misrouted case questions: 8 to 0;
  - misrouted deposit questions: 4 to 0.
- **Model gateway** over several local Ollama machines, with failover or round robin, a hard per-call deadline, a health check, and one log line per call naming the machine that answered.
- **Case follow-ups:**
  - questions about an open case get its status and callback time;
  - a status question never opens a duplicate case;
  - the reply language follows Tagalog words, and an explicit language request locks it.
- **Synthetic refine set** (`refine_v2`, 300 rows) and a speech-noise set. Case follow-ups went from 6/30 to 27/30 recognised; cancel phrasings from 1/30 to 15/30 (the other 15 correctly cancel a pending block).
- **Call screen:**
  - transcript cards with privacy badges and language pills;
  - a call-state banner with a level meter;
  - race-safe push-to-talk;
  - security headers with a per-response nonce Content Security Policy.
- **UAT script:** 56 scenarios, 45 checked automatically. Every turn is checked for secret requests, number leaks and unrequested writes. It found 5 product gaps, all fixed in 1.0.0.0.

## 0.1.0.1 to 0.1.0.6 (2026-12-17)

- **Spoken digits:** mixed spoken digits are joined across pauses, and grouped account numbers are redacted. A number read in groups is answered as one turn; replies that came before the caller finished went from 31/40 to 1/40.
- **Faster barge-in:** median reaction went from 345 ms to 159 ms with a shorter speech-start window, with 0 false stops on steady noise (synthetic caller, local socket).
- **Synthetic speech eval on 360 clips:**
  - word error rate 0.127, ID-digit accuracy 0.814;
  - a bilingual digit prompt raised those to 0.113 and 0.864, and Tagalog ID digits from 0.688 to 0.792;
  - English ID digits dropped from 0.869 to 0.837, recorded as a regression.
- **Scripted dialog eval** on 20 multi-turn calls: 18/20 tasks, then 20/20 after a cancel-wording fix.
- **Knowledge base:** cash-out and withdraw answers; the PESONet cut-off policy; guidance on cancelling complaints and disputes.
- Proposal PDFs, with the diagrams redrawn.

## 0.1.0.0 (2026-12-17): MVP

- **Real-time Taglish voice call in the browser** (Pipecat over a WebSocket): voice activity detection, Whisper speech-to-text, barge-in, and a push-to-talk fallback page.
- **Web limits:** per-address request and call caps, an idle timeout, bounded uploads and expiring sessions.
- **Grounded answers** from a local model with thinking off, kept loaded so an answer fits in a voice turn.
- **Privacy eval** on 200 synthetic PII rows held out from tuning: 3 of 209 spans leaked (1.4%), and 0 of 30 clean rows were falsely redacted.

## 0.0.1.x (2026-12-11 to 2026-12-16)

- **Text core:**
  - normalisation;
  - PII redaction with a vault (OTP, PIN and passwords are discarded);
  - multi-query split;
  - an orchestrator with mock bank tools, ownership checks and a confirmation lifecycle.
- **Fraud first:** the whole turn is checked for a scam or fraud incident before any pending action or tool.
- **Outbound guard:** the bot never asks for an OTP, PIN, MPIN or password, and transfer references are masked in replies.
- **Knowledge base:** English and Tagalog guides with hybrid retrieval (BM25 plus dense, fused with RRF).
- **Synthetic data:** Taglish text and voice generators.
- **Tooling:** a test harness with strict expected failures as the merge gate, and CI on Ubuntu and Windows.
- **Measured:** text-core exact intent match was 0.992 on 600 synthetic rows but 0.567 on 30 handwritten rows never used for tuning. That gap is why the later evals and refine sets exist.
