# Learning path: build it from scratch, one layer at a time

Each step is small, runnable, and adds one idea. Read the file, run the command, then do the exercise.

| Step | Idea | Read | Run | Exercise |
|---|---|---|---|---|
| 1 | Text normalization for speech | `normalize.py` | `pytest -q tests/test_core.py -k digits` | Add "triple" handling tests and Ilocano digit words |
| 2 | PII redaction with a vault | `pii.py` | `python -m voicebot.cli --no-llm --trace` | Add a PH landline pattern and a test |
| 3 | Multi-query splitting | `nlu.py` | eval on `data/heldout_handwritten.jsonl` | Explain each failure: split error or label error? |
| 4 | Orchestration and confirmations | `orchestrator.py`, `tools.py` | CLI: block a card, then say "opo" | Add a "cancel transfer" intent that needs confirmation |
| 5 | Grounded answers | `kb.py`, `llm.py` | `ollama serve`, then the CLI without `--no-llm` | Add a doc and check that answers cite its version in the trace |
| 6 | Voice response policy | `respond.py` | `pytest -q -k speech` | Read dates aloud ("December 18") |
| 7 | Synthetic text | `synth/text_gen.py` | generate 600 and evaluate | Add a new intent with templates in three languages |
| 8 | Audio basics | `speech/audio.py` | phone channel on one clip, listen before and after | Plot the spectrum before and after `telephone()` |
| 9 | STT and WER | `speech/stt.py`, `evals/wer.py` | `evals/run_stt_eval.py` | Compare `language=tl` and `auto` per bucket |
| 10 | TTS | `speech/tts.py` | synthesize one reply in both voices | Blind-listen to 10 replies; score 1 to 5 |
| 11 | Push-to-talk app | `web/server.py`, `index.html` | `uvicorn ...` and talk | Show per-stage timings in the page |
| 12 | Streaming and barge-in | Pipecat docs, then T1 | the Pipecat pipeline | Measure time from caller speech to TTS stop |

Physics connections: Nyquist and the 8 kHz phone band (step 8); signal-to-noise ratio in dB (step 8); measurement uncertainty and bootstrap intervals on WER differences (step 9); queueing and Little's Law for concurrent sessions (deploy).
