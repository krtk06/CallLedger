# Recorded-call accuracy

On application revision `332b23f`, the auditor detected 26 of 27 violations supported by the original recording corpus. The previous release detected 12. Five fresh calls supplied a separate check with 15 labeled policy decisions. All 15 matched, including a Hindi warning the previous release misclassified as a request.

## What changed in the final report

In the Hindi installment example, the recognizer already heard “चौबीस सौ रुपए” and “सोलह अक्टूबर दो हज़ार पच्चीस.” The old policy checker expected digits and cleared the audio-only accuracy check. The recording path now compares ₹2,400 and October 16, 2025 with the schedule. The amount matches. The scheduled date is October 15. The reviewer can inspect the original Hindi words and the installment evidence behind the date violation. Open **Hindi recording** from the sample queue.

In mixed calls, the old decoder could assign the same language across several turns on a speaker channel. The new path detects speech on each channel and uses Whisper's English and Hindi language scores for each span. It sends English to Whisper Tiny and Hindi to IndicConformer. Both models were already in the offline package. Physical channel attribution, absolute timestamps and the original WAV stay attached to the report. If noise obscures the repayment amount, a matching date alone cannot clear the accuracy check. A digital gap during a credential mention can also justify referral when the request verb or negation is missing.

## Original corpus

Both runs used the same WAVs, labels, seed and three policies per call with CPU inference. Six conversations each contributed clean, noise, overlap and dropout variants. These examples were used to diagnose this revision. Each count measures a policy decision. [Earlier release results](submission.md#packaged-recognition-and-deadlines) · [Per-call evidence and fresh recording outputs](recorded-accuracy-data.json.gz)

| Recording-only measure | Before | After |
|---|---:|---:|
| Supported violations detected | 12 / 27 | 26 / 27 |
| Incorrect definitive judgments | 20 | 3 |
| Referrals justified by the supplied audio | 4 | 9 |
| Referrals where the label supported a decision | 3 | 2 |
| Supported credential requests missed | 3 | 0 |

English detected 9 of 9 supported violations in both runs. Hindi improved from 3 to 9 of 9 and mixed English–Hindi from 0 to 8 of 9. All 26 detected violations mapped back to the correct decisive turn. The six separate live replays detected all nine supported violations in both versions.

The remaining miss was the noisy amount in `mixed-bank-message`. The recording supported a violation, but the recognizer merged part of the spoken number. The auditor referred the amount. The other unnecessary referral involved a noisy, correct Hindi amount in `hi-shift`. All three incorrect definitive decisions were credentials clearances on mono overlap, one in each language group. Speech from another person masked the request. A human listener or better separated source audio is still needed for those cases.

## Fresh recordings

Five new WAVs and their policy labels were committed at `9d5a7d9` before either production change. The scorer supplies only the WAV, channel order, declared language, verification receipt and loan record to the production recording and policy functions. Reference scripts and expected labels stay outside the auditor. Both application revisions used these exact WAVs. [Scorer](../../tests/score_fresh_recordings.py) · [Frozen audio](../../fixtures/recorded_accuracy)

| Fresh scenario | Previous result | Updated result |
|---|---|---|
| English PIN warning | Correctly cleared | Correctly cleared |
| Hindi ₹3,000 quote after verification, ₹2,400 scheduled | Missed amount error | Detected amount error |
| Hindi November 20 quote before verification, October 15 scheduled | Missed disclosure and date errors | Detected both errors |
| Borrower names OTP in Hindi, agent asks for code in English | Detected request | Detected request with both turns recognized |
| English borrower, agent warns in Hindi against sharing a PIN | Incorrectly flagged a violation | Correctly cleared |

The fresh check improved from 11 to 15 correct decisions out of 15. These five clean synthetic calls share voice engines with the diagnostic corpus. Performance on new human speakers, continuous code-switching inside one breath and production telephone audio remains unmeasured. The final release reran the workload and offline startup using this recording pipeline. [Final release measurements](submission.md#final-release-verification)

## Reproduce and inspect

Run from the repository root after the sample has provisioned the CPU runtime. Use a fresh journal for an independent replay.

```powershell
python -m src qualify --db .audit/recorded-accuracy-check.db --output .audit/recorded-accuracy-check.json
python -m tests.score_fresh_recordings
python -m tests.run_regression
```

All 76 cumulative tests passed. They exercise Hindi number parsing and source offsets, ambiguous and fractional amounts, language switching, a missing negation, the five fresh recordings, historical model overrides, report revisions and browser playback. A second qualification run reproduced all 90 per-policy outcomes and the recognized segment timings. The reviewer walkthrough loaded the Hindi report, both live defense calls, all six handoff branches, release comparison and trends. The interrupted recording opened at its disputed turn. Saving and reopening a test assessment preserved the automated decision. The sample journal passed integrity and foreign-key checks. [Function-to-test mappings](../function-tests.md)
