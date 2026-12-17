# Eval log

## 2026-12-11: text core

| Run | Data | Exact intent match | Query count | PII leak | Scam precedence | Text core P95 |
|---|---|---|---|---|---|---|
| v0 | 600 synthetic, template-generated | 0.915 | 0.957 | 0.0 | 1.0 | 0.6 ms |
| v1 | same 600 | 0.992 | 0.992 | 0.0 | 1.0 | 0.9 ms |
| v1 | 30 handwritten held-out | 0.567 | 0.967 | 0.0 | 0.5 | under 1 ms |

v0 to v1 changes: knowledge questions take priority over transfer status ("magkano ang fee ng InstaPay transfer"); a piece with a scam signal is never split ("may nag-transfer ng pera ko, hindi ako yan").

Finding: the rules fit the templates that produced the synthetic data. On handwritten utterances, recall drops on paraphrases ("pinasa kong pera", "cut-off", "customer service", "requirements") and one scam was missed ("may tumawag sakin humihingi ng OTP"). Splitting is fine (query count 0.967); labeling is the weak part.

Next:
1. Run the LLM classifier path (`--llm`) on held-out v1 on both hosts.
2. Add LLM paraphrasing to `synth/text_gen.py` so synthetic data is not template-shaped.
3. Train a small embedding classifier on paraphrased synthetic data; compare with rules and LLM.
4. Write held-out v2 (50 utterances from other people, with consent) before touching rules again.

Reports: `docs/eval/`.

## 2026-12-16: PRI0 #2 (fraud first) and PRI0 #4 (PII coverage)

Rules only (no LLM), measured on Windows. Each run imports the code under test from its own checkout.

| Run | Data | N | Exact intent match | Scam precedence | Scam recall (per segment) | PII leak |
|---|---|---|---|---|---|---|
| before #2 (d0035f1) | synthetic | 600 | 0.992 | 1.0 | 1.0 | 0.0 |
| before #2 (d0035f1) | held-out v1 | 30 | 0.567 | 0.5 | 0.5 | 0.0 |
| #2 merged (develop) | synthetic | 600 | 0.992 | 1.0 | 1.0 | 0.0 |
| #2 merged (develop) | held-out v1 | 30 | 0.567 | 1.0 | 0.5 | 0.0 |
| #4 (feature/fsdc-a0003-pii_vault) | synthetic | 600 | 0.992 | 1.0 | 1.0 | 0.0 |
| #4 (feature/fsdc-a0003-pii_vault) | held-out v1 | 30 | 0.567 | 1.0 | 0.5 | 0.0 |

Notes:
- #2 checks the whole turn for a fraud incident before anything else, so every held-out scam turn now runs only the fraud path (precedence 0.5 to 1.0). Per-segment scam labels are unchanged (recall 0.5), so exact match is unchanged.
- Caveat on the held-out gain: the credential-request cue in #2 ("humihingi ... OTP") came from a review example that matches the held-out miss quoted above. Held-out v1 is therefore no longer a clean test of that cue; held-out v2 (D9) is the clean check.
- #4 changes redaction only. The PII leak rate stays 0.0, but it is not meaningful: the held-out v1 rows carry no PII labels (fixed in PRI0 #6 with held-out v2).
- The PR #3 body reported the held-out precedence as 0.5 after #2. That run imported the pre-#2 code from the main checkout; the corrected value is 1.0.

### PRI0 #4 review fixes (R-05 to R-10) and held-out v2

Rules only, measured on Windows; each run imports its own checkout. Held-out v2 (25 rows, PII labels) is scored only; no rule was tuned on it.

| Run | Data | N | Exact intent match | Query count | Scam precedence | PII leak |
|---|---|---|---|---|---|---|
| develop (9b26977) | held-out v1 | 30 | 0.567 | 0.967 | 1.0 | 0.0 |
| #4 with review fixes | held-out v1 | 30 | 0.567 | 0.967 | 1.0 | 0.0 |
| develop (9b26977) | held-out v2 | 25 | 0.2 | 0.72 | 0.0 | 0.12 |
| #4 with review fixes | held-out v2 | 25 | 0.2 | 0.72 | 0.0 | 0.04 |

Notes:
- First meaningful PII number: held-out v2 is the first set with PII labels. The leak rate falls from 0.12 to 0.04 (3 rows to 1).
- Scam precedence on held-out v2 is 0.0 on both: the fraud cues from #2 miss every v2 scam turn. This is the clean check promised above, and it says the #2 gain on v1 did not generalize. The fraud follow-up (R-01 to R-04) is designed from review findings and synthetic cases, not from v2 rows; v2 is rescored after it.
- Exact match 0.2 on v2 (0.567 on v1) is the multi-query split, PRI0 #1/#5 scope.

### Fraud follow-ups (R-01 to R-04), feature/fsdc-a0016-fraud_followups

Rules only, measured on Windows; each run imports its own checkout. Cues came from the review findings and synthetic cases; held-out rows were not read.

| Run | Data | N | Exact intent match | Query count | Scam precedence | PII leak |
|---|---|---|---|---|---|---|
| develop (fbd5ee6) | synthetic | 600 | 0.992 | 0.992 | 1.0 | 0.0 |
| a0016 | synthetic | 600 | 0.992 | 0.992 | 1.0 | 0.0 |
| develop (fbd5ee6) | held-out v1 | 30 | 0.567 | 0.967 | 1.0 | 0.0 |
| a0016 | held-out v1 | 30 | 0.567 | 0.967 | 1.0 | 0.0 |
| develop (fbd5ee6) | held-out v2 | 25 | 0.2 | 0.72 | 0.0 | 0.04 |
| a0016 | held-out v2 | 25 | 0.2 | 0.72 | 0.25 | 0.04 |

Notes:
- Held-out v2 scam precedence rises from 0.0 to 0.25: clause-scoped cues and the new money-taken and credential cues generalize partly. The rest is left for the model path and later work; v2 stays scoring-only.
- The R-03 negation and general-question rules removed no true incident on any set (precedence on v1 and synthetic unchanged).

## D14 RTX 4060 measurements

### Speech-to-text baseline

Measured on Windows with faster-whisper large-v3-turbo, CUDA and float16 at Step 1 head `9abc22b`. Ten synthetic clips contained 37.115 seconds of audio and took 2.473 seconds to transcribe. The measured aggregate real-time factor was **0.0666**. Model load from a cached snapshot took 2.281 seconds. The timed runs excluded decoding, model load and two warm-up calls.

| Device memory measurement | Measured |
| --- | ---: |
| Capacity | 8,188 MiB |
| Idle median before model load | 2,226 MiB |
| Peak during model load | 3,876 MiB |
| Peak during inference | 4,139 MiB |
| Peak inference memory above idle median | 1,913 MiB |

These are device-wide memory readings, sampled about every 25 ms. The difference from idle is an estimate of incremental use. The benchmark explicitly placed `<repo>/src` on the Python import path. The original run did not print `voicebot.__file__`, and that checkout has since been removed.

### Live call latency

The local benchmark ran over the live FastAPI WebSocket on the RTX 4060, using a0007 `21634cc` with Pipecat 1.18.0, faster-whisper large-v3-turbo on CUDA, and Edge speech synthesis. The client and server both printed `voicebot.__file__` as `<repo>/src/voicebot/__init__.py`. One synthetic balance prompt and one synthetic knowledge-base fee prompt were alternated on the same connection. Each prompt was repeated ten times after one warm-up of each type.

Speech recognition and core timings came from the turn event. A timing wrapper on the server measured speech synthesis through the first decoded audio frame. The client measured from simulated push-to-talk release to the turn event and to the first received frame above the silence threshold. Those measurements exclude microphone capture and browser playback scheduling. P50 and P95 use linear interpolation.

| Local stage, measured in milliseconds | Template P50 | Template P95 | Knowledge-base P50 | Knowledge-base P95 |
| --- | ---: | ---: | ---: | ---: |
| Speech recognition | 446.90 | 601.04 | 492.30 | 572.77 |
| Core | 0.30 | 0.40 | 4,089.60 | 4,100.38 |
| Speech synthesis to first decoded PCM | 519.34 | 643.73 | 586.01 | 782.73 |
| Release to turn event | 461.00 | 614.44 | 4,592.44 | 4,677.06 |
| Turn event to first voiced PCM at the client | 651.64 | 776.59 | 713.16 | 918.59 |
| Release to first voiced PCM at the client | **1,194.02** | **1,245.66** | **5,341.91** | **5,527.22** |

The configured model path was enabled with a six-second timeout. No listener was observed on the default local Ollama port during the run. The knowledge-base core timings include the model attempt and fallback, so they do not measure inference by a running language model. Tunnel percentiles and Apple Silicon smoke results are pending. Francis asked to keep the named tunnel stopped until his next test.

### Live call latency with the model on, local and tunnel (2026-12-17)

- **Code and stack:** `develop` `3495a2a` plus `a0012` `bbbf7fb` (model thinking off, `keep_alive` `30m`, `v0.0.1.13`, pending review). Local LLM: `aisingapore/Gemma-SEA-LION-v4.5-E2B-IT` `Q4_K_M` (`4.6B`), loaded fully on GPU (`1.66 GB`). Speech: `faster-whisper` `large-v3-turbo` (CUDA), Edge TTS, Pipecat `1.18.0`. Cloudflare WARP on.
- **Method:** Synthetic push-to-talk caller over `/ws` on one connection, alternating a template prompt (balance) and a KB prompt (InstaPay fee): `1` warm-up each, then `10` timed turns each. "Release" is the end of sending the clip plus `0.8 s` of silence; Silero VAD can end the turn slightly before release, so release-to-event can be shorter than STT. First voiced PCM is the first received frame with RMS > `500`. Excludes microphone capture and browser playback scheduling. P50 and P95 use `numpy.percentile`. Every KB turn used the live model (`trace llm:True`), with `0` missing events and `0` missing audio frames.

| Run and turn type (measured, ms) | STT P50 / P95 | Core P50 / P95 | Release to turn event P50 / P95 | Release to first voiced PCM P50 / P95 |
| --- | ---: | ---: | ---: | ---: |
| Local template (balance) | 489.6 / 579.7 | 0.3 / 0.6 | 220.1 / 319.1 | **2,230.9 / 3,071.3** |
| Local KB (InstaPay fee, model on) | 527.1 / 581.9 | 2,942.1 / 3,004.6 | 3,127.8 / 3,206.4 | **5,192.6 / 6,112.1** |
| Tunnel (`wss://mag-usapp.stream`, edges `hkg10` + `lax12`) template | 509.5 / 594.1 | 0.4 / 0.5 | 567.2 / 643.7 | **2,652.9 / 2,889.8** |
| Tunnel (`wss://mag-usapp.stream`) KB (model on) | 498.5 / 574.2 | 2,933.6 / 2,947.9 | 3,427.2 / 3,485.5 | **5,592.5 / 5,814.9** |

- **Model thinking finding (measured, direct Ollama chat, one short prompt):** thinking on produced `351` tokens in `3.88 s`; thinking off produced `34` tokens in `0.75 s` (`~105 tok/s` either way). Before `a0012`, KB core took `6.7 to 7.2 s` with the model on; after `a0012`, `~3.0 s`. Cold model load took `40.7 s`, which motivates `keep_alive` (`30m`).
- **GPU memory (device-wide, includes desktop apps):** `7,168 to 7,196 MiB` of `8,188 MiB` with both STT and the model loaded.
- **Observations:** The named Cloudflare tunnel adds about `0.3 to 0.4 s`. Turn event to first voiced audio was `~2.0 s` in both runs (compared to `0.65 s` in the earlier local run), making Edge TTS first audio the largest template-turn stage today (likely network/WARP variance; not yet isolated). KB core (model inference, `~2.9 s`) is the largest KB-turn stage.
- **Apple Silicon smoke:** Still pending.

## 2026-12-17: PRI0 #6 honest privacy eval (`heldout_pii_v1`, M-04)

Pre-LLM / pre-log / pre-TTS redaction (`redact(normalize(text), Vault())`), measured on Windows (`feature/fsdc-c0040-privacy_eval`, `v0.0.1.12`). Dataset `data/heldout_pii_v1.jsonl` (`N=200` synthetic rows generated from spec with seed `20261217`; `170` PII rows, `30` no-PII rows, `209` PII spans across `tl`, `en`, `mixed`) is scoring-only; no redaction rules were tuned on it.

| Metric | Value (Measured) |
|---|---|
| Rows evaluated (`N`) | `200` (`170` PII rows, `30` no-PII rows) |
| PII spans evaluated | `209` |
| Leaked spans | `3` |
| Span leak rate | `0.0144` (`1.44%`) |
| Overall span recall | `0.9856` (`98.56%`) |
| False redactions on no-PII rows | `0 / 30` (`0.0`) |

Per-type recall (aggregates only):

| PII Type | Spans (`n`) | Leaked | Recall |
|---|---|---|---|
| `account` | `18` | `3` | `0.8333` |
| `card` | `23` | `0` | `1.0000` |
| `email` | `27` | `0` | `1.0000` |
| `landline` | `16` | `0` | `1.0000` |
| `mobile` | `28` | `0` | `1.0000` |
| `name` | `26` | `0` | `1.0000` |
| `otp` | `26` | `0` | `1.0000` |
| `password` | `21` | `0` | `1.0000` |
| `reference` | `24` | `0` | `1.0000` |

By language bucket: `en` (`69` rows, `69` spans, `1` leaked, `0.0145`), `mixed` (`68` rows, `75` spans, `0` leaked, `0.0`), `tl` (`63` rows, `65` spans, `2` leaked, `0.0308`).

## 2026-12-17 mixed digits and grouped accounts, v0.1.0.1

Measured on Windows with `python -m evals.run_privacy_eval` and `voicebot.__file__ = <repo>/src\voicebot\__init__.py`. The account format came from synth/pii_gen.py (two groups of five). The held-out set was scored only through the aggregate evaluator.

The original independent held-out result remains **3/209 leaked spans (1.4%, measured)**, including 15/18 accounts detected. The same generator produced the evaluation set and supplied the grouping specification for this fix. The repeat score after a fix informed by the generator spec is **optimistic, not independent**. Measured repeat counts were 18/18 accounts detected, 0/209 leaked spans and 0/30 false redactions on clean rows.

## Synthetic speech accuracy (c0045)

> **Scope label:** Every number in this section is **synthetic-only (edge-tts voices); real-voice T7 pending**.

Measured on Windows (RTX 4060, `faster-whisper` `large-v3-turbo`, CUDA float16, `voicebot.__file__ = <repo>/src\voicebot\__init__.py`) on `360` synthetic clips (`120` utterances from `data/synth/text.jsonl` x `3` channels: `clean`, `noise_10db`, `phone`, generated via `synth/voice_gen.py` with `edge-tts` voices). Digit scoring is split into `id_digit_exact` (`evals/wer.py:id_digit_exact`, whole-string multiset exact match for card, phone, and reference digits on `has_digits=True` rows using manifest PII spans, collapsing spaces/hyphens/commas/periods) and `amount_exact` (`evals/wer.py:amount_exact`, numeric equality for peso amounts ignoring thousands commas and trailing zeros). No per-row transcripts are logged.

### Bucketed accuracy (`--language tl`, synthetic-only (edge-tts voices); real-voice T7 pending)

| Bucket | n | WER | CER | entity_acc | id_digit_exact (id_n) | intent_exact (post-STT) | STT P50 (ms) | STT P95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ALL` | 360 | 0.127 | 0.064 | 0.532 | 0.814 (153) | 0.856 | 308 | 989 |
| `lang=en` | 75 | 0.059 | 0.034 | 0.798 | 0.869 (42) | 0.880 | 288 | 792 |
| `lang=mixed` | 150 | 0.164 | 0.083 | 0.556 | 0.873 (63) | 0.860 | 310 | 984 |
| `lang=tl` | 135 | 0.120 | 0.060 | 0.360 | 0.688 (48) | 0.837 | 332 | 1018 |
| `channel=clean` | 120 | 0.119 | 0.063 | 0.540 | 0.817 (51) | 0.867 | 309 | 1076 |
| `channel=noise_10db` | 120 | 0.149 | 0.074 | 0.508 | 0.807 (51) | 0.850 | 309 | 983 |
| `channel=phone` | 120 | 0.113 | 0.055 | 0.548 | 0.817 (51) | 0.850 | 306 | 954 |
| `digits=False` | 192 | 0.137 | 0.080 | 0.111 | N/A (0) | 0.802 | 301 | 1076 |
| `digits=True` | 168 | 0.117 | 0.046 | 0.631 | 0.814 (153) | 0.917 | 315 | 938 |
| `lang=en\|channel=clean` | 25 | 0.047 | 0.023 | 0.869 | 0.869 (14) | 0.880 | 291 | 514 |
| `lang=en\|channel=noise_10db` | 25 | 0.066 | 0.043 | 0.798 | 0.869 (14) | 0.880 | 288 | 680 |
| `lang=en\|channel=phone` | 25 | 0.064 | 0.036 | 0.726 | 0.869 (14) | 0.880 | 284 | 924 |
| `lang=mixed\|channel=clean` | 50 | 0.165 | 0.093 | 0.542 | 0.881 (21) | 0.860 | 311 | 1102 |
| `lang=mixed\|channel=noise_10db` | 50 | 0.190 | 0.092 | 0.521 | 0.857 (21) | 0.840 | 312 | 907 |
| `lang=mixed\|channel=phone` | 50 | 0.137 | 0.063 | 0.604 | 0.881 (21) | 0.880 | 308 | 825 |
| `lang=tl\|channel=clean` | 45 | 0.106 | 0.052 | 0.353 | 0.688 (16) | 0.867 | 322 | 1047 |
| `lang=tl\|channel=noise_10db` | 45 | 0.144 | 0.071 | 0.333 | 0.688 (16) | 0.844 | 332 | 1046 |
| `lang=tl\|channel=phone` | 45 | 0.110 | 0.056 | 0.393 | 0.688 (16) | 0.800 | 338 | 781 |

- **`amount_exact` overall (synthetic-only (edge-tts voices); real-voice T7 pending):** `N/A` (`amount_n = 0`; the `120` synthetic utterances in `data/synth/text.jsonl` contain `0` peso amounts; `amount_exact` is verified via unit tests on comma/decimal/peso fixtures).

### Paired comparison: `--language tl` vs `--language auto` (synthetic-only (edge-tts voices); real-voice T7 pending)

| Bucket | n | WER (`tl` / `auto`) | CER (`tl` / `auto`) | `id_digit_exact` (`tl` / `auto`, `id_n`) | `intent_exact` (`tl` / `auto`) | STT P50 ms (`tl` / `auto`) | STT P95 ms (`tl` / `auto`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ALL` | 360 | 0.127 / 0.127 | 0.064 / 0.063 | 0.814 / 0.814 (153) | 0.856 / 0.856 | 308 / 546 | 989 / 1318 |
| `lang=en` | 75 | 0.059 / 0.058 | 0.034 / 0.032 | 0.869 / 0.869 (42) | 0.880 / 0.880 | 288 / 533 | 792 / 1225 |
| `lang=mixed` | 150 | 0.164 / 0.164 | 0.083 / 0.083 | 0.873 / 0.873 (63) | 0.860 / 0.860 | 310 / 540 | 984 / 1289 |
| `lang=tl` | 135 | 0.120 / 0.120 | 0.060 / 0.060 | 0.688 / 0.688 (48) | 0.837 / 0.837 | 332 / 551 | 1018 / 1420 |
| `channel=clean` | 120 | 0.119 / 0.119 | 0.063 / 0.063 | 0.817 / 0.817 (51) | 0.867 / 0.867 | 309 / 546 | 1076 / 1281 |
| `channel=noise_10db` | 120 | 0.149 / 0.149 | 0.074 / 0.073 | 0.807 / 0.807 (51) | 0.850 / 0.850 | 309 / 551 | 983 / 1724 |
| `channel=phone` | 120 | 0.113 / 0.112 | 0.055 / 0.054 | 0.817 / 0.817 (51) | 0.850 / 0.850 | 306 / 539 | 954 / 1435 |

Key observations (synthetic-only (edge-tts voices); real-voice T7 pending):
- Forcing `--language tl` matches `--language auto` in WER, `id_digit_exact`, and downstream intent accuracy across all language and channel buckets (including English: `0.059` vs `0.058` WER, `0.869` `id_digit_exact`) while cutting STT P50 latency by `~238 ms` (`308 ms` vs `546 ms`) and P95 by `~329 ms` (`989 ms` vs `1,318 ms`).
- Splitting out `id_digit_exact` on `has_digits=True` rows (collapsing space/comma/period/hyphen groups and excluding `digits=False`) raises whole-string ID digit accuracy to `0.814` overall (`0.869` `en`, `0.873` `mixed`, `0.688` `tl`; `0.817` `clean`, `0.807` `noise_10db`, `0.817` `phone`).

## Dialog metrics (b0025)

Measured 2026-12-17 on Windows, v0.1.0.2, with `python -m evals.run_dialog_eval` and `voicebot.__file__ = <repo>/src\voicebot\__init__.py`. The team wrote these 20 synthetic scripts (mt001 through mt020). They measure regression coverage and provide no independent held-out estimate. Offline text replay uses the real orchestrator with model calls disabled. It excludes deferred turns, including the second strike in mt010.

| Metric | Measured |
|---|---:|
| Task success across all active turns and pending states | 18/20 (90%) |
| Turns passing all action checks | 43/45 (95.56%) |
| Turns to completion among successful calls | 2.28 mean, 4 maximum |
| Repeated card or reference question | 2/45 (4.44%) |
| Repeated question including confirmation | 3/45 (6.67%) |
| No match or spoken abstention | 1/45 (2.22%) |
| Calls opening a fraud or human handoff case | 5/20 (25%) |
| Human handoff cases alone | 0/20 (0%) |
| Mid-call fraud overrides | 5/5 (100%) |

All five overrides opened only a fraud case and cleared pending state. These include both scripts labelled `scam_mid_flow` (2/2). No active script required human handoff, so its success remains unmeasured. Completion counts scripted turns, not the time needed in a live call.

Measured task success and turn accuracy by language were English 1/1 and 2/2, mixed 16/17 and 38/39, Tagalog 1/2 and 3/4. The only failing categories were `cancel` and `cancel_hedged`. Full category and language tables appear in the ignored aggregate report `data/dialog_261217.report.json`.

- mt002 failed the second-turn cancellation reply check. The Tagalog marker omits "muna". Pending cleared and no block tool ran.
- mt003 failed the same reply check after hedged consent. Pending cleared and no block tool ran.

Both strict expected failures remain scored as failures. Their historical reasons overstate the current behavior. The reply marker needs separate review.


## 2026-12-17 live turn-taking: barge-in and digit endpointing, v0.1.0.4

Measured on the RTX 4060 desktop over the live call socket (`ws://127.0.0.1:8000/ws`, local, no tunnel) with `python evals/bench_live_turns.py ws://127.0.0.1:8000/ws 10`. The caller is synthetic (edge-tts `fil-PH-BlessicaNeural`, clips trimmed to their voiced span); real-voice T7 is pending. The VAD stop window is `0.6 s`. Aggregates only; no transcripts are logged.

**Barge-in** (caller starts talking while the bot speaks; from the first voiced caller sample): the server flushes playback in `0.59 s` P50 / `0.63 s` P95, and the last bot audio arrives `0.57 s` P50 after the caller started. `30` of `30` interruptions caught across three runs (measured). Target `< 0.3 s`: not met. Most of the gap is VAD speech-start confirmation plus the 20 ms frame pacing.

**Digit endpointing** (a transfer request, then a 12-digit reference read in three groups of four with a pause between groups; `10` calls per pause length):

| Pause between groups | One clean reply, before (v0.1.0.2) | One clean reply, after (v0.1.0.4) |
|---|---:|---:|
| `0.3 s` | `1/10` | `10/10` |
| `0.5 s` | `0/10` | `10/10` |
| `0.7 s` | `0/10` | `10/10` |
| `1.0 s` | `0/10` | `9/10` |

The comparable measure is the premature rate (a reply or a self-interruption before the caller finished reading), which does not depend on the observation window: `31/40` before, `1/40` after (measured). The clean-reply columns are directional only: the before run waited `4 s` for a reply after the last digit and the after run `8 s`, so the `8` before-run replies that came later than `4 s` count as missing there. The event count does not check that the digits were transcribed correctly.

Two changes in `src/voicebot/live/bot.py`: an utterance that ends in an open digit group waits `LIVE_DIGIT_HOLD_SECS` (`0.8 s`) for the next group and joins it, every STT segment now ends in a transcript frame, even an empty or failed one, so held pieces are always finalized. All turns run one at a time under a lock, so a turn released by the digit timer finishes and withdraws an unheard confirmation before the next turn reads the session; a turn still computing when the call ends is dropped. Cost: the reply to a turn ending in a number arrives `4 to 5 s` after the last digit (`0.6 s` VAD, about `0.5 s` STT, `0.8 s` hold, then the reply).

Open, seen in redacted turn traces: Tagalog digit words in the last group are sometimes misheard ("pito walo siyam" came back as a non-digit word), matching the `68.8%` Tagalog digit accuracy in c0045, and a stray word from silence was once joined to the next turn, which sent it to the slower model path.

<<<<<<< HEAD
<<<<<<< HEAD
## 2026-12-17 faster barge-in: speech-start settings, v0.1.0.5

Same setup as the entry above (RTX 4060, local socket, synthetic edge-tts caller, real-voice T7 pending, aggregates only, one socket with repeated trials, nothing else on the GPU). Changes to `evals/bench_live_turns.py`: audio is paced on one clock (a plain `sleep(0.02)` lasts about `31 ms` on Windows, so earlier runs sent audio about `1.5x` slower than real time and stretched every pause; with the clock, requested pauses of `0.3` to `1.5 s` measured within `15 ms` on an in-memory sink), and a false barge-in part plays `1.5 s` of steady white noise (RMS `300` and `1000` on int16) while the bot speaks and counts stops.

Definitions (client clock): reaction is from the send of the caller's audio to the client's receipt of the first `clear` or `interrupted` event; voice stop is to the receipt of the last voiced bot audio packet, not the moment the speaker goes silent. In this first sweep the clock started at send onset, which includes up to `50 ms` of retained lead-in before the caller's first voiced sample, so these figures overstate the reaction by up to `50 ms`. `10` scored trials per cell.

| Speech-start setting (start window, confidence, min volume) | Reaction P50 / P95 | Last bot audio P50 | False stops on noise (RMS 300 / 1000) |
|---|---:|---:|---:|
| `0.2 s, 0.7, 0.6` (Pipecat default, v0.1.0.4) | `392 / 408 ms` | `368 ms` | `0/10, 0/10` |
| `0.1 s, 0.7, 0.6` | `285 / 315 ms` | `281 ms` | `0/10, 0/10` |
| **`0.1 s, 0.7, 0.4` (new default)** | **`198 / 213 ms`** | **`181 ms`** | `0/10, 0/10` |
| `0.05 s, 0.6, 0.4` | `182 / 191 ms` | `170 ms` | `0/10, 0/10` |

The table above is the first sweep, kept as provisional: review found its scoring could accept a trial whose reply had already been cut or had gone quiet, and it timed from the scheduled rather than the measured send. The benchmark was then corrected (the stimulus onset is the measured send of the packet holding the first voiced sample; a trial counts only if, at that onset, this trial's reply had started, had not been cut or replaced, and had voiced audio in the last `150 ms`; reaction, last audio and noise stops are bounded by the next reply; the scoring rules have offline tests in `tests/test_bench_live_turns.py`). Corrected rerun, `10` trials per cell:

| Speech-start setting | Reaction P50 / P95 | Last bot audio P50 / P95 | False stops on noise (RMS 300 / 1000) | Invalid trials |
|---|---:|---:|---:|---:|
| `0.2 s, 0.7, 0.6` (old default) | `345 / 363 ms` | `331 / 354 ms` | `0/9, 0/10` | `0` barge, `1` noise |
| **`0.1 s, 0.7, 0.4` (new default)** | **`159 / 169 ms`** | **`143 / 158 ms`** | `0/10, 0/10` | `0` |

Target `< 0.3 s`: met with the new default (measured, synthetic caller, local socket; a tunnel adds network time). The fastest row was not chosen: in the provisional first sweep it gained only about `16 ms` by also lowering the speech confidence (not rerun with the corrected benchmark). The noise check covers steady noise only; it says nothing about echo of the bot's own voice on a speakerphone, breath, clicks, background speech or TV, which need the real-device check. An offline CPU probe in review (Pipecat Silero, synthetic speech) agreed in direction: short `150 to 350 ms` excerpts were detected `0/5` with the old setting and `5/5` with the new one, and steady noise and short noise bursts triggered neither (`0/2`, `0/3`). The earlier `0.59 s` figure (entry above) used the slow pacing; it is not a matched comparison, so the size of the pacing effect on it is not known. All settings are adjustable through `LIVE_VAD_START_SECS`, `LIVE_VAD_CONFIDENCE` and `LIVE_VAD_MIN_VOLUME`, which the server validates at startup and refuses to start on a non-numeric, non-finite or out-of-range value.

**Digit endpointing at real-time pacing** (same 12-digit reading as above): one reply event and none early in `10/10` calls at every pause (`0.3`, `0.5`, `0.7`, `1.0 s`) with both the old and the new default, `0/80` premature. For comparison: the a0022 run logged above had `1/40` premature (at `1.0 s`), and a separate unlogged rerun on develop `38d87fe` with the old pacing had `4/10` premature at `1.0 s` (`6/10` clean). The slow pacing stretched that pause to about `1.55 s`, which is consistent with the earlier misses, but the runs are not matched, so this does not prove pacing was the only cause. A reply event does not show the digits were transcribed correctly. The reply still arrives about `4.8 to 5 s` after the last digit.

## Tagalog spoken-digit prompt hint and dialog cancel wording (c0048)

> **Scope label:** Every speech number in this section is **synthetic-only (`edge-tts` voices); real-voice T7 pending**.
> **GPU state:** Measured on Windows (RTX 4060, `faster-whisper` `large-v3-turbo`, CUDA float16, `--language tl`, `voicebot.__file__ = <repo>/src\voicebot\__init__.py`) on 2026-12-17 20:34–20:37 Manila time with **nothing else running on the GPU**. No per-row transcripts are logged.

**What shipped (hint only):**
1. **Balanced bilingual digit prompt (`src/voicebot/speech/stt.py`):** Added English (`zero..nine`) and Tagalog (`isa..siyam`) digit words to the shared `PROMPT` (CUDA `faster-whisper` and Apple Silicon `mlx-whisper`).
2. **Fuzzy normalization rules dropped:** All fuzzy normalization rules (`FUZZY_TL_DIGITS`, `_fuzzy_allowed()`) were removed because review found privacy regressions (extending 8-digit credentials into vaulted 9-digit references and mutating prose/amounts/references). `src/voicebot/normalize.py` is unchanged from `38d87fe`.
3. **Unclear & dialog cancel wording (`src/voicebot/orchestrator.py`):** Refined `T["unclear"]` and changed `T["block_cancel"]` Taglish from `"hindi ko muna iba-block"` to `"hindi ko na iba-block"` without loosening `evals/dialog_checks.py`.

### Prompt-only results on the 360 `c0045` clips (before -> after; synthetic-only, real-voice T7 pending)

| Bucket | n (`id_n`) | `id_digit_exact` | WER | CER | `intent_exact` | STT P50 / P95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `ALL` | 360 (153) | `0.814` -> **`0.864`** | `0.127` -> **`0.113`** | `0.064` -> **`0.045`** | `0.856` -> **`0.858`** | `308/399` -> `313/442` |
| `lang=tl` | 135 (48) | `0.688` -> **`0.792`** | `0.120` -> **`0.096`** | `0.060` -> **`0.027`** | `0.837` -> **`0.852`** | `312/402` -> `325/451` |
| `lang=mixed` | 150 (63) | `0.873` -> **`0.937`** | `0.164` -> **`0.149`** | `0.083` -> **`0.060`** | `0.860` -> `0.853` | `308/405` -> `312/458` |
| `lang=en` | 75 (42) | `0.869` -> `0.837` | `0.059` -> `0.068` | `0.034` -> `0.050` | `0.880` -> `0.880` | `292/365` -> `293/354` |
| `channel=clean` | 120 (51) | `0.817` -> **`0.905`** | `0.119` -> **`0.101`** | `0.063` -> **`0.036`** | `0.867` -> `0.867` | `310/399` -> `314/447` |
| `channel=noise_10db` | 120 (51) | `0.807` -> `0.801` | `0.149` -> **`0.140`** | `0.074` -> **`0.064`** | `0.850` -> `0.842` | `307/395` -> `313/430` |
| `channel=phone` | 120 (51) | `0.817` -> **`0.886`** | `0.113` -> **`0.099`** | `0.055` -> **`0.036`** | `0.850` -> **`0.867`** | `307/401` -> `311/451` |

- **Observed English regression on the 360-clip set:** `lang=en` `id_digit_exact` dropped from `0.869` to `0.837` (`WER` `0.059` -> `0.068`, `CER` `0.034` -> `0.050`; concentrated in `lang=en|channel=noise_10db` at `0.774`, while `clean` and `phone` stayed `0.869`). This is recorded as an observed regression alongside the `+0.104` Tagalog and `+0.064` mixed gains.

### Separate 60-clip synthetic check (before -> after; synthetic-only, real-voice T7 pending)

*Separate synthetic check: `20` templates x `3` channels (`clean`, `noise_10db`, `phone`), one seed (`991217`), `45` identifier rows (`21` Tagalog, `12` mixed, `12` English), using `en-SG-LunaNeural`/`en-SG-WayneNeural` + `fil-PH` voices; conditional on no tuning, limited precision due to small sample size.*

| Bucket | n (`id_n`) | `id_digit_exact` | WER | CER | `intent_exact` | STT P50 / P95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `ALL` | 60 (45) | `0.333` -> **`0.622`** | `0.199` -> **`0.153`** | `0.110` -> **`0.074`** | `0.667` -> **`0.700`** | `298/346` -> `304/406` |
| `lang=tl` | 24 (21) | `0.095` -> **`0.571`** | `0.244` -> **`0.190`** | `0.158` -> **`0.078`** | `0.500` -> `0.500` | `306/399` -> `329/415` |
| `lang=mixed` | 18 (12) | `0.417` -> **`0.583`** | `0.272` -> **`0.211`** | `0.139` -> **`0.129`** | `0.722` -> **`0.833`** | `298/340` -> `300/364` |
| `lang=en` | 18 (12) | `0.667` -> **`0.750`** | `0.053` -> **`0.035`** | `0.016` -> **`0.013`** | `0.833` -> `0.833` | `277/305` -> `289/313` |
| `channel=clean` | 20 (15) | `0.333` -> **`0.667`** | `0.182` -> **`0.133`** | `0.110` -> **`0.046`** | `0.650` -> **`0.700`** | `299/613` -> `310/576` |
| `channel=noise_10db` | 20 (15) | `0.267` -> **`0.667`** | `0.217` -> **`0.158`** | `0.108` -> **`0.086`** | `0.650` -> **`0.700`** | `300/335` -> `301/396` |
| `channel=phone` | 20 (15) | `0.400` -> **`0.533`** | `0.197` -> **`0.167`** | `0.110` -> **`0.090`** | `0.700` -> `0.700` | `294/338` -> `298/404` |

### Dialog metrics after `block_cancel` fix (`python -m evals.run_dialog_eval`, synthetic scripts)

- **Tasks:** **`20 / 20` (`1.000`)** (up from `18 / 20`)
- **Turn actions:** **`45 / 45` (`1.000`)** (up from `43 / 45`)
- **Fraud overrides:** **`5 / 5` (`1.000`)**
- Flipped `mt002` and `mt003` out of `XFAIL` in `tests/test_multiturn.py` (`XFAIL` now empty).

## 2026-12-18 a0025: live-demo routing fixes (refine material, two text-logged live sessions)

*Source: two live calls on the demo page, 51 turns, logged as text by the owner in a local, uncommitted samples file. These calls are refine material, so tuning on them is allowed. T7 Forms A and B were not used.*

- **Speech recognition was not the cause.** Every non-empty heard line matched what was said. All wrong replies came from routing.
- **Live-model replay of both sessions** (the 43 turns with known text, synthetic numbers), before -> after:
  - greetings and language requests ended the call: `5` -> `0`;
  - false fraud cases (confusion, insults, a question about the fraud team): `3` -> `0`;
  - case or ticket questions sent to a transfer lookup, the balance or a goodbye: `8` -> `0`;
  - deposit questions answered with the balance or the cash-out passage: `4` -> `0`. The bot now offers to log a case, because the KB has no cash-in facts yet.
- **Still open:** cash-in, fraud contact, callback times and card products need KB facts from the owner. Projected-balance questions ("how much can I withdraw") are not computed. "I want to cancel my subscription", said while a hand-off offer is open, is taken as declining the offer.
- **Dialog eval** (`python -m evals.run_dialog_eval`): tasks `20 / 20`, turn actions `45 / 45`, fraud overrides `5 / 5`, unchanged.
- **Tests:** 680 passed, 13 xfailed. Ruff clean. Review round 1 added tests for cancel or refusal combined with repeat or complaint, fraud-team impersonation, incident words before "at gmail", spoken local parts, the no-answer marker and ambiguous case numbers. Round 2 added uncued and mixed-syntax addresses, receipt reports and impersonation advice that must not open fraud cases, and unsupported case-number lengths. Round 3 added aliases that start with a banking word, possessive prevention advice, and fake-agent advice, all asserting no case of any kind.

## 2026-12-18 a0028: Session 3 fixes (refine material, one text-logged live session)

*Source: live Session 3, 5 turns, in the owner's local samples file. Refine material; T7 Forms A and B were not used.*

- **F1, a follow-up question about an open case got the InstaPay timing.** With a case open on the call, a bare timing or result question (nothing left once timing, result, filler and function words are set aside) ("Gano ka kaya katagal bago ko malaman ang resulta?") now goes to the case answer by rule. Turn 3 went from a model call (`785 ms` core) to `0.5 ms`. A named topic (InstaPay, PESONet, cash-in, withdraw, fees, cards, balance) keeps its own route.
- **F2, case status had no timeframe.** The status reply now gives the callback time for the case kind, a fictional demo value the owner approved: fraud cases twenty-four hours, live-agent cases two business days. The same values are one short line in `data/kb/security*.md`, kept short so it does not outrank transfer passages.
- **F3, "Ah, okay, salamat!" got the English goodbye.** Fillers no longer decide the language, Tagalog decider words do ("salamat", "po", "paano", "gaano" and others), and a short turn with neither keeps the call's language. An explicit language request now holds until the caller asks for another one.
- **Session 3 replay (rules, then with the MacBook model), core ms:** T1 `~5`, T2 `0.2-0.3`, T3 `785 -> 0.5`, T4 `1.3`, T5 `0.3-0.4`. All five replies now match Expected.
- **Earlier 43 live lines:** identical routes. Four Session 1 replies after "Can we speak in English?" now stay English, as decided.
- **Dialog eval:** tasks `20 / 20`, turn actions `45 / 45`, fraud overrides `5 / 5`, unchanged.
- **Tests:** 796 passed, 13 xfailed. Ruff clean. Review round 4 added: an unrelated complaint before a language request ("I can't hear you English please"), with or without a comma, is not a rejection. Review round 3 added: "I can't speak English, Tagalog please" and unpunctuated corrections pick the requested language, from a fresh or a locked call. Review round 2 added: a named case's timing uses that case and its own timeframe, an unknown case is not found, status plus timing for two cases answers both, a rejected language is skipped, a rail fee question answers from that rail, and the callback times are separate KB lines. Review round 1 added: policy questions with their own subject (hold, lock, verification, refund) never become case questions; naming InstaPay or PESONet keeps the hold and limit passages; a case follow-up replaces a pending block or reference question; a fraud report drops queued requests; two named cases, or why plus timing, get separate answers; a language label with no language keeps the lock.

## 2026-12-18 a0030: refine_v2 gaps (synthetic refine set, not held out)

Ran the 300 refine_v2 rows through `turn()` with each row's context set up (case open, pending block, English lock). Rules only, no model.

| Category (30 rows each) | Before | After |
|---|---:|---:|
| Case follow-ups | 6 | 27 |
| Named-case timing | 27 | 30 |
| Greeting plus request | 29 | 30 |
| Mixed banking requests | 23 | 25 |
| Never-mind and cancel | 1 | 15 (the other 15 cancel a pending block correctly; the probe counts no route for them) |
| Complaints, language requests, cash-in, closings, topic timing | unchanged | unchanged |

Fixed: a status question about an open case ("How many hours for fraud case 1001?", "How soon will an agent call about ticket 1001?") no longer opens a second case; a lost card ("nawala ko yung debit card ko", "I lost my debit card", "pa-lock ng card") starts the block; bare callback and status follow-ups with a case open go to the case; more never-mind phrasings ("Scratch that", "Balewala na lang po yun").

Review round 1 added: a status cue never exempts a turn with deception, payment or taking words, and the exemption needs a question; a lost card must be the object of the loss, and hypothetical or denied losses do not arm a block; "Have an agent call me" stays a request; "Wait lang" is a pause, not a follow-up. Review round 2 replaced the status rule with an allowlist shared by agent and fraud-team questions: a timing word with a callback verb or a case number, or "status of case 1001"; any demand for money, deception, taking or request phrasing rules it out, and a recognised fraud-team status question always routes to the open case. Review round 3: with a fraud case and a hand-off both open, the team named picks its own case (and a team with no case of its kind gets no other case); "arrange" or "schedule an agent callback" is a request. Review round 4: "schedule" counts as a request only as a verb with its object ("schedule an agent callback"); "on the schedule" stays a status question. Review round 5: a recipient may come before the object ("schedule me an agent callback"). Checks: 953 passed, 13 xfailed; Ruff clean. Dialog eval: tasks 20/20, actions 45/45, fraud overrides 5/5. The 43 live-session lines keep identical routes. Held-out sets not used.

## 2026-12-18 UAT script (app v0.1.0.12, #51)

`python -m evals.uat verify`, rules only, on fresh sessions: `56` scenarios, `45` automatic. Every turn, setup lines included, is checked for a reply that asks for a secret, a caller number leaking past its last four digits (as digits, groups or spoken digits, in the reply, the redacted line or the trace), and any write or state change the step did not declare.

| Result | Count |
|---|---:|
| Pass | 40 |
| Known product gap (fails exactly as recorded) | 5 |
| Unexpected failure | 0 |

Known gaps:
- An offered OTP is masked and never repeated, but gets the generic reply instead of a warning.
- "Paano makaiwas sa phishing?" gets the PESONet cut-off passage.
- The verified wallet limit gets the basic wallet limit.
- A daily-limit question quotes the basic balance limit.
- Cebuano is not recognised.

The dialog eval on the same build is unchanged: tasks `20/20`, actions `45/45`, fraud overrides `5/5`. Held-out sets were not used.

## 2026-12-18 v1.0.0.0 release check (#53, #54)

The five UAT gaps are fixed:
- an offered OTP, PIN or MPIN gets the security warning;
- scam-prevention questions are answered from the security guide;
- the verified wallet limit is answered correctly;
- limits the guides do not cover get the honest live-agent offer;
- unsupported languages are recognised.

Results:
- `python -m evals.uat verify`: `45` automatic, `45` pass, `0` failed, `0` known gaps.
- Dialog eval: tasks `20/20`, actions `45/45`, fraud overrides `5/5`.
- refine_v2 language rows: `25/30` to `30/30`.
- Tests: 1133 passed, 13 xfailed.

Held-out sets were not used.
