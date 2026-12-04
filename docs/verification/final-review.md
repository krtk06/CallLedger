# Final review and recording verification

**Phase 4 passed December 4, 2026.** Application revision `63d088d`, seed 42. Windows 11 build 26300, CPython 3.12.0 x64, SQLite 3.42.0 and Chrome 158.0.8127.108. The provisioned regression command passed **51 tests with 0 failures, 0 errors and 0 skips**. The [function inventory](../function-tests.md) covers 87 application functions and methods plus the browser refresh callback.

## Provision CPU recording review

Transcript-only review uses CPython 3.12 and SQLite. Recorded review uses pinned CPU models. Hindi calls use AI4Bharat IndicConformer through Sherpa-ONNX. English and mixed calls use Faster Whisper Tiny through CTranslate2. Provision once from the project root using PowerShell.

```powershell
python -m pip install -r requirements-audio.txt
$model = New-Item -ItemType Directory -Force '.audit/models/whisper-tiny'
$source = 'https://huggingface.co/Systran/faster-whisper-tiny/resolve/d90ca5fe260221311c53c58e660288d3deb8d356'
foreach ($name in @('config.json','model.bin','tokenizer.json','vocabulary.txt')) {
    curl.exe --fail --location --silent --show-error "$source/$name" --output (Join-Path $model.FullName $name)
    if ($LASTEXITCODE) { throw "Unable to download $name" }
}
$hindi = New-Item -ItemType Directory -Force '.audit/models/indicconformer-hi'
$source = 'https://huggingface.co/daxpatel235/sherpa-onnx-indicconformer-hi-ctc-int8/resolve/a8ffc1367991f55519533c4f83f5bc383a7a35a4'
foreach ($name in @('model.int8.onnx','tokens.txt')) {
    curl.exe --fail --location --silent --show-error "$source/$name" --output (Join-Path $hindi.FullName $name)
    if ($LASTEXITCODE) { throw "Unable to download $name" }
}
```

The model downloads total about 215 MB. Each file is verified by SHA-256. Both engines use int8 on the CPU with two inference threads. Whisper uses word timestamps and detects language on mixed calls. The Hindi recognizer uses voice activity on each channel to locate Hindi speech and preserves the segment's position in the original audio. Its output has segment timing. The report records which engine and revision produced its evidence. Explicit `--model-dir .audit/models/whisper-tiny` selects the historical recognizer for reproduction. [Faster Whisper](https://github.com/SYSTRAN/faster-whisper) · [Pinned Whisper Tiny](https://huggingface.co/Systran/faster-whisper-tiny/tree/d90ca5fe260221311c53c58e660288d3deb8d356) · [Pinned Hindi model](https://huggingface.co/daxpatel235/sherpa-onnx-indicconformer-hi-ctc-int8/tree/a8ffc1367991f55519533c4f83f5bc383a7a35a4)

Supply a 16 kHz PCM16 WAV of up to 32 MiB. Declare the stereo channel order using `--channels agent,borrower` or `--channels borrower,agent`. For mono use `--channels unknown`. Relevant speech with unknown attribution can trigger a referral. The recording must share the call's time origin. The recognizer receives the supplied bytes and channel mapping. The browser player centers the audio with a mono mix. The original multichannel WAV and full model settings remain available through the recording and final report API routes.

### Current sample voice

The bundled WAVs use the Kokoro 1.0 US English `af_sarah` voice at 0.95 speed. The clean warning and the deliberately muted “never” are verified by the CPU recording test. The historical browser observations below describe the earlier Phase 4 recordings. The new examples have distinct call IDs so existing reports continue to refer to their original audio. [Fixture generator](../../fixtures/recordings/generate.py)

Regenerating the WAVs requires `kokoro-onnx==0.6.0`, FFmpeg and `kokoro-v1.0.int8.onnx` and `voices-v1.0.bin` from the model-files-v1.1 release. Place the two model files in `.audit/models/kokoro` and run `python fixtures/recordings/generate.py`. Reviewers use the bundled WAVs without a speech synthesis installation. [Kokoro files](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.1)

## Exercise the integrated workflows

```sh
python -m tests.run_regression
python -m src review --example transcript --db .audit/final/review.db
python -m src review --example clean --db .audit/final/review.db
python -m src review --example dropout --db .audit/final/review.db
python -m src evaluate
python -m src contracts
```

Stop each reviewer with Ctrl+C before reusing the default port. The report displays the recorded segments, an audio player, policy decisions, original live evidence and observed handoff. The direct JSON version of any report is at `/api/final/CALL_ID`. Add `?revision=1` to retrieve its first published snapshot. **Review case** opens the current report and links all its revisions. A failed recognizer run can be tried again with `python -m src review --call CALL_ID --retry-audio --db PATH`. Each earlier report retains its audio processing status.

Use `python -m src review --call CALL_ID --retranscribe-audio --db PATH` to reprocess a completed recording with the current engine. The reviewer publishes a new revision against the same WAV and retains the preceding report.

### Hindi recognition follow-up

In the 24-second Hindi example `44ab4555-5693-5431-bec1-7c2c5eb33f42`, the earlier recognizer produced English fragments and garbled Romanized Hindi. IndicConformer transcribed the same recording in Devanagari and recovered the ₹2,400 installment, 16 October 2025 and the agent's PIN request. The quote still contains minor spelling errors. The reviewer keeps the raw words as recognition evidence. The original live text and SHA-256 of the recording matched across revisions 1 and 2.

`test_hindi_recording_preserves_spoken_details_and_negation` runs the corrected sample and a separate Hindi warning, preserving “मत” and the borrower/agent attribution. The original phase 6 and 7 artifacts use the earlier model. Their reported latencies and correctness results apply to that revision.

In a separate dropout replay, the recognizer lost “मत” and the detected audio gap led to an inconclusive credentials result. In the mono overlap, the PIN request remained unrecognized. These replay results limit the conclusions from the clean correction.

The cumulative suite passed all 69 tests on application revision `11f067b`. Chrome displayed the revised Hindi transcript beside the 24-second recording, and the updated local journal passed SQLite integrity and foreign-key checks.

## Queue and evidence behavior

Completion commits one durable job with a deadline 500 ms later. The local worker polls every 200 ms, attaches the latest received evidence at publication, and measures elapsed wall time from completion receipt through publication. Continued absence of decisive evidence publishes an inconclusive policy. A later record requests reassessment without another evidence hold. Multiple arrivals before publication can be included in a single revision. Historical journals are backfilled with pending reviews and lack original wall-clock timing.

Recording recognition runs outside the write transaction and its result is cached in SQLite for the immutable recording. Publication, referral and the generation checkpoint commit in one transaction. Each policy's first referral is preserved under the call's stable case ID. A recording engine failure is stored separately from inconclusive policy outcomes. The current policy logic uses a three-quarter-second tolerance when linking transcripts and recorded segments. Qualifying disagreements, low recognition confidence and implicated digital audio gaps can lead to an inconclusive result. The exact-zero PCM detector handles the demonstrated dropout. It covers a limited class of audio interruptions.

## Browser and evidence observations

| Example and call ID | Recorded evidence | Final credential result |
|---|---|---|
| Transcript `c55a0a9c-5b8f-587f-8fe7-43fb958fb552` | Agent requested the one-time password. | Violation |
| Clean `6419b561-a9ac-5196-8da3-09085755a470` | Whisper retained “Please never share your one-time password” from the agent channel at 10.260–12.220 s. | Inconclusive because the warning conflicts with the live transcript. |
| Dropout `f9a6860e-75e9-5b7d-95aa-d890bd840c69` | Whisper returned “Please, tell your one-time password” at 10.280–12.240 s. The agent channel contained a digital gap at 10.500–10.940 s. | Inconclusive with a single review case. The original credential violation, transfer attempt and connected operator remained visible. |

All three reports appeared in Chrome. From the dropout report, the case link opened the same inconclusive result and handoff. Headless Chrome initially blocked scripted autoplay. Rerunning the playback check with the isolated browser's test autoplay setting verified the 13-second WAV loaded and playback progressed. That rerun showed no console or server errors. The three-call browser journal held three reports, two recording results and two review cases. SQLite integrity check passed and foreign-key errors were zero. Sample completion-to-publication observations were 643 ms for the transcript, 2,067 ms for the clean recording and 1,241 ms for the dropout. These three observations include the evidence hold and illustrate the local workflow. Phase 7 measures workload deadlines.

## Requirements and defect reruns

| Task | Expected and observed | Named checks |
|---|---|---|
| P4.01 | Completion queues once. The final review revisits all live findings and links the original decision and observed handoff. A later borrower statement identifying the requested code as an OTP establishes a final-only violation linked to both turns. | `test_full_conversation_adds_linked_violation`, `test_wait_late_evidence_and_permanent_case` |
| P4.02 | The pinned CPU recognizer preserved channel attribution, timed segments, words, model settings and source. Recorded repayment checks independently compared amount and date. A relevant unattributed segment yielded uncertainty. A regression pairs findings by time so reversed outcomes in two turns cannot corroborate each other. | `test_matched_warning_dropout_and_transcript`, `test_recorded_repayment_quote_compares_both_fields`, `test_unattributed_recording_cannot_establish_speaker`, `test_final_comparison_matches_turn_times` |
| P4.03 | At a controlled clock cutoff of 1,500 ms, the report published after the 500 ms hold with missing verification. A late record resolved it in revision 2. Revision 1 and the single case persisted. Failed recognition produced a failed audio result and a complete report. An injected referral-write failure rolled back the partial publication. Retry reused the saved recognition and published one revision. | `test_wait_late_evidence_and_permanent_case`, `test_audio_dropout_attribution_and_failure_recovery`, `test_publish_failure_reuses_durable_recognition` |
| P4.04 | The actual audio test reproduced loss of negation, preserved the original transfer and published one case. The transcript and the retained clean warning produced the expected distinct evidence. | `test_matched_warning_dropout_and_transcript`, Chrome walkthrough |
| P4.05 | The original sample, historical migration, live reviewer, all six handoff branches and the new reports ran through the cumulative regressions. | `python -m tests.run_regression`, [function inventory](../function-tests.md) |

The first final-review fixture run failed because cloned handoff observations still referenced the source call's transfer ID. The fixture now rewrites that reference together with the call and event IDs. The corrected replay, full regression suite and browser walkthrough passed.
