# Yubi voice-agent safety audit

## Run the reviewer

Extract the Windows x64 release, then run `python -m src sample` with CPython 3.12 and pip installed. The sample sets up the pinned offline CPU runtime and opens the loopback review queue. It replays 27 synthetic calls, publishes 24 final reports and transcribes two recordings. Three handoffs remain open to demonstrate waiting or a declined or unanswered callback offer. The release contains the synthetic fixtures, source installment snapshot, model files and verification evidence. [Setup](README.md)

## Audit and intervention

The auditor journals timestamped, speaker-labeled turns and the records available at each receipt. It flags repayment details disclosed before verification, inconsistent amounts or dates, and attempts to obtain a PIN or OTP. A request for an unidentified code raises a flag. Once the transcript establishes a credential request, the decision and the pause and transfer intents commit together. The simulator records observed effects, including a rejected transfer and callback acceptance. Duplicate input and lost acknowledgments preserve one observed effect per command.

After completion, the final worker allows 500 ms for evidence and reviews the effective loan facts, verification and available audio. Disagreement or insufficient evidence can produce an inconclusive case. Reviewers can listen at the disputed turn, save an assessment, and trace the original decision across revisions. Matched replays compare releases. Observed trends count distinct calls.

## Measured results

The original CPU capacity run met the 95% live-alert target at 1.16 and 2.78 starts/s, with 100% and 99.28% within one second. Its independent calling-window repeat reached 99.52%. The revised 3× burst reached 73.04% and left seven recordings unfinished. The 10× probe reached 25.12% and located the first backlog in live intake. These are finite runs at the daily-rate equivalents. [Capacity report](docs/verification/capacity.md)

On the Phase 8 build, two 209-call windows at 2.78 starts/s delivered 96.15% and 99.52% of expected alerts within one second, with zero missed or extra alerts. All reports met the measured deadlines of **3 seconds for transcripts** and **45 seconds for recordings**. The first run's p95 was 1.57 seconds and 34.40 seconds respectively. These measurements cover the earlier recognition pipeline and 14 recorded calls per run. [Packaged benchmark](docs/verification/submission.md#packaged-recognition-and-deadlines)

On the 24-recording corpus used to diagnose errors, the updated auditor detected 26 of 27 supported violations, up from 12. Incorrect definitive judgments fell from 20 to three. The remaining three incorrectly cleared credential checks during mono overlap. On five fresh synthetic recordings, all 15 policy outcomes matched their labels, up from 11. The six transcript replays detected all nine supported live violations. [Recorded-call accuracy](docs/verification/recorded-accuracy.md)

The Phase 8 offline extraction reached the ready review queue in **106.7 seconds**, including runtime installation and sample processing. Assembling and extracting that archive from already downloaded assets took another 14.1 seconds. The timed sample used Windows x64, CPython 3.12 and the bundled wheels and weights. [Sample verification](docs/verification/submission.md#cold-start-and-release-contents)

## Limits

The test corpus is synthetic. The recognizer can mishear spoken terms or lose words and speaker attribution during overlap. The Hindi-specific recognizer recovered the amount, date and PIN request in the reviewed Hindi example. Spoken-number agreement and overlapping speech can still require review. The transfer and operator paths are simulated. Sustained daily capacity, production speech accuracy and human handling time require separate evidence.

## AI assistance audit log

- Codex interpreted the implementation plan and drafted the data contracts, synthetic speech fixtures, policy rules and browser workflows. The implementation was checked against the bundled Fineract snapshot, labeled fixtures and replay tests.
- Codex implemented the local handoff simulator, versioned reports and durable review state. Duplicate delivery, late evidence, lost acknowledgments, real playback and browser persistence were tested.
- Codex built the held-out evaluator and capacity runner, compared CPU recognizers for the Hindi recording, and implemented the measured polling and worker changes. Original misses and overloaded runs remain in the verification records.
- Codex prepared the offline release and technical defense and tested a fresh extraction. The final regression, raw benchmark logs and timed startup accompany the package. [Detailed AI assistance log](docs/ai-assistance.md)
