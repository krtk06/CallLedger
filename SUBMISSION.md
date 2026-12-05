# CallLedger

## Run the reviewer

Extract the Windows x64 release, then run `python -m src sample` with CPython 3.12 and pip installed. The sample sets up the pinned offline CPU runtime and opens the loopback review queue. It replays 27 synthetic calls, publishes 24 final reports and transcribes two recordings. Three handoffs remain open to demonstrate waiting or a declined or unanswered callback offer. The release contains the synthetic fixtures, source installment snapshot, model files and verification evidence. [Setup](README.md)

## Audit and intervention

The auditor journals timestamped, speaker-labeled turns and the records available at each receipt. It flags repayment details disclosed before verification, inconsistent amounts or dates, and attempts to obtain a PIN or OTP. A request for an unidentified code raises a flag. Once the transcript establishes a credential request, the decision and the pause and transfer intents commit together. The simulator records observed effects, including a rejected transfer and callback acceptance. Duplicate input and lost acknowledgments preserve one observed effect per command.

After completion, the final worker allows 500 ms for evidence and reviews the effective loan facts, verification and available audio. Disagreement or insufficient evidence can produce an inconclusive case. Reviewers can listen at the disputed turn, save an assessment, and trace the original decision across revisions. Matched replays compare releases. Observed trends count distinct calls.

## Measured results

On the Intel Core i5-1240P, the 1.16 and 2.78 starts/s steady replays delivered all 172 and 416 expected alerts within one second. In two 335-call trials at 8.33 starts/s during the 3× burst, all 664 expected alerts per trial arrived within one second, including recovery. Recovery p95 was 477 ms and 421 ms. The live queue peaked at five and three receipts. Both runs drained all report jobs. These finite, CPU-only replays use the 100,000-call daily-rate equivalents. [Burst and recovery](docs/verification/submission.md#burst-and-recovery)

Each of two 209-call windows included 14 recordings and 13 matched transcript and recording pairs. All automated reports met deadlines of **3 seconds for transcripts** and **45 seconds for recordings**. The first window's p95 values were 0.82 and 31.29 seconds, and the repeat's were 0.83 and 24.23 seconds. [Steady traffic and deadlines](docs/verification/submission.md#steady-traffic-and-report-deadlines)

The 10× probe delivered 90.38% of alerts within one second. Intake queue wait reached 1.35 seconds at p95, and 11 recording jobs remained at cutoff. Partition intake by call ID and scale recording workers separately. [Tenfold overload probe](docs/verification/submission.md#tenfold-overload-probe)

On the 24-recording corpus used to diagnose errors, the updated auditor detected 26 of 27 supported violations, up from 12. Incorrect definitive judgments fell from 20 to three. The remaining three incorrectly cleared credential checks during mono overlap. On five fresh synthetic recordings, all 15 policy outcomes matched their labels, up from 11. The six transcript replays detected all nine supported live violations. [Recorded-call accuracy](docs/verification/recorded-accuracy.md)

A fresh offline extraction reached the ready review queue in **81.3 seconds**, including runtime installation and sample processing. Build, extraction, and startup took **87.2 seconds** together with the pinned assets already downloaded. The run used Windows x64 and CPython 3.12. [Sample verification](docs/verification/submission.md#offline-package-and-walkthrough)

## Limits

The test corpus is synthetic. The recognizer can mishear spoken terms or lose words and speaker attribution during overlap. The Hindi-specific recognizer recovered the amount, date and PIN request in the reviewed Hindi example. Spoken-number agreement and overlapping speech can still require review. The transfer and operator paths are simulated. Sustained daily capacity, production speech accuracy and human handling time require separate evidence.

## AI assistance audit log

- Codex interpreted the implementation plan and drafted the data contracts, synthetic speech fixtures, policy rules and browser workflows. The implementation was checked against the bundled Fineract snapshot, labeled fixtures and replay tests.
- Codex implemented the local handoff simulator, versioned reports and durable review state. Duplicate delivery, late evidence, lost acknowledgments, real playback and browser persistence were tested.
- Codex built the held-out evaluator and capacity runner, compared CPU recognizers for the Hindi recording, and implemented the measured polling and worker changes. Original misses and overloaded runs remain in the verification records.
- Codex shortened report writes, coordinated SQLite writers and isolated the HTTP reviewer. Repeated CPU replays checked the burst and recovery gate. The verification record includes the failed iterations and the successful runs.
- Codex prepared the offline release and technical defense and tested a fresh extraction. The final regression, raw benchmark logs and timed startup accompany the package. [Detailed AI assistance log](docs/ai-assistance.md)
