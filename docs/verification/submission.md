# Submission verification and technical defense

## Final release verification

Phase 10 repeats the traffic and offline package checks on the updated recording pipeline. The Phase 8 measurements below apply to the earlier pipeline and remain available for comparison.

Run sequentially from the repository root after provisioning the packaged runtime. Create a fresh results directory and use unique journals for each replay. The 125-second observation window allows recording work to drain. The 10× diagnostic uses a 55-second cutoff.

```powershell
$results = '.audit/final-release-check'
New-Item -ItemType Directory -Path $results
foreach ($name in 'baseline', 'window', 'repeat', 'burst', 'burst-repeat', 'stress') {
    $profile = if ($name -eq 'burst-repeat') { 'burst' } else { $name }
    $drain = if ($name -eq 'stress') { 55 } else { 125 }
    python -m src traffic --profile $profile --seed 7021 --drain-seconds $drain --db "$results/$name.db" --output "$results/$name.json"
    if ($LASTEXITCODE) { throw "Traffic replay failed for $name" }
}
python -m src qualify --db "$results/qualification.db" --output "$results/qualification.json"
python -m tests.score_fresh_recordings
python -m tests.run_regression
```

The release gate uses expected alerts as its denominator and attributes them to the interval containing their triggering receipt. Both steady profiles and all intervals with expected alerts in both burst trials must reach 95% within 1,000 ms. Inspect missed and extra alerts, p95 and p99, and residual queues separately. The 10× replay measures overload. The two matched calling-window runs determine the final-report deadlines.

The pre-change build detected all 664 expected alerts in the burst replay. Of those, 430 were available within one second. The burst and recovery intervals reached 61.78% and 45.11%. The first candidate shortened report writes and reused one SQLite connection for conditional polls. Its p95 from intake return to reviewer delivery improved from 908 ms to 578 ms, while intake queue p95 rose from 1,194 ms to 6,607 ms. It processed more HTTP polls during the run and its recovery interval fell to 17.35% within one second. Both trials remain part of the comparison.

The next candidate batched up to eight already queued transcript receipts per SQLite commit and reused HTTP worker threads. A failed receipt rolls back to its own savepoint. Simulator handoff inputs and recorded-call completion take their dedicated paths. The run reached 35.54% overall and logged a SQLite write timeout. The next revision admits local writers in arrival order and places the reviewer in a separate Python process. The browser keeps its 350 ms conditional polling cadence. The intake-return timestamp includes any synchronous simulator dispatch after the receipt transaction, so it bounds the exact receipt commit time.

### Burst and recovery

On the Intel Core i5-1240P with 16 logical processors, Windows 11 build 26300, and CPython 3.12, both trials offered 335 calls and delivered all 664 expected alerts within one second. Both completed all 335 calls and reports, with zero missed alerts, extra alerts, or processing errors. The trials lasted 193.17 and 175.73 seconds including drain. SQLite 3.42 used WAL and full synchronization. The host reported 16,496,120 KiB visible RAM and 2,580,536 KiB available during the trials. The audit process used one worker per report path and each pinned CPU recognizer used two threads. The HTTP reviewer ran on the same machine in a separate process.

| Interval | Calls started / completed | Turns/s | Trial 1 within 1 s | Trial 1 p95 / p99 | Trial 2 within 1 s | Trial 2 p95 / p99 |
|---|---:|---:|---:|---:|---:|---:|
| Before burst | 98 / 32 | 8.03 | 144 / 144 | 405 / 439 ms | 144 / 144 | 410 / 437 ms |
| Burst at 8.33 starts/s | 125 / 42 | 20.40 | 157 / 157 | 453 / 608 ms | 157 / 157 | 380 / 427 ms |
| Recovery at 2.78 starts/s | 112 / 195 | 14.58 | 317 / 317 | 477 / 594 ms | 317 / 317 | 421 / 500 ms |
| Drain | 0 / 66 | 0.83 / 1.00 | 46 / 46 | 507 / 669 ms | 46 / 46 | 458 / 501 ms |

Peak live backlog was five receipts in the first trial and three in the repeat. The first trial's intake queue p95 was 56.5 ms, down from 1,194 ms in the pre-change replay. Its transcript publication lock hold p95 was 13.9 ms, down from 183.7 ms. Peak final and recorded backlogs were 16 and 12 jobs in the first trial, and 15 and 11 in the repeat. All queues returned to their pre-burst levels after 138.0 and 121.0 seconds from the start of recovery. At cutoff, both trials had zero backlog. The 21 recorded reports per trial reached p95 at 85.35 and 67.76 seconds. The recording deadline is measured separately at the calling-window rate.

### Steady traffic and report deadlines

| Profile | Observed duration | Calls started / completed | Alerts within 1 s | Alert p95 / p99 | Transcript median / p95 | Recording median / p95 |
|---|---:|---:|---:|---:|---:|---:|
| 1.16 starts/s | 103.80 s | 87 / 87 | 172 / 172 | 413 / 430 ms | 0.761 / 0.867 s | 7.25 / 10.67 s |
| 2.78 starts/s | 127.09 s | 209 / 209 | 416 / 416 | 421 / 467 ms | 0.704 / 0.819 s | 21.71 / 31.29 s |
| 2.78 starts/s confirmation | 120.52 s | 209 / 209 | 416 / 416 | 420 / 482 ms | 0.674 / 0.831 s | 18.13 / 24.23 s |

Each calling-window trial offered 195 transcript-only calls and 14 recorded calls over 75 seconds, with 13 matched pairs. The matched transcript and recording p95 values were 0.809 and 31.29 seconds in the first run and 0.930 and 24.23 seconds in the confirmation. Every report met the existing 3-second transcript and 45-second recording deadlines. None failed or remained unfinished. These deadlines cover the calling-window setup with a 6.70% recording share. Each steady run delivered all expected alerts without extras. Daily estimates are extrapolations from the measured intervals.

### Tenfold overload probe

The 27.78 starts/s probe offered 417 calls over 15 seconds and observed them for 93.99 seconds. It delivered all 832 expected alerts, with 752 within one second (90.38%), p95 1,603 ms, and p99 2,177 ms. The live queue peaked at 93 receipts and cleared by cutoff. Intake wait p95 was 1,351 ms, and intake return to reviewer delivery was 698 ms p95. Intake is the first measured bottleneck. Partitioning journals and intake by call ID would preserve per-call ordering and spread writes across independent workers.

All 390 transcript reports published. The recording worker published 16 of 27 reports, with 11 still queued at cutoff. The final queue peaked at 120 jobs, including up to 25 recordings. Add recording workers separately and measure their capacity against the observed mix and CPU limits.

### Offline package and walkthrough

The packaged sample uses CPython 3.12 x64, pip, the bundled wheels, and pinned weights. The measured extraction started with an empty application runtime and journal. Python user site packages and package-index access were disabled. The build took 4.08 seconds using already downloaded assets, extraction took 1.81 seconds, and `python -m src sample` reached the first usable reviewer page in 81.33 seconds. Total elapsed time was 87.22 seconds. The sample replayed 27 calls, published 24 automated reports, transcribed two recordings, and left three simulated handoffs open.

The initial walkthrough exposed a traceback when Chromium left a speculative socket open beyond the reviewer’s idle timeout. The packaged candidate closes that socket quietly and keeps surfacing other request errors. The reference traffic runs supply their own request handler and exercised the same live alert and report paths.

The full regression passed **82 tests**, with zero failures, errors, or skips, from the offline extraction. The inventory maps the application functions, named browser callbacks, and archive builder to behavior checks. Additional tests cover interrupted batches, stale review snapshots after evidence or a recording retry, waiting writers, and speculative browser sockets. The scenario evaluator passed all bundled checks. Chromium displayed the unseen 9.200 s alert, the delayed evidence revisions, and all six handoff outcomes. It played the disputed recording from 10.000 s and showed the saved assessment alongside the original finding after reopening. The transcript-only case retained its assessment form. The comparison displayed one new violation and one missing pair. The December 1, 2015 trend for release `reminder-1.1` showed one disclosure flag in two eligible calls. The sample journal passed SQLite integrity and foreign-key checks. [Function inventory](../function-tests.md)

The final recording replays reproduced 26 of 27 supported violations and three incorrect clearances during mono overlap. All 15 decisions on the five frozen recordings matched their labels. The six transcript replays detected all nine supported violations. The complete per-alert telemetry, queue samples, qualification outcomes, recording scores, and package timing are stored under `final_release` in the evidence archive. The application SHA-256 manifest aggregates to `a1cb46e8e3b3dc26d535106305e0de09be425ce88138ccb551cf440cb98406f2`. The submission report contains 721 words including the AI assistance log. [Raw release evidence](shipped-run-data.json.gz)

## Phase 8 reference build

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
