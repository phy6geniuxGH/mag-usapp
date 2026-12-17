# Proposal outline (to write on Dec 17)

Audience: the interviewer, then the Director of Conversational AI. Lead with the recommendation and the demo link; keep each section short.

1. **Summary (half a page).** What was built, the live link, three headline numbers (WER per bucket, PII leak rate, voice-to-voice P95), and the one main finding (rules vs held-out gap).
2. **What kind of system.** A cascaded voice agent for a Philippine e-wallet: Taglish callers, account actions, policy questions, scam reports. Why cascaded (VB-01).
3. **Pipeline.** The architecture diagram; one turn traced end to end with real timings.
4. **Tech stack.** Pipecat, Silero VAD, faster-whisper / mlx-whisper, Ollama with a Filipino-tuned Gemma model, hybrid retrieval, Edge Filipino voices, FastAPI, Cloudflare Tunnel. Two hosts (CUDA and Apple Silicon) and why.
5. **Handling the interview topics.**
   - WER: definition, normalization first, per-bucket results, entity accuracy on digits.
   - Multiple queries in one utterance: splitting method, results, failure cases.
   - Processing the LLM output for the customer: voice response policy, grounding, safety check.
   - PII in real time: normalize, redact, vault, what each component can see; leak-rate results.
6. **Data needed.** Production: consented call recordings with transcripts, intent taxonomy, KB documents with versions, tool APIs, escalation outcomes. For this MVP: synthetic text and voice, plus a small consented held-out set.
7. **Synthetic data generation.** Text (templates, then LLM paraphrase with label checks, fake PH PII) and voice (multiple voices and rates, noise, 8 kHz phone channel). Limits: synthetic speech is easier; how the held-out set controls for that.
8. **Metrics.** STT (WER, CER, entity accuracy), understanding (intent exact match, query count), safety (PII leak, scam precedence, credential-request block), outcome (task success, containment, re-ask rate), latency (P50/P95 per stage), turn-taking (cut-offs, false barge-ins), TTS (blind listening).
9. **Latency.** Budget vs measured per host; what streaming changes; the next three levers.
10. **Results and what I would do next.** Honest table; roadmap to production (telephony via SIP, NER-based PII, fine-tuned Taglish STT, online evals, human hand-off integration); product roadmap from the IDEA.md scope boundary (LLM-driven multi-agent orchestration with a refund agent, SQLite records, speech analytics, NiceGUI web and desktop app, more hosts, cloud LLM fallback).
11. **Questions for the team.** Which channels (app voice, phone, both); current STT vendor and Taglish WER; how containment and resolution are measured; PII and data-residency rules for audio; where analytics run.

Appendix: repo map, how to run, eval reports.
