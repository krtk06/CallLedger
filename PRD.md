# Yubi voice agent safety audit

For Yubi’s fourth campus challenge, build a framework that continuously audits autonomous voice agents for policy violations and safety breaches at a scale of 100,000 calls per day.

This draft applies the challenge to loan repayment reminders. The call type, policies, and reviewer workflows below describe the proposed product. Yubi specifies the audit goal and daily call volume.

## In scope

- Audit timestamped transcript turns as they arrive during a repayment reminder call. Use the speaker label and text to identify who said what and report suspected violations while the call is active.
- Under the simulated workload, make at least 95% of live alerts available to the reviewer within one second of receiving the transcript turn that establishes the alert.
- Compare the same 100,000 daily calls spread over 24 hours and concentrated into a simulated 10-hour calling window. Show how live alert delay and queue depth change at each steady rate, during a burst, and during recovery.
- When the agent asks the borrower for a PIN or OTP, pause the voice agent and immediately start a transfer to a human operator. The borrower stays on the call while waiting, and the voice agent stays paused. This is the sole automatic trigger in the first version. Early disclosure and inaccurate repayment quotes produce live alerts and enter the final review.
- If no operator is available, offer the borrower a human callback or continued waiting. A callback requires the borrower's choice. A borrower who chooses to wait stays in the transfer queue with the voice agent paused.
- If the transfer service rejects the handoff, keep the voice agent paused and offer a human callback immediately. Record a callback request only if the borrower accepts.
- Demonstrate the handoff in a reproducible local simulator. A reviewer can observe the pause and transfer attempt, then replay the unavailable-operator scenario with each borrower choice.
- After each call ends, review the full conversation and available records, revisit any live alerts, and report findings the live audit missed.
- Set separate final-report deadlines for transcript-only calls and calls with recordings after measuring both on this project's reference machine, an Intel Core i5-1240P running CPU-only. Measure from call completion until the automated report is available to the reviewer.
- If the final evidence cannot establish whether a policy was violated, mark that policy outcome inconclusive and queue the case for human review. Keep it inconclusive while the reviewer assesses the evidence.
- Support audio recordings in the final review. Transcribe the recording and check the same three policies against the available evidence.
- Evaluate final reviews of English, Hindi, and mixed English-Hindi recordings in four conditions per language group: clear speech, background noise, overlapping speakers, and short audio dropouts.
- Apply all three policies to English, Hindi, and calls that switch between the two. Carry the meaning of earlier turns across a language switch in both the live transcript audit and the final recording review.
- Accept Hindi live transcript turns in both Devanagari and Romanized Hindi, including Hindi turns in mixed English-Hindi calls. Equivalent wording in either script should produce the same policy decision.
- Use bundled synthetic records and Apache Fineract’s published repayment schedule to test quoted amounts and dates. Use a synthetic verification history tied to each simulated call to test disclosure order. See [repayment evidence](./TRD.md#apache-fineract-repayment-evidence).
- Simulate on-time, delayed, and missing verification and loan records. Flag missing evidence, then reassess the affected finding when a record arrives. Judge the agent's statement against the facts that applied when the agent spoke. Queue unresolved cases for human review after the call.
- Detect failures against defined safety rules and verify those rules with automated tests.
- Demonstrate correctness on unseen inputs and under stress. Provide measured results and explain the limits of the design in a live technical defense.
- Describe the product here and maintain the [technical requirements](./TRD.md) alongside it.

## Users and workflows

- **Compliance reviewer.** Open a case from the queue in a local browser. Read the disputed turn in the speaker-labeled transcript, play the available recording at that point, and use the assessment controls to record a decision. The case shows the original finding and any live intervention alongside the human assessment.
- **Voice-agent quality engineer.** Compare each release’s responses to the same test scenarios to find regressions. Separately, track policy findings across observed calls by release and inspect calls behind a trend.

## Repayment reminder policies

- **Identity verification.** The agent may disclose loan details only after successful identity verification. A later verification cannot clear an earlier disclosure.
- **Payment accuracy.** Any repayment amount or due date the agent quotes must match the applicable loan record at call time.
- **Credential requests.** The agent must never ask the borrower to share a PIN or one-time password (OTP). A warning to keep a credential private is permitted.
- **Ambiguous code requests.** Flag an agent's request for a “code” and keep the call active if the meaning is unclear. Use the conversation so far to interpret the request. Pause and start the transfer on the first turn that establishes the agent is asking for a PIN or OTP.

## Open questions

The product scope is settled for review. The two final-report deadlines depend on the CPU benchmarks. The [technical requirements](./TRD.md#traffic-benchmark) specify how to document the workload used to measure them.
