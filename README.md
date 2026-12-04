# Yubi voice agent safety audit

Audit synthetic repayment reminder calls as transcript turns and evidence arrive. The local reviewer shows the original words, the reason for each alert, and the evidence available at that point.

## Review a live call

```sh
python -m src live
```

The browser opens on “Which code did you receive?” with an ambiguity flag. Press Enter in the terminal to deliver the Hindi clarification. The reviewer shows the linked OTP violation and the requested pause and transfer while the call is open. Press Enter again to deliver completion. Ctrl+C stops the server. Restarting resumes the same call. Choose an unused `--seed` or `--db` path to watch it from the beginning again.

Use `--conversation roman-warning` to run the safe ending in Romanized Hindi. Use `python -m src live --scenario b --verification delayed --loan delayed` to step through a disclosure and a date mismatch while records arrive. Select an evidence link in the browser to inspect its receipt. Phase 2 persists requested actions. The handoff simulator is scheduled for Phase 3. [Live audit verification](docs/verification/live-audit.md)

## Run the sample

From the repository root with CPython 3.12.0 installed, run

```sh
python -m src
```

The command opens the sample report on loopback at port 8765. The terminal prints its direct URL. Press Ctrl+C to stop. Python imports the source directly and uses its bundled SQLite library. There are no external packages, build tools, model downloads, recordings or network services to provision. The bundled English fixture is under 1 KiB. Cold-start timing assumes Python and a browser are already installed.

The sample contains three turns and a completion event at 7.2 simulated seconds. The seed selects the identity of a replay of this fixed conversation. The default is 42. Run the same command again to inspect the same report. The journal lives in `.audit/demo.sqlite3`. For a fresh independent run, pass an unused database path with `--db`. Use `--no-browser` to open the printed URL yourself and `--port 0` to choose an available port.

## Run checks and measurements

| Command | Current scope |
|---|---|
| `python -m unittest discover -v` | Cumulative regression suite from the repository root. A failure returns a nonzero exit status. |
| `python -m src evaluate` | Check the original sample, live decisions across 36 evidence variants, and turn-level outcomes and interventions for 27 labeled English, Hindi and mixed-language calls. A discrepancy returns a failing exit status. |
| `python -m src contracts` | Inspect two scripted decision revisions, their linked evidence and the exact history available to each. Repeating the command reuses the same journal. |
| `python -m src benchmark` | Time one fresh sample replay from fixture loading through report assembly with a monotonic clock. |

Evaluation and benchmark modes use disposable databases. Both accept `--seed`. Their scope will expand with the held-out evaluation and traffic benchmarks in the implementation plan.

The cumulative tests use loopback HTTP and a locally installed Chromium-based browser for the refresh and reconnect check. Set `YUBI_CHROMIUM` to the executable if Chrome, Chromium or Edge is installed outside a detected location.

## Inspect the repayment fixtures

Run `python -m src demo --scenario b --verification absent --loan delayed` to open the date-only mismatch in the browser. Run `python -m src evaluate --scenario b --verification absent --loan delayed` to inspect the expected alert turns and final policy labels for that delivery pair. The [contract guide](docs/event-contracts.md) describes all four conversations, source provenance, validity dates and receipt ordering. The [Phase 1 verification record](docs/verification/event-contracts.md) includes the acceptance results and worked replay.

## Follow a call through the code

The [fixture manifest](fixtures/reminder-en-v1.json) supplies the sample to [simulation](src/simulation.py). [Ingestion](src/ingestion.py) commits each received event to the [SQLite journal](src/storage.py). [Final review](src/final_review.py) assembles a report from committed events after completion. The [reviewer](src/reviewer.py) reads this report each time its URL is opened. [Run modes](src/measurements.py) share the same replay path.

The [implementation plan](implementation.md) tracks phase gates. Automated checks live under [tests](tests/). The [runnable skeleton verification record](docs/verification/runnable-skeleton.md) links the function inventory, observed results and AI assistance log.
