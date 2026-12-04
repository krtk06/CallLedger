# Yubi voice agent safety audit

Replay a synthetic repayment reminder call and inspect the completed transcript in a local browser. The runnable skeleton records receipt and completion. Policy assessment is shown as **Unevaluated**.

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
| `python -m src evaluate` | Replay the bundled fixture twice, check persisted events and report identity, and return a failing status on a discrepancy. |
| `python -m src benchmark` | Time one fresh sample replay from fixture loading through report assembly with a monotonic clock. |

Evaluation and benchmark modes use disposable databases. Both accept `--seed`. Their scope will expand with the held-out evaluation and traffic benchmarks in the implementation plan.

## Follow a call through the code

The [fixture manifest](fixtures/reminder-en-v1.json) supplies the sample to [simulation](src/simulation.py). [Ingestion](src/ingestion.py) commits each received event to the [SQLite journal](src/storage.py). [Final review](src/final_review.py) assembles a report from committed events after completion. The [reviewer](src/reviewer.py) reads this report each time its URL is opened. [Run modes](src/measurements.py) share the same replay path.

The [implementation plan](implementation.md) tracks phase gates. Automated checks live under [tests](tests/). The [runnable skeleton verification record](docs/verification/runnable-skeleton.md) links the function inventory, observed results and AI assistance log.
