# Event and evidence contracts

## Reproduce a delivery

The four English conversations share an opening and a borrower reply. Each quotes one installment at 5,000 ms and completes at 9,000 ms. Choose each record's delivery independently with `--verification` and `--loan`. Each accepts `on-time`, `delayed` or `absent`. The four conversations and nine delivery pairs produce 36 fixture variants.

| Scenario | Quote at turn t3 | Reference |
|---|---|---|
| a | Scheduled USD 945.60 due December 1 | Published first installment |
| b | Scheduled USD 945.60 due December 2 | Same installment, date-only difference |
| c | Scheduled USD 946.60 due December 1 | Same installment, amount-only difference |
| d | Remaining USD 845.60 due December 1 | Synthetic installment with USD 100.00 already paid |

All dates in these conversations are in 2015. Open a transcript with `python -m src demo --scenario b --verification absent --loan delayed`. Inspect the independent expectations for that combination with `python -m src evaluate --scenario b --verification absent --loan delayed`. The evaluator compares the persisted inputs with reference transcripts, speakers, effective facts, delivery times and quote labels. The returned policy outcomes and interventions are expectations for later policy evaluation.

## Receipt order and effective time

A version 1 envelope contains its globally unique event ID, call ID, kind, occurrence and receipt offsets in integer milliseconds, a delivery sequence and a typed payload. Each call records the scenario, language group, agent release and rule version. Repayment calls also carry their UTC start, loan ID and installment ID. The seed and scenario configuration determine a stable call ID. Per-call event suffixes identify logical inputs independently of their delivery position.

1. Deliver receipts in contiguous sequence starting at 1. Receipt time is nondecreasing. When times tie, sequence establishes exactly what the auditor had received. The fixture generator preserves slot order for tied deliveries. In the double-delay variant, verification arrives immediately before the installment at 8,000 ms. A decision can cite either prefix.
2. A turn has its own contiguous transcript sequence, stable turn ID, speaker, original text and optional half-open audio span in milliseconds. Transcript turns arrive in speaking order. Completion closes speech. Verification, installments and simulator observations may still arrive after completion.
3. Verification has its own effective time and source. Success or failure is independent of delivery. The `complete_history` flag describes whether the source accounts for verification history through that effective instant. Equal effective and disclosure times alone do not establish prior success. Receipt order establishes visibility only.
4. A decision stores its simulation time and last included receipt sequence. Its linked turns and evidence must belong to that call and already be visible. Earlier occurrence times are valid on a newly delivered record. Backdating its receipt across a saved decision is rejected. Identical delivery retries are accepted, including after restart. Reusing an ID with changed content fails atomically.

## Installment evidence and provenance

The bundled snapshot projects all 12 published periods onto their period number, start and due dates, scheduled amount, amount paid and outstanding installment amount. Currency is USD with two decimal places. The amounts are serialized as decimal strings and compared as Python decimals. The first period begins November 1, 2015. Its published scheduled and outstanding amounts are USD 945.60, with USD 0.00 paid. The fixture uses the installment outstanding field for a balance quote. [Bundled snapshot](../fixtures/sources/fineract-schedule-v1.json) · [Published schedule response](https://demo.mifos.io/api-docs/apiLive.htm#loanschedule)

The simulation starts each repayment call at noon UTC on November 30, 2015. Its declared applicability interval is November 1 inclusive through December 2 exclusive, including the scheduled due date. This interval is a fixture choice. A lookup intersects the call's loan and installment IDs, the date when the turn occurred and the receipt cutoff. Zero candidates represent missing evidence. Multiple applicable candidates remain available for resolving ambiguity. The partially paid record and all verification histories are synthetic. [Simulator inputs](../fixtures/contracts/replays-v1.json)

## Inspect a decision

Run `python -m src contracts` twice. The example uses a dedicated journal at `.audit/contracts.sqlite3`. It prints both scripted decisions, read back from SQLite, and all receipts visible at each decision. The first cites the disclosure. The revision cites that same turn and the newly arrived success record. The final call completion occurs after both decisions. Use `--db` to select a different journal.

The `decisions` table holds immutable revision chains. Every row carries policy, outcome, reason, implicated turn IDs, evidence IDs, decision time, delivery cutoff and finding identity. Each successor points to its predecessor. The `commands` table records requested actions. Simulator observations are separate inbound receipts. The journal enforces one transfer per call and one callback per accepted request identity. An accepted observation must be from the same call. A review case is keyed by call ID and links to the roots of all its referred findings.

The simulator reads the replay specifications and source facts. The auditor receives the call and the delivered receipts. The evaluator alone loads clean transcript references and scoring labels. The original skeleton sample still uses its stable report ID. Opening a previous skeleton journal upgrades it transactionally, retains its original rows and materializes versioned receipts. Missing historical metadata is recorded as unknown. [Evaluator manifest](../fixtures/evaluator/expectations-v1.json)
