# Event and evidence contract verification

**Gate passed December 4, 2026.** Application and test revision `9c44e2e`, seed 42. Verification used Windows 11, CPython 3.12.0 x64, SQLite 3.42.0 and local Chrome. The [function inventory](../function-tests.md) covers all 39 project-defined application functions and methods.

## Reproduction

Run these commands from the project root. Use a fresh database path for the first contract command, then repeat it against the same file. Stop each browser demo with Ctrl+C before starting the next.

```sh
python -m unittest discover -v
python -m src contracts --db .audit/review/contracts.db
python -m src contracts --db .audit/review/contracts.db
python -m src evaluate
python -m src evaluate --scenario b --verification absent --loan delayed
python -m src benchmark
python -m src demo --port 0 --db .audit/review/original.db
python -m src demo --scenario b --verification absent --loan delayed --port 0 --db .audit/review/repayment.db
```

## Requirement evidence

| Task | Expected and observed | Automated check |
|---|---|---|
| P1.01 | Stable identities, metadata, typed wire round-trip and deterministic ties. Two records at 8,000 ms remained separately queryable by sequence. The old database opened with its original transcript and report identity. | `test_receipt_order_and_cutoff`, `test_legacy_migration_and_unknown_version` |
| P1.02 | A 3,000 ms verification was absent at disclosure and available after its 8,000 ms delivery. Exact scheduled and remaining amounts differed for the partially paid installment. The date and receipt cutoffs rejected unavailable, expired, future and unrelated facts and retained overlapping candidates. | `test_payload_validation_and_exact_amounts`, `test_receipt_and_effective_date_filter` |
| P1.03 | Published first installment expected and observed USD 945.60 scheduled, USD 0.00 paid, USD 945.60 remaining, due 2015-12-01. Cases b and c each changed exactly one quoted field. Every delivery pair preserved the transcript. The snapshot covers 12 periods, Git blob `5a6c05c33790326041836e79a1fa08027cc175cb`. | `test_source_snapshot_and_isolated_transcripts`, `test_evaluation_and_benchmark_modes` |
| P1.04 | Decision revisions survived restart and retained their original inputs. Duplicate requests left one transfer and one callback for the accepted offer. Multiple findings shared one case. The store rejected a forked revision, a cross-call event-ID conflict, an unaccepted callback and a delivery backdated across a saved decision. | `test_reconstruct_and_group_revisions`, `test_command_intents_and_observations`, `test_receipt_cannot_backdate_a_published_snapshot` |
| P1.05 | Independent references covered all 36 variants. In scenario b with absent verification and a delayed loan, both policies expect a flag at t3. The final labels are inconclusive disclosure, an inaccurate quote and permitted credential behavior, with zero interventions. Deliberately altering a clean transcript and a paid amount produced the corresponding two fixture-check failures. | `test_focused_oracle_and_tampered_reference`, `test_source_snapshot_and_isolated_transcripts` |
| P1.06 | Cumulative suite passed 20 tests with 0 failures, 0 errors and 0 skips. The integration test measured 0.352 s to read the fresh skeleton report and 0.279 s on restart. The separate one-call benchmark measured 125.215 ms from fixture loading to report assembly. | `test_inventory_maps_every_application_function_to_existing_tests`, `test_command_to_report_and_restart`, browser walkthrough below |

## Worked replay and browser walkthrough

The repeated contract command produced identical JSON for call `3b903fc3-ca52-55ba-86b7-ec434cfab26c`. At 5,000 ms the scripted disclosure flag referenced t3 and receipt prefix 4. At 8,000 ms the linked permitted revision included prefix 5 and the success effective at 3,000 ms. After both runs SQLite contained one call, six receipts and two decisions. Integrity check returned `ok` and the foreign-key check returned zero rows.

Chrome opened each fresh demo through the root redirect. The original report showed three turns and a 7.200 s duration. The repayment report showed a 9.000 s duration and the agent's USD 945.60 quote for December 2 at 5.000 s. Its journal contained three turns, one loan receipt and one completion. Both reports displayed **Unevaluated**. The server logged HTTP 302 then 200 for each. The page-error and console logs were empty. The browser tool reused its existing Chrome session for the second navigation.

The contract command demonstrates storage with explicitly scripted decisions. Live policy inference begins in Phase 2. The malformed inputs, conflicting retries and tampered scoring references produced their expected failures. No unexpected application error remained at sign-off.
