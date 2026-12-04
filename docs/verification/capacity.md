# Live capacity and final-report verification

**Phase 7 verification completed December 4, 2026.** Application revision `6010bf1`. The cumulative suite passed **67 tests with zero failures, errors or skips**, including Chromium and CPU recording checks. The steady-rate alert target and both calling-window report deadlines were confirmed. The burst missed the alert target and the 10× diagnostic established the queueing limits.

## Reproduce the workload

Provision the pinned CPU recognizer and set `PYTHONPATH` using the [recording setup](final-review.md). Run each profile against a fresh local journal. Run profiles sequentially so their browser clients and audio workers do not contend with each other.

```powershell
$env:PYTHONPATH = (Resolve-Path .audit/audio-deps).Path
foreach ($loadProfile in 'baseline', 'window', 'burst', 'repeat', 'stress') {
    $drain = if ($loadProfile -in 'window', 'repeat') { 125 } else { 55 }
    python -m src traffic --profile $loadProfile --seed 7021 --drain-seconds $drain --model-dir .audit/models/whisper-tiny --db ".audit/capacity/$loadProfile.sqlite3" --output ".audit/capacity/$loadProfile.json"
}
```

| Profile | Offered starts per second | Scheduled starts | Offering period |
|---|---:|---:|---|
| 24-hour baseline | 100,000 / 86,400 = 1.1574 | 87 | 75 s |
| 10-hour window | 100,000 / 36,000 = 2.7778 | 209 | 75 s |
| Burst and recovery | 2.7778 → 8.3333 → 2.7778 | 98 + 125 + 112 | 35 s, 15 s, 40 s |
| Confirmation | 2.7778 | 209 | 75 s |
| 10× probe | 27.7778 | 417 | 15 s |

The first call starts at the beginning of each interval. Exact rational offsets determine every subsequent start. The producer follows a monotonic clock, including when the auditor is behind. It offers receipts into an unbounded measurement queue, and a single intake thread commits them through the actual audit application. Recorded calls use a clean 16 kHz stereo WAV, attached just before completion. The default cutoff is 55 s after the last scheduled completion or the offering period, whichever ends later. Use `--drain-seconds` for a longer observation of unfinished jobs. Each run can end early after all planned inputs, live observations and reports finish.

The seed and manifest hashes pin the inputs. Six 24-second held-out scenarios supply the four spoken turns at 0.500, 4.500, 11.500 and 16.500 s. The installment receipt arrives at the start. Verification arrives at 1.500 s or 10.200 s according to the source history. Two positions in every 16-call block use the 20-second mixed simulator handoff. It flags the ambiguous request at 5 s and escalates after an explicit OTP request at 10 s. The scheduled agent utterance at 11 s is suppressed, and the operator answers at 18 s. The block opens with a recorded case and its transcript-only twin. The twin uses the same words, receipt times and facts. The recorded scenario rotates through the six source conversations. A partial last block can produce a recorded call without a twin. The report gives actual language mix and audio share. These are finite rate replays. Daily volume and capacity figures extrapolated from them depend on sustaining the observed rates.

## Measurement boundaries

- Live latency starts when the scheduler makes the triggering receipt available to intake. It ends after a client receives and parses the reviewer page's actual HTML fragment over loopback. Each client waits 350 ms after its preceding response, as the browser does. Sixteen client threads share the work. Queued requests and HTTP delays count. This probe measures the server-delivered fragment. The integrated Chrome checks exercise the browser's subsequent DOM update.
- The independent manifest expects a policy, outcome, spoken turn and triggering receipt for each alert. A flag and a later escalation are two denominator entries. The service is given no expected alerts. Misses count toward failing the 1,000 ms target. Extra alerts are counted separately. The report includes an expected-alert denominator and a delivered-only percentage. Percentiles use nearest rank for delivered samples. The median is the ordinary sample median.
- Final timing starts when the completion receipt reaches intake. The probe observes the first committed current report through the same journal the reviewer uses, polling at 125 ms. This includes intake and worker queues, the 500 ms evidence wait, recognition and observation delay. Failed recognition and unfinished reports count separately. Deadlines use finite matched and overall samples. Browser links and playback are checked separately.
- The time series samples offered and completed calls and actual live and final backlog around once per second. Live includes work in service until its write returns. Final includes queued and in-service jobs. The recording backlog is the part of the final queue with a registered recording. Recovery is the first of three consecutive samples at or below the last pre-burst live, final and recording levels. The measured final-report and alert times exclude human review. The mixed handoff's scripted operator wait is 8 s in scenario time.

## Environment

The run used a local Intel Core i5-1240P with 16 logical processors, Windows 11 build 26300, Python 3.12.0 and SQLite 3.42.0. Execution was outside a container. The Windows job reported no configured CPU rate cap or memory limit. Installed physical RAM reported by Windows was 16,892,026,880 bytes, with available memory observed between about 335 and 962 MB during the initial runs. The recording backend was CTranslate2 4.9.1 with faster-whisper 1.2.1 and the pinned Whisper Tiny model `d90ca5fe260221311c53c58e660288d3deb8d356`. It used one recognition worker, two CPU threads, int8, beam size five, and word timestamps. The evidence wait, model and browser polling frequency were fixed.

## Original result and targeted changes

The original shared-worker revision `91bf4d3` delivered all 172 expected baseline alerts within one second. At 2.7778 starts/s it delivered all 416 expected alerts, with 390 within one second (93.75%). The live queue wait rose from a 27.5 ms p95 to 421.8 ms. During the original burst run it reached 19.46 s p95, with 481 live receipts in the queue at its sampled peak. The original burst found all 664 alerts, with 149 within one second (22.44%). The final queue peaked at 200 outstanding jobs. Fourteen remained at cutoff.

Revision `22ffa24` enabled SQLite WAL for fresh journals and separated the transcript and recorded final workers. A controlled test held recognition open while an independent transcript report published, then released recognition and observed one report per call. Under the same calling-window load, matched transcript median fell from the original result to 0.785 s. Live delivery in that run still reached only 75.24% within one second, and two of 14 recordings were unfinished at the 55 s drain cutoff.

Revision `6010bf1` added conditional polling to the real reviewer and the benchmark client. Each unchanged receipt version returns HTTP 304. A changed version renders the current page fragment, and Chrome still retries an interrupted connection. The outcome denominator, 350 ms cadence and client pool are the same. Window and confirmation runs extend the observation cutoff to 125 s to capture the longer end of the recording distribution.

In the first calling-window run at `6010bf1`, intake queue wait was 34.3 ms p95. The client recorded 10,398 unchanged responses out of 12,086 requests. All 416 expected alerts arrived, with 413 (99.28%) within 1,000 ms. The full journal drained in 110.30 s after its first offer.

## Live steady-load results

| Revised profile | Observed duration | Calls offered / completed | Expected alerts within 1 s | Missed / extra | Alert p95 / p99 | 95% target |
|---|---:|---:|---:|---:|---:|---|
| 24-hour baseline | 99.02 s | 87 / 87 | 172 / 172 (100.00%) | 0 / 0 | 505 / 754 ms | Met |
| 10-hour calling window | 110.30 s | 209 / 209 | 413 / 416 (99.28%) | 0 / 0 | 540 / 910 ms | Met |
| Calling-window confirmation | 111.16 s | 209 / 209 | 414 / 416 (99.52%) | 0 / 0 | 763 / 901 ms | Met |

The baseline offered six recordings. Each calling-window run offered 14. During the 75-second offering periods, 61 baseline calls completed and 144 calling-window calls completed in each repeat. Per-second committed turns were 3.91 at the baseline and 9.29 at the calling-window rate. The [summary](capacity-summary.json) separates the offering and drain intervals, including their live target results and queue peaks.

## Automated report deadlines

The qualification workload for the deadlines offers 209 calls at 2.7778 starts/s over 75 seconds. Calls last 20 or 24 seconds. Fourteen calls include a recording (6.70%), and 13 have a separate matched transcript-only replay. The first run's overall p95 was 0.875 s for transcript reports and 22.36 s for recordings. Rounding those up with 0.625 s and 7.64 s of headroom gives deadlines of **1.5 s for transcript reports** and **30 s for recorded reports**, timed from completion receipt to automated availability. These deadlines describe the measured calling-window workload; other traffic mixes and concurrency have separate results below.

| Run and input path | Completed / expected | Median | p95 | Failed / unfinished | Within deadline |
|---|---:|---:|---:|---:|---:|
| Calling window, all transcript | 195 / 195 | 0.701 s | 0.875 s | 0 / 0 | 195 / 195 |
| Calling window, all recording | 14 / 14 | 13.13 s | 22.36 s | 0 / 0 | 14 / 14 |
| Confirmation, all transcript | 195 / 195 | 0.689 s | 0.835 s | 0 / 0 | 195 / 195 |
| Confirmation, all recording | 14 / 14 | 12.94 s | 20.34 s | 0 / 0 | 14 / 14 |
| Calling window, matched transcript | 13 / 13 | 0.729 s | 0.824 s | 0 / 0 | 13 / 13 |
| Calling window, matched recording | 13 / 13 | 13.19 s | 22.36 s | 0 / 0 | 13 / 13 |
| Confirmation, matched transcript | 13 / 13 | 0.668 s | 0.789 s | 0 / 0 | 13 / 13 |
| Confirmation, matched recording | 13 / 13 | 13.61 s | 20.34 s | 0 / 0 | 13 / 13 |

Each calling-window run offered 62 English, 61 Hindi and 86 mixed calls. The peak during the offering interval was 66 active calls. The sample size makes the recorded p95 equal to the largest observed latency in both runs. The deadline recurrence was tested once against a fresh 209-call journal.

The initial ambiguous-credential flags in the 26 scripted handoffs had p95 647 ms. The later escalation on the same calls had p95 881 ms, with 25 of 26 escalations arriving within one second. In the confirmation the respective p95 values were 484 ms and 856 ms, and all 26 flags and all 26 escalations arrived within one second. Call `3d4cb729-31d0-57fe-9ba3-d32132383d3c` had the 1,036 ms escalation in the first run. The two late alerts on `d4d71539-dc3a-5634-a53f-f6870a62bf98` shared the second turn and arrived at 1,212 ms.

## Burst and queue recovery

The revised burst run offered 335 calls, including 21 recordings. The set included 100 English, 98 Hindi and 137 mixed calls. All calls completed and all 664 expected alerts arrived, with zero extras. Overall 485 of 664 (73.04%) arrived within one second, compared with 22.44% for the original run. The revised run ended at 168.60 s with seven recorded reports unfinished.

| Revised interval | Offered / completed | Turns/s | Peak active | Peak live / final / recorded queue | Within 1 s | Alert p95 / p99 | 95% target |
|---|---:|---:|---:|---:|---:|---:|---|
| Pre-burst, 35 s | 98 / 32 | 8.03 | 66 | 2 / 5 / 2 | 144 / 144 (100.00%) | 688 / 774 ms | Met |
| Burst, 15 s | 125 / 41 | 19.27 | 145 | 31 / 8 / 3 | 131 / 157 (83.44%) | 1,551 / 1,811 ms | Missed |
| Recovery, 40 s | 112 / 196 | 15.00 | 154 | 62 / 41 / 13 | 164 / 317 (51.74%) | 2,280 / 2,685 ms | Missed |
| Drain | 0 / 66 | 1.09 | 66 | 1 / 17 / 15 | 46 / 46 (100.00%) | 791 / 908 ms | Met |

The disputed receipt in call `d74776d1-416b-58ae-a911-df61e050de26` arrived 60.273 s after the first offer. Its accuracy alert appeared 3.069 s later. The revised peak live backlog fell from 481 to 62 receipts. The sampled live queue returned to its pre-burst depth of zero after 23.01 s, measured from the start of recovery. The final and recording queues remained above their pre-burst levels at cutoff, with seven jobs awaiting recognition. The p95 time spent in the live intake queue was 1.262 s during the overall burst run, already above the alert target before delivery. Active calls begun during the burst continued producing receipts in recovery. Of the recorded reports published before cutoff, p95 completion was 90.37 s.

![Sampled live, final and recorded queue depth during the original and revised burst](capacity-burst.png)

## 10× diagnostic and capacity limit

The 27.7778 starts/s probe offered all 417 calls during 15 seconds. The 20- and 24-second calls continued to deliver receipts after the offering interval. In the revised run, all 417 calls completed by 93.98 s. All 832 expected alerts arrived, with zero extras and 209 (25.12%) within one second. The alert p95 was 11.16 s and p99 was 16.85 s. The peak live queue was 389 receipts. Intake queue wait reached 18.51 s p95, versus 50.0 ms p95 spent in receipt processing. During the 15-second offering interval 209 of 363 alert triggers arrived within target. The remaining 469 triggers occurred during drain and were all late.

The peak final queue was 73 jobs, with up to 23 recordings outstanding. All 390 transcript reports published by cutoff and had a 21.44 s p95. Nine of 27 recorded reports published. Their measured p95 was 58.42 s, and the other 18 jobs were still awaiting recognition. Those 18 are excluded from the completed-sample percentile. The earlier split-worker run without conditional polling had 1,445 queued live receipts at peak, with 56 expected alerts undelivered at its cutoff. Both 10× runs are included in the archive.

The first measured bottleneck at 10× was the single live intake lane, before alerts could be published. A scaled deployment can partition receipt queues and journals by call ID, with one durable writer per partition, so ordering and interventions remain consistent within a call. Distributing the HTTP readers with those partitions would also spread the polling work. The recording queue needs a separate capacity increase. At a one-in-16 recording share, this 10× arrival rate implies about 1.74 recorded calls/s if sustained. That rate is a projection. CPU recognition workers can be added across independent partitions and sized against measured recording backlogs, using the pinned recognition settings for comparable quality checks. These short runs establish sampled rates and deadline distributions. They leave sustained daily capacity and the higher-load deadlines open.

## Reconcile individual results

The [machine-readable summary](capacity-summary.json) holds the aggregate results and per-interval distributions. The [compressed run data](capacity-runs.json.gz) contains the exact receipt and observation times, matched-call IDs, environment, and every sampled queue depth. The case IDs are deterministic for this seed. To open the sample recorded call in the journal created by the reproduced window run, use the following command.

```powershell
python -m src review --call 2c3792b2-904c-5ae1-9e1f-6c57072cb424 --db .audit/capacity/window.sqlite3 --port 0
```

```python
import gzip
import json

with gzip.open("docs/verification/capacity-runs.json.gz", "rt", encoding="utf-8") as source:
    run = json.load(source)["runs"]["revised-window"]
for alert in run["expected_alerts"]:
    if alert["latency_ms"] is None or alert["latency_ms"] > 1000:
        print(alert["call_id"], alert["policy"], alert["turn"], alert["trigger"], alert["latency_ms"])
```

## Acceptance checks

The browser opened the default three-turn report and all six simulated handoff outcomes. It also opened recording `2c3792b2-904c-5ae1-9e1f-6c57072cb424` directly from the measured journal. The server returned a byte-range response for its 24-second WAV. In the fresh reviewer workspace, **Mixed request** sought to exactly 10.000 s and advanced to 10.164 s after play. **Pending verification** opened at 5.000 s. Both saved assessments and their original automated findings remained visible after reopening. The six release-comparison outcomes rendered, and filtering trends to December 1, 2015 showed one flagged disclosure across two eligible calls. Chrome reported no page errors. Server logs showed an initial 200 followed by 304 for unchanged live fragments.

The timed transcript assessment rehearsal took 1.28 s from page open to confirmation using browser automation and synthetic notes. The operator wait used a separate eight-second simulator event. Real human handling time remains unmeasured.

`python -m src evaluate` passed 36 evidence-delivery variants, 27 multilingual development calls and all six handoffs. The contract replay returned the two expected decisions, including the delayed verification resolution. The existing single-call microbenchmark completed in 79.961 ms.

All five revised benchmark journals and the browser walkthrough journal passed SQLite integrity and foreign-key checks. The archived results reconciled for all ten runs. The two calling-window runs produced 418 reports within their respective deadlines.

| Task | Verification |
|---|---|
| P7.01 | `test_rational_arrivals_and_identical_matched_calls` drains the source queue only after all offers and compares the same seeded call prefix across rates. The raw runs include actual sampled depth. |
| P7.02 | The 75-second baseline and calling window and the 90-second three-interval burst use exact scheduled rates. The observed volumes and durations are reported independently of extrapolated daily rates. |
| P7.03 | `test_real_html_polling_and_committed_final_report` uses the actual reviewer server and committed journal. The measured burst reports offered and completed volume, turns, active calls and sampled queue depth, plus recovery and residuals. |
| P7.04 | `test_lateness_coverage_empty_samples_and_recovery` checks a late alert, a missing alert, an extra alert and an empty denominator. The runs distinguish the initial ambiguous flag from its escalation. |
| P7.05 | The two matched lanes share the same inputs. The report provides both timing distributions and unfinished counts. `test_transcript_worker_publishes_while_recording_waits` holds CPU work to verify lane isolation. |
| P7.06 | The recorded calling-window repeat confirms both deadlines. The original and revised burst and 10× probe give the failure surface and mitigation basis. |
| P7.07 | The [function inventory](../function-tests.md) maps 147 Python functions and methods and two browser callbacks to named tests. `python -m tests.run_regression` exercises the integrated application, including the held-out CPU recording evaluation. |
