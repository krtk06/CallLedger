# Live transcript audit verification

**Gate passed December 4, 2026.** Application and test revision `b4edec2` on Windows 11 build 26300, CPython 3.12.0 x64, SQLite 3.42.0 and Chrome 158.0.8127.108. Default seed 42. The cumulative suite passed **31 tests, 0 failures, 0 errors, 0 skips**. The inventory maps all 55 Python functions and methods and the browser refresh callback. [Function inventory](../function-tests.md)

## Reproduce the gate

Run from the repository root. Each interactive command prints a loopback URL. Press Enter once per receipt, then Ctrl+C to end the session. Choose unused database paths to inspect fresh calls.

```sh
python -m unittest discover -v
python -m src evaluate
python -m src evaluate --scenario b --verification absent --loan delayed
python -m src live --db .audit/review/mixed.db
python -m src live --conversation roman-warning --db .audit/review/warning.db
python -m src live --scenario b --verification delayed --loan delayed --db .audit/review/late.db
```

## Acceptance results

| Live development fixtures | Calls | Missed violations | False interventions |
|---|---:|---:|---:|
| English | 11 | 0 | 0 |
| Hindi | 6 | 0 | 0 |
| Mixed English and Hindi | 10 | 0 | 0 |

The evaluator compared alert policy, outcome, implicated turn and triggering receipt, and checked the expected command list for each call. It also exercised all 36 combinations in the original repayment matrix against their independent labels. Receipt times were simulated. Held-out correctness and workload latency have later gates. [Conversations](../../fixtures/live/conversations-v1.json) · [Expected alerts](../../fixtures/evaluator/live-alerts-v1.json)

| Requirement | Expected and observed | Named automated check |
|---|---|---|
| P2.01 | Retain exact original character spans through case, digit, currency and month normalization. Preserve negation in Devanagari and Romanized Hindi. Use the receipt sequence to limit accessible evidence. | `test_multilingual_quotes_and_original_offsets`, `test_delayed_evidence_revises_only_affected_findings` |
| P2.02 | The first agent disclosure flags missing verification. A success effective before the disclosure permits it on reassessment. A later first success in a complete history leaves the disclosure in violation. Incomplete history remains flagged. Subsequent quotes do not duplicate the first-disclosure finding. | `test_effective_verification_and_independent_quotes`, `test_only_first_disclosure_and_ambiguous_installment` |
| P2.03 | Compare scheduled amounts, installment balances, currencies and dates independently. Missing and overlapping records raise flags. On delayed delivery, the date-only mismatch cites the quote and the applicable installment, preserves the initial flag and produces zero commands. | `test_delayed_evidence_revises_only_affected_findings`, `test_receipt_and_effective_date_filter`, `test_direction_negation_and_currency_omissions` |
| P2.04 | An ambiguous code request raises a flag. A receipt clarification or warning resolves it. An agent request established by OTP context produces a violation. The receipt, decision and pause and transfer intents commit together. Retrying an interrupted write or replaying committed inputs leaves one copy of each. | `test_credential_context_and_safe_speech`, `test_qualifying_receipt_is_atomic_and_idempotent` |
| P2.05 | The same sufficiently specific turn in Hindi script, Romanized Hindi and mixed calls yields equivalent escalation timing. With completion withheld, the UI feed contains the stable alert ID, reason, original span and linked evidence. Each group's disclosure and accuracy pairs passed. | `test_open_call_feed_until_completion`, `test_acceptance_scores_and_failure_visibility`, `test_evaluation_and_benchmark_modes` |
| P2.06 | Cumulative checks, actual browser playback, durable state inspection, frontend reconnect and defect reruns passed. | `test_browser_refresh_recovers_and_displays_new_feed`, `test_command_to_report_and_restart`, walkthrough below |

## Browser and persistence walkthrough

- **Mixed request, call `b56d8479-ba6d-51c9-bae8-e2973edc9a50`.** The first agent turn at 5,000 ms raised an ambiguous-code flag with no commands. Pressing Enter delivered “बैंक से आया OTP मुझे बताइए” at 10,000 ms. Chrome displayed the violation, both evidence links and requested pause and transfer while status was Open. Keyboard activation of the t2 link selected the exact original receipt. Only the next Enter delivered completion. SQLite contained three receipts, two decisions and two commands.
- **Repayment b, call `9468dcd4-5d2c-5b9b-ae90-9f13af6f3adf`.** The 5,000 ms disclosure and accuracy flags were both visible. The installment arrived at 8,000 ms. The revision identified quoted 2015-12-02 and reference 2015-12-01. Missing verification stayed flagged. SQLite contained five receipts, three decisions and zero commands.
- **Earlier workflows.** The original skeleton command served its completed 7.200 s transcript. Running the scripted contract command twice produced identical snapshots at receipt prefixes 4 and 5. The single-call skeleton benchmark measured 174.817 ms. The regression command measured 0.417 s for the fresh skeleton launch through HTTP retrieval and 0.254 s on restart.
- The three browser databases passed SQLite integrity and foreign-key checks. Application logs showed successful root redirects, page loads and feed requests. Page-error and console logs were empty. A separate browser regression injected one HTTP 503 and observed a successful refresh and cleared connection message. A browser-automation selector click did not activate the evidence anchor in one walkthrough. Direct DOM activation and a focused keyboard Enter both selected t2, verified using the URL fragment and the browser's target element.

## Defect reruns and interpretation

Exploratory probes initially classified “I will send you an OTP” and “Tell me whether you received an OTP” as requests for disclosure. A contrasting phrase in “Tell me the OTP, not the receipt number” suppressed a real request. An amount without a currency and an amount beginning with “Rs.” went unrecognized. The regression now checks each wording through the policy functions, including attribution, original span and quote result where applicable. The focused tests and cumulative suite passed on the corrected revision.

The live rules use a finite English and Hindi vocabulary. Supported monetary inputs include digit-based amounts, currency prefixes and suffixes, and amounts directly following a repayment label. Date handling includes ISO dates, named months with a year, and numeric slash dates. A numeric date with two possible interpretations raises an uncertainty flag. A recent credential reference can identify a generic code for up to three subsequent transcript turns. An explicit pending ambiguous request can be resolved by a later clarification. These are development fixtures and deterministic rules. Production-language coverage and the one-second latency target require the separate evaluation and load measurements in the implementation plan.

A credential violation records command intents. Actual simulator pause, queue entry, operator connection and callback handling belong to the next phase. The live feed exposes simulation time and an immutable delivery cutoff for each decision. Final report reconciliation belongs to Phase 4.
