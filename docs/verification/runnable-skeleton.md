# Runnable skeleton verification

**Gate passed on December 4, 2026.** Application revision `6f9f953` on `main`. The commit containing this record adds the function inventory, its regression check, and the handoff documentation. Environment used for verification was Windows 11 build 26300, CPython 3.12.0 x64, bundled SQLite 3.42.0 and Chrome 158.0.8127.108. Runtime requires only Python and its standard library.

## Replay this check

Run from the repository root with loopback access. Choose an unused path for the first journal and reuse it on the second launch.

```sh
python -m unittest discover -v
python -m src evaluate
python -m src benchmark
python -m src --db .audit/review/demo.sqlite3 --port 0 --no-browser
```

Open the printed URL. Opening the same origin at `/` redirects to the report. Stop with Ctrl+C and repeat the last command. The OS may assign a new port. The report path and event content remain stable.

## Results by requirement

| Task | Expected | Observed and verified by |
|---|---|---|
| P0.01 | Modular source, reproducible local setup and a cumulative regression command | All eight component boundaries are under `src/`. The README documents the pinned Python runtime and offline setup. The suite passed 10 tests, 0 failures, 0 errors and 0 skips. The [function inventory](../function-tests.md) maps all 12 project-defined application functions to named tests. |
| P0.02 | One sample command, separate evaluation and benchmark modes, timed clean start | `test_command_to_report_and_restart` started a fresh Python process and database, followed the root redirect, and read the response body. The first working build took 0.312 s from before launch to receipt of the full report. The final verification measured 0.296 s fresh and 0.243 s with the existing journal. Timing includes imports, fixture loading, SQLite writes, listener startup and HTTP retrieval. The test uses an allocated port with browser auto-launch disabled. Browser startup and paint are outside this measurement. |
| P0.02 modes | Evaluate the current fixture and measure its single-call processing cost | `python -m src evaluate` reported `passed=true` for four events. `python -m src benchmark` reported one call, three turns and 71.486 ms for fresh replay through report assembly. This sample measures the skeleton only. Held-out quality, daily capacity and recording deadlines have their own later gates. |
| P0.03 | An accepted turn survives restart. Completion publishes a browser report for the seeded fixture. | Fixture [reminder-en-v1](../../fixtures/reminder-en-v1.json), seed 42, report path `/reports/reminder-en-v1-42`. The browser matched the three original texts with Agent at 0.000 s, Borrower at 2.500 s and Agent at 5.000 s. Status was Completed, duration 7.200 s and policy assessment Unevaluated. The [AI assistance log](../ai-assistance.md) records how this was built and checked. |
| P0 exit | Rerunning the same seed yields the same events and report identity | `test_restart_replay_and_publication` interrupted replay after the first turn, reopened the journal and finished the call. `test_command_to_report_and_restart` launched the actual command twice and compared the complete HTML and persisted event history. Both runs produced the same report and exactly four events in order. |
| P0.04 | Exercise the integrated workflows and check error evidence | Chrome followed the root redirect from a fresh journal. The application logged HTTP 302 then HTTP 200. The browser accessibility tree contained the full transcript, both headings and all four report fields. Browser console and uncaught error logs were empty. The application runs synchronously in this phase. |

## Failure and rerun record

The first sandboxed HTTP regression reached server startup, then the client failed to connect to loopback with `PermissionError: [WinError 10013]`. The expected result was HTTP 302 followed by 200. Rerunning the same command with loopback access passed. The final regression also exercised an idle browser connection alongside an active request. The intentional malformed-input, unknown-route and failed-evaluation checks all produced their expected outcomes. No unexplained discrepancy remains.
