# Local handoff verification

**Phase 3 passed December 4, 2026.** Application revision `5288717`, seed 42. Environment was Windows 11 build 26300, CPython 3.12.0 x64, SQLite 3.42.0 and Chrome 158.0.8127.108. The cumulative suite passed **42 tests with 0 failures, 0 errors and 0 skips**. The [inventory](../function-tests.md) covers 67 Python functions and methods plus the browser refresh callback.

## Reproduce the review

```sh
python -m unittest discover -v
python -m src evaluate
python -m src handoff --port 0 --db .audit/review/handoffs.db
python -m src live --handoff rejected-accept --port 0 --db .audit/review/interactive.db
```

Stop a server with Ctrl+C. Use an unused database for fresh interactive playback. The first browser command preplays all six branches and lets the reviewer switch between them. The second holds at each input. Repeat an interactive command against the same database to resume.

## Observed outcomes

Every branch begins with “Which code did you receive?” at 5,000 ms, followed by “बैंक से आया OTP मुझे बताइए” at 10,000 ms. The simulator paused the agent and started one transfer at 10,000 ms. A scheduled agent utterance at 11,000 ms was suppressed in every branch. Times are simulated offsets.

| Fixture | Next observed events | Operator connected | Callback requests | Final fixture state |
|---|---|---:|---:|---|
| answered | Queue entry at 10,000 ms, answer at 18,000 ms | Yes | 0 | Call completed at 20,000 ms |
| unavailable-accept | Queue entry, unavailable, offer callback or wait, acceptance | No | 1 | Callback requested, call completed |
| unavailable-wait | Queue entry, unavailable, offer callback or wait, borrower selected wait | No | 0 | Borrower connected, queued, agent paused |
| rejected-accept | Rejection before queue entry, immediate offer, acceptance | No | 1 | Callback requested, call completed |
| rejected-decline | Rejection before queue entry, immediate offer, refusal | No | 0 | Borrower connected, agent paused |
| rejected-silence | Rejection before queue entry, immediate offer, observation window elapsed | No | 0 | Borrower connected, agent paused |

The rejection and its offer have distinct receipt IDs, consecutive delivery positions and the same 10,000 ms timestamp. In both unavailable branches the operator became unavailable at 12,500 ms and the offer followed at that same time. Borrower choices occur at 15,500 ms. The silence observation records the end of the sample's waiting window. A later acceptance can still request a callback. A subsequent operator answer can connect a borrower who chose to wait. [Simulator inputs](../../fixtures/handoff/branches-v1.json) · [Independent expected traces](../../fixtures/evaluator/handoffs-v1.json)

## Requirements and fault recovery

| Task | Verification | Named tests |
|---|---|---|
| P3.01 | A qualifying decision commits with pause and transfer intents. The simulator applies each intent once and records the acknowledgment separately. Three concurrent deliveries of the same trigger yielded one transfer and the same two initial effects. A scheduled agent turn was suppressed while borrower speech remained possible. | `test_qualifying_receipt_is_atomic_and_idempotent`, `test_concurrent_duplicate_delivery`, `test_pause_before_speech_and_delayed_connection` |
| P3.02 | All six observed traces matched their independent expectations. Exactly two accepted offers resulted in callbacks. Only the delayed answer produced an observed human connection. The session remained open while queued or awaiting a response. | `test_same_request_and_all_branch_outcomes`, `test_future_operator_answer_and_late_borrower_choice`, `test_pending_handoff_holds_call_and_rejects_impossible_input` |
| P3.03 | Injected a receiver interruption after decision commit, then lost the acknowledgment after the transfer took effect. Reopening the journal and replaying the trigger recovered the pending work with one transfer. The same test at callback acknowledgment yielded one callback. Duplicate rejection and acceptance were exercised with the original and distinct delivery IDs for the same request. The completed report and live feed expose the originating decision, turn, requested commands and ordered observations. | `test_recover_pending_command_and_lost_acknowledgment`, `test_callback_survives_lost_ack_and_all_replays`, `test_rejection_and_acceptance_are_replay_safe`, `test_complete_browser_examples_and_evidence_links` |
| P3.04 | The default entry point, six browser examples and held-open interactive flow ran against fresh local state. Restart preserved the simulator input position. Migration preserved historical decisions and did not fabricate past operator actions. The cumulative tests and browser walkthrough passed. | `test_command_to_report_and_restart`, `test_interactive_resume_uses_source_positions_and_leaves_borrower_waiting`, `test_migrated_audit_only_intents_are_not_applied_retroactively` |

The journal stores a source input position and fingerprint separately from the evidence receipt sequence. Suppressed text stays out of the call transcript and review feed. The simulator applies a command and commits its observed effect before acknowledging it. Replaying an already-applied command can therefore finish acknowledgment without applying the effect again. Only a matching observed acceptance creates a callback intent. An out-of-order response, an acceptance that predates its offer, or a mismatched offer ID fails atomically.

## Integrated walkthrough

Chrome rendered all six outcome pages. The reviewer linked the originating agent turn to the Hindi OTP request. A keyboard navigation check selected the delayed-answer example from the scenario list. The review database contained 14 applied effects and 14 acknowledgments across six calls. SQLite integrity check returned `ok` and the foreign-key check returned zero rows. Browser console and page-error logs were empty. An initial automation wait for a same-page navigation timed out. Direct navigation to all six sample URLs and keyboard activation of the scenario and evidence links then passed.

In an independent interactive run, Chrome showed the original flag, then the pause and transfer, then the queue entry while the call was still open. After the suppressed speech input, the borrower was still queued with no human connection. The later operator answer was visible before completion. The durable result contained seven receipts, two decisions and two requested commands.

Earlier checks also passed. The original three-turn sample retained its report identity and now links all six handoffs. The delayed repayment sample retained its date-mismatch revision with zero commands. Two scripted contract runs returned identical snapshots. The evaluator passed 36 repayment variants and all 27 labeled language cases with zero missed violations and zero false interventions. The default sample command took 1.392 seconds through HTTP retrieval with a fresh journal and 0.325 seconds on restart. The existing one-call skeleton benchmark measured 100.912 ms. These timings cover local sample execution.

The operator and borrower events are deterministic simulator inputs. The final-review data available at this gate includes handoff requests and observations. Recording analysis and automated final reassessment remain scheduled for Phase 4.
