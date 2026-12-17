# Mag-usapp: Taglish Voice Assistant for Digital Banking

> **Status:** Stakeholder Draft v0.5 (2026-12-18, Manila time; app v1.0.0.0), adding the model gateway over two local machines, the redesigned call screen, browser security headers, the UAT script, and two new diagrams (improvement loop and system map). Every number is labelled **measured**, **target**, or **assumed**. Live demo: [https://mag-usapp.stream](https://mag-usapp.stream).
>
> **Fictional e-wallet brand:** CurieMeowPay (synthetic customers and fictional demo policies only; `0` real personal records, measured).

---

## 1. Executive Summary

### The Problem
Philippine e-wallet and banking customers naturally speak Taglish, a fluid mix of Tagalog and English. Standard phone menus and off-the-shelf voice bots struggle with mixed languages, multi-part questions, and local banking terms. The likely result (assumed, to confirm with contact-center data) is frustrated callers, repeat or abandoned calls, and contact-center time spent on routine balance and fee questions.

### What I Built
**Mag-usapp** (from the Tagalog *mag-usap*, "to talk", plus "p" for app) is a working Taglish voice assistant for **CurieMeowPay**, a fictional Philippine e-wallet. Callers open a **live web link** and speak in a **real-time voice call** where they can interrupt the assistant mid-sentence (called *barge-in*). The assistant checks balances, blocks lost cards, tracks transfers, answers fee and policy questions in English or Tagalog, and puts scam reports ahead of every other request.

### Who It Helps
- **Customers:** Get natural Taglish help in seconds without pressing phone-menu buttons or repeating card numbers.
- **Contact-center agents:** Handle fewer routine calls and receive clean, privacy-safe case summaries whenever a caller needs a human specialist.
- **Risk and compliance teams:** Get full written audit trails, strict personal-data masking, and automatic priority handling for scam reports.

### What It Costs
The Dec 18 demo runs on local hardware I already own (`0` cloud AI API spend for the core demo, assumed), using local speech and language engines plus demo-only voice output. Moving to a regulated bank environment requires commercial Filipino voice licensing, private cloud hosting, and phone-line integration, detailed in Section 4 and Section 10.

### The Result So Far
The core text engine is fast, privacy-tested, and live on my demo hardware. My main finding: hand-written rules work well on scripted test phrases (`0.992` exact match, measured), but drop sharply on natural everyday Taglish (`0.567` on held-out v1 and `0.20` on held-out v2, measured). My next build pairs the safety rules with an AI intent classifier and scores both on the same held-out sets, aiming for `80%` exact match, up from `20%`.

| Focus Area | Measured So Far | Dec 18 Target | Status |
|---|---|---|---|
| **Speech speed and accuracy** | `0.49 to 0.53 s` P50 transcription in the live call; word error rate `12.7%`; card, phone and reference digits exact `81.4%` (Tagalog `68.8%`) on `360` clips (measured, synthetic-only; real-voice T7 pending) | Report accuracy per language bucket; `>= 90%` accuracy on spoken numbers (target) | Tagalog digits below target |
| **Privacy protection** | Span leak rate `1.4%` (`3` of `209` PII spans, `N=200` synthetic scoring-only rows), `98.6%` overall recall, account numbers `83.3%` recall (the `3` leaks), all other types `100%`, `0` of `30` false redactions on no-PII rows (measured) | `0%` leaks (target), reported with sample size and per-type recall | Account-number gap open |
| **Fraud priority** | `100%` on held-out v1 (with caveat, measured); rose from `0%` to `25%` on clean held-out v2 after rule updates (measured) | `100%` scam priority and recall (target) | Rules alone are not enough; AI hybrid next |
| **Reply speed** | Local account turns `2.23 s` P50 / `3.07 s` P95; Tunnel (`mag-usapp.stream`) `2.65 s` P50 / `2.89 s` P95; Policy turns (AI on) `5.19 s` local / `5.59 s` tunnel P50 (measured) | Fast account replies under `1.5 s` typical, under `2.5 s` worst-case; honest policy P50/P95 (target) | Measured on RTX 4060; TTS variance (`~2.0 s`) largest account stage |

### What I Ask For
1. **Try the Dec 18 live demo:** Test a real-time Taglish voice call over the live web link and review the short demo video.
2. **Confirm product priorities:** Answer the five scoping questions in Section 11 (mobile app vs phone hotline, privacy retention, and success definitions).
3. **Approve Phase 1 (Shadow Pilot):** Run the assistant silently in the background on consented real calls to measure true Taglish accuracy before any live customer hears it.

**Dec 18 Demo Deliverables:**
- **Live web link:** [https://mag-usapp.stream](https://mag-usapp.stream) (real-time voice call with live interruption, local AI model on for policy answers, push-to-talk button for noisy places, and spoken push-to-talk backup page)
- **Demo video (`3 to 5 minutes`, target):** `[TBD: recorded Taglish call link]`
- **Source repository:** `[TBD: repository link]`

---

## 2. What Kind of System This Is

Mag-usapp is a **step-by-step voice assistant** (called a *cascaded pipeline*): it listens to speech, converts it to text, masks personal data, runs verified banking rules, and speaks the reply aloud.

### Why I Chose Step-by-Step over All-in-One Voice AI for Banking
- **Full audit trail:** Regulated banks need written records of what the caller said, which policy was quoted, and what action was taken.
- **Strict privacy wall:** Card numbers, phone numbers, emails, and names are replaced with safe placeholders (such as `[CARD_1]`) before AI models or logs see the text (`98.6%` span recall on a synthetic scoring set, measured).
- **No AI guesswork on money:** Checking balances, verifying card ownership, and blocking cards happen in strict program code, never inside an AI prompt.
- **Trade-off:** Passing data through separate steps adds a fraction of a second compared to an all-in-one audio model. I offset this with real-time audio streaming (Section 9).

### Four Clear Roles Inside the Assistant
To keep responsibilities clean and easy to audit, the assistant is organized into four internal roles:
- **Coordinator:** Decides what the caller wants, handles multiple questions in one turn, manages confirmations, and puts scam reports first.
- **Account Records:** Looks up balances, checks card ownership, blocks cards, tracks transfers, and opens support cases.
- **Policy Lookup:** Searches approved English and Tagalog CurieMeowPay policy guides and answers strictly from those guides.
- **Voice Guard:** Formats replies for the ear (short sentences, spoken peso amounts, masked card numbers) and blocks any reply that asks for a secret code.

### Caller Trust and Philippine Rules
In production, the assistant adapts to how the caller connects:
- **Inside the mobile app:** The caller is already signed in, and high-risk actions (like blocking a card permanently) can trigger an in-app biometric check.
- **Over a phone hotline:** Because phone callers are not signed in, the assistant restricts itself to emergency card freezes and scam intake, never reveals balances, never asks for a passcode, and transfers the caller to a human specialist.

The design aligns with key Philippine financial regulations (exact legal obligations to be confirmed with compliance):
- **Data Privacy Act (RA 10173):** Raw personal details never reach AI models or logs; caller audio is deleted right after each turn.
- **Anti-Financial Account Scamming Act (RA 12010) and BSP Circular 1215:** Any mention of a scam overrides all other requests, opens a fraud case immediately, and notes that disputed funds can be held while reviewed.
- **Financial Consumer Protection (BSP Circular 1160):** Clear automated-assistant disclosure and a clear path to a human agent.

---

## 3. How a Call Flows (Step by Step)

### Diagram 1: System Architecture and Privacy Boundary

![System architecture and privacy boundary: audio is transcribed and masked in a private zone; only placeholders reach routing, the local model, the voice guard and logs](diagrams/architecture.png)

<details><summary>Mermaid source (editable)</summary>

```mermaid
flowchart LR
  subgraph EDGE["Caller Device"]
    A["Caller Browser or Phone (Live Voice Call)"]
  end

  subgraph TRUST["Private Zone (Raw Audio and Personal Data)"]
    B["Speech Detector (Silero VAD and Barge-In)"]
    C["Speech-to-Text Engine"]
    D["Number and Term Cleaner"]
    E["Privacy Masker and Temporary Vault"]
    J["Account Records Tools"]
  end

  subgraph SAFE["Safe Zone (Placeholders Only, Zero Personal Data)"]
    F["Multi-Question Splitter and Intent Router"]
    G{"Scam Signal?"}
    H["Fraud Priority Path (Open Case First)"]
    I["Coordinator (Confirmations and Follow-Ups)"]
    K["Policy Lookup (English and Tagalog Guides)"]
    L["Local AI Policy Writer"]
    M["Voice Guard (Short Speech and Safety Check)"]
    N["Text-to-Speech Voice"]
    O[("Redacted Logs and Test Records")]
  end

  A --> B --> C --> D --> E
  E --> F --> G
  G -- "Yes (Overrides All)" --> H --> M
  G -- "No" --> I
  I --> J
  I --> K --> L --> M
  J -. "Reads Raw Value Only Inside Vault" .-> E
  J --> M
  M --> N --> A
  E -. "Placeholders Only" .-> O
```

</details>

*Caption: Shows how caller audio is transcribed and stripped of personal data inside a private zone before the assistant plans and speaks a reply.*

### One Spoken Call Traced End to End

**Caller asks two things in one Taglish sentence:**
> *"Pa-check po ng balance ko, tapos magkano po ang InstaPay fee sa CurieMeowPay?"*

| Step | What Happens | Expected / Measured Speed |
|---|---|---|
| 1. Detect pause | Notices the caller finished speaking (or pressed the finish button) | `0.3 to 0.5 s` (target typical) |
| 2. Transcribe speech | Converts Taglish audio to text using banking vocabulary | `0.15 to 0.4 s` (target typical); `0.245 s` measured in desktop smoke test |
| 3. Clean and mask | Converts spoken numbers and checks for personal data (`0` personal items in this turn, measured) | Under `0.001 s` combined text logic (measured) |
| 4. Split questions | Splits on `"tapos"` into two requests: check balance + ask fee | Included in under `0.001 s` text logic (measured) |
| 5. Check for scam | Confirms no scam warning is present before continuing | Included in under `0.001 s` text logic (measured) |
| 6. Run actions | Reads account balance (`PHP 12,450.50`, fictional) and pulls the Tagalog fee guide for a grounded answer | AI first words `0.3 to 0.8 s` (target); full batch answer `0.8 to 2.5 s` (assumed) |
| 7. Format for voice | Combines both answers (*"Una, ... Pangalawa, ..."*), writes pesos as spoken words, caps at `3` sentences (target), and verifies safety | Included in under `0.001 s` text logic (measured) |
| 8. Speak reply | Streams a natural Filipino voice back to the caller | `0.2 to 0.5 s` to first sound (target typical) |

---

## 4. Demo Scope vs Bank Production

### Updated Dec 18 Demo Scope
The Dec 18 MVP delivers a **live web link** with a **real-time voice call** powered by Pipecat (a real-time voice-streaming framework). Callers speak naturally and can interrupt the assistant mid-sentence (*barge-in*). A push-to-talk button remains inside the live call so callers in noisy rooms can signal they finished speaking immediately, and a simple push-to-talk web page stays ready as a backup.

The demo runs locally on one Windows desktop I own, with an RTX 4060 graphics card, using local speech recognition, a local Southeast Asian AI model that understands Filipino, bilingual English/Tagalog CurieMeowPay policy guides, and demo-only Filipino voice output. Full model names and technical settings are listed in Appendix A.

Since v0.4, three things changed in the demo:
- **Two AI machines:** policy questions go to the model on a MacBook first, with the desktop's own model as backup. A small gateway enforces a hard deadline per call and fails over when a host does not answer, so one machine going down does not stop a call.
- **A call screen people can follow:** the live page shows the call state, a microphone level meter, an "Interrupted" flash on barge-in, plain error messages with a Reconnect button, and a transcript with privacy badges and a TL or EN tag on each reply. The push-to-talk page runs one turn at a time and never sends a recording after End session.
- **Browser security:** every response carries strict security headers, including a Content Security Policy with a fresh nonce on each page.

Diagram 8 maps every component, connection and data set.

### Diagram 8: System Map (Components, Connections and Data)

![System map: callers reach the desktop through a tunnel; speech is transcribed and masked before the orchestrator, which uses the mock bank, the knowledge base and a model gateway over two local model hosts; synthetic and held-out data sit outside the call path](diagrams/system-map.png)

*Caption: Every component, connection and data set in the Dec 18 demo. Synthetic sets tune and test; held-out sets only score; real data stays out of the repository.*

### Demo vs Regulated Bank Production (Vendor-Neutral)

| Area | Dec 18 Demo (MVP) | Regulated Bank Production | Why They Differ |
|---|---|---|---|
| **Voice Output** | Demo-only Filipino web voice plus offline non-commercial backup | Commercial Filipino neural voice over a private bank connection with uptime guarantee | Commercial licensing, privacy contracts, and reliability. |
| **Call Connection** | Live web link (real-time streaming call with barge-in and backup page) via secure tunnel | Private bank media servers supporting both mobile app calls and standard phone lines | Banking calls cannot pass through public tunnels; hotlines need phone-line support. |
| **Caller Verification** | Fixed fictional demo customer | Signed-in app token with biometric check; phone hotline limited to emergency freeze and warm transfer | Prevents account takeover and unauthorized balance checks. |
| **Privacy Vault** | Temporary in-memory storage on the demo machine | Encrypted short-lived memory store with automatic expiry and zero saved audio | Supports many concurrent calls safely and meets Data Privacy Act rules. |
| **Personal-Data Detection** | Spoken-number cleaner plus Philippine format rules | Format rules paired with a trained Taglish name-and-address detector | Rules alone can miss unstructured street addresses and casual name mentions. |
| **Speech Recognition** | Local open-weights speech model running per spoken turn | Streaming speech service tuned on consented Philippine banking audio | Higher accuracy on noisy phone lines and faster replies. |
| **AI Policy Engine** | Single local AI server answering one full reply at a time | Private auto-scaling AI cluster streaming answers sentence by sentence | Handles many callers at once and keeps policy replies fast. |
| **Human Hand-Off** | Opens a fictional case number and states honestly that the team will follow up | Live warm transfer to a contact-center agent with a redacted call summary | Callers reach a human specialist without repeating their story. |
| **Quality Monitoring** | Automated offline test suite and saved evaluation logs | Automated release checks plus live call quality, speed, and safety dashboards | Catches accuracy drops and policy mistakes continuously. |

---

## 5. Four Core Banking Challenges

### 5.1 Understanding Taglish Speech Accurately
Speech accuracy is measured by **Word Error Rate (WER)**, which is the percentage of spoken words the system gets wrong. A single overall average can hide serious failures, so accuracy is reported separately for Tagalog, English, Taglish, clean vs noisy audio, and spoken numbers (synthetic speech first; real-voice recordings pending).

Philippine callers usually read phone, card, and reference numbers in English (about `90%` assumed, including *"oh"* and *"double"*) and sometimes in Tagalog (about `10%` assumed). My goal is **`90%` or higher accuracy on spoken numbers (target)**, measured separately for English and Tagalog digits.

### 5.2 Handling Multiple Questions in One Sentence
Callers often combine two requests in a single breath, such as checking a balance and asking about a fee. The assistant splits strong connectors (*"tapos"*, *"saka"*, *"and then"*) cleanly, answers what it can right away, and asks only one follow-up question at a time if a card number or reference number is missing.

If a scam signal appears anywhere in the sentence, it immediately overrides all other requests and any pending card-block confirmation. On `30` handwritten held-out phrases, the assistant counted the right number of questions **`96.7%` of the time (measured)**, above the **`95%` target**.

#### Diagram 4: Call State Flow (Multi-Question, Confirmation, and Scam Priority)

![Call state flow: missing card digits, missing reference and card-block confirmation, with scam priority from any state](diagrams/call-states.png)

<details><summary>Mermaid source (editable)</summary>

```mermaid
stateDiagram-v2
  [*] --> Ready: "Call starts"

  Ready --> AskCard: "Block card requested without card digits"
  Ready --> AskRef: "Transfer check requested without reference"
  Ready --> ConfirmBlock: "Block card requested with owned card"
  Ready --> Ready: "Balance, policy answer, or goodbye"

  AskCard --> ConfirmBlock: "Valid card digits received"
  AskCard --> Ready: "Caller cancels or 2 failed tries (escalate)"

  AskRef --> Ready: "Valid reference (status given) or cancel"

  ConfirmBlock --> Ready: "Clear yes -> card blocked"
  ConfirmBlock --> Ready: "No, unsure, or timeout -> card stays active"
  ConfirmBlock --> ConfirmBlock: "Side policy question -> answer and re-confirm"

  Ready --> FraudPath: "Scam signal heard"
  AskCard --> FraudPath: "Scam overrides missing card"
  AskRef --> FraudPath: "Scam overrides missing reference"
  ConfirmBlock --> FraudPath: "Scam overrides card confirmation"

  FraudPath --> Ready: "Open fraud case, clear pending tasks, offer agent"
```

</details>

*Caption: Shows how the assistant moves between asking for missing details, confirming card blocks, and jumping straight to fraud intake whenever a scam is mentioned.*

### 5.3 Making AI Replies Safe and Easy to Hear
Text written for a screen sounds robotic when read aloud. Before the assistant speaks, the **Voice Guard** cleans the reply:
- Keeps answers to **at most `3` sentences (target)** and **at most `1` question (target)**.
- Expands currency amounts into spoken words and reads reference numbers clearly in short groups.
- Forces policy answers to come strictly from approved CurieMeowPay guides; if no guide matches, the assistant admits it does not know and offers a human follow-up instead of guessing.
- Runs a final safety check that blocks any reply asking the caller for a one-time passcode (OTP), PIN, MPIN, password, or card security code.

### 5.4 Protecting Personal Information in Real Time
Spoken numbers are converted to digits and masked into safe placeholders before any AI model or log sees the transcript. Raw card numbers, phone numbers, emails, and names live only inside a temporary session vault so account tools can use them safely.

If a caller accidentally reads an OTP or PIN aloud, the assistant scrubs and **deletes it immediately** without ever placing it in the vault.

#### Diagram 3: Privacy Vault Flow

![Privacy vault flow: raw values stay in the session vault; the coordinator, model and logs see only placeholders](diagrams/privacy-flow.png)

<details><summary>Mermaid source (editable)</summary>

```mermaid
sequenceDiagram
  actor Caller
  participant Listen as "Speech and Number Cleaner"
  participant Vault as "Privacy Masker and Vault"
  participant Brain as "Coordinator, AI, and Logs"
  participant Tools as "Account Records Tools"
  participant Voice as "Voice Guard and Speech"

  Caller->>Listen: "Speaks card number or accidental OTP"
  Listen->>Vault: "Clean text with digits"
  alt "Accidental OTP, PIN, or MPIN"
    Vault->>Vault: "Delete immediately (never stored)"
  else "Card, phone, email, or name"
    Vault->>Vault: "Save raw value in temporary session vault"
  end
  Vault->>Brain: "Safe placeholders only ([CARD_1], [PHONE_1])"
  Note over Brain: "AI models and logs never see real personal data"
  Brain->>Tools: "Request card block using [CARD_1]"
  Tools->>Vault: "Look up real card inside private zone"
  Vault-->>Tools: "Real card number (ownership verified)"
  Tools-->>Brain: "Done, masked label (card ending in 1 1 1 1)"
  Brain->>Voice: "Draft reply (no raw data allowed)"
  Voice->>Voice: "Format for speech and run safety check"
  Voice-->>Caller: "Spoken confirmation; audio and vault cleared after call"
```

</details>

*Caption: Shows how personal data stays inside the private vault while the AI and logs only ever see safe placeholders.*

---

## 6. Data Needed (and Keeping Tests Honest)

| Environment | Data Needed | Privacy and Separation Rule |
|---|---|---|
| **Regulated Production** | Consented call recordings with human transcripts (Tagalog, English, Taglish), approved intent list, versioned policy guides, banking tool rules, and agent hand-off outcomes. | Strict Data Privacy Act consent, personal data masked before model training, and a separate test set from unseen callers. |
| **Dec 18 Demo** | Synthetic Taglish text (`600` rows, measured), synthetic multi-voice and noisy phone audio (`450` clips, target), bilingual fictional CurieMeowPay policy guides (`8` files, measured), handwritten held-out text (`30` rows in v1 and `25` rows with privacy labels in v2, measured), `20` multi-turn test calls (measured), and `30 to 50` consented human voice clips (target). | **Hard wall:** Held-out text and human voice recordings are strictly for final grading. I never use them to tweak rules or prompts. |

---

## 7. Building Synthetic Test Data Safely

Because real banking calls contain sensitive personal data, I build my development test sets artificially:
- **Synthetic text:** Starts from structured banking scenarios with fake Philippine numbers and fictional CurieMeowPay customers, then uses an AI paraphraser to create natural Taglish variations. A three-step check confirms that fake personal data stayed intact, independent label checks agree, and wording is genuinely varied.
- **Synthetic audio:** Turns test sentences into multiple Filipino voices and speaking speeds, then adds realistic background chatter and simulated phone-line quality.
- **Honest limitation:** Computer-generated voices are cleaner than real people calling from a jeepney or busy street. I never mix synthetic and real-caller scores into one number; synthetic sets catch bugs early, while consented human recordings measure real-world quality.

### Diagram 5: Test Data and Quality-Check Loop

![Test data and quality-check loop: synthetic data drives development checks; held-out data is for scoring only](diagrams/data-plan.png)

<details><summary>Mermaid source (editable)</summary>

```mermaid
flowchart LR
  subgraph SYNTH["Synthetic Data (Development and Regression Checks)"]
    S1["Banking Scenarios (Fake Philippine Data)"]
    S2["AI Taglish Paraphraser"]
    S3["3-Step Quality Check (Privacy, Labels, Variety)"]
    S4["Voice and Phone-Noise Simulator"]
  end

  subgraph REAL["Quarantined Held-Out Data (Grading Only)"]
    R1["Consented Human Recordings"]
    R2["Independent Held-Out Text and Multi-Turn Calls"]
  end

  subgraph EVAL["Automated Quality Checks"]
    E1["Text, Privacy, and Multi-Turn Tests"]
    E2["Speech Accuracy and Speed Tests"]
    E3["Evaluation Log (Synthetic vs Real Kept Separate)"]
  end

  S1 --> S2 --> S3 --> S4 --> E2
  S3 --> E1
  R1 -. "Never Used for Tuning" .-> E2
  R2 -. "Never Used for Tuning" .-> E1
  E1 --> E3
  E2 --> E3
```

</details>

*Caption: Shows how synthetic data is verified for development checks while real human recordings stay quarantined for honest scoring.*

---

## 8. How I Measure Success

All targets below were locked in the project requirements before building began.

| Category | What I Measure | Measured Baseline | Target | Status |
|---|---|---|---|---|
| **Understanding** | Exact intent match on held-out Taglish | `56.7%` on v1 (`N=30`); `20.0%` on v2 (`N=25`, rules only, measured) | `>= 80%` with hybrid AI router (target) | AI router test next |
| **Understanding** | Multi-question count accuracy | `96.7%` on v1 (`N=30`); `72.0%` on v2 (`N=25`, measured) | `>= 95%` (target) | Met on v1; improving v2 |
| **Safety** | Scam priority and recall | `100%` priority on v1 (with caveat); `25%` on clean v2 (measured) | `100%` (target) | Needs AI hybrid router |
| **Privacy** | Span leak rate on PII-labelled scoring set (`N=200` rows, `209` spans) | `1.4%` (`3` of `209` spans leaked; `98.6%` recall; account numbers `83.3%`, all other types `100%`; `0` of `30` false redactions, measured) | `0%` leaks (target) | Account-number gap open |
| **Speech** | Word Error Rate per language and noise bucket | `12.7%` overall; English `5.9%`, mixed `16.4%`, Tagalog `12.0%`; clean `11.9%`, noisy `14.9%`, phone `11.3%` (`360` clips, measured, synthetic-only; real-voice T7 pending) | Report every bucket with `95%` confidence range (target) | Measured; intervals next |
| **Speech** | Spoken number accuracy (card, phone and reference digits exactly right) | `81.4%` (`153` numbers); English `86.9%`, mixed `87.3%`, Tagalog `68.8%` (measured, synthetic-only; real-voice T7 pending) | `>= 90%` (target) | Below target on Tagalog |
| **Speed** | Voice-to-voice response time (fast account turns) | Local `2.23 s` P50 / `3.07 s` P95; tunnel `2.65 s` / `2.89 s` (measured) | Typical `< 1.5 s`, worst-case `< 2.5 s` (target) | Above target; demo TTS is the largest stage |
| **Turn-Taking** | Interruption (barge-in) stop speed | `0.59 s` P50 / `0.63 s` P95, `30` of `30` caught (measured, synthetic-only; real-voice T7 pending) | Under `0.3 s` (target) | About `2x` over target |
| **Turn-Taking** | Digits read in 3 groups with `0.3 to 1.0 s` pauses answered as one turn | `39` of `40` after the digit-pause fix, from `1` of `40` (measured, synthetic-only; real-voice T7 pending) | No cut-offs (target) | Fixed; reply arrives `4 to 5 s` after the last digit |
| **Conversation** | Task success on `20` scripted multi-turn calls (written by me, not independent) | `90%` (`18` of `20`); `95.6%` of turns with the right actions; `4.4%` re-asks; `5` of `5` mid-call scam overrides (measured) | Report on held-out calls (target) | Two cancellation-wording misses |
| **Caller Outcome** | Scripted tasks completed by live testers | Pending tester sessions | `>= 4 of 5` tasks per tester (target) | Pending |
| **Voice Quality** | Blind listening score (`1 to 5` scale, `10` replies) | Pending listening check | Report average and range (target) | Pending |

---

## 9. Response Speed and Real-Time Voice Streaming

### Fast Account Replies vs AI Policy Answers
Account actions (checking a balance, blocking a card, checking a transfer, or logging a scam) use fast templates and skip the AI writer completely. Policy questions ask the local AI to summarize a policy guide, which takes extra time (`2.94 s` P50 on the demo desktop, measured). I always report these two turn types separately so the fast turns never disguise the slower AI turns.

| Call Stage | Target Typical Speed | Measured on Demo Desktop (RTX 4060, Model On, synthetic caller; real-voice T7 pending) |
|---|---|---|
| Detect caller finished speaking | `0.3 to 0.5 s` (target) | Silero VAD + `0.8 s` synthetic release (`220 ms` local / `567 ms` tunnel P50 release-to-event, measured) |
| Transcribe speech to text | `0.15 to 0.4 s` (target) | `0.49 to 0.53 s` P50 (`0.57 to 0.59 s` P95) in live call; `0.245 s` offline smoke (measured) |
| Text logic (masking, routing, safety) | Under `0.01 s` (target) | `0.0003 to 0.0004 s` P50 (`0.0005 to 0.0006 s` P95, measured) |
| AI policy writer (policy turns only) | `0.3 to 0.8 s` first words (target) | `2.94 s` local / `2.93 s` tunnel P50 (`3.00 s` / `2.95 s` P95, thinking off, measured) |
| Start speaking reply (demo Edge TTS) | `0.2 to 0.5 s` (target) | `~2.0 s` turn-event to first voiced audio vs `0.65 s` earlier local run (network/WARP variance, measured) |
| **Total: Fast account turn** | **Under `1.5 s` typical, under `2.5 s` P95 (target)** | **Local `2.23 s` P50 / `3.07 s` P95; Tunnel `2.65 s` P50 / `2.89 s` P95 (measured)** |
| **Total: Policy turn (model on, batch)** | **Honest full time reported (target)** | **Local `5.19 s` P50 / `6.11 s` P95; Tunnel `5.59 s` P50 / `5.81 s` P95 (measured)** |

### Real-Time Voice Call Plan
The Dec 18 MVP uses **Pipecat** (a real-time voice-streaming framework) over a live web link so callers can talk naturally and interrupt the assistant mid-sentence (`under 0.3 s` stop time, target). Inside the live call screen, a push-to-talk button stays available as an instant "I am done speaking" signal for noisy places, and the simpler push-to-talk web page remains ready as a backup.

### Diagram 2: Response Speed Comparison (Backup Page vs Real-Time Voice Call)

![Response speed: the push-to-talk page waits for each step; the live call streams and allows barge-in](diagrams/speed-paths.png)

<details><summary>Mermaid source (editable)</summary>

```mermaid
flowchart TD
  subgraph BATCH["Backup Push-to-Talk Page (Waits for Each Full Step)"]
    B1["1. Caller finishes full recording"] --> B2["2. Full speech transcription (0.15 to 0.4 s target)"]
    B2 --> B3["3. Text logic (under 0.001 s measured)"]
    B3 --> B4["4. Full AI policy reply if needed (0.8 to 2.5 s assumed)"]
    B4 --> B5["5. Full voice audio generated"]
    B5 --> B6["6. Playback starts (slower; no interruption)"]
  end

  subgraph STREAM["MVP Live Voice Call (Real-Time Streaming and Barge-In)"]
    S1["1. Pause detector (0.3 to 0.5 s target) or finish button"] --> S2["2. Fast speech transcription (0.15 to 0.4 s target)"]
    S2 --> S3["3. Text logic (under 0.001 s measured)"]
    S3 --> S4["4. Account turn: instant; Policy turn: stream by sentence (next upgrade)"]
    S4 --> S5["5. Speak first sentence immediately (0.2 to 0.5 s target)"]
    S5 --> S6["6. Live playback with interruption under 0.3 s (target)"]
  end
```

</details>

*Caption: Compares waiting for a full turn on the backup page against streaming audio with live interruption in the real-time voice call.*

### Next Three Speed Upgrades
1. **Speak policy answers sentence by sentence:** Start speaking the first verified sentence while the AI finishes the second, bringing policy replies close to the `1.5 s` (target) goal.
2. **Transcribe while the caller is still speaking:** Overlap listening and transcription to cut waiting time after a pause to under `0.15 s` (target).
3. **Separate speech and AI servers in production:** Give speech and AI their own server pools so heavy call volume never slows down voice responsiveness.

---

## 10. Results So Far and Path to Production

### Measured Results to Date

| Test Run | Dataset Size | Exact Intent Match | Question Count | Scam Priority | Privacy Leaks | Takeaway |
|---|---|---|---|---|---|---|
| Rules baseline (v0) | Synthetic (`N=600`, measured) | `91.5%` (measured) | `95.7%` (measured) | `100%` (measured) | `0%` (measured) | Initial baseline |
| Rules updated (v1) | Synthetic (`N=600`, measured) | `99.2%` (measured) | `99.2%` (measured) | `100%` (measured) | `0%` (measured) | Overfit to synthetic templates |
| Rules on handwritten v1 | Held-out v1 (`N=30`, measured) | `56.7%` (measured) | `96.7%` (measured) | `100%` after fraud-first fix (measured) | Not meaningful (`0` privacy rows) | Natural phrasing breaks simple rules |
| Privacy fix on labelled v2 | Held-out v2 (`N=25`, measured) | `20.0%` (measured) | `72.0%` (measured) | `0%` before cues (measured) | Dropped `12%` to `4%` (measured) | First real privacy score (`3` rows to `1`) |
| Fraud cues follow-up | Held-out v2 (`N=25`, measured) | `20.0%` (measured) | `72.0%` (measured) | Rose `0%` to `25%` (measured) | `4%` (measured) | Partial gain; AI hybrid needed |
| Honest privacy eval (`heldout_pii_v1`) | Synthetic scoring-only (`N=200` rows, `209` spans, measured) | - | - | - | `1.4%` (`3` of `209` spans, `0/30` false redactions, measured) | `98.6%` recall; account numbers `83.3%`, all other types `100%`; account-number gap open |
| Desktop speech speed test | Synthetic (`10` clips, `37.1 s` audio, measured) | - | - | - | - | `0.245 s` median per clip (`15x` faster than real time, measured); speed only |
| Live call (RTX 4060, local + tunnel, model on, synthetic caller) | `10` account + `10` policy turns each (measured) | - | - | - | - | Local: `2.23 s` / `5.19 s` P50; Tunnel (`mag-usapp.stream`): `2.65 s` / `5.59 s` P50 (`+0.3 to 0.4 s` tunnel; `~2.0 s` demo TTS variance; `7,168 to 7,196 MiB` GPU device-wide, measured) |
| Multi-turn call tests | `20` scripted calls, `45` turns (measured, app v0.1.0.12) | `45` of `45` actions right (measured) | - | `5` of `5` scam overrides (measured) | - | Task success `20` of `20`, up from `18`; asks again for a number on `2` of `45` turns |
| UAT script (rules only) | `56` scenarios, `45` automatic (measured) | - | - | - | `0` leaks and `0` secret requests on every turn (measured) | All `45` pass on v1.0.0.0, after the `5` product gaps it found were fixed |

### Three Honest Caveats
- **Why held-out v1 scam score did not hold on v2:** One fraud phrase added during early review overlapped with a v1 example, lifting v1 to `100%` (measured). On the untouched `25`-row v2 test set, rules reached `25%` (measured), suggesting that open Taglish scam phrasing needs an AI classifier alongside rules.
- **Why v1 privacy score was not counted:** Held-out v1 had `0` privacy-labelled rows (measured), so its `0%` leak rate was retracted. Held-out v2 (`12` privacy rows, measured) is my first honest privacy test.
- **What the desktop speech test shows:** The `10`-clip test shows my local graphics card is fast enough for live calls (`0.245 s` typical, measured) with comfortable memory headroom, but it used one computer voice and does not yet measure real Taglish word accuracy.

### How Each Fix Is Made
The UAT script found five gaps, all fixed before v1.0.0.0: an offered OTP is masked but gets no spoken warning; a phishing question gets the PESONet answer; the verified wallet limit gets the basic one; a daily-limit question quotes a balance limit; and Cebuano is not recognised.

Each gap follows the loop in Diagram 7:
1. A live test or a UAT run finds it.
2. Synthetic data reproduces it.
3. One fix branch changes the rules, guides or prompts.
4. Tests, evals and the UAT run.
5. An independent reviewer checks the fix.
6. I approve it before it ships.

Held-out sets only score.

### Diagram 7: Improvement and Tuning Loop

![Improvement and tuning loop: live tests and redacted logs become findings and synthetic tuning data; each fix ships only after tests, evals, an independent review and owner approval; held-out sets only score](diagrams/improvement-loop.png)

*Caption: How each fix is found, tuned on synthetic data, checked, reviewed and shipped; held-out sets never tune anything.*

### Diagram 6: Demo Setup vs Regulated Bank Setup (Vendor-Neutral)

![Demo setup on one GPU desktop behind a tunnel versus a vendor-neutral regulated bank production setup](diagrams/demo-vs-production.png)

<details><summary>Mermaid source (editable)</summary>

```mermaid
flowchart LR
  subgraph DEMO["Dec 18 Demo (One GPU Desktop)"]
    D1["Tester Web Browser"] --> D2["Secure Demo Tunnel"]
    D2 --> D3["Windows Desktop with GPU (Live Call, Speech, Local AI)"]
    D3 --> D5["Demo-Only Filipino Voice"]
  end

  subgraph PROD["Regulated Bank Production (Private Bank Cloud)"]
    P1["Mobile App and Phone Hotline"] --> P2["Private Call Gateway (Turn Detection and Verification)"]
    P2 --> P3["Streaming Taglish Speech Cluster"]
    P3 --> P4["Privacy Masker and Encrypted Vault"]
    P4 --> P5["Coordinator and Core Banking Tools"]
    P4 --> P6["Private AI Policy Cluster and Approved Guides"]
    P5 --> P7["Voice Guard and Commercial Filipino Voice"]
    P6 --> P7
    P5 --> P8["Live Agent Warm Transfer with Redacted Summary"]
    P7 --> P2
  end
```

</details>

*Caption: Contrasts the one-desktop local demo setup with a private, vendor-neutral bank production environment.*

### Four-Phase Safe Rollout to Production
1. **Phase 1 (Shadow Listening):** Run speech transcription, privacy masking, and intent detection silently on consented real calls to measure true accuracy and leak rate without any caller hearing the assistant.
2. **Phase 2 (Agent Assist):** Show live redacted transcripts, policy citations, and suggested replies to human agents while verifying clean hand-off summaries.
3. **Phase 3 (Read-Only App Beta):** Let signed-in mobile app users ask for balances, transfer status, and policy answers by voice, automatically handing off to a human after `2` unclear turns (target).
4. **Phase 4 (Full Transactions and Hotline):** Add confirmed card blocks, phone-line integration, trained Taglish privacy detection, and warm transfer to fraud specialists.

### Post-MVP Product Roadmap
After the Dec 18 demo, planned upgrades include persistent database storage (replacing in-memory demo accounts), post-call analytics on redacted transcripts (tracking caller sentiment and common issues), a dedicated desktop/web app, and coordinated specialist AI agents once an automated evaluation suite is in place.

### Future Work: Physics-Informed Acoustics
Unless completed before Dec 18, automatic audio-quality monitoring is planned as **future work**. It measures background noise, detects whether a call is on a narrow phone line or a clear app connection, and automatically gives callers extra pause time when they are reading long card or reference numbers (`1.0 to 1.2 s` instead of `0.35 to 0.45 s`, target). It stores **zero voiceprints or speaker identity features**, preserving caller privacy.

---

## 11. Questions for Stakeholders

1. **Primary channel:** Should the first production launch focus on in-app voice (signed-in mobile users), a traditional phone hotline, or both?
2. **Current accuracy baseline:** What speech system is in use today, and how accurately does it understand Taglish and spoken numbers?
3. **Definition of a resolved call:** How does the team measure true self-service resolution (for example, no repeat call within `24 hours`, assumed) vs simple call deflection?
4. **Audio retention and compliance:** What exact retention, encryption, and data-residency rules apply to raw caller audio and redacted transcripts under your interpretation of RA 10173 and BSP rules?
5. **Analytics integration:** Where do post-call quality and fraud-trend analytics run today, and what summary format do those teams need from a voice assistant?

---

## Technical Appendix (For Engineering and Security Reviewers)

### A. Pipeline Components, Models, and Runtime Stack
- **Architecture pattern (`VB-01`, `S2`):** Cascaded modular Python pipeline (`src/voicebot/`) organized around four logical roles: `orchestrator.py` (Coordinator), `tools.py` (Account Records), `kb.py` + `llm.py` (Policy Lookup), and `respond.py` (Voice Guard). LLM-driven multi-agent orchestration is deferred to post-MVP (`S2`).
- **Transport and turn-taking (`VB-02`, `D13`):** Pipecat over a FastAPI WebSocket (`/ws`, 16-bit PCM from an AudioWorklet) with Silero VAD and barge-in (`< 300 ms`, target), plus push-to-talk inside the live page as a forced end-of-turn signal. The FastAPI push-to-talk page (`/ptt`) stays as fallback. Exposed for demo testers over HTTPS via Cloudflare Tunnel.
- **Web security:** every response carries `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, a Permissions-Policy that allows only the microphone, and `Cross-Origin-Opener-Policy: same-origin`, including rate-limit (`429`) and generic error (`500`) replies. Pages carry a Content Security Policy with a per-response nonce and no outside scripts, styles or fonts.
- **Model gateway (`docs/LLM_GATEWAY.md`):** `VOICEBOT_LLM_HOSTS` lists Ollama hosts in order (MacBook first, the RTX 4060 as backup), with failover or round-robin policy, a per-call timeout and a total budget per turn. Each call logs which machine answered, its model and its time.
- **Speech-to-text (`VB-03`):** `Whisper large-v3-turbo` via `faster-whisper` (CUDA float16 on RTX 4060, `configs/cuda.env`) and `mlx-whisper` (Apple Silicon, `configs/mac.env`), forced to `language="tl"` with a Taglish banking initial prompt. RTX 4060 smoke test (`10` synthetic 16 kHz clips, `37.115 s` total audio, Microsoft Zira Desktop): `2.473 s` total inference, `245 ms` median (`237 to 265 ms`), `0.0666` aggregate RTF, `4,139 MiB` peak VRAM (`+1,913 MiB` above `2,226 MiB` idle), `2.281 s` cached load (all measured).
- **Local LLM (`VB-07`, `S7`):** `aisingapore/Gemma-SEA-LION-v4.5-E2B-IT` `Q4_K_M` (`4.6B`, `1.66 GB` fully on GPU, Southeast Asian multimodal model supporting Filipino, not a Filipino-only fine-tune), served locally via Ollama (`stream=False` in MVP, thinking tokens disabled via `a0012`, `keep_alive` `30m` to avoid `40.7 s` cold load, measured; direct chat `34` tokens in `0.75 s` off vs `351` tokens in `3.88 s` on at `~105 tok/s`, measured) through an OpenAI-format client so other local runtimes (`S7`) or placeholder-only cloud fallback (`S8`) are a config swap. With both STT and the model loaded, device-wide GPU memory is `7,168 to 7,196 MiB` of `8,188 MiB` (measured).
- **Knowledge base:** `8` versioned Markdown files (`data/kb/`, English and Tagalog parity: `cards`, `fees`, `limits`, `security` and `*_tl`, CurieMeowPay fictional values, `doc_id@version` citations) retrieved via hybrid BM25 + dense similarity fused with Reciprocal Rank Fusion (RRF), with matching-language extractive fallback when Ollama is offline.
- **TTS (`VB-06`):** `edge-tts` (`fil-PH` neural voices) with `facebook/mms-tts-tgl` offline fallback. Both are strictly demo-only (`edge-tts` uses an undocumented consumer endpoint with no commercial rights/SLA; `mms-tts-tgl` is CC-BY-NC 4.0).
- **Demo host (`S6`):** RTX 4060 mini-desktop (CUDA). Apple Silicon support (`configs/mac.env`, `mlx-whisper`) stays in the code but is not part of the Dec 18 demo.

### B. Privacy Redaction, Normalization, and Guardrail Mechanics
- **Strict order (`VB-04`):** `normalize()` converts spoken English, Tagalog, and Spanish-derived digit words (including comma-paused groups) into digits *before* `redact()` runs.
- **PII detection and vaulting:** Philippine regex rules cover Luhn-valid cards, `+63`/local mobile numbers, landlines, emails, and polite-introduction names, replacing them with typed placeholders (`[CARD_1]`, `[PHONE_1]`) stored only in the ephemeral per-session `Vault`. Tools read raw values exclusively via the `Vault`, and `customer_id` comes strictly from the authenticated session, never from model output.
- **Credential discard:** Unsolicited OTPs, PINs, or MPINs spoken by the caller are scrubbed from the transcript and discarded immediately (never written to the vault).
- **Outbound voice guard (`respond.py`):** `for_speech()` strips markdown/links/citations, removes any leaked placeholder token, expands `PHP` amounts (`speak_amount()`), reads case/reference numbers in groups of four, and enforces the `3`-sentence / `1`-question cap (target). `is_safe()` runs on the final spoken string and blocks any reply asking for an OTP, PIN, MPIN, password, CVV/CVC, or card expiry.

### C. Evaluation Methodology and Statistical Reporting
- **Symmetric WER normalization:** Corpus WER (`sum(S + D + I) / sum(N)`) is computed after identical normalization of reference and hypothesis (lowercasing, punctuation removal, spoken-digit normalization, and banking term canonicalization such as `instapay`/`pesonet`).
- **Bootstrap confidence intervals:** Bucketed WER/CER (by language mix, channel, and digit presence) and paired `language="tl"` vs `language=auto` comparisons use `2,000`-resample paired/cluster `95%` bootstrap confidence intervals (target).
- **Synthetic 3-gate verifier (`synth/text_gen.py`):** Checks (1) injected fake PII token survival, (2) blinded label agreement, and (3) n-gram diversity gain over raw templates. Voice augmentation (`synth/voice_gen.py`) adds babble noise and an `8 kHz` telephone bandpass (`300 to 3,400 Hz`) with full seed/SNR provenance.
- **Multi-turn regression (`tests/test_multiturn.py`):** `20` scripted multi-turn scenarios (`mt001` to `mt020`, covering scam mid-flow, cancel during confirmation, slot repair, and mid-turn language switch) gated by strict `xfail` markers mapped to open backlog items.

### D. Future Work Detail: Physics-Informed Acoustics (T10)
- **Module (`src/voicebot/speech/acoustics.py`, `numpy` + `scipy` only):** Blind apparent stationary-floor SNR estimation (speech-minus-noise power on Silero VAD frames), `8 kHz` narrowband vs `16 kHz` wideband bandwidth detection from active-speech PSD, clipping rate, and pause-aware digit endpointing (extending VAD silence from `350 to 450 ms` to `1,000 to 1,200 ms`, target, only while digits are being read).
- **Operating curves & guardrails:** Corpus WER plotted against SNR and bandwidth with `2,000`-resample cluster bootstrap intervals (target). No blind denoising before STT (tested per bucket first), and **zero biometric features stored** (no speaker ID, no voiceprints, no persisted `F0` pitch contours).

### E. Repository Map and How to Run

```text
mag-usapp/
  src/voicebot/        Core pipeline: normalize, pii, nlu, orchestrator, tools, kb, llm, respond, speech/, web/
  data/kb/             Versioned English and Tagalog policy documents (CurieMeowPay fictional demo values)
  data/heldout_drafts/ Held-out review drafts (quarantined; never used for tuning)
  synth/               Synthetic Taglish text and multi-channel voice generators
  evals/               WER, text, STT, dialog and UAT evaluation runners
  tests/               Unit, web, multi-turn, and strict xfail regression suites
  configs/             Host environment files (cuda.env, mac.env)
  docs/                IDEA.md, PRD.md, ARCHITECTURE.md, PLAN.md, EVAL_LOG.md, PROPOSAL.md
```

```bash
# 1. Text core and regression tests (runs on any host, no GPU needed)
python -m pytest

# 2. Lint check
ruff check src/ tests/

# 3. Text evaluation (rules baseline; add --llm for local Ollama classifier)
python -m evals.run_text_eval

# 4. Multi-turn dialog eval and UAT script (checklist in docs/UAT_SCRIPT.md)
python -m evals.run_dialog_eval
python -m evals.uat verify

# 5. Web voice demo (configs/cuda.env on the RTX 4060)
uvicorn voicebot.web.server:app --host 127.0.0.1 --port 8000
```

- **Running metrics log:** `docs/EVAL_LOG.md`
- **Architecture and technical decisions (`VB-01` to `VB-07`):** `docs/ARCHITECTURE.md`
