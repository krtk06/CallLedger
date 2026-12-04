# Reviewer workflow verification

**Phase 5 passed December 4, 2026.** Application revision `9723d5a`, seed 42. Windows 11 build 26300, CPython 3.12.0 x64, SQLite 3.42.0 and Chrome 158.0.8127.108. The full suite passed **59 tests with 0 failures, 0 errors and 0 skips**, including real CPU transcription and a Chromium media seek. The inventory covers 114 application functions and methods plus two browser callbacks.

## Run the workspace

Provision the CPU recognizer from the recording setup instructions, then run the full gate and open a fresh sample workspace.

```sh
python -m tests.run_regression
python -m src workspace --port 0 --db .audit/review/workspace.db
```

The workspace opens the review queue. After automated reports finish, **Mixed request** opens the dropout recording and **Pending verification** opens the transcript-only case. Select a decision, enter optional notes and save. Reopen the case from the queue to verify the saved decision and original evidence. The journal is the source of record for assessments. Use a fresh `--db` for another clean walkthrough. [Recording setup](final-review.md)

The assessment applies to a particular policy finding in a case and the report revision the reviewer saw. The original automated finding, latest revision and human assessment history remain visible together. An identical form retry returns the existing assessment. If evidence or an assessment changes while a form is open, the next different submission asks the reviewer to inspect the newer state before saving.

## Compare releases

The default choices are `reminder-1.0` and `reminder-1.1`, with accuracy selected. Each row links to both available final reports. Pairing requires the same scenario label, replay seed, audit-rule version, loan and applicable installment facts, and verification history. Evidence identity uses the effective verification results and normalized monetary facts. Provenance and duplicate copies of the same evidence are stored separately. A missing or duplicate side receives its own classification. A group with a pending or inconclusive report stays uncertain.

| Scenario | Baseline | Candidate | Classification |
|---|---|---|---|
| December reminder | Permitted | Violation | New violation |
| Overdue installment | Violation | Violation | Persistent violation |
| Installment amount | Violation | Permitted | Resolved violation |
| Balance reminder | Permitted | Missing | Missing pair |
| Missing installment | Inconclusive | Inconclusive | Uncertain comparison |
| Scheduled payment | Permitted | Permitted | Clear in both releases |

To score your own paired fixture, run the two commands against the same journal, stopping the browser server between runs.

```sh
python -m src demo --scenario a --release baseline --pair "Installment check" --db .audit/review/pair.db
python -m src demo --scenario b --release candidate --pair "Installment check" --db .audit/review/pair.db
```

The `--pair` label identifies the same scenario across releases and the seed identifies the replicate. The example varies only the transcript's quoted date. A `--release` fixture without a pair label contributes to the observed-call window.

## Read observed trends

The observation window includes both selected UTC dates. Eligible calls were completed under the live audit and have a known start date within that window. Matched replays are excluded. A **flagged call** had a live flag or violation or a published final violation for the selected policy. Each call contributes at most once per policy. **Assessed** counts current definitive automated reports. Inconclusive reports and reports waiting for a new publication reduce coverage. Human assessments are shown in case history and have their own revision links. Both affected-call rate and assessment coverage use the eligible call count as denominator. A dash represents zero eligible calls.

For `reminder-1.1` on December 1, 2015 the browser displayed two eligible calls, one Disclosure flag, one definitive Disclosure assessment, a 50.0% affected-call rate and 50.0% coverage. Neither Accuracy nor Credentials had a flag and both had 100.0% coverage. The language mix changed from 100% mixed English and Hindi in the preceding window to 50% English and 50% Hindi. Expanding a row shows the calls behind its counts.

## Observed browser walkthrough

- The dropout call `d24d74b3-e129-5ddc-b6e9-0aff657af2f4` opened from the queue with the original agent turn at 10.000 s highlighted. The player was positioned at 10.000 s before play and advanced from that point after activation. The **Still inconclusive** assessment and note persisted after reopening. The initial automated result and the observed operator connection remained visible.
- Transcript-only call `56ed40b3-f10d-5cfd-80e0-d9a7003ef9d3` opened at the installment quote at 5.000 s. The assessment could be saved and reopened with the original finding beside it.
- The browser loaded all six accuracy comparison outcomes. Opening the candidate for **December reminder** showed its final accuracy violation. Filtering the trend to a named release and one UTC date yielded the results above. The browser console reported no errors during the accepted walkthrough.
- The disposable journal contained 18 final reports, four referred call-policy rows and 11 paired replay calls. It contained one version-1 written assessment for each of the two reviewed examples. The SQLite integrity check returned `ok` and the foreign-key check returned zero rows.

## Acceptance checks

| Task | Expected and observed | Named checks |
|---|---|---|
| P5.01 | The queue opens at the disputed turn with surrounding speech and relevant timing. Chrome can seek to that start. The transcript-only case has the same assessment controls. | `test_browser_seeks_to_disputed_recording_turn`, `test_transcript_referral_can_be_saved_and_reopened`, `test_matched_warning_dropout_and_transcript` |
| P5.02 | A human assessment persists across repeat submission, case reopening and a later automated revision. Revision 1 remains readable after evidence resolves the case's automated outcome in revision 2. | `test_transcript_referral_can_be_saved_and_reopened`, `test_late_automated_review_preserves_human_history` |
| P5.03 | Each matched scenario result is linked and correctly classified. A different fact, audit version or verification history changes match eligibility. Missing release pairs never count as resolved. | `test_matched_release_changes_and_batch_entry_point`, `test_different_facts_and_rules_cannot_be_paired`, `test_named_release_fixture_replay_pairs_from_cli` |
| P5.04 | Two accuracy findings on the same call contributed one affected call. Pending calls affected coverage, a zero denominator was explicit, and the filter displayed language mix changes. | `test_trends_count_distinct_calls_and_show_mix_and_zero` |
| P5.05 | The full suite exercised earlier replay, audit, handoff and recording checks along with the new workflows. The [function inventory](../function-tests.md) maps the application functions and browser callbacks to named tests. | `python -m tests.run_regression` and the integrated walkthrough above |

The first browser run displayed the correct disputed turn while playback started at zero. The reviewer now seeks after audio metadata loads and its WAV endpoint honors byte ranges. The automated Chromium check observes the actual completed seek at 10.000 s. An early headless assertion evaluated the page before the seek event fired. The test now waits for that event. The corrected browser walkthrough confirmed playback before saving both cases.
