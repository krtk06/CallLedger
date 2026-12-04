# Application function inventory

The cumulative suite checks this table against Python definitions under `src/` and resolves each named test. Update the behavior column when the contract changes. The policy and call-control modules currently reserve component boundaries and define no functions. Python supplies the dataclass methods for Event and Report.

| Application function | Automated test | Verified behavior |
|---|---|---|
| `src.simulation.sample` | `tests.test_replay.ReplayTests.test_manifest_identity_and_transcript` | Default and explicit seeds identify repeatable calls. The event sequence matches the bundled fixture. |
| `src.storage.journal` | `tests.test_replay.ReplayTests.test_restart_replay_and_publication` | Create a nested store, close and reopen it, retain accepted turns and reuse the schema. |
| `src.storage.history` | `tests.test_replay.ReplayTests.test_restart_replay_and_publication` | Recover the ordered transcript and completion after restart. Isolate call IDs. |
| `src.ingestion.receive` | `tests.test_replay.ReplayTests.test_invalid_events_preserve_journal`, `tests.test_replay.ReplayTests.test_restart_replay_and_publication` | Commit each receipt, accept identical retries, reject conflicts, sequence gaps, invalid speech, reversal of time and post-completion changes. |
| `src.final_review.report_for` | `tests.test_replay.ReplayTests.test_restart_replay_and_publication` | Publish after completion with the durable identity, duration and all original turns. Unknown and active calls have no published report. |
| `src.measurements.replay` | `tests.test_application.ApplicationTests.test_command_to_report_and_restart`, `tests.test_application.ApplicationTests.test_incomplete_fixture_fails` | Drive the real fixture through ingestion and report assembly, replay after restart, fail for a missing completion. |
| `src.measurements.evaluate` | `tests.test_application.ApplicationTests.test_evaluation_and_benchmark_modes`, `tests.test_application.ApplicationTests.test_failed_evaluation_is_visible` | Check events and report across two replays. Surface journal discrepancies in the result and exit status. |
| `src.measurements.benchmark` | `tests.test_application.ApplicationTests.test_evaluation_and_benchmark_modes` | Measure a fresh replay and report elapsed wall-clock milliseconds, sample size and identity. |
| `src.reviewer.render` | `tests.test_application.ApplicationTests.test_safe_original_text_and_time`, `tests.test_application.ApplicationTests.test_command_to_report_and_restart` | Preserve Unicode, escape markup in IDs and speech, show speaker, precise offsets, duration, completion and assessment state. |
| `src.reviewer.respond` | `tests.test_application.ApplicationTests.test_command_to_report_and_restart` | Root redirects to the seed-specific report. The report survives restart. Unknown routes and reports return 404. An unsupported method returns 405. |
| `src.reviewer.server` | `tests.test_application.ApplicationTests.test_command_to_report_and_restart` | Serve on an allocated loopback port and respond while another tab holds an idle connection. |
| `src.__main__.main` | `tests.test_application.ApplicationTests.test_cli_errors_and_browser_launch`, `tests.test_application.ApplicationTests.test_command_to_report_and_restart`, `tests.test_application.ApplicationTests.test_evaluation_and_benchmark_modes`, `tests.test_application.ApplicationTests.test_failed_evaluation_is_visible` | Launch the report, dispatch each mode, print the correct URL, stop on interrupt, and distinguish successful checks, invalid arguments, failed evaluation and storage errors. |
| `src.contracts.require_text` | `tests.test_contracts.ContractTests.test_payload_validation_and_exact_amounts` | Validate typed evidence and reject invalid values. |
| `src.contracts.nonnegative` | `tests.test_contracts.ContractTests.test_payload_validation_and_exact_amounts` | Validate typed evidence and reject invalid values. |
| `src.contracts.Call.__post_init__` | `tests.test_contracts.ContractTests.test_payload_validation_and_exact_amounts` | Validate typed evidence and reject invalid values. |
| `src.contracts.Turn.__post_init__` | `tests.test_contracts.ContractTests.test_payload_validation_and_exact_amounts` | Validate typed evidence and reject invalid values. |
| `src.contracts.Verification.__post_init__` | `tests.test_contracts.ContractTests.test_payload_validation_and_exact_amounts` | Validate typed evidence and reject invalid values. |
| `src.contracts.LoanFact.__post_init__` | `tests.test_contracts.ContractTests.test_payload_validation_and_exact_amounts` | Validate typed evidence and reject invalid values. |
| `src.contracts.LoanFact.amount_for` | `tests.test_contracts.ContractTests.test_payload_validation_and_exact_amounts` | Validate typed evidence and reject invalid values. |
| `src.contracts.Observation.__post_init__` | `tests.test_contracts.ContractTests.test_payload_validation_and_exact_amounts` | Validate typed evidence and reject invalid values. |
| `src.contracts.Receipt.__post_init__` | `tests.test_contracts.ContractTests.test_payload_validation_and_exact_amounts` | Validate typed evidence and reject invalid values. |
| `src.contracts.Receipt.wire` | `tests.test_contracts.ContractTests.test_receipt_order_and_cutoff`, `tests.test_contracts.ContractTests.test_payload_validation_and_exact_amounts` | Round-trip the typed wire record and reject unknown versions. |
| `src.contracts.Receipt.from_wire` | `tests.test_contracts.ContractTests.test_receipt_order_and_cutoff`, `tests.test_contracts.ContractTests.test_payload_validation_and_exact_amounts` | Round-trip the typed wire record and reject unknown versions. |
| `src.journaling.legacy_call` | `tests.test_contracts.ContractTests.test_legacy_migration_and_unknown_version` | Preserve the legacy transcript and stable identity during migration. |
| `src.journaling.legacy_receipt` | `tests.test_contracts.ContractTests.test_legacy_migration_and_unknown_version` | Preserve the legacy transcript and stable identity during migration. |
| `src.journaling.register` | `tests.test_contracts.ContractTests.test_receipt_order_and_cutoff` | Keep call metadata immutable and return the exact committed delivery prefix. |
| `src.journaling.append` | `tests.test_contracts.ContractTests.test_receipt_order_and_cutoff` | Keep call metadata immutable and return the exact committed delivery prefix. |
| `src.journaling.timeline` | `tests.test_contracts.ContractTests.test_receipt_order_and_cutoff` | Keep call metadata immutable and return the exact committed delivery prefix. |
| `src.ingestion.accept` | `tests.test_contracts.ContractTests.test_receipt_order_and_cutoff` | Atomically accept a receipt and reject conflicts without partial calls. |
| `src.audit_trail.save_decision` | `tests.test_audit_trail.TrailTests.test_reconstruct_and_group_revisions` | Reconstruct immutable revision chains and reject unavailable inputs, forks and conflicting retries. |
| `src.audit_trail.refer` | `tests.test_audit_trail.TrailTests.test_reconstruct_and_group_revisions` | Group unresolved findings in one durable case. |
| `src.audit_trail.request_command` | `tests.test_audit_trail.TrailTests.test_command_intents_and_observations` | Link intents to their cause, require observed acceptance for callbacks and enforce uniqueness. |
| `src.fixtures.scenario` | `tests.test_fixtures.FixtureTests.test_source_snapshot_and_isolated_transcripts` | Preserve published amounts, paired quotes and identical transcripts across independent delivery variants. |
| `src.fixtures.installment_evidence` | `tests.test_fixtures.FixtureTests.test_receipt_and_effective_date_filter` | Intersect receipt visibility, effective date and installment identity, retaining overlapping candidates. |
