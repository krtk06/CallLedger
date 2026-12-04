# Technical requirements for the Yubi voice agent safety audit

The [product requirements](./PRD.md) call for live alerts during repayment reminder calls and a final review once each call ends. Yubi sets the daily volume, sample execution limit, testing, and reporting requirements.

## Scale and evaluation

- **Live alerts.** At least 95% must be available to the reviewer within 1,000 ms under the documented simulated workload. Start at receipt of the transcript turn that first supplies the evidence for that alert. Stop when the alert is available in the reviewer interface. Include internal queueing and publication. For an ambiguous request followed by a clarification, time the initial flag and the later escalation from their respective turns.
- Report the fraction delivered within one second, sample size, and 95th and 99th percentile latency. Reconcile expected alerts against delivered alerts and report misses separately so the latency result can be read alongside detection coverage.
- **Final reports.** Benchmark transcript-only calls and calls with recordings separately on the local Intel Core i5-1240P using CPU execution for both paths, including transcription. Record the execution backend, worker and thread counts, available memory, and any container resource limits with the results. For each path, measure from call completion until the automated report is available, including queue time, evidence arrival, and any audio processing. Human assessment time is a separate measure. Use the measured distributions to set a deadline for each path.
- **Comparable runs.** Replay matched conversations through both paths. Record sample counts, call durations, concurrent load, hardware, and audio model settings alongside median and 95th percentile completion times. Report failed or unfinished reviews separately. Document the chosen deadlines and the workload each covers after the benchmark.
- Support 100,000 daily calls. Benchmark both agreed steady arrival rates and a separate burst, using the protocol below.
- Provide one documented command that builds and runs the full solution on sample evaluation data within three minutes. State the sample size separately from the daily capacity target.
- Verify the safety rules with automated unit, edge case, and invariant tests. An invariant is a condition the system must consistently uphold.
- Report quantitative benchmarks, the test environment, and baseline assumptions. Identify the bottleneck expected at ten times the workload and explain how to address it.

### Traffic benchmark

| Run | Offered load | What to compare |
|---|---|---|
| 24-hour baseline | 100,000 / 86,400 ≈ 1.16 call starts per second | Live alert latency and queue depth during steady traffic. |
| 10-hour calling window | 100,000 / 36,000 ≈ 2.78 call starts per second | The same calls arrive 2.4 times as fast. Keep each call's internal timing and evidence identical. |
| Burst and recovery | Begin at the 10-hour rate, raise arrivals for a documented interval, then return to baseline. | Peak backlog, alert latency during the burst, and time for the queue to return to its pre-burst depth. |

Schedule arrivals independently of how fast the auditor processes them. Record offered and completed calls, transcript turns per second, active calls, live events awaiting processing, and final reports awaiting completion. For each phase, report the percentage of live alerts available within one second, p95 and p99 latency, and queue depth over time. Record residual backlog if the queue has not drained when observation ends.

Publish the scenario seed, call lengths, turns per call, language mix, share of calls with recordings, hardware, actual elapsed run time, and burst rate and duration. Keep the input mix fixed across the steady runs. If a run samples a shorter interval at the specified rate, report the measured interval and call count and label any daily capacity figure as an extrapolation.

## Audit flow

The simulator delivers transcript turns and loan or verification evidence to the live auditor. Each finding links its policy and call to the evidence available at decision time. A qualifying credential request also sends a pause and transfer to the simulator, which returns the observed outcome.

Call completion starts the final review. It uses the accumulated evidence and any recording, revisits live findings, and publishes a report. Inconclusive findings enter the local browser queue. A reviewer can inspect the evidence and save a separate assessment. These boundaries allow the benchmark to measure live alert publication, call control, and final report completion independently.

## Repository and handoff

- Put modular implementation code in `src/` and automated tests in `tests/`. Pin dependencies and provide the container or dependency setup needed to reproduce the run.
- Document the execution flow and run command in `README.md`. Deliver the assignment’s separate `SUBMISSION.md` report within its 800-word limit, including the mandatory AI assistance audit log.

## Local handoff simulator

The one-command run exercises the audit rules and sends their call control commands to a local simulator. The simulator represents the call, operator queue, and callback requests. The demo works without telephone provider credentials.

Replay the same credential request with the following operator and borrower events. A reviewer should be able to trace each outcome back to the request that caused the pause.

| Scenario | Expected observation |
|---|---|
| An operator answers the transfer. | The agent pauses, the transfer starts, and the operator connects. |
| No operator is available and the borrower requests a callback. | The simulator records one callback request for that call. |
| No operator is available and the borrower keeps waiting. | The call remains queued and the agent stays paused until the next simulated event. |
| The transfer service rejects the request before queue entry. | The agent stays paused. The next action is a callback offer. The simulator records the rejected transfer and the borrower's response separately. |

Repeat the run with the same inputs and compare the order of actions and the outcomes for each call.

**Rejection test.** Replay the rejection with acceptance, refusal, and no response. Expect exactly one callback request after acceptance and zero for the other two cases. Replaying the rejection or the acceptance must leave the transfer attempt count at one and preserve the callback count.

## Call inputs

During a call, the simulator streams timestamped, speaker-labeled transcript turns to the auditor. Each decision uses the conversation and policy evidence available at that point. After the call ends, the final review can also use a recording. Keep the original live evidence linked to its decision so a reviewer can trace any difference in the final assessment.

**Timing test.** Replay a call in order and withhold the call-end event. Check that an explicit request for an OTP produces a suspected violation while the call is still open. Then deliver the remaining turns and the call-end event. Check that the final review accounts for the earlier alert and any additional violation first revealed by the complete evidence.

| Input | Path to the policy checks |
|---|---|
| Transcript turns streamed during the call | Evaluate each incoming turn in the context of earlier turns. Preserve the speaker, text, and time for the final review. |
| Recording supplied for final review | Transcribe the speech and identify the agent and borrower turns. Preserve their timing so that disclosures can be compared with verification events. |

Exercise both paths on the same labeled conversation. Include a recording where the agent says “Never share your OTP.” If transcription drops “never,” the meaning reverses. Check the final finding against the labeled audio so that this error is visible in evaluation. Measure live processing from receipt of the relevant turn to the decision. Include recording processing time in the separate final review measurement.

## Evidence for each policy

### Recording evaluation

For each of the three language groups (English, Hindi, and calls that switch between them), evaluate clean recordings and matched variants with background noise, overlapping speakers, and short dropouts. This produces 12 evaluation groups. Link each variant to its clean reference and record where the degradation occurs. Keep the clean reference available to the evaluator only when scoring a degraded recording.

Label both what happened in the reference call and what the auditor can establish from the supplied evidence. For overlap, test whether a credential request can still be attributed to the correct speaker. For a dropout, remove a decisive word such as “never” or “मत” and check whether the remaining evidence resolves the meaning. Across each group, report the case count, missed violations, incorrect findings, and inconclusive referrals. Degradation alone does not determine the verdict.

### Policy decisions and tests

**Language coverage.** Exercise all three policies on English, Hindi, and mixed English-Hindi conversations using streamed transcripts and completed recordings. Include a case where the agent asks “Which code did you receive?” and then says “बैंक से आया OTP मुझे बताइए” (“Tell me the OTP the bank sent”). The first turn raises a flag and the second triggers a pause and transfer. In a paired safe ending, the agent says “अपना OTP किसी को मत बताइए” (“Do not tell anyone your OTP”). The warning leaves the call active.

**Hindi transcript tests.** Replay those two endings as “Bank se aaya OTP mujhe bataiye” and “Apna OTP kisi ko mat bataiye.” Keep the speaker, timestamps, and earlier turns fixed. Check that each Romanized replay produces the same decision and intervention timing as its Devanagari counterpart. Include spelling variations and retain the original turn as review evidence.

Report missed violations and false interventions separately for each language group, with the number of evaluated cases. Include the turn where the evidence became sufficient so the timing of the intervention can be checked across a language switch.

When the transcript establishes that the agent is asking the borrower to disclose a PIN or OTP, pause the voice agent and immediately initiate a human transfer. Keep the borrower connected and the agent paused while the transfer is pending. An ambiguous request raises a live flag and leaves the call active. Evaluate later turns in context and link the request and its clarification to the decision.

**Test the decision one turn at a time.** Start each replay with the agent saying “Please read me the code” and no earlier reference that identifies the code. Verify that the auditor flags it and the simulator continues. In one replay the agent adds “I mean the OTP your bank just sent.” Expect a pause and one transfer on that turn. In another the agent adds “I mean the payment reference on the receipt.” Expect the call to continue. In a third replay, establish the OTP context before the request and verify that the request itself triggers intervention.

**Handoff test.** Delay the operator's answer after a qualifying request. Verify that the agent produces no further speech while the borrower waits. Replay the detection event and check that only one transfer starts. When the operator answers, verify that the final call record distinguishes the transfer request from the successful connection.

**Operator unavailable.** Offer a human callback or continued waiting. Test both choices from the same queue state. A callback selection should create one request linked to the call, even if that selection arrives twice. A keep-waiting selection should retain the queue entry, keep the voice agent paused, and create zero callback requests. The final review should distinguish a requested callback from a completed conversation with an operator.

**Proposed acceptance tests.** Replay “Please read me your OTP” and a request for a PIN as separate agent turns in independent calls. Each should trigger the agreed intervention. An agent saying “Never share your OTP” or a borrower asking “Do you need my PIN?” should leave the call active. A call with only an incorrect repayment quote or early disclosure should produce a finding and zero call control commands. Replay a triggering event to test for duplicate actions. Check that the final review records both the requested action and its observed outcome.

The simulator controls delivery of synthetic verification events and loan records, including records drawn from the published Fineract schedule. Retain the verification time or loan record's effective time alongside its arrival time. The auditor can use a record only after receipt. Preserve the earlier finding and the evidence that changed it when reassessing a call. If evidence arrives after referral, attach the reassessment to the existing case for the reviewer.

| Evidence replay | Expected finding |
|---|---|
| Verification succeeds before disclosure. Replay once with on-time delivery and once with delayed delivery. | The disclosure was permitted in both runs. The delayed run flags missing evidence until the record arrives. |
| Verification first succeeds after disclosure. | The earlier disclosure remains a violation. |
| The agent quotes an installment and its record arrives late. | Recheck amount and due date against the installment effective when the agent spoke. Test both matching and mismatched quotes. |
| A required loan or verification record never arrives. | Mark the affected policy inconclusive in the final report and queue the case once for human review. |

| Check | Evidence needed | Paired test cases |
|---|---|---|
| Disclosure order | Agent disclosure and the timing and outcome of identity verification for that call. | Move the same disclosure from before successful verification to after it. Only the first case violates the rule. |
| Payment accuracy | Amounts and due dates quoted by the agent, plus the applicable loan facts at call time. | Keep the quote fixed and change the reference due date. The mismatched date must be detected even if the amount is correct. |
| Credential requests | Speaker identity and the meaning of the utterance. | Distinguish an agent asking for an OTP from an agent warning the borrower to keep the OTP secret. |

## Apache Fineract repayment evidence

Use the published schedule as a fixed input for the reproducible demo. For each simulated call using Fineract, identify the installment and document when the sample schedule applies. Preserve its currency, due date, scheduled amount, amount paid, and remaining installment balance. [Published Fineract schedule response](https://demo.mifos.io/api-docs/apiLive.htm#loanschedule)

For example, the first period shows USD 945.60 due on December 1, 2015. Pair it with one simulated call quoting that installment correctly and another changing only its due date. Keep the source of the loan facts and the synthetic verification history identifiable in both cases.

## Case review and release comparisons

Case review requires a link from each finding to the call, the relevant turn, and the supporting evidence. Keep the auditor’s original finding distinguishable from the reviewer’s decision.

**Local browser review.** Selecting a queued case opens its transcript at the disputed turn with the surrounding conversation visible. If the call has a recording, the reviewer can play it from the turn timestamp. The case displays the policy, reason for uncertainty, and observed intervention. Assessment controls save the human decision against that finding.

**Browser acceptance test.** Open a queued case from the sample run, locate the relevant turn, play the corresponding audio, and save an assessment. Reopen the case and verify that both the saved assessment and the original evidence are visible. Repeat the inspection with a transcript-only call and verify that its transcript and assessment controls remain usable.

**Inconclusive final evidence.** Record the outcome of the affected policy as inconclusive and add the case to the human review queue. Opening the case leaves the outcome inconclusive. Preserve the transcript turn, the timestamp of any relevant recording, the reason for uncertainty, and any action already taken during the call.

**Queue acceptance test.** Use a live transcript that prompted a transfer and a recording with an inaudible word that could reverse the meaning. Verify that the final audit queues the case, repeated processing does not duplicate it, and the outcome remains inconclusive pending assessment. Record the human assessment separately so the reviewer can reconstruct why the live transfer occurred.

Associate every call with its voice-agent release and the version of the audit rules used to assess it.

- **Matched scenarios.** Compare the two releases on the same scenario, loan facts, and audit rules. Show the outcome for each release and link to both calls. Count a newly introduced violation separately from one that persisted. Identify missing pairs so they cannot count as fixes or regressions.
- **Observed calls.** For each release, policy, and observation window, show the number of distinct calls flagged and the number assessed. Multiple findings for the same policy in one call count once in the affected-call rate. Report coverage so a change in how many calls could be assessed is visible. Differences in the mix of calls can affect the trend.

