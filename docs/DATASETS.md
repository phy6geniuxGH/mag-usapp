# External Speech Dataset Cards (Tagalog / Filipino)

> **Purpose:** Reference cards for public Filipino/Tagalog speech corpora evaluated for Mag-usapp (**CurieMeowPay** voicebot) speech-recognition benchmarking.
> **Download policy:** **No dataset files have been downloaded or committed.** Any approved downloads go exclusively into git-ignored `data/external/`.
> **Provenance rule:** Every figure below is explicitly marked **verified** (with public source URL and check date `2026-12-18`) or **unverified** (where public listings omit the exact split figure or byte size).

---

## 1. FLEURS (Google, Filipino `fil_ph`)

| Field | Details |
|---|---|
| **Publisher** | Google Research (`google/fleurs` on Hugging Face) (`verified`, https://huggingface.co/datasets/google/fleurs, 2026-12-18) |
| **License** | Creative Commons Attribution 4.0 International (`CC-BY-4.0`) (`verified`, https://huggingface.co/datasets/google/fleurs, 2026-12-18) |
| **Hours & Speakers (Filipino)** | Roughly `10 to 12 hours` of supervised speech per language configuration (`verified`, https://huggingface.co/datasets/google/fleurs, 2026-12-18), with `~400 to 450` utterances in the test/validation splits (`verified`, 2026-12-18). Distinct speakers separate train from dev/test (`verified`, 2026-12-18); exact unique speaker count for `fil_ph` is `unverified`. |
| **Speaking Style** | Read speech from translated Wikipedia sentences; formal Filipino with minimal conversational Taglish code-switching (`verified`, 2026-12-18). |
| **Audio Format** | `16 kHz`, `16-bit` PCM mono WAV packaged in split tarballs (`train.tar.gz`, `dev.tar.gz`, `test.tar.gz`) and Hugging Face Parquet metadata (`verified`, https://huggingface.co/datasets/google/fleurs, 2026-12-18). All splits combined total `~2.65 GB` (`verified`, 2026-12-18). |
| **Access** | Free direct download via Hugging Face Hub or `datasets.load_dataset("google/fleurs", "fil_ph", split="test")`; no approval request required (`verified`, 2026-12-18). |
| **Usage Restrictions** | Commercial and non-commercial use permitted; requires attribution (`CC-BY-4.0`) (`verified`, 2026-12-18). |
| **Fit: WER Testing** | **Strong.** Clean, standard `16 kHz` multi-speaker Filipino benchmark that directly matches our Whisper input format and lets us compare against published FLEURS baselines. |
| **Fit: Taglish Banking** | **Low.** Wikipedia prose lacks e-wallet vocabulary (`InstaPay`, `PESONet`, `OTP`, `i-block`) and spoken digit sequences. |
| **Does Not Help With** | Spontaneous Taglish code-switching, noisy 8 kHz phone lines, barge-in turn-taking, or spoken card/phone/reference numbers. |

---

## 2. Mozilla Common Voice (Tagalog `tl`)

| Field | Details |
|---|---|
| **Publisher** | Mozilla Foundation, distributed via Mozilla Data Collective (MDC) (`verified`, https://mozilladatacollective.com, 2026-12-18) |
| **License** | Creative Commons Zero `CC0 1.0 Universal` (Public Domain Dedication) (`verified`, https://mozilladatacollective.com, 2026-12-18) |
| **Hours & Speakers (Tagalog)** | Exact current validated hours and unique speaker count for Tagalog (`tl`) are `unverified` here because totals change with each periodic MDC release (versions `23.0` to `27.0+`, `verified`, 2026-12-18); inspect the live `tl` bundle metadata on MDC before downloading. |
| **Speaking Style** | Crowdsourced read sentences across varied microphones and environments; primarily single-sentence read Tagalog with limited natural code-switching (`verified`, 2026-12-18). |
| **Audio Format** | Compressed `MP3` audio clips paired with tab-separated metadata (`validated.tsv`, `train.tsv`, `dev.tsv`, `test.tsv`) containing sentence text, client IDs, and vote counts (`verified`, https://mozilladatacollective.com, 2026-12-18). Exact `tl` archive size is `unverified`. |
| **Access** | Free download via the Mozilla Data Collective web portal or MDC API/SDK (requires free sign-in/API token for bundle download) (`verified`, https://mozilladatacollective.com, 2026-12-18). |
| **Usage Restrictions** | None under `CC0 1.0` (commercial use, modification, and redistribution permitted without restriction); standard Common Voice privacy rule advises against attempting to identify speakers (`verified`, 2026-12-18). |
| **Fit: WER Testing** | **Strong.** Broad speaker, gender, age, and microphone diversity makes it a practical commercial-safe complement to FLEURS. |
| **Fit: Taglish Banking** | **Low.** General-domain read sentences do not cover Philippine digital-banking workflows, multi-intent turns, or spoken account digits. |
| **Does Not Help With** | Real-time phone-call acoustics, conversational Taglish code-switching, banking domain jargon, or spoken digit entity accuracy. |

---

## 3. UP DSP Philippine Languages Database (`UP-DSP-PLD`)

| Field | Details |
|---|---|
| **Publisher** | University of the Philippines Diliman, Electrical and Electronics Engineering Institute, Digital Signal Processing Laboratory (`verified`, https://mozilladatacollective.com and https://aclanthology.org, 2026-12-18) |
| **License** | Creative Commons Attribution-NonCommercial 4.0 International (`CC-BY-NC-4.0`) (`verified`, https://mozilladatacollective.com, 2026-12-18) |
| **Hours & Speakers** | Over `454 hours` total across `10` Philippine languages/dialects (Filipino, English, Cebuano, Kapampangan, Hiligaynon, Ilokano, Bikolano, Waray, Tausug, plus regional varieties) (`verified`, https://mozilladatacollective.com, 2026-12-18). Exact Tagalog/Filipino-only hours and unique speaker count are `unverified`. |
| **Speaking Style** | Multi-domain read and spontaneous everyday speech (news, medical, education, tourism, and conversational segments) (`verified`, https://mozilladatacollective.com, 2026-12-18). |
| **Audio Format** | Exact file container, sample rate, and archive byte size on the current release are `unverified`. |
| **Access** | Research access via Mozilla Data Collective / UP DSP terms acceptance; redistribution or third-party sharing requires prior written consent (`verified`, https://mozilladatacollective.com, 2026-12-18). |
| **Usage Restrictions** | Strictly **non-commercial research only** (`CC-BY-NC-4.0`); no redistribution without written consent; no speaker identification or re-identification (`verified`, 2026-12-18). |
| **Fit: WER Testing** | **High (research only).** Largest Philippine-accented corpus with spontaneous everyday speech, very useful for offline research WER checks. |
| **Fit: Taglish Banking** | **Low to Moderate.** Captures authentic Philippine accents and some spontaneous speech, but lacks e-wallet/banking transactions and spoken PII/digit flows. |
| **Does Not Help With** | Commercial or production model fine-tuning (non-commercial license), regulated banking vocabulary, or multi-turn banking dialog evaluation. |

---

## 4. ASR-SFDuSC on MagicHub

| Field | Details |
|---|---|
| **Publisher** | Magic Data Technology on MagicHub (`ASR-SFDuSC: A Scripted Filipino Daily-use Speech Corpus`) (`verified`, https://magichub.com, 2026-12-18) |
| **License** | Creative Commons Attribution-NonCommercial-NoDerivatives 4.0 International (`CC-BY-NC-ND-4.0`) (`verified`, https://magichub.com, 2026-12-18) |
| **Hours & Speakers (Filipino)** | `4.58 hours` (`~4,073` utterances) from `10` speakers (`tl-PH`) (`verified`, https://magichub.com, 2026-12-18). |
| **Speaking Style** | Scripted daily-use Filipino monologue recorded on mobile devices indoors; minimal natural code-switching (`verified`, https://magichub.com, 2026-12-18). |
| **Audio Format** | `16 kHz`, `16-bit` mono WAV (PCM) with UTF-8 TXT transcripts (`verified`, https://magichub.com, 2026-12-18). Exact compressed archive size is `unverified` (estimated `~0.5 GB` uncompressed from `4.58 h` of 16 kHz 16-bit mono PCM). |
| **Access** | Free download after creating a MagicHub account and accepting the open-source license agreement (`verified`, https://magichub.com, 2026-12-18). |
| **Usage Restrictions** | **Non-commercial and no-derivatives** (`CC-BY-NC-ND-4.0`): research and educational use only, no commercial use, no derivative redistribution (`verified`, 2026-12-18). |
| **Fit: WER Testing** | **Moderate (small secondary check).** Useful mobile-mic `16 kHz` WAV check, but only `10` speakers limits statistical generalization. |
| **Fit: Taglish Banking** | **Low.** Scripted everyday sentences without banking terms, multi-intent utterances, or spoken card/reference digits. |
| **Does Not Help With** | Speaker diversity (only `10` speakers), commercial fine-tuning (`NC-ND`), noisy street/8 kHz phone channels, or Taglish banking phrases. |

---

## Recommendation: What to Download First into `data/external/`

None of these public datasets replace our consented real-voice **T7** banking recordings for Taglish banking terms and spoken digits. For independent, multi-speaker Filipino **WER sanity checks**, request and download **two** commercial-safe corpora first (into git-ignored `data/external/`):

1. **First choice: FLEURS `fil_ph` test split (`CC-BY-4.0`)**
   - **Why first:** Zero sign-up friction, commercial-safe license, native `16 kHz` mono WAV matching `faster-whisper` / `mlx-whisper`, and an established public Filipino WER reference point.
   - **Exact files to approve:** `data/fil_ph/audio/test.tar.gz` and `data/fil_ph/test.tsv` from `https://huggingface.co/datasets/google/fleurs` (estimated `~150 to 300 MB` `unverified` subset of the `~2.65 GB` `verified` all-splits directory; `~400 to 450` test utterances).
2. **Second choice: Mozilla Common Voice Tagalog `tl` test split (`CC0 1.0`)**
   - **Why second:** Public-domain license with broader speaker and microphone diversity than FLEURS or ASR-SFDuSC.
   - **Exact files to approve:** Latest Tagalog (`tl`) release bundle (`cv-corpus-*-tl.tar.gz`, using `test.tsv` and corresponding `clips/*.mp3`) from `https://mozilladatacollective.com` (exact archive size `unverified` until the current MDC release is selected; typically `~50 to 500 MB` depending on validated hours).
3. **Hold for optional research-only later:** `UP-DSP-PLD` (`CC-BY-NC-4.0`, huge spontaneous Philippine coverage but non-commercial) and `ASR-SFDuSC` (`CC-BY-NC-ND-4.0`, only `10` speakers and non-commercial/no-derivatives).
