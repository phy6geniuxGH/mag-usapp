# Plan and task board (deadline Dec 18, 2026)

Deliverables: (1) a working MVP on GitHub with a live web link, (2) a proposal (architecture, diagrams, data plan, metrics, results), (3) a 3 to 5 minute demo video. Time: about 3 h on weekdays, 6 h on Sat and Sun.

## Progress (updated 2026-12-16)

| Item | Branch | Status |
|---|---|---|
| Step 1 test harness | `feature/fsdc-a0001-test_harness` | merged (v0.0.1.1) |
| PRI0 #2 fraud first | `feature/fsdc-a0002-fraud_first` | merged (v0.0.1.2) |
| CI tests on every PR | `feature/fsdc-a0014-ci_tests` | merged |
| PRI0 #4 PII coverage and vault | `feature/fsdc-a0003-pii_vault` | in review (v0.0.1.3) |
| PRI0 #3, #5, #1, #7, #6 | `a0004` to `a0008` | next, in that order |
| T1 Pipecat with push-to-talk as a forced end-of-turn signal (D13) | `feature/fsdc-a0010-t1_pipecat` | after Steps 2 and 3; push-to-talk page stays as the fallback |
## Day plan

| Day | Goal | Done when |
|---|---|---|
| Thu Dec 11 | Text core, synthetic text, text eval, speech adapters, push-to-talk web demo | `pytest` green, eval log v0, v1 and held-out v1 written (done) |
| Fri Dec 12 | Run speech on both hosts: STT + TTS through the push-to-talk page | A spoken Taglish turn works on the 4060 box and the Mac; timings recorded |
| Sat Dec 13 | Pipecat streaming pipeline with barge-in (T1) and LLM classifier eval (T2) | Talking over the bot stops it; held-out v1 scored with `--llm` |
| Sun Dec 14 | Synthetic voice set (T3), STT eval per bucket (T4), paraphrase generator (T5) | WER table by language, channel and digits; entity accuracy |
| Mon Dec 15 | Latency instrumentation (T6); held-out v2 recordings (T7) moved to the end, see Remaining order | P50/P95 per stage on both hosts |
| Tue Dec 16 | Deploy through Cloudflare Tunnel (T8), testers, feedback form | 3 to 5 people complete scripted tasks; task success logged |
| Wed Dec 17 | Proposal, diagrams, README results; demo video (T9) moved to the end, see Remaining order | Proposal reviewed by the language reviewer and the reviewer |
| Thu Dec 18 | Buffer, final checks, send | Email sent with repo link, live link, proposal and video |

## Remaining order (updated 2026-12-18)

Items that need my own time go last, so they run on the final build. My open items are tracked in a local owner checklist.

1. Done: faster barge-in (#41), Tagalog spoken digits and the mt002/mt003 reply marker (#42), recording scripts (#43).
2. Live-demo routing fixes (`feature/fsdc-a0025-live_demo_fixes`): greetings, language switch, repeat, complaints, case questions, cash-in, an honest no-answer offer and spoken email redaction. Found in two text-logged live calls; review, merge, retest on the live link.
3. KB facts I still owe: cash-in channels and fees, fraud team contact, callback times, card products, subscriptions and case statuses (see the checklist).
4. LLM gateway (`feature/fsdc-a0026-llm_gateway`): several Ollama hosts (RTX 4060, MacBook, Mac mini) with failover or round robin (`docs/LLM_GATEWAY.md`). Then, optionally, a larger model on a Mac, compared against the current model on the same live-call lines.
5. Last: T7 recordings (refine set, Form A and Form B, from recording scripts kept private because Forms A and B are for scoring only), then score them.
6. Last: demo video (T9), recorded on the final build after the T7 numbers are in.

## Tasks (one Orca worktree each)

### T1 `feat/pipeline-pipecat`: streaming pipeline with barge-in (The builder)
- Pipecat pipeline: transport input, Silero VAD, STT service, a custom processor that calls `voicebot.orchestrator.turn` on each final transcript, TTS service, transport output.
- STT: wrap `voicebot.speech.stt.transcribe` (or use Pipecat's Whisper or MLX Whisper service if it supports `initial_prompt` and `language`).
- TTS: stream Edge audio; start speaking on the first sentence.
- Interruptions on: when the caller speaks, stop TTS and drop unspoken text from history.
- Transport: Pipecat's FastAPI WebSocket transport, Pipecat pinned at 1.18.0 (D13a, replaces the small WebRTC transport: it works through an HTTPS tunnel with no TURN server). Push-to-talk inside the call is the forced end-of-turn signal (D13).
- Acceptance: a two-intent Taglish request works end to end on both hosts; barge-in stops playback in under 300 ms; per-stage timestamps are logged.

### T2 `eval/llm-classifier`: is the LLM a better intent labeler? (The reviewer)
- Add `--classifier {rules,llm,hybrid}` to `evals/run_text_eval.py` (hybrid: rules for scam and agent requests, LLM for the rest).
- Score on synthetic and held-out v1, on both hosts; log latency per classification.
- Acceptance: a table in `docs/EVAL_LOG.md`; recommendation for VB-05.

### T3 `feat/synth-voice`: synthetic voice set (The builder)
- Run `synth/voice_gen.py` for 150 utterances x 3 channels; add a babble-noise option and a speaking-rate sweep.
- Acceptance: manifest and audio on both hosts (audio is git-ignored).

### T4 `eval/stt`: STT eval per bucket (The reviewer)
- Run `evals/run_stt_eval.py` with faster-whisper and mlx-whisper, `language=tl` vs `auto`.
- Acceptance: WER, CER, entity accuracy and STT P50/P95 by language, channel and digits; paired bootstrap interval for tl vs auto.

### T5 `feat/synth-paraphrase`: less template-shaped synthetic text (The language reviewer)
- Add `--paraphrase` to `synth/text_gen.py`: the LLM rewrites each utterance in natural Taglish; keep it only if the rules or a checker confirm the labels and every PII value is still present.
- Acceptance: diversity stats (distinct n-grams) before and after; text eval on the new set.

### T6 `feat/latency`: timing across the whole turn (The builder)
- Timestamps: end of speech, STT final, core done, LLM first token, TTS first byte, first audio played in the browser.
- Acceptance: P50/P95 table per stage for both hosts in `docs/EVAL_LOG.md`.

### T7 held-out v2 (Francis)
- 30 to 50 utterances from other people, read from cards with fake details, with written consent; store under `data/real/` (git-ignored); transcribe by hand.

### T8 `feat/deploy`: public demo (The builder)
- Cloudflare Tunnel to the 4060 box; HTTPS for microphone access; rate limit; session time-out; delete audio after each turn.
- Acceptance: link works on a phone on mobile data.

### T9 `docs/proposal`: proposal and demo video (drafted and reviewed)
- Follow `docs/PROPOSAL_OUTLINE.md`.

### T10 `feat/acoustics`: physics-informed acoustic quality layer (STRETCH, only after the MVP is complete)
Start only when T1 to T9 and the PRI0 fixes in the Day 1 review merge log (`docs/reviews/claude_261212_merge-log.md`, local only, not in the public repo) are done and the demo works end to end. If there is no time before Dec 18, it moves to the post-demo roadmap and is described in the proposal as next work.
- `src/voicebot/speech/acoustics.py` (numpy and scipy only): per-utterance estimated SNR (signal-to-noise ratio), detected bandwidth (narrowband 8 kHz vs wideband), clipping rate, speech rate, pause map, F0 (pitch) contour.
- STT eval: attach the acoustic measures to each clip; report WER against SNR and against detected bandwidth, with bootstrap intervals.
- One control change: pause-aware end-of-turn detection while digits are being read; report the cut-off rate before and after.
- Web demo: show the spectrogram and quality readings per turn.
- Out of scope: denoising before STT (test later, per bucket), emotion or stress detection, speaker identification or voiceprints (biometric data).
- Acceptance: WER-vs-SNR chart and the cut-off comparison in `docs/EVAL_LOG.md`; no acoustic feature stored that could identify a speaker.

## Post-MVP backlog (after v0.1.0.0)

Items deferred by Francis; not built before the Dec 18 demo.

| Item | What it does | Acceptance | Decision |
|---|---|---|---|
| Two-strike escalation | A session counter rises on each turn the bot cannot understand or answer, and resets on a successful turn. On the second consecutive miss, the bot opens a handoff case and says so honestly ("I created case N; an agent will follow up"), with no claim of a live transfer. Builds on PRI1 #12 (honest hand-off wording). | Restore turn 2 of multi-turn scenario mt010 (expects `open_case:handoff` and honest case wording) and make it pass. | S11 |

## Risks

| Risk | Plan |
|---|---|
| Pipecat API changes or setup trouble | The push-to-talk demo already works with the same core; ship that and describe streaming as next step |
| Whisper language confusion on Taglish | Report per bucket; try `language=tl` vs `auto`; normalization and prompt |
| Small local LLM gives weak Taglish answers | Extractive KB fallback already exists; compare a larger model on the Mac |
| Edge TTS unavailable | `TTS_BACKEND=mms` local fallback |
| Synthetic speech is easier than real speech | Held-out v2 with real voices; report both |
