# CallLedger implementation plan

**Status** — Phases 0–10 have recorded verification. The offline package passes the steady traffic, burst and recovery, report deadline, and fresh startup gates. [Final release verification](./docs/verification/submission.md#final-release-verification)

**Deliverable** — A reproducible local audit of loan repayment reminder calls for Yubi’s fourth campus challenge. A reviewer must be able to trace an alert from the words the agent used through any intervention, final report and human assessment. A quality engineer must be able to reproduce the same scenario across releases and inspect observed policy trends.

**Sources** — [Product requirements](./PRD.md), [technical requirements](./TRD.md), and the approved decisions in the Codex chat “Yubi voice agent safety audit”. The challenge sets the daily scale and submission constraints. The repayment policies, languages, intervention behavior and measurement protocol come from the project review.

## Decisions carried forward

| Area | Agreed behavior | Where to verify |
|---|---|---|
| Live and final inputs | Audit timestamped, speaker-labeled transcript turns during the call. Review the whole conversation, records and optional recording after completion. Preserve the evidence available to each decision. | Phases 2, 4 |
| Authority | Early disclosure and inaccurate quotes raise alerts. Only an established agent request for the borrower’s PIN or OTP pauses the agent and immediately initiates transfer. Ambiguous “code” requests raise a flag while the call continues. | Phases 2–3 |
| Human handoff | Use a local simulator. Keep the borrower connected and agent paused during transfer. On unavailability offer callback or continued waiting. On rejection offer callback immediately. Create a callback only on borrower acceptance. | Phase 3 |
| Languages | Apply all three policies to English, Hindi and mixed calls. Carry context across language switches. Accept Devanagari and Romanized Hindi in live turns. | Phases 2, 4, 6 |
| Evidence | Use synthetic verification histories and bundled synthetic and published Fineract loan facts. Model on-time, delayed and missing evidence. Reassess using the facts effective when the agent spoke. | Phases 1–2, 4–5 |
| Uncertainty | Queue inconclusive final cases for local browser review. Keep the automated evidence and finding alongside a separate, durable human assessment. | Phases 4–5 |
| Release comparisons | Compare paired scenarios under identical facts and audit rules. For observed calls, report distinct affected calls and assessment coverage by release, policy and time window. | Phase 5 |
| Recording evaluation | Compare clean, noisy, overlapping and dropout recordings for each of the three language groups. Score against both the reference event and what can be established from the supplied audio. | Phases 4, 6 |
| Performance | At least 95% of live alerts available to reviewers within 1,000 ms. Compare 100,000 calls/day over 24 and 10 hours plus burst and recovery. Derive separate transcript and recording deadlines on the Intel Core i5-1240P, CPU only. | Phase 7 |
| Delivery | One documented build-and-run command on sample data within three minutes. Modular source, automated tests, reproducible dependencies, README and separate submission report of at most 800 words including the AI assistance audit log. | Phases 0, 8 |

## Proposed implementation choices

The review approved the behaviors above. Language, database, speech model and numerical final deadlines were left to implementation or measurement.

- Use Python for the simulator, deterministic policy checks, report worker and benchmark harness. Start with SQLite for durable local state, one writer with short transactions, and a small HTTP service serving a local browser interface. An indexed alert feed can support both the reviewer and a measurement client. Verify the storage choice under concurrent reads and writes in Phase 7.
- Keep live processing separate from CPU-heavy recording jobs. Process events serially per call. Limit audio worker count and tune it on the reference machine. Reuse the policy evaluator across paths so a difference can be traced to evidence or attribution.
- Start with explicit rules, normalized text and short conversation history for policy decisions. Retain original text and spans, including negation. Start the audio proof with a pinned multilingual CPU recognizer that produces timestamps. Compare candidate models using policy meaning, attribution, latency and memory before locking model and settings. For a controlled two-channel recording, a documented channel-to-speaker mapping is suitable. For single-channel audio, evaluate speaker assignment and refer uncertain attribution.
- Keep simulation time for policy ordering and monotonic elapsed time for latency. Never use a simulated timestamp to claim a wall-clock performance result.

## Execution order and handoff

| Phase | Requires | Deliverable to inspect | Requirement |
|---|---|---|---|
| 0 · Runnable skeleton | PRD and TRD | One seeded call opens as a report in the browser | [Repository and handoff](./TRD.md#repository-and-handoff) |
| 1 · Event and evidence contracts | 0 | Replay fixtures, evidence history and evaluator labels | [Repayment evidence](./TRD.md#apache-fineract-repayment-evidence) |
| 2 · Live decisions | 1 | Alerts appear at the decisive turn while the call is open | [Policy decisions and tests](./TRD.md#policy-decisions-and-tests) |
| 3 · Handoff | 2 | Replayable pause, transfer and borrower-choice traces | [Local handoff simulator](./TRD.md#local-handoff-simulator) |
| 4 · Final review | 2 for core work, 3 for the integrated handoff check | Transcript and recording reports with evidence revisions and referrals | [Call inputs](./TRD.md#call-inputs) |
| 5 · Browser workflows | 3 and 4 | Saved reviewer assessment, paired release results and observed-call trends | [Case review and release comparisons](./TRD.md#case-review-and-release-comparisons) |
| 6 · Correctness evaluation | 5 | Held-out results by policy, language and recording condition | [Recording evaluation](./TRD.md#recording-evaluation) |
| 7 · Capacity and deadlines | 6 | Latency distributions, backlog curves and two measured deadlines | [Scale and evaluation](./TRD.md#scale-and-evaluation) |
| 8 · Submission | 7 | Timed sample run, README, submission report and defense walkthrough | [Repository and handoff](./TRD.md#repository-and-handoff) |

Phases 0 → 1 → 2 establish a working transcript audit. Phases 3 and 4 can then proceed independently against the same event contract. Phase 5 integrates both. Phase 6 qualifies correctness before Phase 7 produces performance claims. Phase 8 verifies the shipped package. Begin collecting actual AI-use notes in Phase 0.

For each phase, mark its tasks complete only after the exit check passes. Record the run command, seed or fixture IDs, expected and actual results, and any unresolved discrepancy. A subsequent implementer can resume at the first unchecked task whose prerequisites are satisfied. Paths below describe planned components.

Use the task ID in test reports and handoffs. For example, a Phase 1 result can record `P1.03 | fixture fineract-period-1 | expected USD 945.60 due 2015-12-01 | actual … | evidence …`. Keep gates unchecked until the integrated checks have run.

### Worked replay for delayed verification

Use one disclosure turn and vary only the verification record. Times below are offsets within a synthetic call. Save the turn and the record under distinct event IDs so that each revision can cite its inputs.

| Replay step | What the auditor can establish | Expected observable result |
|---|---|---|
| At 5 s the agent states the balance. No verification record has arrived. | The disclosure is known. Prior verification is unknown. | Flag missing verification evidence and keep the call active. |
| At 8 s a success arrives with effective time 3 s. | Verification preceded disclosure. | Append a permitted assessment linked to both events. The original live flag remains visible. |
| Replay with success effective at 7 s and a complete history establishing this was the first success. | Verification followed disclosure. | Record an early-disclosure violation. The live agent continues. |
| Replay with the record withheld through final publication. Deliver the 3 s success after referral. | The automated report was inconclusive when published. The late record resolves the timing. | Create one review case, append the reassessment to that case and preserve any human assessment. |

## Verification required at the end of every phase

Apply these checks to the integrated application as it exists at the end of each phase, starting with Phase 0. When parallel work is integrated, repeat the checks on the combined revision.

1. **Verify every function.** Inventory each project-defined application function and method, including internal helpers, route handlers, callbacks and worker entry points. Update the inventory for every addition, change, rename or removal. Map each function to a named automated test and the behavior it asserts. A direct unit test or a test through the real caller is appropriate if an incorrect result or side effect would make that test fail. Cover normal behavior and applicable boundaries, invalid inputs and failure paths. For example, a duplicate callback acceptance must still leave exactly one callback record.
2. **Run the cumulative suite.** From Phase 0 onward, maintain one documented regression command that returns a failure status when a required check fails. Run every implemented unit, integration, invariant and end-to-end test, plus the acceptance scenarios and benchmarks due by this phase. Compare the test results with the PRD, TRD and each applicable phase exit check. Treat a missing test mapping, skipped required check or untested acceptance criterion as an incomplete phase.
3. **Exercise the running application.** Start it through the documented entry point with fresh sample state. Drive all available workflows end to end, including earlier phases, and check user-visible results and persisted state. In Phase 0, replay a call and open its report. As features land, extend this run to live alerts, each transfer outcome, recorded and transcript-only reviews, saved assessments and release comparisons. Inspect application, worker and browser errors during the run and distinguish expected simulated failures from application defects.
4. **Fix and retest.** For each unexpected result, capture the failing input, reproduction steps, expected and actual behavior, and relevant error output. Fix the defect, add or strengthen a regression assertion, rerun the failing case, then repeat the full suite and application walkthrough on the corrected revision. Keep the phase open while a required check fails, is blocked or has an unexplained error.
5. **Record evidence before signing off.** Record the phase, revision, environment, commands, fixture IDs, function-to-test mappings, requirement-to-test mappings, pass/fail/skip totals, walkthrough observations and defect rerun results. Link the evidence from the phase completion checkbox. A phase passes when every function has verified behavior, all applicable requirements pass and the application run has no unexplained errors.

### Phase 0 — Establish the runnable skeleton

**Input:** Approved PRD and TRD. **Output:** A clean-start skeleton and repeatable event replay.

- [x] **P0.01** Create modules under `src/` for simulation, ingestion, policy decisions, call control, final review, storage, reviewer UI and measurements. Put automated checks under `tests/`. Pin runtime dependencies and document the local setup.
- [x] **P0.02** Define one project entry point with a small default demo, reproducible sample data and separate full evaluation and benchmark modes. Keep model acquisition, asset sizes and cold-start assumptions explicit. Start a timer around the complete sample build-and-run command from the first working build.
- [x] **P0.03** Pass one synthetic call through turn receipt, durable storage, call completion and browser-visible report. Include a fixture manifest and an AI assistance log with the task, assistance used and how the result was verified.

**Exit check:** A second run with the same seed reproduces the same call events and report identity. A new developer can locate the entry point, tests and evidence for that run.

- [x] **P0.04** Complete the [end-of-phase verification](#verification-required-at-the-end-of-every-phase) and link the [passing results for this revision](./docs/verification/runnable-skeleton.md).

### Phase 1 — Build event, evidence and fixture contracts

**Input:** Phase 0. **Output:** Versioned replay fixtures and a queryable history.

- [x] **P1.01** Give each event a stable event ID, call ID, event type, occurrence time and receipt time. Include turn ID, speaker, original text, sequence and optional audio offsets on turns. Associate calls with scenario, language group, agent release and audit-rule version. Document ordering and tie handling for events with indistinguishable timestamps.
- [x] **P1.02** Model verification success or failure with call and effective time. Model loan facts with loan and installment IDs, validity interval, currency, exact decimal amounts, due date, scheduled amount, paid amount and remaining balance. Store source and receipt time. Make quote type explicit so a balance quote compares with balance and a scheduled amount with scheduled amount.
- [x] **P1.03** Bundle a fixed snapshot of the published Fineract schedule with provenance and applicability dates. Use the first-period USD 945.60 due December 1, 2015 example from the TRD. Pair a correct quote with a date-only mismatch and include an independent amount-only mismatch. Generate on-time, delayed and absent record variants against identical turns.
- [x] **P1.04** Persist decisions with policy, outcome, reason, implicated turns, evidence IDs, decision time and revision linkage. Record requested commands and observed simulator events separately. Enforce uniqueness for inbound event IDs, transfer per call, callback per accepted request and queue case per call. Group multiple unresolved findings under their case.
- [x] **P1.05** Separate evaluator-only expectations and clean references from auditor inputs. Keep expected alert turns, effective facts, speaker labels for scoring, expected interventions and final outcomes in the evaluator manifest.

**Exit check:** Replay duplicate events and delayed records. Inspect exactly what the auditor knew before and after receipt. The original decision remains reconstructable, and the evaluator can independently identify the expected result.

- [x] **P1.06** Complete the [end-of-phase verification](#verification-required-at-the-end-of-every-phase) and link the [passing results for this revision](./docs/verification/event-contracts.md).

### Phase 2 — Deliver the live transcript audit

**Input:** Phase 1 contracts and fixtures. **Output:** Reviewer-visible live alerts and qualifying intervention decisions.

- [x] **P2.01** Evaluate each turn with only the events already received. Normalize dates, monetary expressions and Hindi script or spelling variants while retaining original evidence. Track speaker, preceding references to credentials, pending ambiguous requests and the turn that resolves each one.
- [x] **P2.02** For disclosure, identify the first agent turn revealing loan details and compare it to successful verification effective before disclosure. Flag missing evidence. Upon receipt, recompute that decision using event time. A later successful verification cannot authorize an earlier disclosure.
- [x] **P2.03** For accuracy, compare each quoted amount and date independently to the applicable installment. Emit a mismatch with quoted and reference values, or flag the missing or ambiguous record. Re-evaluate when relevant records arrive.
- [x] **P2.04** For credentials, distinguish requests, warnings, borrower speech and ambiguous code references. Link a clarification to its original request. Publish alerts with a stable ID and cause turn through the same feed consumed by the UI.
- [x] **P2.05** Withhold call-end during a replay and observe the alert. Test explicit PIN and OTP requests, “Never share your OTP”, borrower questions, receipt-reference clarification and prior OTP context. Replay “Which code did you receive?” followed by the TRD’s Hindi request or warning in both scripts, including spelling variants. Run disclosure and accuracy pairs in all three language groups too.

**Exit check:** Each alert appears at its expected turn with the right speaker, reason and evidence links. Both Hindi scripts yield the same decision and intervention turn. A disclosure or quote finding produces zero call-control commands.

- [x] **P2.06** Complete the [end-of-phase verification](#verification-required-at-the-end-of-every-phase) and link the [passing results for this revision](./docs/verification/live-audit.md).

### Phase 3 — Implement pause, transfer and borrower choice

**Input:** Confirmed credential decisions from Phase 2. **Output:** An observable, replay-safe local handoff.

- [x] **P3.01** Persist the triggering decision and pending control action together. Apply the pause before the next simulated agent utterance and immediately initiate transfer. Use stable command identities on retries. Retain the request, queue entry, rejection, connection, offer and borrower response as distinct events.
- [x] **P3.02** Drive the following state transitions with deterministic operator and borrower inputs. Only the simulator’s observed connection counts as a successful handoff.

| Input after a qualifying request | Expected trace or state |
|---|---|
| Delayed operator answer | Agent paused → transfer requested → borrower waiting → operator connected. No agent speech during the wait. |
| No operator, callback accepted | Offer callback or wait → acceptance → exactly one callback request. |
| No operator, borrower waits | Retain the queue entry and pause. Zero callbacks. |
| Service rejects before queue entry | Record rejection → offer callback immediately with agent paused. Acceptance creates one request. Refusal or silence creates zero. |

- [x] **P3.03** Replay the detection, rejection and acceptance events, including a simulated retry between command persistence and acknowledgment. Assert one transfer attempt and the same callback count. Expose the causal turn and ordered trace to final review.

**Exit check:** The same credential request demonstrates all branches locally without telephony credentials. No replay resumes agent speech while transfer is pending or duplicates an external action.

- [x] **P3.04** Complete the [end-of-phase verification](#verification-required-at-the-end-of-every-phase) and link the [passing results for this revision](./docs/verification/local-handoff.md).

### Phase 4 — Build final review and recording support

**Input:** Phase 2 evaluator and call-end events. **Output:** A versioned automated report for each completed call.

- [x] **P4.01** Enqueue final review idempotently on call completion. Re-evaluate the complete transcript against effective evidence, reconcile every live finding and list newly discovered violations. Link each intervention to its observed outcome when available. Preserve the original live trail.
- [x] **P4.02** Transcribe supplied recordings on CPU. Preserve timed segments, speaker attribution, source and model settings. Apply all three policies to attributed speech and record which evidence supports the final result. Evaluate disagreements between live and recorded evidence explicitly. Mark the affected outcome inconclusive when negation, speaker or decisive facts cannot be resolved.
- [x] **P4.03** Publish a report even when required evidence is missing. Use a documented, bounded evidence-wait policy and include that wait in report timing. A later record appends a reassessment to the same case. Make retries safe after partial processing and distinguish failed audio jobs from completed reports with inconclusive policy findings.
- [x] **P4.04** Test matched transcript and recording paths, including a live transfer followed by an audio dropout on the decisive word. Verify an unresolved final result, a single referral and a visible original transfer. Include a full-conversation finding first established after the live audit.

**Exit check:** Completed calls yield traceable reports. For an uncertain finding, the report explains what evidence is missing, which prior action occurred and where a reviewer should look.

- [x] **P4.05** Complete the [end-of-phase verification](#verification-required-at-the-end-of-every-phase) and link the [passing results for this revision](./docs/verification/final-review.md).

### Phase 5 — Complete reviewer and release workflows

**Input:** Phases 3 and 4. **Output:** Local browser review and two distinct quality-engineering views.

- [x] **P5.01** Open a case from the queue at the disputed turn with surrounding original text, speaker, timing, policy, uncertainty reason, evidence revisions and intervention trace. Seek available audio to the disputed segment. Provide usable assessment controls on transcript-only cases.
- [x] **P5.02** Save the reviewer’s decision against the finding. Opening a case preserves its inconclusive outcome. Exercise save, reopen, repeated final processing and post-referral evidence arrival. Show the initial finding, automated revisions and human assessment together.
- [x] **P5.03** Pair release runs by scenario, loan facts and audit-rule version. Show both calls and classify new, persistent and resolved violations. Show missing pairs and uncertain comparisons separately. Test one example of each classification.
- [x] **P5.04** For observed calls, group by release, policy and observation window. Display distinct flagged calls, assessed calls, total eligible calls, affected-call rate and assessment coverage. Define assessment eligibility and denominators in the view. Handle zero denominators explicitly. Link to contributing calls and identify changes in call mix.

**Exit check:** A reviewer can play audio from the disputed turn, save an assessment and recover it after reopening. Two same-policy findings on one call count once in the observed-call numerator. An absent release pair cannot count as a fix.

- [x] **P5.05** Complete the [end-of-phase verification](#verification-required-at-the-end-of-every-phase) and link the [passing results for this revision](./docs/verification/reviewer-workflows.md).

### Phase 6 — Qualify detection on unseen and degraded inputs

**Input:** End-to-end audit and reviewer workflow. **Output:** A fixed evaluation set and reproducible correctness report.

- [x] **P6.01** Keep held-out conversations and paraphrases separate from rule development. Split by underlying conversation before constructing translations, alternate scripts or degraded recordings. Store the seed, fixture inventory and rule/model versions with each result.
- [x] **P6.02** Cross English, Hindi and mixed calls with clean speech, background noise, overlap and short dropouts. For all 12 groups record sample count, missed violations, incorrect findings and inconclusive referrals. Track false interventions and misses by language, policy and first sufficient turn on both input paths.
- [x] **P6.03** Mark each degradation span and link to the clean reference in the scoring data only. Label both what happened and what the supplied evidence supports. Check “never” and “मत” loss, overlap that changes speaker attribution, and degraded examples where enough evidence survives to decide.
- [x] **P6.04** Run unit tests for normalization and policy semantics, edge cases for delayed evidence and language switching, invariant tests for duplicate deliveries and handoff, and end-to-end browser and simulator checks. Report failures and example call IDs alongside aggregate results.

**Exit check:** Every policy has live and recorded coverage in every language group. The report distinguishes an incorrect clear verdict, a missed violation and a justified referral. A reviewer can reproduce an individual error from the manifest.

- [x] **P6.05** Complete the [end-of-phase verification](#verification-required-at-the-end-of-every-phase) and link the [passing results for this revision](./docs/verification/correctness-evaluation.md).

### Phase 7 — Measure live capacity and set final-report deadlines

**Input:** Qualified evaluator, fixed scenarios and working reviewer interface. **Output:** Reproducible benchmark results and two evidence-based deadlines.

- [x] **P7.01** Build an open-loop scheduler that starts calls at the offered rate regardless of auditor throughput. Fix call lengths, turns, internal event spacing, language mix, recording share and evidence delays across runs. Sample actual queue depth and active calls over wall-clock time.
- [x] **P7.02** Run 100,000 / 86,400 ≈ 1.16 starts/s and 100,000 / 36,000 ≈ 2.78 starts/s. Then start at 2.78/s, increase to a declared burst rate for a declared duration, and return to 2.78/s. Publish actual duration and volume. Label daily projections from shorter runs as extrapolations.
- [x] **P7.03** For each interval, count offered and completed calls, turns/s, active calls and both live and final backlogs. Report peak backlog, recovery time to pre-burst depth, or residual backlog at cutoff. Measure from receipt of the first sufficient turn until availability in the reviewer interface, including queueing and publication. Instrument the consumer to include any delivery or polling delay. Time an ambiguous flag and its escalation separately.
- [x] **P7.04** Reconcile expected and delivered alerts by call, policy and decisive turn. Publish misses, extra alerts, sample count, percentage within 1,000 ms and p95/p99. An empty alert sample has no measurable latency percentile. Report each phase’s measured result against the 95% target.
- [x] **P7.05** On the Intel Core i5-1240P, CPU only, replay matched transcript-only and recorded calls under documented concurrent load. Time call end to automated report availability, including waits, queueing and transcription. Publish median, p95, sample size, call durations, failures and unfinished jobs separately for each path. Record model, execution backend, workers, threads, available RAM and container limits. Measure human handling separately.
- [x] **P7.06** Set a deadline for each path from its observed distribution, state the workload and percentile it covers, and confirm it in a repeat run. Profile queue growth and resource use to identify the first likely bottleneck at 10× load. Explain a mitigation tied to that measurement and distinguish projected behavior from measured behavior.

**Exit check:** A reader can reproduce the offered workload, evaluate coverage alongside latency, and trace each deadline to measurements. If a target fails, identify the constrained stage, repeat after a targeted change and retain both results.

- [x] **P7.07** Complete the [end-of-phase verification](#verification-required-at-the-end-of-every-phase) and link the [passing results for this revision](./docs/verification/capacity.md).

### Phase 8 — Package and rehearse the submission

**Input:** Passing acceptance checks and measured results, with remaining limitations documented. **Output:** Reproducible sample and technical defense materials.

- [x] **P8.01** Pin dependencies and model artifacts. Package the sample fixtures, published schedule snapshot and minimum assets needed for the full sample path. Document the exact build-and-run command, prerequisites, asset provisioning, sample size and expected browser location in `README.md`.
- [x] **P8.02** Time the command in the documented clean environment. Include build, startup and sample processing. Record any cached assets or setup assumptions explicitly. Verify completion within 180 seconds and report this separately from the daily traffic benchmark.
- [x] **P8.03** Document the audit flow, evidence timing, intervention trace, test and benchmark commands, reviewer walkthrough and known limitations. Write `SUBMISSION.md` within 800 words, including the mandatory AI assistance audit log and measured results.
- [x] **P8.04** Rehearse a defense using an unseen conversation, delayed evidence, a rejected handoff, an inconclusive recording and a burst plot. Show the original turn, timing, action, final decision and supporting measurement for each relevant claim.

**Exit check:** A fresh evaluator can run one command, observe the sample results, review a case, rerun the tests and locate the benchmark evidence. Verify the submission word count including the AI log. Close the plan only when the two measured deadlines, sample runtime and remaining limitations are recorded.

- [x] **P8.05** Complete the [end-of-phase verification](#verification-required-at-the-end-of-every-phase) and link the [passing results for this revision](./docs/verification/submission.md).

### Phase 9 — Improve recorded-call accuracy

- [x] Trace the shipped recording errors through recognition, repayment extraction and final reconciliation.
- [x] Preserve the original Hindi evidence while interpreting spoken repayment values, route mixed speech by language, and refer interrupted or unclear evidence.
- [x] Repeat the 24-recording comparison and score independent WAVs frozen before implementation. Verify the cumulative suite and the running reviewer. [Results and remaining errors](docs/verification/recorded-accuracy.md)

### Phase 10 — Verify and package the final release

**Input** — The updated recording pipeline and the existing offline sample. **Output** — A verified Windows x64 archive, SHA-256 sidecar, and submission report.

- [x] **P10.01** Verify the application functions, named browser callbacks, and release builder. Pass 82 cumulative tests and rehearse the reviewer workflows. [Regression and walkthrough](./docs/verification/submission.md#offline-package-and-walkthrough)
- [x] **P10.02** Compare the pre-change and release pipelines with seed 7021, fixed evidence timing, and independent open-loop arrivals. Record intake queueing, SQLite write-lock timing, and reviewer delivery. [Raw evidence](./docs/verification/shipped-run-data.json.gz)
- [x] **P10.03** Pass the one-second alert gate at both steady rates and in every interval of two 3× burst trials on the Intel Core i5-1240P. Measure the 10× diagnostic separately. [Burst and recovery](./docs/verification/submission.md#burst-and-recovery)
- [x] **P10.04** Confirm the 3-second transcript and 45-second recording deadlines on two matched calling-window runs. Rerun the 12 recording groups and five frozen recordings and document residual errors. [Steady traffic and deadlines](./docs/verification/submission.md#steady-traffic-and-report-deadlines)
- [x] **P10.05** Build and checksum the offline package. Verify the fresh 27-call sample, 24 reports, two CPU transcriptions, three open handoffs, and journal integrity within the packaged walkthrough. [Offline package and walkthrough](./docs/verification/submission.md#offline-package-and-walkthrough)
- [x] **P10.06** Include the source and benchmark evidence and verify the 800-word limit including the AI assistance audit log. [Submission report](./SUBMISSION.md)
