# Mag-usapp: Taglish Voice Assistant for Digital Banking

> **Status:** Executive Proposal v0.5 (2026-12-18, Manila time; app v1.0.0.0). Every number is labelled **measured**, **target**, or **assumed**. Fictional e-wallet: **CurieMeowPay** (`0` real personal records, measured). Live demo: [https://mag-usapp.stream](https://mag-usapp.stream). Full details: [docs/PROPOSAL_FULL.md](PROPOSAL_FULL.md).

---

## 1. The Problem

Philippine e-wallet callers naturally speak Taglish (mixed Tagalog and English). Standard phone menus and global voice bots struggle with mixed-language speech, multi-part requests, and local banking terms. The likely result (assumed, to confirm with contact-center data) is repeat and abandoned calls, and agent time spent on routine balance and fee questions.

---

## 2. What I Built

**Mag-usapp** (*mag-usap*, "to talk", plus "p" for app) is a working Taglish voice assistant for **CurieMeowPay**. Callers open **[https://mag-usapp.stream](https://mag-usapp.stream)** for a **real-time voice call** (Pipecat streaming) where they can interrupt mid-sentence (*barge-in*). A push-to-talk button stays available for noisy rooms, with a spoken push-to-talk page as backup. The live demo runs with the local Southeast Asian AI model **on** for grounded policy answers.

I use a **step-by-step pipeline** (*cascaded*) instead of an all-in-one audio AI, so each step leaves a written record:
- **Strict account code:** Balances, card ownership, card blocks, and transfer lookups run in deterministic code, never AI prompts.
- **Scam reports come first:** Once a scam cue is detected, pending tasks pause and a fraud case opens with an offer of human follow-up. Detection catches `25%` of open Taglish scam phrasing on held-out v2 (measured), so an AI classifier is next.
- **Real-time privacy masking:** Card numbers, phones, emails, and names become placeholders (`[CARD_1]`) before the AI or logs see the text; `98.6%` of personal-data spans are caught on a synthetic scoring set (account numbers `83.3%`, measured). Accidental OTPs or PINs are deleted immediately.
- **Voice-ready replies:** A voice guard caps replies at `3` sentences and `1` question (target), answers policy questions strictly from approved English/Tagalog CurieMeowPay guides, and blocks passcode requests.
- **Two local AI machines:** A small model gateway sends policy questions to a MacBook first and falls back to the desktop's own model, with a hard per-call deadline, so one machine going down does not stop the call.
- **A call screen people can follow:** The live page shows the call state (listening, thinking, speaking, interrupted), a microphone level meter, and a transcript where masked values appear as privacy badges (`[CARD_1]`) with a TL or EN tag on each reply. Every page is served with strict browser security headers.
- **A repeatable acceptance test:** A user acceptance test (UAT) script of `56` scenarios, `45` of them checked automatically on every change (measured on v1.0.0.0: all `45` pass after the `5` product gaps it found were fixed, `0` failures).

### Diagram 8: System Map (Components, Connections and Data)

![System map: callers reach the desktop through a tunnel; speech is transcribed and masked before the orchestrator, which uses the mock bank, the knowledge base and a model gateway over two local model hosts; synthetic and held-out data sit outside the call path](diagrams/system-map.png)

*Caption: Every component, connection and data set in the Dec 18 demo, with test data kept outside the call path.*

### Diagram 1: System Architecture and Privacy Boundary

![System architecture and privacy boundary: audio is transcribed and masked in a private zone; only placeholders reach routing, the local model, the voice guard and logs](diagrams/architecture.png)

*Caption: Caller audio is transcribed and stripped of personal data inside a private zone before planning a reply.*

### Diagram 2: Call State Flow (Multi-Question, Confirmation, and Scam Priority)

![Call state flow: missing card digits, missing reference and card-block confirmation, with scam priority from any state](diagrams/call-states.png)

*Caption: Shows how the assistant handles missing details, card confirmations, and immediate scam priority.*

### Diagram 3: Privacy Vault Flow

![Privacy vault flow: raw values stay in the session vault; the coordinator, model and logs see only placeholders](diagrams/privacy-flow.png)

*Caption: Personal data stays in the temporary vault while AI models and logs see only safe placeholders.*

---

## 3. Who It Helps

- **Customers:** Get natural Taglish answers in seconds without phone menus.
- **Agents:** Handle fewer routine calls and receive clean, redacted case summaries on hand-off.
- **Compliance teams:** Get written audit trails aligned with RA 10173 (Data Privacy), RA 12010 and BSP Circular 1215 (scam protection), and BSP Circular 1160 (consumer protection), pending compliance sign-off.

---

## 4. Results So Far

Rules score `99.2%` on synthetic templates (measured) but drop to `56.7%` on held-out v1 and `20.0%` on held-out v2 (measured), motivating a hybrid AI router. On the live RTX 4060 demo with a synthetic caller and the local AI model **on** (`10` turns each, `0` dropped frames, measured, synthetic-only; real-voice T7 pending), turning model thinking off cut policy-core time from `6.7 to 7.2 s` to `2.94 s` (measured).

| Metric | Measured So Far | Dec 18 Target | Status |
|---|---|---|---|
| **Exact intent match** | `99.2%` synth (`N=600`); `56.7%` v1 (`N=30`); `20.0%` v2 (`N=25`, rules, measured) | `>= 80%` hybrid AI (target) | Hybrid next |
| **Multi-question count** | `96.7%` v1 (`N=30`); `72.0%` v2 (`N=25`, measured) | `>= 95%` (target) | Met v1; tuning v2 |
| **Scam priority** | `100%` v1 (caveat); `0%` to `25%` v2 (measured) | `100%` (target) | Needs hybrid AI |
| **Privacy leak rate** | `1.4%` span leak rate (`3` of `209` PII spans, `N=200` synthetic scoring-only rows; `98.6%` recall; account numbers `83.3%`, all other types `100%`; `0` of `30` false redactions, measured) | `0%` leaks (target) | Account-number gap open |
| **Live account turns** | Local `2.23 s` P50 / `3.07 s` P95; Tunnel `2.65 s` P50 / `2.89 s` P95 (measured) | `< 1.5 s` P50, `< 2.5 s` P95 (target) | TTS variance (`~2.0 s`) |
| **Live policy turns (AI on)** | Local `5.19 s` P50 / `6.11 s` P95; Tunnel `5.59 s` P50 / `5.81 s` P95 (measured) | `~1.5 s` P50 with sentence streaming (target) | Core `2.94 s`; stream next |
| **Speech recognition** | WER `12.7%`; card, phone and reference digits exact `81.4%`; STT `0.49 to 0.53 s` P50 in the live call (measured, synthetic-only; real-voice T7 pending) | WER per bucket; `>= 90%` digits (target) | Tagalog digits `68.8%` |

### Voice Scorecard

Speech and turn-taking numbers come from synthetic voices (Philippine edge-tts voices over clean, noisy and phone-line audio). Real-voice recordings (T7) are pending, so read these as a floor for bugs, not as real-caller accuracy.

| Area | Metric | Measured | Target |
|---|---|---|---|
| **Speech recognition** | Word error rate, `360` clips: English / mixed / Tagalog | `12.7%` overall: `5.9%` / `16.4%` / `12.0%` (measured) | Report per bucket (target) |
| | Word error rate: clean / noisy (10 dB) / phone line | `11.9%` / `14.9%` / `11.3%` (measured) | Report per bucket (target) |
| | Card, phone and reference digits exactly right (`153` numbers) | `81.4%`: English `86.9%`, mixed `87.3%`, Tagalog `68.8%` (measured) | `>= 90%` (target) |
| | Forcing Tagalog recognition vs auto-detect | Same accuracy, `238 ms` faster P50 (measured) | Keep the faster setting |
| **Turn-taking** | Barge-in: caller starts talking to bot audio stops | `0.59 s` P50 / `0.63 s` P95, `30` of `30` caught (measured) | `< 0.3 s` (target) |
| | Digits read in 3 groups, pauses `0.3 to 1.0 s`: one clean reply | `39` of `40` after the digit-pause fix, from `1` of `40` (measured) | No cut-offs (target) |
| **Conversation** | Task success on `20` scripted calls (written by me, not independent) | `100%` (`20` of `20`, up from `18`); actions right on `45` of `45` turns (measured, app v0.1.0.12) | Report with held-out calls (target) |
| | Bot asks again for a card or reference number | `4.4%` of turns (`2` of `45`, measured) | As low as possible |
| | Scam reported mid-call overrides the pending task | `5` of `5` (measured) | `100%` (target) |

Open gaps from this scorecard: barge-in is about `2x` slower than target, Tagalog digit words are the weakest speech bucket, and a reply after a long number arrives `4 to 5 s` after the last digit (the digit pause adds `0.8 s`).

**Speed note:** Demo voice synthesis took `~2.0 s` after the turn event (vs `0.65 s` earlier), making network/WARP voice variance the main account-turn bottleneck (not yet isolated). Speech plus AI fit on one `8 GB` GPU (`7,168 to 7,196 MiB` of `8,188 MiB` device-wide, measured).

### Diagram 4: Test Data and Quality-Check Loop

![Test data and quality-check loop: synthetic data drives development checks; held-out data is for scoring only](diagrams/data-plan.png)

*Caption: Verified synthetic data drives development checks while human recordings stay quarantined for honest scoring.*

### Diagram 5: Response Speed Comparison (Backup Page vs Real-Time Voice Call)

![Response speed: the push-to-talk page waits for each step; the live call streams and allows barge-in](diagrams/speed-paths.png)

*Caption: Compares full-turn waiting on the backup page against streaming audio with live interruption.*

### Diagram 7: Improvement and Tuning Loop

![Improvement and tuning loop: live tests and redacted logs become findings and synthetic tuning data; each fix ships only after tests, evals, an independent review and owner approval; held-out sets only score](diagrams/improvement-loop.png)

*Caption: How each fix is found, tuned on synthetic data, checked, reviewed and shipped; held-out sets never tune anything.*

---

## 5. Cost and Path to Production

**Cost:** The Dec 18 demo runs on owned local hardware at **`0` cloud AI API spend (assumed)** using local models and demo-only voice output. Vendor-neutral production adds licensed commercial Filipino voice (removing demo TTS network variance), private cloud speech/AI pools, encrypted session storage, and phone-line integration.

**Four-Phase Safe Rollout:**
1. **Shadow Listening:** Measure real Taglish Word Error Rate (share of misheard words) and privacy recall silently on consented calls.
2. **Agent Assist:** Surface live redacted transcripts and cited policy drafts to human agents.
3. **Read-Only App Beta:** Self-service balance, transfer, and policy replies inside the signed-in app, escalating after `2` unclear turns (target).
4. **Full Transactions and Hotline:** Confirmed card blocks, emergency phone freeze intake, trained Taglish privacy detection, and warm fraud transfer.

### Diagram 6: Demo Setup vs Regulated Bank Setup (Vendor-Neutral)

![Demo setup on one GPU desktop behind a tunnel versus a vendor-neutral regulated bank production setup](diagrams/demo-vs-production.png)

*Caption: Contrasts the one-desktop local demo with a private, vendor-neutral bank production setup.*

---

## 6. Key Risks and Mitigations

| Risk | Mitigation |
|---|---|
| **Taglish phrasing breaks rules** | Pair deterministic safety rules with an AI intent classifier; score both on quarantined held-out v1 and v2. |
| **Demo voice network variance (`~2.0 s`, measured)** | Swap demo web voice to a licensed commercial Filipino voice over a private endpoint in production. |
| **Policy model batch wait (`2.94 s`, measured)** | Keep model warm in GPU memory (`keep_alive`) for demo; stream sentence-by-sentence to voice in production. |
| **Noisy lines cut off spoken digits** | Keep push-to-talk finish button in demo; add privacy-safe acoustic monitoring (no voiceprints) as future work (`1.0 to 1.2 s` digit pause, target). |

---

## 7. What I Ask For

1. **Try the Dec 18 demo:** Test a live Taglish voice call at **[https://mag-usapp.stream](https://mag-usapp.stream)** and review the `3 to 5 minute` (target) video at `[TBD: video link]` (code: `[TBD: repo link]`).
2. **Confirm five choices:** Target channel (app, hotline, or both), current speech baseline, resolution definition, audio retention rules, and analytics format.
3. **Approve Phase 1 (Shadow Listening):** Run a shadow test on consented calls, unheard by callers, to measure real-world accuracy before launch.

---

**Detailed Appendix:** Full 11-section design, model stack, privacy/eval mechanics, future acoustics work, repository map, and run commands: [docs/PROPOSAL_FULL.md](PROPOSAL_FULL.md) and [docs/EVAL_LOG.md](EVAL_LOG.md).
