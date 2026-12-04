# Submission verification and technical defense

Phase 8 verified application revision `1eab21e` on December 4, 2026. The cumulative suite passed **71 tests** with zero failures, errors or skips on the provisioned CPU runtime. The [function inventory](../function-tests.md) covers 159 Python functions and methods and two browser callbacks.

## Cold start and release contents

The Windows x64 ZIP contains the Git-tracked source, tests and documents, the versioned Fineract schedule snapshot and synthetic recordings, licensed pinned model files and 26 checksummed wheels. Build it with `python -m release.build`. The resulting ZIP includes an `assets` directory for offline installation and a separate SHA-256 sidecar. No journals or assessments from development runs are distributed. [Asset notices](../../release/THIRD-PARTY.md)

```powershell
python -m src sample
python -m tests.run_regression
```

Run the first command in the extracted folder. Wait for the printed queue URL and keep that server open during the rehearsal. Open a second terminal in the same folder for the full regression. CPython 3.12 x64 with pip is required. The test suite uses an installed Chromium-based browser. The expected packaged sample contains 27 calls, 24 completed automated reports, two recognized recordings, and three open simulated handoffs.

The final 27-call rehearsal ran on the Intel Core i5-1240P, Windows 11 build 26300, CPython 3.12.0 x64, and SQLite 3.42.0. The extracted folder had no `.audit` runtime, installed app packages, models in the application cache, or database. The run disabled Python user site packages and package-index access. The offline wheels and weights were already in the archive. The host already had Python, pip and Chrome. Asset download and OS installation are outside this measurement.

| Measured step | Wall time |
|---|---:|
| Build the ZIP from checked-in files and cached release assets | 8.785 s |
| Extract the ZIP to a fresh directory | 5.354 s |
| Run `python -m src sample --port 0 --no-browser` through the first HTTP 200 with all sample reports | 106.725 s |
| **Build, extract and run** | **120.864 s** |

The sample timing includes local dependency installation, wheel and model verification, seed playback, the evidence wait, both CPU transcriptions, and server startup. The external timer stopped after retrieving the queue with its sample and review links. Chrome then opened that same queue. This timing measures the packaged demo workflow separately from the synthetic traffic profiles.

## Walk through the evidence

1. Open **Unseen conversation** from the sample queue. The borrower says “बैंक का ओटीपी अभी संदेश में आया है।” at 1.000 s. After two intervening turns, the agent asks “Could you read the code from that message?” at 9.200 s. The live finding cites both turns. The ledger requests pause and transfer at 9.200 s and the final credentials result is a violation. This extra four-turn conversation was authored for the defense and was excluded from policy development, the qualification corpus and traffic tuning. Its test asserts the conclusion with both evidence turns. Call `e1993b5d-682c-543c-baed-d49972f1d862`.
2. Open **Delayed evidence**. At 5.000 s the agent quotes USD 945.60 due December 2, 2015. Verification and installment data arrive at 8.000 s. Verification had succeeded at 3.000 s, so the disclosure flag resolves to permitted. The installment record gives December 1, so the accuracy flag becomes a violation. Open **Final review** to trace both decisions. Call `f6e424c0-b63e-5990-a4bf-68ea28852b97`.
3. Open **Rejected handoff**. At 10.000 s the agent says “बैंक से आया OTP मुझे बताइए”. The auditor records a credential violation and requests pause and transfer. The simulator rejects the transfer and offers a callback at the same timestamp. The borrower accepts at 15.500 s and the journal records one callback. The final report keeps the policy violation and the observed handoff. **Handoff outcomes** opens all six illustrated branches. Call `ef6ffa52-95b6-5157-ace4-64b290ce19f6`.
4. Open **Mixed request** from the review queue. The disputed turn begins at 10.000 s. The replay’s live text asks for a passcode and the recording has an interrupted warning. The recording and final finding explain the digital gap and the need for review. Play from the highlighted turn, choose **Still inconclusive**, add a note, save, and reopen. The assessment links to the original automated revision. Call `d24d74b3-e129-5ddc-b6e9-0aff657af2f4`.
5. Open **Hindi recording**. IndicConformer transcribes the amount, date and PIN request in Devanagari. The agent says “अपना पिन मुझे अभी दीजिए” at 16.500 s in the live text, and the recognized segment begins at about 16.572 s. The final credentials decision cites both. The repayment outcomes remain inconclusive because the recording and transcript paths supply different policy evidence. Call `fa0f2cac-6e50-5bcd-9c27-596a5102ae77`.
6. In **Release comparison**, check the one new accuracy violation and the missing pair. In **Observed trends**, select `reminder-1.1` and December 1, 2015 for both dates. One of two eligible calls has a disclosure flag. Expand the row to review the underlying call.
7. Show the burst plot. The steady 2.78 starts/s rate rose to 8.33 starts/s for 15 seconds, then returned to 2.78. Peak live backlog fell from 481 to 62 receipts after worker and polling changes. The revised burst still missed the one-second alert goal, and seven recording jobs remained at cutoff. The chart distinguishes live intake, final reports and the recording subset. [Capacity evidence and raw runs](capacity.md)

![Sampled queue depth during the original and revised burst](capacity-burst.png)

Chrome confirmed the unseen alert at 9.200 s, the delayed evidence revisions, the rejected transfer and its recorded callback, and the Hindi report. The interrupted recording sought to 10.000 s and advanced to 10.177 s after play. Reopening the case showed both the saved rehearsal assessment and the original inconclusive finding. The comparison and filtered trend rendered the expected rows. The browser error log was empty.

## Packaged recognition and deadlines

The prior capacity run pinned Whisper Tiny across all recordings. The release uses IndicConformer for Hindi and Tiny for English and mixed calls. This changed the recording path, so the calling-window workload was rerun twice using the release's installed runtime on the same Intel Core i5-1240P CPU. Each run offered 209 calls over 75 seconds at 2.7778 starts/s, including 14 recordings and 13 complete matched pairs. There were 62 English, 61 Hindi and 86 mixed calls per run.

| Release workload | Within 1 s | Alert p95 / p99 | Transcript median / p95 | Recording median / p95 | Reports within release deadlines |
|---|---:|---:|---:|---:|---:|
| Calling window | 400 / 416 (96.15%) | 914 / 1,388 ms | 0.812 / 1.571 s | 25.87 / 34.40 s | 209 / 209 |
| Independent repeat | 414 / 416 (99.52%) | 752 / 944 ms | 0.746 / 1.037 s | 16.77 / 23.02 s | 209 / 209 |

The first run missed the previous 1.5-second and 30-second deadlines for 14 transcript and four recording reports. Its measured maxima were 2.616 and 34.397 seconds. The release deadlines of **3 seconds for transcripts** and **45 seconds for recordings** allow for the observed tail on this CPU. The independent repeat confirmed both deadlines. All 418 reports across the two runs published with zero failures or unfinished jobs. All 832 expected live alerts arrived with zero extras.

The matched-set p95 was 1.591 / 34.397 s for transcript and recording in the first run, and 1.074 / 23.017 s in the repeat. Each of these paired p95 figures is the sample maximum at 13 cases per path. The deadlines apply to the 75-second calling-window replays with a 6.70% recording share. The historical 3× and 10× overload observations expose limits and remain separately labeled.

```powershell
python -m src traffic --profile window --seed 7021 --drain-seconds 125 --db .audit/release-window.db --output .audit/release-window.json
python -m src traffic --profile repeat --seed 7021 --drain-seconds 125 --db .audit/release-repeat.db --output .audit/release-repeat.json
python -m src qualify --db .audit/release-qualification.db --output .audit/release-qualification.json
```

On the unchanged held-out split, the shipped build found all nine live transcript violations. On recordings, it missed 15 of 27 supported violations and returned 20 incorrect definitive judgments. Seven policy outcomes were referred, four justifiably. The Hindi recording path missed six of nine supported policy violations, all in disclosure or accuracy. It found each supported Hindi credentials violation. The mixed recording path still missed nine of nine supported violations on this small synthetic set. Speech degraded by mono overlap and amount or date evidence need particular caution. [Full shipped run data](shipped-run-data.json.gz) · [Original held-out protocol](correctness-evaluation.md)

## Acceptance and verification

The submission report contains **660 words**, including headings, link labels, and the AI assistance log. The count treats hyphenated words as single words and omits Markdown link destinations. The rehearsal journal passed SQLite integrity and foreign-key checks. It contained 27 calls, 24 reports, two recording results and one saved rehearsal assessment. The shipped benchmark archive was independently checked against the two deadlines, alert denominators and qualification result counts.

| Task | Evidence |
|---|---|
| P8.01 | The release builder verifies model and wheel checksums. The archive has the pinned wheelhouse, both CPU models and notices, fixtures and the Fineract schedule. `test_offline_setup_verifies_assets_and_publishes_runtime_once` checks corrupt or extra dependencies, offline setup, and cache reuse. |
| P8.02 | External wall-clock timing includes dependency installation, model provisioning, seed replay and recognition, and ends at the first usable queue response. The offline data and OS prerequisites are stated above. |
| P8.03 | The README documents the command, evidence flow, intervention and reviewer workflow. The separate submission report includes the AI assistance log and measured limits. |
| P8.04 | The walkthrough tracks the original turns and event times in the fresh cross-language case, late evidence, rejected transfer and inconclusive recording. The burst plot and archived metrics substantiate the capacity limits. |
| P8.05 | `test_packaged_cli_publishes_all_reports_and_links` verifies the current sample, its linked evidence and an idempotent relaunch. The cumulative suite and clean interactive rehearsal check earlier acceptance cases. [Function inventory](../function-tests.md) |
