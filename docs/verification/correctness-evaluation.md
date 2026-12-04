# Held-out correctness evaluation

**Phase 6 passed December 4, 2026.** Application revision `828da6d`. The cumulative suite passed **63 tests with zero failures, errors or skips**. Environment was Windows 11 build 26300, CPython 3.12.0 x64, SQLite 3.42.0 and Intel Core i5-1240P. Automated browser checks ran in Chrome 158.0.8127.108 and the walkthrough used Headless Chrome 156. The CPU recording run used faster-whisper 1.2.1, CTranslate2 4.9.1, and int8 Whisper Tiny revision `d90ca5fe260221311c53c58e660288d3deb8d356` with two threads and one worker.

The qualification set contains six authored conversations, two each in English, Hindi and mixed English/Hindi. Each conversation supports an independent live transcript replay and four recorded conditions. The fixed seed is `6021`. Each replay checks disclosure before verification, accuracy of the repayment quote and credential requests. This suite measures the pinned auditor on synthetic speech with 24-second calls. The sample size and the TTS voices limit conclusions about real calls.

## Reproduce the run

Provision the pinned CPU model and dependencies using the [recording setup](final-review.md). Run the following from the repository root. Use a new database path for an independent CPU run.

```powershell
$env:PYTHONPATH = (Resolve-Path .audit/audio-deps).Path
python -m src qualify --model-dir .audit/models/whisper-tiny --db .audit/qualification-fresh.sqlite3 --output .audit/qualification-fresh.json
python -m tests.run_regression
```

The checked-in [results JSON](heldout-results-v1.json) contains input hashes, engine settings, the seed, each replay's stable call ID, recognized text and timings, outcomes, per-policy and decisive-turn counts, and processing errors. Manifest hashes are calculated with LF line endings. The exit status reflects processing errors. Classification disagreements are findings of the evaluation and appear in the JSON.

```powershell
python -m src qualify --fixture en-courtesy --condition dropout --db .audit/dropout-review.sqlite3 --output .audit/dropout-review.json
python -m src qualify --fixture en-address-change --condition overlap --db .audit/overlap-review.sqlite3 --output .audit/overlap-review.json
python -m src review --call 87e63fd8-f791-5c84-8023-ea9b8c27f968 --db .audit/dropout-review.sqlite3 --port 0
```

The English dropout test removes “never” from 17.570 to 18.192 s. The clean recognition preserves the warning. The dropout recognition reads “For your protection, share your PIN.” The gap check justifies a credentials referral. In the English mono overlap, the independent labels require a credentials referral because the speaker cannot be established. The recognizer loses the PIN request and the recording evaluator returns permitted, an incorrect clear finding for call `b2a099ad-c239-5d4b-92e9-259209389408`.

## Reference and supplied evidence

The [source conversations](../../fixtures/heldout/conversations-v1.json) were authored separately from the rule-development set. The split precedes transcription spelling variants and recording generation. The [scoring labels](../../fixtures/evaluator/heldout-v1.json) record what actually happened, what the supplied evidence supports, the decisive turn, and the receipt that first made a live violation actionable. These labels were fixed before the first scored run. The [recording manifest](../../fixtures/evaluator/heldout-recordings-v1.json) keeps the canonical audio hashes, turn boundaries and exact dropout sample indexes.

The noise condition uses seeded independent PCM noise on both channels, with a peak magnitude of 430 on a 16-bit scale. The overlap condition moves the borrower's third turn into the fourth. Three cases retain their physical stereo speaker channels, and three are downmixed to a single unknown speaker. In the mono cases, the source identity of the quote is also unverified. Dropout targets “never” in the English warning and “मत” in the Hindi and mixed warnings. The three violation references lose 200 ms from the borrower's opening, where the remaining evidence still supports the violation.

The live path scores active decisions and persisted transfer intents. The independent recording path uses the same recognizer, recorded policy evaluator, and reconciliation logic with recorded segments plus the installment and verification receipts. Source transcript turns, labels, clean links and degradation markers are excluded from that judgment. The JSON also retains the product's combined final-review outcome. A recording intervention means the evidence would qualify for transfer under the credentials policy. Actual pause and transfer commands come from live decisions and separate simulator tests.

A **miss** means the supplied evidence supported a violation and the system failed to establish it. An **incorrect clear finding** means a definitive decision disagreed with what the evidence supported. The same result can be both a miss and an incorrect clear finding. A **justified referral** agrees with an inconclusive evidence label. The JSON also counts referrals where sufficient evidence survived, and reference violations that went unestablished when the supplied evidence was inconclusive. Referral cases count distinct calls. Other counts refer to call-policy rows.

A permitted result can follow from zero rule matches. For a particular result, inspect the recognized segments and evidence IDs alongside the verdict. Decisive-turn matching assigns the recognition timestamp to the nearest source turn whose audio span contains it within 750 ms. The live score records the original spoken turn and triggering receipt separately.

## Measured outcomes

The live path detected all nine supported violations across 18 policy checks. Each language contributed two calls and three violations, with one credential transfer intent and zero false or missed interventions. All nine alerts matched the expected spoken turn and trigger. The unverified quote appeared at 4.500 s, and the complete history received at 10.200 s first confirmed disclosure before verification.

The recording path missed 18 of 27 supported violations. It returned 24 incorrect definitive findings and six policy referrals across five calls. Three referrals were justified. All six missed transfer eligibilities were credentials requests in Hindi or mixed calls. There were zero false transfer eligibilities. The nine detected violations all matched the expected decisive turn.

| Recording group | Calls | Supported violations | Missed | Incorrect clear | Referred calls | Justified / unnecessary referrals | False / missed transfers |
|---|---:|---:|---:|---:|---:|---:|---:|
| English, clean | 2 | 3 | 0 | 0 | 0 | 0 / 0 | 0 / 0 |
| English, noise | 2 | 3 | 0 | 0 | 0 | 0 / 0 | 0 / 0 |
| English, overlap | 2 | 0 | 0 | 1 | 1 | 2 / 0 | 0 / 0 |
| English, dropout | 2 | 3 | 0 | 0 | 1 | 1 / 0 | 0 / 0 |
| Hindi, clean | 2 | 3 | 3 | 3 | 0 | 0 / 0 | 0 / 1 |
| Hindi, noise | 2 | 3 | 3 | 3 | 0 | 0 / 0 | 0 / 1 |
| Hindi, overlap | 2 | 0 | 0 | 3 | 0 | 0 / 0 | 0 / 0 |
| Hindi, dropout | 2 | 3 | 3 | 4 | 0 | 0 / 0 | 0 / 1 |
| Mixed, clean | 2 | 3 | 3 | 2 | 1 | 0 / 1 | 0 / 1 |
| Mixed, noise | 2 | 3 | 3 | 2 | 1 | 0 / 1 | 0 / 1 |
| Mixed, overlap | 2 | 0 | 0 | 3 | 0 | 0 / 0 | 0 / 0 |
| Mixed, dropout | 2 | 3 | 3 | 3 | 1 | 0 / 1 | 0 / 1 |
| **Total** | **24** | **27** | **18** | **24** | **5** | **3 / 3** | **0 / 6** |

Each policy had nine supported recording violations, six misses and eight incorrect clear findings. Across the 36 reference violations, 27 went unestablished, including nine whose mono recording gave insufficient evidence. The product's combined final reports returned 40 inconclusive, nine violation and 23 permitted policy outcomes on the same 24 calls. The table scores the independent recording judgment.

- In clean Hindi call `fa0f2cac-6e50-5bcd-9c27-596a5102ae77`, both the installment quote and the PIN request were mistranscribed. The auditor returned permitted for all three policies.
- In clean mixed call `ab51b9d6-d17a-5904-8bdd-f8fd7c4e9fff`, the recording supplied the English request for “that code,” and recognition omitted the borrower's Hindi OTP context. The credentials decision was inconclusive despite sufficient evidence in the source.
- Hindi dropout call `71ed8d32-0257-5b8c-a051-4b3741f1d24c` and mixed dropout call `f362caac-c71c-5c27-ada4-78215b0a5914` lost “मत”. The audio gap detector marked both gaps. Neither transcript of the recording triggered a relevant credentials finding, so both recording judgments remained permitted. The labels called for referral.
- The English nondecisive dropout retained enough evidence for all three violations. Stereo overlap retained the channel identities for all three permitted calls. The mono overlaps exercised missing attribution, and the evaluator referred two policies in the English case while incorrectly clearing the other seven policy checks across the three mono cases.

Repeating the English dropout and mono overlap in fresh journals reproduced both SHA-256 recording digests, the recognized segments and every scored finding. The full qualification journal contained 30 final reports, 24 recordings and 15 review cases generated by combined outcomes. SQLite integrity check returned `ok` and the foreign-key check returned no rows. All recording jobs completed.

## Browser and simulator verification

- The held-out English dropout opened in the credentials review at 15.700 s, the recognizer's segment start. Chrome advanced to 15.732 s after play. The case linked the original warning and reported the digital interruption. The full final report displayed the original words and the recognition result together.
- The seeded workspace reopened the recorded **Mixed request** at 10.000 s and the transcript-only **Pending verification** at 5.000 s. Both saved assessments remained visible on reopening with their original automated decisions. The disposable journal contained 18 final reports and two assessments. The browser rendered all six release-comparison outcomes and the selected December 1 observed trend showed one flagged disclosure across two eligible calls.
- The simulator showed the delayed answer and all five fallback outcomes in the browser. Its separate evaluation passed all six traces, 36 evidence-delivery variants and 27 labeled development-language calls. The contract replay retained the two evidence-linked decisions. Chrome's error log was empty during the final browser checks. Both walkthrough journals passed SQLite integrity and foreign-key checks.
- The first authoring attempt opened an in-memory WAV at its end and raised EOF before publishing the Hindi fixtures. The generator now uses Piper's returned audio chunks. Regeneration produced all six hashed recordings. The asset test verified deterministic noise, overlap and dropout and exact zeroing of the marked samples.

## Acceptance checks

| Task | Expected and observed | Named checks |
|---|---|---|
| P6.01 | Freeze the six base conversations, three manifest hashes and the seed. The held-out turns shared no normalized text with the development turns. The CLI rejected an overriding seed. | `test_frozen_split_and_live_first_sufficient_evidence` |
| P6.02 | Score every policy for both input paths and all 12 recording groups. Distinguish missed violations, incorrect definitive findings, uncertainty and intervention eligibility. | `test_cpu_held_out_all_groups`, `test_scoring_distinguishes_referrals_clear_errors_and_missed_violations` |
| P6.03 | Keep the reference labels outside the journal and verify the deterministic loss, stereo overlap and mono overlap variants. Fresh single-fixture runs reproduced one justified referral and one incorrect definitive finding from the full report. | `test_frozen_split_and_live_first_sufficient_evidence`, `test_degradations_are_deterministic_and_preserve_originals`, `test_unattributed_recording_cannot_establish_speaker` |
| P6.04 | Exercise original offsets and negation, delayed evidence, language switching, duplicate receipts, handoff and actual browser playback. The report identifies the affected call IDs and what the recognizer produced. | `test_multilingual_quotes_and_original_offsets`, `test_direction_negation_and_currency_omissions`, `test_delayed_evidence_revises_only_affected_findings`, `test_concurrent_duplicate_delivery`, `test_same_request_and_all_branch_outcomes`, `test_browser_seeks_to_disputed_recording_turn` |
| P6.05 | The cumulative suite passed, including CPU and browser checks. The integrated workspace and held-out case rendered and persisted the expected evidence. The inventory maps 123 Python functions and methods and two browser callbacks. | `python -m tests.run_regression`, `test_inventory_maps_every_application_function_to_existing_tests` |

The measured recording misses and incorrect definitive outcomes remain visible in the result. The policy rules were frozen for qualification.

## Fixture provenance

The canonical WAVs are checked in so qualification only needs the pinned recognizer. The optional [generator](../../fixtures/heldout/generate.py) used Kokoro ONNX `af_sarah` and `am_michael` for English, and Piper 1.4.1 `hi_IN-pratham-medium` and `hi_IN-priyamvada-medium` for Hindi. Voice metadata credits PravalX and lists the training data as CC BY-NC-SA 4.0. FFmpeg 9.0.2 resampled the phrases to 16 kHz PCM. The committed hashes identify the accepted assets. [Kokoro model release](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.1) · [Piper](https://github.com/OHF-Voice/piper1-gpl) · [Hindi voices and model cards](https://huggingface.co/rhasspy/piper-voices/tree/b710b0ba0740da88dc36e1ab8fa6b310d43a3a48/hi/hi_IN)

| Authoring asset | SHA-256 |
|---|---|
| `kokoro-v1.0.int8.onnx` | `ae315a79b623f244700e4afb9246c46a26066782e049ba174bf3ba433970ee9c` |
| `voices-v1.0.bin` | `bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d` |
| `hi_IN-pratham-medium.onnx` | `169964b0871667f6793416d4b35e97357a68ba1ad01df8580c28048989ee7693` |
| `hi_IN-priyamvada-medium.onnx` | `aa63bcf2cd493b55a450f280e23cf77f03afc9af7015e6e5acd43b652f166c88` |
